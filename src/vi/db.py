"""SQLite — bağlantı + şema (spec Bölüm 10).

Schema-on-write: Claude Code yalnızca sorgular, parse etmez. Long format
(entity, metric, date) triple'ları; append-only; IF NOT EXISTS idempotent.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from vi.config import DB_PATH


def connect(path: Path | None = None) -> sqlite3.Connection:
    target = Path(path) if path is not None else DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def transaction(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL: str = """
-- Şirket metadata (Bölüm 1.3, 10.2)
CREATE TABLE IF NOT EXISTS companies (
    ticker TEXT PRIMARY KEY,
    name TEXT,
    cik TEXT,
    gics_sector TEXT,
    gics_sub_industry TEXT,
    damodaran_industry TEXT,
    country TEXT,
    date_added_sp500 DATE,
    status TEXT  -- 'active' / 'removed'
);

-- Ham fundamental (SEC EDGAR parsed, 23 logical concept × 10 yıl)
-- Spec Bölüm 10.2
CREATE TABLE IF NOT EXISTS fundamentals (
    ticker TEXT,
    concept TEXT,               -- 23 logical concept (tag_resolver çıktısı)
    fiscal_year INTEGER,
    fiscal_period TEXT,         -- 'FY', 'Q1', 'Q2', 'Q3'
    period_end_date DATE,
    filed_date DATE,            -- SEC filing tarihi (PIT look-ahead engelleyicisi)
    value REAL,
    source_tag TEXT,            -- hangi us-gaap tag ile çözüldü
    filing_accession TEXT,
    last_refreshed DATETIME,
    PRIMARY KEY (ticker, concept, fiscal_year, fiscal_period)
);

-- Fiyat verileri (Bölüm 1.2, 10.2)
CREATE TABLE IF NOT EXISTS prices (
    ticker TEXT,
    trade_date DATE,
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    adj_close REAL,
    volume INTEGER,
    PRIMARY KEY (ticker, trade_date)
);

-- Hesaplanmış (materialized) metrikler: piotroski_fscore, beneish_m_score, roc_greenblatt, roic, vs.
CREATE TABLE IF NOT EXISTS company_metrics (
    ticker TEXT,
    fiscal_year INTEGER,
    metric_name TEXT,
    value REAL,
    computed_at DATETIME,
    PRIMARY KEY (ticker, fiscal_year, metric_name)
);

-- Damodaran sektör dataset'leri (Bölüm 6.5)
CREATE TABLE IF NOT EXISTS damodaran_datasets (
    dataset_name TEXT,          -- 'wacc', 'betas', 'margin', ...
    industry_name TEXT,         -- 'Computers/Peripherals', ...
    metric_name TEXT,           -- 'WACC', 'Cost of Equity', ...
    metric_value REAL,
    as_of_date DATE,            -- 2026-01-09 gibi
    source_file TEXT,
    PRIMARY KEY (dataset_name, industry_name, metric_name, as_of_date)
);

CREATE TABLE IF NOT EXISTS damodaran_company_mapping (
    ticker TEXT PRIMARY KEY,
    company_name TEXT,
    damodaran_industry TEXT,
    country TEXT,
    as_of_date DATE
);

-- Makro seriler (Bölüm 7.4): FRED + CAPE
CREATE TABLE IF NOT EXISTS macro_series (
    series_id TEXT,
    observation_date DATE,
    value REAL,
    PRIMARY KEY (series_id, observation_date)
);

-- SEC 8-K event feed (Bölüm 8.3) — Stage A hard filter için kritik
CREATE TABLE IF NOT EXISTS sec_events (
    cik TEXT,
    ticker TEXT,
    filing_date DATE,
    form TEXT,
    items TEXT,                 -- '4.02,5.02' comma-delimited
    accession_number TEXT,
    PRIMARY KEY (cik, filing_date, form, accession_number)
);

-- S&P 500 universe addition/deletion log (survivorship bias için)
CREATE TABLE IF NOT EXISTS universe_changes (
    event_date DATE,
    ticker TEXT,
    action TEXT,                -- 'added' | 'removed'
    PRIMARY KEY (event_date, ticker, action)
);

-- Layer 2b moat assessment (spec Philosophy Part III Layer 2b)
-- Porter 5 Forces (sektör zorluğu) + Helmer 7 Powers (şirket moat)
CREATE TABLE IF NOT EXISTS moat_assessments (
    ticker TEXT,
    assessment_date DATE,
    porter_scores TEXT,             -- JSON {force: int 1-5}
    porter_total INTEGER,           -- toplam 5-25
    porter_difficulty TEXT,         -- 'hard' (>=18) | 'moderate' (12-17) | 'easy' (<12)
    helmer_scores TEXT,             -- JSON {power: {benefit, barrier, notes}}
    strong_powers_count INTEGER,    -- benefit>=4 AND barrier>=4
    moderate_powers_count INTEGER,  -- benefit>=3 AND barrier>=3
    moat_tier TEXT,                 -- 'wide' | 'medium' | 'narrow' | 'none'
    cap_years INTEGER,              -- DCF fade'e feed
    evidence TEXT,
    assessed_by TEXT,               -- 'claude_code' | 'user' | ...
    confidence REAL,                -- 0-1
    PRIMARY KEY (ticker, assessment_date)
);

CREATE INDEX IF NOT EXISTS idx_moat_ticker_date
    ON moat_assessments(ticker, assessment_date DESC);

-- Layer 2c management quality (spec Philosophy Part III Layer 2c)
-- Thorndike capital allocation + Earnings forensics + red flag clustering
CREATE TABLE IF NOT EXISTS management_assessments (
    ticker TEXT,
    assessment_date DATE,
    capital_allocation TEXT,        -- JSON {buyback_quality, ma_track_record, ...}
    capital_allocation_total INTEGER,
    earnings_quality TEXT,          -- JSON {cfo_ni_ratio, dso_trend, ...}
    earnings_quality_total INTEGER,
    red_flags TEXT,                 -- JSON list of flag codes
    red_flag_count INTEGER,
    red_flag_severity TEXT,         -- 'clean' | 'concerning' | 'toxic'
    tier TEXT,                      -- 'excellent' | 'good' | 'adequate' | 'concerning' | 'toxic'
    evidence TEXT,
    assessed_by TEXT,
    confidence REAL,
    PRIMARY KEY (ticker, assessment_date)
);

CREATE INDEX IF NOT EXISTS idx_mgmt_ticker_date
    ON management_assessments(ticker, assessment_date DESC);

-- Layer 2d catalyst (spec Philosophy Part III Layer 2d)
-- Bir thesis'i justify eden somut değer realizasyon mekanizması
CREATE TABLE IF NOT EXISTS catalysts (
    catalyst_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    catalyst_type TEXT NOT NULL,        -- 7 tür (schema.py CATALYST_TYPES)
    description TEXT,
    expected_timeline_months INTEGER,   -- spec: 12-36 ay, esnek bound 1-60
    value_realization_mechanism TEXT,
    probability REAL,                    -- 0-1 agent judgement
    invalidation_conditions TEXT,
    status TEXT,                         -- 'active'|'realized'|'invalidated'|'extended'
    created_date DATE,
    resolved_date DATE,
    outcome_notes TEXT,
    assessed_by TEXT
);

CREATE INDEX IF NOT EXISTS idx_catalysts_ticker_status
    ON catalysts(ticker, status);

-- Layer 3e positions — paper/live trading kayıtları
-- Spec: 10-15 pozisyon Faz 1, tek pozisyon %15 max, tek sektör %30 max
CREATE TABLE IF NOT EXISTS positions (
    position_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    thesis_id INTEGER,                  -- FK to theses (nullable)
    entry_date DATE NOT NULL,
    entry_price REAL NOT NULL,
    shares REAL NOT NULL,               -- fractional shares destekli
    status TEXT NOT NULL,               -- 'open' | 'closed'
    exit_date DATE,
    exit_price REAL,
    realized_pnl REAL,
    close_reason TEXT,                  -- vi.portfolio.schema.SELL_REASONS
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_positions_ticker_status
    ON positions(ticker, status);
CREATE INDEX IF NOT EXISTS idx_positions_thesis
    ON positions(thesis_id);

-- Key-value config (starting_capital gibi tek seferlik ayarlar)
CREATE TABLE IF NOT EXISTS portfolio_config (
    key TEXT PRIMARY KEY,
    value TEXT
);

-- Layer 3a thesis (spec Philosophy Part III Layer 3)
-- 3-bileşen düşünme (piyasa/ben/fark) + pre-mortem + invalidation criteria
-- + Layer 2 snapshot'ları + lifecycle
CREATE TABLE IF NOT EXISTS theses (
    thesis_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    created_date DATE,
    market_view TEXT,
    own_view TEXT,
    divergence_reason TEXT,
    premortem_scenarios TEXT,       -- JSON list[{description, probability, expected_loss_pct}]
    invalidation_criteria TEXT,     -- JSON list[str]
    conviction_score INTEGER,       -- 1-5
    risk_score INTEGER,             -- 1-5
    moat_tier TEXT,                 -- snapshot at creation
    management_tier TEXT,
    dcf_per_share REAL,
    relative_per_share REAL,
    pessimistic_floor REAL,
    spot_at_creation REAL,
    catalyst_ids TEXT,              -- JSON list[int] FK to catalysts
    status TEXT,                    -- 'draft'|'complete'|'passed'|'acted_on'|'closed'
    assessed_by TEXT,
    notes TEXT,
    closed_date DATE,
    closed_reason TEXT
);

CREATE INDEX IF NOT EXISTS idx_theses_ticker_status
    ON theses(ticker, status);

-- Layer 1 Stage B composite scoring (spec Part III Stage B)
-- 5-boyut weighted score, sector-stratified percentile rank
CREATE TABLE IF NOT EXISTS stage_b_results (
    ticker TEXT,
    evaluation_date DATE,
    rank INTEGER,                    -- composite_score DESC (1 = best, universe-wide)
    composite_score REAL,            -- 0-1 weighted
    sector TEXT,                     -- GICS sector (normalization context)
    normalization TEXT,              -- 'sector_internal' | 'universe_fallback' | 'universe' | 'sector' (legacy)
    sector_rank INTEGER,             -- sektör içi rank (sector_internal modda doldurulur)
    sector_peer_count INTEGER,       -- sektördeki geçerli peer sayısı
    ucuzluk_score REAL,              -- 0-1 dimension scores (None if unresolved)
    kalite_score REAL,
    finansal_saglik_score REAL,
    momentum_score REAL,
    anti_trap_score REAL,
    PRIMARY KEY (ticker, evaluation_date)
);

CREATE INDEX IF NOT EXISTS idx_stage_b_date
    ON stage_b_results(evaluation_date, rank);

-- Layer 1 Stage C deep anti-trap (spec Part III Stage C)
-- ~30-50 Stage B passer'dan ~10-15 final aday
CREATE TABLE IF NOT EXISTS stage_c_results (
    ticker TEXT,
    evaluation_date DATE,
    passed INTEGER,                  -- 0/1
    status TEXT,                     -- 'pass' | 'fail' | 'awaiting_data'
    reasons_failed TEXT,             -- JSON array
    beneish_m_score REAL,
    beneish_passed INTEGER,
    red_flag_count INTEGER,
    red_flag_severity TEXT,
    red_flag_passed INTEGER,
    mgmt_quick_score REAL,           -- 0-1 normalized
    mgmt_passed INTEGER,
    PRIMARY KEY (ticker, evaluation_date)
);

CREATE INDEX IF NOT EXISTS idx_stage_c_date
    ON stage_c_results(evaluation_date, passed);

-- Audit: decision log (Part VI düzenli kayıt disiplini)
-- Her checklist çalıştırması + karar (opened/passed/rejected/deferred) izlenir
CREATE TABLE IF NOT EXISTS decision_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    log_date DATE,
    ticker TEXT,
    thesis_id INTEGER,
    decision TEXT,                   -- 'opened' | 'passed' | 'rejected' | 'deferred'
    layer_reached TEXT,              -- 'stage_a' | 'stage_b' | 'layer2' | 'layer3' | 'checklist'
    summary TEXT,                    -- JSON (e.g., checklist result, blocks)
    rationale TEXT,
    logged_by TEXT
);

CREATE INDEX IF NOT EXISTS idx_decision_ticker_date
    ON decision_logs(ticker, log_date DESC);

-- Audit: monitoring events (weekly/monthly/annual reports persisted)
CREATE TABLE IF NOT EXISTS monitoring_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_date DATE,
    run_type TEXT,                   -- 'weekly' | 'monthly' | 'annual'
    ticker TEXT,
    position_id INTEGER,
    event_category TEXT,             -- 'flag' | 'action' | 'review_item'
    event_code TEXT,                 -- 'red_flag_cluster', 'trim_concentration', ...
    severity TEXT,
    details TEXT                     -- JSON
);

CREATE INDEX IF NOT EXISTS idx_monitoring_run_date
    ON monitoring_events(run_type, event_date DESC);
CREATE INDEX IF NOT EXISTS idx_monitoring_ticker
    ON monitoring_events(ticker, event_date DESC);

-- Layer 1 Stage A sonuç tablosu (spec Part III Stage A)
CREATE TABLE IF NOT EXISTS stage_a_results (
    ticker TEXT,
    evaluation_date DATE,
    evaluation_year INTEGER,        -- değerlendirmede kullanılan latest FY
    passed INTEGER,                 -- 0/1
    status TEXT,                    -- 'pass' | 'fail' | 'awaiting_data'
    reasons_failed TEXT,            -- JSON array of reason codes
    warnings TEXT,                  -- JSON array
    piotroski_fscore INTEGER,
    roic_t REAL,
    roic_tm1 REAL,
    roic_tm2 REAL,
    wacc REAL,
    wacc_source TEXT,               -- 'damodaran' | 'fallback'
    cfo_ni_ratio_3y REAL,
    has_red_flag_combo INTEGER,     -- 0/1
    PRIMARY KEY (ticker, evaluation_date)
);

CREATE INDEX IF NOT EXISTS idx_stage_a_date
    ON stage_a_results(evaluation_date, passed);

-- Stock splits (hisse bölünmeleri) — historical share count adjustment.
-- SEC companyfacts API split-adjusted DEĞİL; raw share counts zamanında ne
-- filed edilmişse o değeri döndürür. Bu tablo splits'leri yfinance'ten
-- ayrıca çekip saklar, böylece cross-year share comparison (buyback vs
-- dilution) doğru hesaplanır. Detay: vi/splits.py.
--
-- ratio semantiği: 10-for-1 split → 10.0 (1 hisse 10 hisseye böldü).
--                  1-for-2 reverse → 0.5 (2 hisse 1 hisseye birleşti).
CREATE TABLE IF NOT EXISTS stock_splits (
    ticker TEXT NOT NULL,
    ex_date DATE NOT NULL,          -- split'in effective date'i (ticker o gün bölündü)
    ratio REAL NOT NULL,            -- new_shares / old_shares
    source TEXT NOT NULL,           -- 'yfinance' | 'sec' | 'manual'
    fetched_at DATETIME NOT NULL,
    PRIMARY KEY (ticker, ex_date)
);
CREATE INDEX IF NOT EXISTS idx_stock_splits_ticker_date
    ON stock_splits(ticker, ex_date);

-- Refresh audit log (Bölüm 11.4)
CREATE TABLE IF NOT EXISTS refresh_log (
    refresh_id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset TEXT,
    started_at DATETIME,
    finished_at DATETIME,
    status TEXT,                -- 'success' | 'failed' | 'partial'
    records_updated INTEGER,
    error_message TEXT
);

-- Data quality gate (vi.data_quality)
CREATE TABLE IF NOT EXISTS data_completeness (
    ticker TEXT NOT NULL,
    scope TEXT NOT NULL,          -- 'stage_a' | 'stage_b' | 'stage_c' | …
    checked_at TEXT NOT NULL,
    status TEXT NOT NULL,         -- 'ready' | 'incomplete'
    missing_fields TEXT,          -- JSON list
    required_count INTEGER,
    present_count INTEGER,
    details TEXT,                 -- JSON {warnings, details}
    PRIMARY KEY (ticker, scope)
);

CREATE TABLE IF NOT EXISTS collector_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    collector TEXT NOT NULL,
    ticker TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    status TEXT NOT NULL,         -- 'success' | 'failed' | 'partial' | 'skipped'
    records_written INTEGER,
    error_message TEXT,
    context TEXT                  -- JSON
);
CREATE INDEX IF NOT EXISTS idx_collector_runs_lookup
    ON collector_runs(collector, ticker, finished_at);

-- PM market context (vi.pm.context / collectors.market_data)
CREATE TABLE IF NOT EXISTS equity_forward_metrics (
    ticker TEXT NOT NULL,
    metric_name TEXT NOT NULL,   -- 'forward_pe' | 'trailing_pe' | …
    as_of_date TEXT NOT NULL,
    value REAL,
    last_refreshed TEXT,
    PRIMARY KEY (ticker, metric_name, as_of_date)
);

CREATE TABLE IF NOT EXISTS earnings_calendar (
    ticker TEXT PRIMARY KEY,
    next_earnings_date TEXT,
    last_refreshed TEXT
);

-- Index'ler (Bölüm 10.3)
CREATE INDEX IF NOT EXISTS idx_fundamentals_ticker_year
    ON fundamentals(ticker, fiscal_year);
CREATE INDEX IF NOT EXISTS idx_prices_ticker_date
    ON prices(ticker, trade_date);
CREATE INDEX IF NOT EXISTS idx_metrics_ticker
    ON company_metrics(ticker);
CREATE INDEX IF NOT EXISTS idx_macro_series_date
    ON macro_series(series_id, observation_date);
CREATE INDEX IF NOT EXISTS idx_sec_events_ticker
    ON sec_events(ticker, filing_date);
CREATE INDEX IF NOT EXISTS idx_damodaran_datasets_lookup
    ON damodaran_datasets(industry_name, metric_name, as_of_date);
"""


# Mevcut DB'ye idempotent olarak eklenmesi gereken kolonlar.
# Format: (table, column, column_def). apply_migrations, PRAGMA table_info
# ile kolonu kontrol eder; yoksa ADD COLUMN çalıştırır.
_MIGRATIONS: list[tuple[str, str, str]] = [
    ("fundamentals", "filed_date", "DATE"),
    ("stage_b_results", "sector_rank", "INTEGER"),
    ("stage_b_results", "sector_peer_count", "INTEGER"),
]


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r[1] == column for r in rows)


def apply_migrations(conn: sqlite3.Connection) -> list[str]:
    """Mevcut tablolara eksik kolonları ekler. Uygulanan migration adlarını döner."""
    applied: list[str] = []
    for table, column, coldef in _MIGRATIONS:
        # Tablo yoksa SCHEMA_SQL yaratmış olmalı; yine de güvenli ol.
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
        if rows is None:
            continue
        if _column_exists(conn, table, column):
            continue
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {coldef}")
        applied.append(f"{table}.{column}")
    if applied:
        conn.commit()
    return applied


def apply_schema(conn: sqlite3.Connection) -> None:
    """SCHEMA_SQL + migrations — idempotent tam şema kurulumu."""
    conn.executescript(SCHEMA_SQL)
    apply_migrations(conn)
    conn.commit()
