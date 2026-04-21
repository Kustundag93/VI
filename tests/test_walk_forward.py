"""vi.validation.walk_forward + pit_filter — cohort analysis testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db import SCHEMA_SQL
from vi.validation.walk_forward import (
    CohortReturn, CohortSummary, build_cohort_returns,
    compute_forward_return, summarize_cohort,
)
from vi.validation.pit_filter import (
    pit_passes_stage_a_simplified, pit_stage_a_passers,
)
from vi.backtest import PointInTimeContext


def _fresh_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _insert_company(conn, ticker, sector="Information Technology"):
    conn.execute(
        """INSERT INTO companies (ticker, cik, gics_sector, status)
           VALUES (?, ?, ?, 'active')""",
        (ticker, f"CIK_{ticker}", sector),
    )


def _insert_price(conn, ticker, date, price):
    conn.execute(
        """INSERT INTO prices (ticker, trade_date, close, adj_close)
           VALUES (?, ?, ?, ?)""",
        (ticker, date, price, price),
    )


def _insert_fund(conn, ticker, concept, year, value, filed_date=None):
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag,
                                     filing_accession, last_refreshed, filed_date)
           VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17', ?)""",
        (ticker, concept, year, f"{year}-12-31", value, filed_date),
    )


def _insert_metric(conn, ticker, year, name, value):
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, ?, ?, '2026-04-17')""",
        (ticker, year, name, value),
    )


# --- compute_forward_return -------------------------------------------------

def test_forward_return_simple():
    conn = _fresh_db()
    _insert_price(conn, "A", "2020-01-02", 100.0)
    _insert_price(conn, "A", "2021-01-04", 120.0)   # +20%
    conn.commit()

    r = compute_forward_return(conn, "A", entry_date="2020-01-02", horizon_years=1)
    assert r == pytest.approx(0.20, abs=0.001)


def test_forward_return_missing_entry():
    conn = _fresh_db()
    # Only future price, no entry
    _insert_price(conn, "B", "2021-01-04", 120.0)
    conn.commit()
    assert compute_forward_return(conn, "B", entry_date="2020-01-02", horizon_years=1) is None


def test_forward_return_missing_exit():
    conn = _fresh_db()
    _insert_price(conn, "B", "2020-01-02", 100.0)
    # No future price
    conn.commit()
    assert compute_forward_return(conn, "B", entry_date="2020-01-02", horizon_years=1) is None


def test_forward_return_uses_latest_on_or_before_entry():
    """Entry tarihi işlem günü değilse, en yakın önceki işlem günü."""
    conn = _fresh_db()
    _insert_price(conn, "A", "2019-12-30", 100.0)  # Pazartesi
    _insert_price(conn, "A", "2021-01-04", 130.0)  # ~1 yıl sonra
    conn.commit()

    r = compute_forward_return(conn, "A", entry_date="2020-01-01", horizon_years=1)
    assert r == pytest.approx(0.30, abs=0.001)


def test_forward_return_negative():
    conn = _fresh_db()
    _insert_price(conn, "A", "2020-01-02", 100.0)
    _insert_price(conn, "A", "2021-01-04", 50.0)   # -50%
    conn.commit()
    r = compute_forward_return(conn, "A", entry_date="2020-01-02", horizon_years=1)
    assert r == pytest.approx(-0.50, abs=0.001)


# --- build_cohort_returns ---------------------------------------------------

def test_build_cohort_multi_horizon():
    conn = _fresh_db()
    _insert_price(conn, "A", "2020-01-02", 100.0)
    _insert_price(conn, "A", "2021-01-04", 110.0)  # +10% @ 1y
    _insert_price(conn, "A", "2022-01-04", 125.0)  # +25% @ 2y
    _insert_price(conn, "A", "2023-01-04", 150.0)  # +50% @ 3y
    conn.commit()

    cohort = build_cohort_returns(
        conn, tickers=["A"], entry_date="2020-01-02",
        horizons_years=(1, 2, 3),
    )
    assert len(cohort) == 1
    c = cohort[0]
    assert c.ticker == "A"
    assert c.entry_price == 100.0
    assert c.fwd_1y == pytest.approx(0.10, abs=0.001)
    assert c.fwd_2y == pytest.approx(0.25, abs=0.001)
    assert c.fwd_3y == pytest.approx(0.50, abs=0.001)


def test_build_cohort_partial_horizons():
    """Sadece 1y istenince 2y/3y None olmalı."""
    conn = _fresh_db()
    _insert_price(conn, "A", "2020-01-02", 100.0)
    _insert_price(conn, "A", "2021-01-04", 110.0)
    conn.commit()
    cohort = build_cohort_returns(
        conn, tickers=["A"], entry_date="2020-01-02",
        horizons_years=(1,),
    )
    assert cohort[0].fwd_1y == pytest.approx(0.10, abs=0.001)
    assert cohort[0].fwd_2y is None
    assert cohort[0].fwd_3y is None


def test_build_cohort_empty_horizons_rejected():
    conn = _fresh_db()
    with pytest.raises(ValueError):
        build_cohort_returns(conn, tickers=[], entry_date="2020-01-02",
                             horizons_years=())


# --- summarize_cohort -------------------------------------------------------

def test_summarize_cohort_hit_rate():
    """3 şirket: +10%, +30%, -5%; SPY +15%. Median=10%, hit_rate 1/3."""
    conn = _fresh_db()
    # SPY
    _insert_price(conn, "SPY", "2020-01-02", 100.0)
    _insert_price(conn, "SPY", "2021-01-04", 115.0)
    # A: +10% (SPY altı)
    _insert_price(conn, "A", "2020-01-02", 100.0)
    _insert_price(conn, "A", "2021-01-04", 110.0)
    # B: +30% (SPY üstü — kazanır)
    _insert_price(conn, "B", "2020-01-02", 100.0)
    _insert_price(conn, "B", "2021-01-04", 130.0)
    # C: -5%
    _insert_price(conn, "C", "2020-01-02", 100.0)
    _insert_price(conn, "C", "2021-01-04", 95.0)
    conn.commit()

    cohort = build_cohort_returns(
        conn, tickers=["A", "B", "C"], entry_date="2020-01-02",
        horizons_years=(1,),
    )
    s = summarize_cohort(conn, cohort, benchmark="SPY")
    assert s.n_tickers == 3
    assert s.n_with_1y == 3
    assert s.median_fwd_1y == pytest.approx(0.10, abs=0.001)
    assert s.bench_1y == pytest.approx(0.15, abs=0.001)
    # Yalnızca B SPY'yi yenedi → 1/3
    assert s.hit_rate_vs_bench_1y == pytest.approx(1 / 3)
    assert s.excess_1y == pytest.approx(0.10 - 0.15, abs=0.001)


def test_summarize_cohort_empty_rejected():
    conn = _fresh_db()
    with pytest.raises(ValueError):
        summarize_cohort(conn, [], benchmark="SPY")


def test_summarize_cohort_missing_benchmark():
    """SPY verisi yoksa bench_1y None, hit_rate None."""
    conn = _fresh_db()
    _insert_price(conn, "A", "2020-01-02", 100.0)
    _insert_price(conn, "A", "2021-01-04", 110.0)
    conn.commit()

    cohort = build_cohort_returns(
        conn, tickers=["A"], entry_date="2020-01-02", horizons_years=(1,),
    )
    s = summarize_cohort(conn, cohort, benchmark="SPY")
    assert s.median_fwd_1y is not None
    assert s.bench_1y is None
    assert s.hit_rate_vs_bench_1y is None
    assert s.excess_1y is None


# --- PIT filter -------------------------------------------------------------

def _seed_ok_company(conn, ticker, sector="Information Technology",
                      fy_start=2018, fy_end=2020, filed_lag_days=60):
    """Piotroski + CFO/NI geçen şirket."""
    _insert_company(conn, ticker, sector=sector)
    # 3 FY fundamentals + filed_date
    from datetime import date, timedelta
    for y in range(fy_start, fy_end + 1):
        filed = (date(y, 12, 31) + timedelta(days=filed_lag_days)).isoformat()
        _insert_fund(conn, ticker, "cfo", y, 120.0, filed_date=filed)
        _insert_fund(conn, ticker, "net_income", y, 100.0, filed_date=filed)
    # Piotroski metric (latest FY)
    _insert_metric(conn, ticker, fy_end, "piotroski_fscore", 7)


def test_pit_stage_a_clean_company_passes():
    conn = _fresh_db()
    _seed_ok_company(conn, "A")
    conn.commit()
    ctx = PointInTimeContext(as_of_date="2021-12-31")
    assert pit_passes_stage_a_simplified(conn, "A", ctx=ctx) is True


def test_pit_stage_a_low_piotroski_fails():
    conn = _fresh_db()
    _seed_ok_company(conn, "A")
    conn.execute(
        "UPDATE company_metrics SET value = 3 WHERE ticker='A' AND metric_name='piotroski_fscore'"
    )
    conn.commit()
    ctx = PointInTimeContext(as_of_date="2021-12-31")
    assert pit_passes_stage_a_simplified(conn, "A", ctx=ctx) is False


def test_pit_stage_a_low_cfo_ni_fails():
    conn = _fresh_db()
    _seed_ok_company(conn, "A")
    conn.execute("UPDATE fundamentals SET value = 60 WHERE ticker='A' AND concept='cfo'")
    conn.commit()
    ctx = PointInTimeContext(as_of_date="2021-12-31")
    assert pit_passes_stage_a_simplified(conn, "A", ctx=ctx) is False


def test_pit_stage_a_excluded_sector_fails():
    conn = _fresh_db()
    _seed_ok_company(conn, "A", sector="Financials")
    conn.commit()
    ctx = PointInTimeContext(as_of_date="2021-12-31")
    assert pit_passes_stage_a_simplified(conn, "A", ctx=ctx) is False


def test_pit_stage_a_respects_lookahead():
    """filed_date as_of'tan sonraysa fundamentals görünmez → CFO check fails."""
    conn = _fresh_db()
    # Her şey 2022-03-31'de filelanmış → 2022-01-01'de görünmez
    _seed_ok_company(conn, "A", filed_lag_days=90)
    conn.commit()
    # As-of 2021-06-30 → 2020 FY henüz file edilmemiş (2021-03-31'de filed)
    # Yani sadece 2018, 2019 visible olmalı → 3 FY gerekiyor, 2 yeterli değil
    ctx = PointInTimeContext(as_of_date="2021-06-30")
    assert pit_passes_stage_a_simplified(conn, "A", ctx=ctx) is True
    # As-of 2019-06-30 → sadece 2018 visible → yetersiz
    ctx2 = PointInTimeContext(as_of_date="2019-06-30")
    assert pit_passes_stage_a_simplified(conn, "A", ctx=ctx2) is False
