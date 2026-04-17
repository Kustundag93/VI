"""Backtest runner testleri — synthetic multi-year data."""
from __future__ import annotations

import sqlite3

import pytest

from vi.backtest import BacktestConfig, BacktestReport, run_backtest
from vi.db.schema import SCHEMA_SQL


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _seed_company(conn, ticker, sector="Information Technology"):
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES (?, ?, '1', ?, 'Sub', NULL, 'US', '2020-01-01', 'active')""",
        (ticker, f"{ticker}.Co", sector),
    )


def _seed_universe_add(conn, ticker, date_str="2019-12-30"):
    conn.execute(
        "INSERT INTO universe_changes (event_date, ticker, action) VALUES (?, ?, 'added')",
        (date_str, ticker),
    )


def _seed_metric(conn, ticker, year, name, value):
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, ?, ?, '2026-04-17')""",
        (ticker, year, name, value),
    )


def _seed_price(conn, ticker, date_str, close):
    conn.execute(
        """INSERT INTO prices (ticker, trade_date, open, high, low, close, adj_close, volume)
           VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
        (ticker, date_str, close, close, close, close, close),
    )


def _seed_full_company_history(conn, ticker, *, piotroski=7, roic=0.20, price_growth=0.10):
    """3 yıllık veri + 5 yıllık fiyat (2020-01 → 2024-12)."""
    _seed_company(conn, ticker)
    _seed_universe_add(conn, ticker)
    # Metrics her yıl için (2019, 2020, 2021, 2022, 2023)
    for year in (2019, 2020, 2021, 2022, 2023):
        _seed_metric(conn, ticker, year, "piotroski_fscore", piotroski)
        _seed_metric(conn, ticker, year, "roic_classical", roic)
    # Fiyatlar: her yılbaşı 1 Nisan'da (rebalance tarihi için)
    base_price = 100.0
    for year_offset in range(6):
        year = 2020 + year_offset
        px = base_price * ((1 + price_growth) ** year_offset)
        _seed_price(conn, ticker, f"{year}-04-01", px)
        _seed_price(conn, ticker, f"{year}-06-30", px)
        _seed_price(conn, ticker, f"{year}-12-31", px)


# ---- Config validation ----

def test_invalid_rebalance_freq():
    with pytest.raises(ValueError):
        BacktestConfig(start_date="2020-01-01", end_date="2025-12-31",
                       rebalance_freq="weekly")


def test_invalid_capital():
    with pytest.raises(ValueError):
        BacktestConfig(start_date="2020-01-01", end_date="2025-12-31",
                       initial_capital=0)


def test_invalid_top_n():
    with pytest.raises(ValueError):
        BacktestConfig(start_date="2020-01-01", end_date="2025-12-31",
                       top_n=0)


def test_start_after_end_raises():
    with pytest.raises(ValueError):
        BacktestConfig(start_date="2025-01-01", end_date="2020-01-01")


# ---- Runner happy path ----

def test_single_ticker_buy_and_hold():
    conn = _temp_db()
    _seed_full_company_history(conn, "ONE", price_growth=0.20)
    conn.commit()

    config = BacktestConfig(
        start_date="2020-04-01", end_date="2024-04-01",
        initial_capital=10_000, top_n=1,
    )
    report = run_backtest(conn, config)

    # 4 yıl her yıl %20 → (1.20)^4 - 1 = 1.0736 = %107
    # Annual rebalance olduğu için birden fazla işlem ama tek ticker → flat held
    assert report.final_value > report.initial_value
    assert report.n_rebalances == 5   # 2020, 2021, 2022, 2023, 2024
    assert report.tickers_held[0] == ["ONE"]


def test_portfolio_values_tracked_at_each_rebalance():
    conn = _temp_db()
    _seed_full_company_history(conn, "A", price_growth=0.15)
    _seed_full_company_history(conn, "B", price_growth=0.15)
    conn.commit()

    config = BacktestConfig(
        start_date="2020-04-01", end_date="2023-04-01",
        initial_capital=10_000, top_n=2,
    )
    report = run_backtest(conn, config)

    assert len(report.portfolio_values) == len(report.rebalance_dates)
    # Monotonic-ish (20% growth, we expect increasing values)
    assert report.portfolio_values[-1] > report.portfolio_values[0]


def test_cagr_calculation():
    conn = _temp_db()
    # %10/yıl deterministik
    _seed_full_company_history(conn, "C", price_growth=0.10)
    conn.commit()

    config = BacktestConfig(
        start_date="2020-04-01", end_date="2024-04-01",
        initial_capital=10_000, top_n=1,
    )
    report = run_backtest(conn, config)
    # Final / initial ≈ 1.10^4 = 1.4641 → CAGR ≈ %10
    assert report.cagr == pytest.approx(0.10, abs=0.02)


# ---- Filtering ----

def test_low_piotroski_ticker_excluded():
    conn = _temp_db()
    _seed_full_company_history(conn, "GOOD", piotroski=8)
    _seed_full_company_history(conn, "LOW", piotroski=3)   # below min 5
    conn.commit()

    config = BacktestConfig(
        start_date="2020-04-01", end_date="2021-04-01",
        top_n=5, min_piotroski=5,
    )
    report = run_backtest(conn, config)
    for picks in report.tickers_held:
        assert "LOW" not in picks
        assert "GOOD" in picks


def test_excluded_sector_never_picked():
    conn = _temp_db()
    _seed_full_company_history(conn, "TECH")
    _seed_full_company_history(conn, "BANK")
    # Change BANK's sector
    conn.execute(
        "UPDATE companies SET gics_sector='Financials' WHERE ticker='BANK'"
    )
    conn.commit()

    config = BacktestConfig(
        start_date="2020-04-01", end_date="2021-04-01",
        top_n=5,
    )
    report = run_backtest(conn, config)
    for picks in report.tickers_held:
        assert "BANK" not in picks


# ---- Ranking ----

def test_higher_roic_wins_at_tie_piotroski():
    conn = _temp_db()
    _seed_full_company_history(conn, "HI_ROIC", piotroski=7, roic=0.40)
    _seed_full_company_history(conn, "LO_ROIC", piotroski=7, roic=0.10)
    conn.commit()

    config = BacktestConfig(
        start_date="2020-04-01", end_date="2021-04-01",
        top_n=1,
    )
    report = run_backtest(conn, config)
    # HI_ROIC should rank first (score = piotroski + min(roic, 0.5)*20)
    # HI: 7 + 0.4*20 = 15; LO: 7 + 0.1*20 = 9
    assert report.tickers_held[0] == ["HI_ROIC"]


# ---- Equal weight ----

def test_equal_weight_allocation():
    conn = _temp_db()
    _seed_full_company_history(conn, "A", price_growth=0.0)   # no growth
    _seed_full_company_history(conn, "B", price_growth=0.0)
    conn.commit()

    config = BacktestConfig(
        start_date="2020-04-01", end_date="2020-04-02",  # minimal range, 1 rebalance
        initial_capital=10_000, top_n=2,
    )
    report = run_backtest(conn, config)
    # 2 ticker equal weight → each ~$5000 worth
    # No growth → final close to initial
    assert report.final_value == pytest.approx(10_000, abs=1.0)


# ---- Empty universe ----

def test_no_universe_keeps_cash():
    conn = _temp_db()
    # No companies / universe entries
    config = BacktestConfig(
        start_date="2020-04-01", end_date="2022-04-01",
    )
    report = run_backtest(conn, config)
    # Cash stays at initial
    assert report.final_value == pytest.approx(50_000)
    assert all(len(picks) == 0 for picks in report.tickers_held)


def test_no_scored_tickers_keeps_cash():
    conn = _temp_db()
    # Universe has company but no metrics
    _seed_company(conn, "EMPTY")
    _seed_universe_add(conn, "EMPTY")
    conn.commit()
    config = BacktestConfig(
        start_date="2020-04-01", end_date="2021-04-01",
    )
    report = run_backtest(conn, config)
    # Can't score, picks empty
    assert all(len(picks) == 0 for picks in report.tickers_held)
    assert report.final_value == pytest.approx(50_000)


# ---- Report structure ----

def test_report_summary_line():
    conn = _temp_db()
    _seed_full_company_history(conn, "S")
    conn.commit()
    config = BacktestConfig(
        start_date="2020-04-01", end_date="2022-04-01",
        initial_capital=10_000, top_n=1,
    )
    report = run_backtest(conn, config)
    line = report.summary_line
    assert "Start" in line
    assert "CAGR" in line
    assert "rebalances" in line


def test_report_years_elapsed():
    conn = _temp_db()
    _seed_full_company_history(conn, "T")
    conn.commit()
    config = BacktestConfig(
        start_date="2020-04-01", end_date="2024-04-01",
        top_n=1,
    )
    report = run_backtest(conn, config)
    assert report.years_elapsed == pytest.approx(4.0, abs=0.01)


def test_quarterly_frequency_more_rebalances():
    conn = _temp_db()
    _seed_full_company_history(conn, "Q")
    conn.commit()
    config_a = BacktestConfig(
        start_date="2020-04-01", end_date="2022-04-01",
        rebalance_freq="annual", top_n=1,
    )
    config_q = BacktestConfig(
        start_date="2020-04-01", end_date="2022-04-01",
        rebalance_freq="quarterly", top_n=1,
    )
    r_a = run_backtest(conn, config_a)
    r_q = run_backtest(conn, config_q)
    assert r_q.n_rebalances > r_a.n_rebalances
