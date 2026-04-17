"""Layer 1 pipeline testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.pipeline import RANKING_METHODS, run_layer1_pipeline
from vi.pipeline.layer1 import build_candidate_snapshot


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _seed_company(conn, ticker, sector="Information Technology",
                   damodaran_industry="Computers/Peripherals"):
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES (?, ?, '1', ?, 'Sub', ?, 'US', '2000-01-01', 'active')""",
        (ticker, f"{ticker}.Co", sector, damodaran_industry),
    )


def _seed_fund(conn, ticker, year, concept, value):
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
        (ticker, concept, year, f"{year}-12-31", value),
    )


def _seed_metric(conn, ticker, year, name, value):
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, ?, ?, '2026-04-17')""",
        (ticker, year, name, value),
    )


def _seed_wacc(conn, industry, value=0.09):
    conn.execute(
        """INSERT OR REPLACE INTO damodaran_datasets
            (dataset_name, industry_name, metric_name, metric_value, as_of_date, source_file)
           VALUES ('wacc', ?, 'Cost of Capital', ?, '2026-01-09', 'wacc.xls')""",
        (industry, value),
    )


def _seed_price(conn, ticker, date, close):
    conn.execute(
        """INSERT INTO prices (ticker, trade_date, open, high, low, close, adj_close, volume)
           VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
        (ticker, date, close, close, close, close, close),
    )


def _seed_full_company(conn, ticker, *, sector="Information Technology"):
    """Stage A geçmeye yetecek minimum veri + Layer 2 hesapları için fundamentals."""
    _seed_company(conn, ticker, sector=sector)
    _seed_wacc(conn, "Computers/Peripherals")
    _seed_price(conn, ticker, "2026-04-15", 80.0)
    # 3 yıllık fundamentals
    for year in (2021, 2022, 2023):
        _seed_fund(conn, ticker, year, "revenue", 1000.0 * (year - 2020))
        _seed_fund(conn, ticker, year, "cogs", 600.0 * (year - 2020))
        _seed_fund(conn, ticker, year, "net_income", 100.0 * (year - 2020))
        _seed_fund(conn, ticker, year, "cfo", 120.0 * (year - 2020))
        _seed_fund(conn, ticker, year, "capex", 15.0 * (year - 2020))
        _seed_fund(conn, ticker, year, "total_assets", 2000.0)
        _seed_fund(conn, ticker, year, "current_assets", 500.0)
        _seed_fund(conn, ticker, year, "current_liabilities", 300.0)
        _seed_fund(conn, ticker, year, "long_term_debt", 200.0)
        _seed_fund(conn, ticker, year, "short_term_debt", 50.0)
        _seed_fund(conn, ticker, year, "cash_and_equivalents", 150.0)
        _seed_fund(conn, ticker, year, "total_equity", 800.0)
        _seed_fund(conn, ticker, year, "ebit", 200.0)
        _seed_fund(conn, ticker, year, "diluted_shares", 10.0)
        _seed_fund(conn, ticker, year, "depreciation_amortization", 30.0)
        _seed_fund(conn, ticker, year, "accounts_receivable", 100.0)
        _seed_fund(conn, ticker, year, "ppe_net", 500.0)
        _seed_fund(conn, ticker, year, "sga", 150.0)
        _seed_fund(conn, ticker, year, "income_from_continuing_operations", 100.0)
        _seed_fund(conn, ticker, year, "pretax_income", 180.0)
        _seed_fund(conn, ticker, year, "tax_expense", 36.0)
        # Metrics
        _seed_metric(conn, ticker, year, "piotroski_fscore", 7.0)
        _seed_metric(conn, ticker, year, "roic_classical", 0.15)   # > WACC 9%
        _seed_metric(conn, ticker, year, "beneish_m_score", -2.5)


# ---- Pipeline smoke ----

def test_empty_universe_returns_empty_report():
    conn = _temp_db()
    r = run_layer1_pipeline(conn, top_n=10)
    assert r.universe_size == 0
    assert r.stage_a_passed == 0
    assert r.candidates == []


def test_excluded_sector_skipped_from_stage_a():
    conn = _temp_db()
    _seed_company(conn, "BANK", sector="Financials")
    conn.commit()
    r = run_layer1_pipeline(conn)
    # Stage A uses get_active_tickers(exclude_sectors=...) → BANK not in universe
    assert r.universe_size == 0


def test_stage_a_pass_produces_candidate():
    conn = _temp_db()
    _seed_full_company(conn, "GOOD")
    conn.commit()
    r = run_layer1_pipeline(conn, top_n=10)
    assert r.universe_size == 1
    assert r.stage_a_passed == 1
    assert len(r.candidates) == 1
    c = r.candidates[0]
    assert c.ticker == "GOOD"
    assert c.stage_a_passed is True
    assert c.piotroski_fscore == 7
    assert c.spot_price == 80.0


def test_candidate_has_valuation_snapshot():
    conn = _temp_db()
    _seed_full_company(conn, "V")
    conn.commit()
    r = run_layer1_pipeline(conn, top_n=10)
    c = r.candidates[0]
    # DCF may or may not compute depending on fixture; at least relative should exist
    # because we have PE-like raw data via fundamentals
    # Note: no Damodaran pedata/vebitda seeded in fixture → relative None
    # DCF should work: we have cfo + capex + debt + shares
    assert c.dcf_per_share is not None
    # MoS computed if DCF positive
    if c.dcf_per_share > 0 and c.spot_price is not None:
        assert c.mos_vs_dcf is not None


def test_ranking_sorts_descending_by_mos():
    conn = _temp_db()
    _seed_full_company(conn, "CHEAP")
    _seed_full_company(conn, "EXPENSIVE")
    # CHEAP spot $40, EXPENSIVE spot $400 — both have same DCF
    conn.execute("DELETE FROM prices WHERE ticker IN ('CHEAP', 'EXPENSIVE')")
    _seed_price(conn, "CHEAP", "2026-04-15", 40.0)
    _seed_price(conn, "EXPENSIVE", "2026-04-15", 400.0)
    conn.commit()
    r = run_layer1_pipeline(conn, ranking_method="dcf")
    # CHEAP has higher MoS (more discount) → should rank first
    assert r.candidates[0].ticker == "CHEAP"


def test_include_failures_flag():
    conn = _temp_db()
    _seed_company(conn, "NO_METRICS")   # Stage A fails — no metrics
    conn.commit()
    r_no = run_layer1_pipeline(conn, include_failures=False)
    r_yes = run_layer1_pipeline(conn, include_failures=True,
                                  persist_stage_a=False)
    assert len(r_no.candidates) == 0
    assert len(r_yes.candidates) == 1
    assert r_yes.candidates[0].stage_a_passed is False


def test_invalid_ranking_method_raises():
    conn = _temp_db()
    with pytest.raises(ValueError):
        run_layer1_pipeline(conn, ranking_method="random")


def test_ranking_methods_count():
    assert set(RANKING_METHODS) == {
        "dcf", "relative_preferred", "triangle_median", "stage_b_composite",
    }


# ---- Stage B / C integration ----

def test_include_stage_b_attaches_composite():
    conn = _temp_db()
    _seed_full_company(conn, "A")
    _seed_full_company(conn, "B")
    conn.commit()
    r = run_layer1_pipeline(conn, include_stage_b=True)
    for c in r.candidates:
        assert c.stage_b_composite is not None
    assert r.stage_b_scored == 2


def test_stage_b_composite_ranking():
    conn = _temp_db()
    _seed_full_company(conn, "GOOD")
    _seed_full_company(conn, "WEAK")
    # Break WEAK's margin to lower its composite
    conn.execute(
        "UPDATE fundamentals SET value = 950 WHERE ticker='WEAK' AND concept='cogs'"
    )
    conn.commit()
    r = run_layer1_pipeline(
        conn, include_stage_b=True, ranking_method="stage_b_composite",
    )
    # Higher composite ranks first
    assert r.candidates[0].stage_b_composite >= (
        r.candidates[1].stage_b_composite or 0
    )


def test_ranking_stage_b_without_include_raises():
    conn = _temp_db()
    with pytest.raises(ValueError, match="include_stage_b"):
        run_layer1_pipeline(conn, ranking_method="stage_b_composite")


def test_include_stage_c_filters_to_passers():
    conn = _temp_db()
    _seed_full_company(conn, "CLEAN")
    _seed_full_company(conn, "DIRTY")
    # DIRTY: inject Beneish > -1.49 → Stage C fail
    conn.execute(
        "UPDATE company_metrics SET value = 0.5 WHERE ticker='DIRTY' AND metric_name='beneish_m_score'"
    )
    conn.commit()
    r = run_layer1_pipeline(conn, include_stage_c=True)
    # Only CLEAN should be in candidates
    tickers = [c.ticker for c in r.candidates]
    assert "CLEAN" in tickers
    assert "DIRTY" not in tickers
    # Report counter
    assert r.stage_c_passed == 1


def test_include_stage_c_attaches_status():
    conn = _temp_db()
    _seed_full_company(conn, "C")
    conn.commit()
    r = run_layer1_pipeline(conn, include_stage_c=True)
    c = next(cand for cand in r.candidates if cand.ticker == "C")
    assert c.stage_c_passed is True
    assert c.stage_c_reasons_failed == []


def test_b_and_c_combined_stage_c_top_n_limit():
    """Stage B top 1 → Stage C'ye sadece en iyi giriyor."""
    conn = _temp_db()
    _seed_full_company(conn, "BEST")
    _seed_full_company(conn, "OK")
    # Differentiate BEST higher than OK via margin
    conn.execute(
        "UPDATE fundamentals SET value = 700 WHERE ticker='OK' AND concept='cogs'"
    )
    conn.commit()
    # stage_b_top_n=1 → only the top Stage B passer goes to Stage C
    r = run_layer1_pipeline(
        conn, include_stage_b=True, include_stage_c=True, stage_b_top_n=1,
    )
    # Only one ticker ends up as Stage C input
    assert r.stage_c_passed <= 1


def test_top_n_limits_output():
    conn = _temp_db()
    for t in ("A", "B", "C", "D", "E"):
        _seed_full_company(conn, t)
    conn.commit()
    r = run_layer1_pipeline(conn, top_n=3)
    assert len(r.candidates) == 3


def test_top_zero_returns_all():
    conn = _temp_db()
    for t in ("A", "B", "C"):
        _seed_full_company(conn, t)
    conn.commit()
    r = run_layer1_pipeline(conn, top_n=0)
    # top_n=0 → no slice
    assert len(r.candidates) == 3


# ---- Snapshot resilience ----

def test_snapshot_gracefully_handles_missing_data():
    conn = _temp_db()
    _seed_company(conn, "BAD")
    # No fundamentals, prices → many components None but snapshot still returns
    conn.commit()
    snap = build_candidate_snapshot(conn, "BAD", stage_a_passed=False)
    assert snap.ticker == "BAD"
    assert snap.dcf_per_share is None
    assert snap.spot_price is None
    assert snap.mos_vs_dcf is None


def test_snapshot_rank_score_sentinel_for_missing_mos():
    conn = _temp_db()
    _seed_company(conn, "GAP")
    conn.commit()
    r = run_layer1_pipeline(conn, include_failures=True,
                             ranking_method="triangle_median")
    c = r.candidates[0]
    # Missing MoS → very low rank_score (sentinel)
    assert c.rank_score == -1e9
