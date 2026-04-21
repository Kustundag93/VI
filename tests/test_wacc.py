"""Company-specific WACC + yfinance beta collector testleri (Ders 4)."""
from __future__ import annotations

from _helpers import make_temp_db as _temp_db

import pytest

from vi.collectors.rate_limit import RateLimiter
from vi.collectors import yfinance_betas
from vi.valuation.wacc import (
    DEFAULT_TAX_RATE, DEFAULT_WACC_FALLBACK,
    compute_capm_wacc, get_company_wacc,
)


def _no_wait() -> RateLimiter:
    return RateLimiter(10.0, clock=lambda: 9e9, sleep=lambda _: None)


def _seed_capm_inputs(conn, ticker: str, *,
                      beta: float = 1.0, rf: float = 0.04, erp: float = 0.05,
                      price: float = 100.0, shares: float = 1_000_000_000,
                      lt_debt: float = 5_000_000_000, st_debt: float = 500_000_000,
                      tax_expense: float = 1e9, pretax: float = 5e9):
    """CAPM'e gerekli tüm girdileri seed et."""
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, status, country)
           VALUES (?, ?, NULL, 'Information Technology', 'active', 'US')""",
        (ticker, f"{ticker} Corp"),
    )
    # Beta (company_metrics)
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, 2026, 'beta_5y', ?, '2026-04-17')""",
        (ticker, beta),
    )
    # Risk-free (macro_series DGS10 — FRED %'yi decimal'e çevirir)
    conn.execute(
        """INSERT OR REPLACE INTO macro_series (series_id, observation_date, value)
           VALUES ('DGS10', '2026-04-15', ?)""",
        (rf * 100,),
    )
    # ERP (Damodaran)
    conn.execute(
        """INSERT OR REPLACE INTO damodaran_datasets
           (dataset_name, industry_name, metric_name, metric_value, as_of_date, source_file)
           VALUES ('DAMO_ERP_SP500_TBOND', 'US', 'implied_erp', ?, '2026-01-09', 'test')""",
        (erp,),
    )
    # Fundamentals: diluted_shares, debt, tax
    for concept, value in [
        ("diluted_shares", shares),
        ("long_term_debt", lt_debt),
        ("short_term_debt", st_debt),
        ("tax_expense", tax_expense),
        ("pretax_income", pretax),
    ]:
        conn.execute(
            """INSERT INTO fundamentals
               (ticker, concept, fiscal_year, fiscal_period, period_end_date, value, source_tag)
               VALUES (?, ?, 2025, 'FY', '2025-12-31', ?, 'test')""",
            (ticker, concept, value),
        )
    # Latest price
    conn.execute(
        """INSERT INTO prices (ticker, trade_date, open, high, low, close, adj_close, volume)
           VALUES (?, '2026-04-17', ?, ?, ?, ?, ?, 0)""",
        (ticker, price, price, price, price, price),
    )


# ---- yfinance beta collector ----

def test_beta_collector_writes_metric():
    conn = _temp_db()
    # Company row — companies table'a gerek var mı? collector_run olmayabilir ama
    # genelde çalışır. Kolektor doğrudan company_metrics'e yazar.
    n = yfinance_betas.collect_ticker(
        "AAPL", conn,
        fetcher=lambda t: 1.2,
        rate_limiter=_no_wait(),
    )
    assert n == 1
    row = conn.execute(
        "SELECT value FROM company_metrics WHERE ticker='AAPL' AND metric_name='beta_5y'"
    ).fetchone()
    assert row is not None
    assert row[0] == pytest.approx(1.2)


def test_beta_collector_skips_when_no_beta():
    conn = _temp_db()
    n = yfinance_betas.collect_ticker(
        "X", conn,
        fetcher=lambda t: None,
        rate_limiter=_no_wait(),
    )
    assert n == 0


def test_beta_collector_all_continues_on_error():
    conn = _temp_db()
    def flaky(ticker):
        if ticker == "BAD":
            raise RuntimeError("boom")
        return 1.0
    results = yfinance_betas.collect_all(
        conn, ["A", "BAD", "B"], fetcher=flaky, rate_limiter=_no_wait(),
    )
    assert results["A"] == 1
    assert results["BAD"] == -1
    assert results["B"] == 1


# ---- CAPM WACC ----

def test_capm_wacc_basic():
    """Temel CAPM senaryosu: beta 1.0, rf 4%, ERP 5%, no debt → cost_of_equity = 9%."""
    conn = _temp_db()
    _seed_capm_inputs(
        conn, "EQ", beta=1.0, rf=0.04, erp=0.05,
        price=100, shares=1_000_000_000,  # market cap $100B
        lt_debt=0, st_debt=0,  # no debt
    )
    conn.commit()
    b = compute_capm_wacc(conn, "EQ")
    assert b is not None
    assert b.method == "capm"
    assert b.cost_of_equity == pytest.approx(0.09, abs=1e-6)
    # All equity → WACC = cost_of_equity
    assert b.wacc == pytest.approx(0.09, abs=1e-6)
    assert b.equity_weight == pytest.approx(1.0)


def test_capm_low_beta_company_has_lower_wacc():
    """KO-tipi düşük beta (0.4) → cost_of_equity düşük → WACC düşük."""
    conn = _temp_db()
    _seed_capm_inputs(conn, "KO", beta=0.4, rf=0.04, erp=0.05,
                     lt_debt=0, st_debt=0)
    conn.commit()
    b = compute_capm_wacc(conn, "KO")
    assert b is not None
    # cost_of_equity = 0.04 + 0.4 × 0.05 = 0.06
    assert b.cost_of_equity == pytest.approx(0.06, abs=1e-6)


def test_capm_high_beta_company_has_higher_wacc():
    """NVDA-tipi yüksek beta (2.0) → WACC yükselir."""
    conn = _temp_db()
    _seed_capm_inputs(conn, "NV", beta=2.0, rf=0.04, erp=0.05,
                     lt_debt=0, st_debt=0)
    conn.commit()
    b = compute_capm_wacc(conn, "NV")
    assert b is not None
    # cost_of_equity = 0.04 + 2.0 × 0.05 = 0.14
    assert b.cost_of_equity == pytest.approx(0.14, abs=1e-6)


def test_capm_weighted_with_debt():
    """Borç varsa weighted average: equity %80, debt %20 senaryosu."""
    conn = _temp_db()
    _seed_capm_inputs(
        conn, "LEV", beta=1.0, rf=0.04, erp=0.05,
        price=100, shares=800_000_000,    # market cap $80B
        lt_debt=20_000_000_000, st_debt=0,  # $20B debt → 80/20 split
    )
    conn.commit()
    b = compute_capm_wacc(conn, "LEV")
    assert b is not None
    assert b.equity_weight == pytest.approx(0.80, abs=1e-3)
    assert b.debt_weight == pytest.approx(0.20, abs=1e-3)
    # cost_of_equity = 9%, cost_of_debt_at = (4% + 2%) × (1 - tax) ≈ 6% × 0.8 = 4.8%
    # WACC = 0.8 × 0.09 + 0.2 × 4.8% = 0.072 + 0.0096 = 0.0816 approx
    assert 0.075 < b.wacc < 0.085


def test_capm_returns_none_when_beta_missing():
    conn = _temp_db()
    _seed_capm_inputs(conn, "X", beta=1.0)
    # Beta satırını sil
    conn.execute("DELETE FROM company_metrics WHERE metric_name='beta_5y'")
    conn.commit()
    assert compute_capm_wacc(conn, "X") is None


def test_capm_returns_none_when_no_rf():
    conn = _temp_db()
    _seed_capm_inputs(conn, "X", beta=1.0)
    conn.execute("DELETE FROM macro_series WHERE series_id='DGS10'")
    conn.commit()
    assert compute_capm_wacc(conn, "X") is None


# ---- get_company_wacc fallback chain ----

def test_get_company_wacc_uses_capm_when_available():
    conn = _temp_db()
    _seed_capm_inputs(conn, "AAPL", beta=1.1, lt_debt=0, st_debt=0)
    conn.commit()
    b = get_company_wacc(conn, "AAPL")
    assert b.method == "capm"
    # rf 0.04 + 1.1 × 0.05 = 0.095
    assert b.wacc == pytest.approx(0.095, abs=1e-4)


def test_get_company_wacc_falls_back_to_sector():
    """CAPM için veri eksikse sektör Damodaran WACC."""
    conn = _temp_db()
    # Damodaran company mapping + WACC seed
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, status)
           VALUES ('X', 'X Corp', NULL, 'IT', 'active')"""
    )
    conn.execute(
        """INSERT INTO damodaran_company_mapping
           (ticker, company_name, damodaran_industry, country, as_of_date)
           VALUES ('X', 'X Corp', 'Software', 'US', '2026-01-09')"""
    )
    conn.execute(
        """INSERT INTO damodaran_datasets
           (dataset_name, industry_name, metric_name, metric_value, as_of_date, source_file)
           VALUES ('wacc', 'Software', 'Cost of Capital', 0.085, '2026-01-09', 'test')"""
    )
    conn.commit()
    b = get_company_wacc(conn, "X")
    assert b.method == "sector_damodaran"
    assert b.wacc == pytest.approx(0.085)


def test_get_company_wacc_falls_back_to_default():
    """CAPM + sektör ikisi de yok → fallback sabit."""
    conn = _temp_db()
    b = get_company_wacc(conn, "UNK")
    assert b.method == "fallback"
    assert b.wacc == DEFAULT_WACC_FALLBACK


def test_capm_wacc_sanity_check_rejects_extreme():
    """WACC %2 altı veya %25 üstü → fallback (CAPM güvenilmez)."""
    conn = _temp_db()
    # Aşırı yüksek beta (4.0), yüksek ERP (10%) → cost_of_equity 44%
    _seed_capm_inputs(conn, "EXT", beta=4.0, rf=0.04, erp=0.10,
                     lt_debt=0, st_debt=0)
    conn.commit()
    b = compute_capm_wacc(conn, "EXT")
    assert b is None   # sanity rejected


# ---- Ders 7 Aşama 4: Beta "latest" semantiği ----

def test_beta_collector_latest_semantics_no_duplicates():
    """Beta refresh 2 kez çalıştırılırsa tek satır kalmalı (fiscal_year
    point-in-time, duplicate year kaydı olmaz).
    """
    conn = _temp_db()
    # İlk çağrı — 2025 ile
    yfinance_betas.collect_ticker(
        "AAPL", conn, fetcher=lambda t: 1.1,
        rate_limiter=_no_wait(),
    )
    # İkinci çağrı — beta güncellendi (mock'ta farklı yıl olur gerçekte)
    yfinance_betas.collect_ticker(
        "AAPL", conn, fetcher=lambda t: 1.3,
        rate_limiter=_no_wait(),
    )
    # AAPL için tek beta kaydı olmalı
    rows = conn.execute(
        "SELECT fiscal_year, value FROM company_metrics "
        "WHERE ticker='AAPL' AND metric_name='beta_5y'"
    ).fetchall()
    assert len(rows) == 1
    # Son yazılan değer 1.3 (eski 1.1 silinmeli)
    assert rows[0][1] == pytest.approx(1.3)
