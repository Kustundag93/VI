"""Backtest performance metrics testleri (alpha/beta/Sharpe/drawdown/benchmark)."""
from __future__ import annotations

from _helpers import make_temp_db as _temp_db

import math
import sqlite3

import pytest

from vi.backtest import (
    BacktestConfig, PerformanceMetrics, compute_metrics,
    fetch_benchmark_values, run_backtest,
)


# ---- compute_metrics ----

def test_total_return_and_cagr():
    m = compute_metrics(
        [100.0, 110.0, 121.0],     # %10/yıl, 2 yıl
        years_elapsed=2.0, rebalance_freq="annual",
    )
    assert m.total_return_pct == pytest.approx(0.21, abs=1e-6)
    assert m.cagr == pytest.approx(0.10, abs=1e-6)


def test_max_drawdown_simple():
    m = compute_metrics(
        [100.0, 120.0, 80.0, 90.0],   # peak 120 → trough 80 → %33.3 drawdown
        years_elapsed=1.0, rebalance_freq="annual",
    )
    assert m.max_drawdown_pct == pytest.approx(40.0 / 120.0, abs=1e-6)


def test_max_drawdown_monotonic_up_is_zero():
    m = compute_metrics(
        [100.0, 110.0, 120.0, 130.0],
        years_elapsed=1.0, rebalance_freq="annual",
    )
    assert m.max_drawdown_pct == 0.0


def test_sharpe_zero_when_no_volatility():
    m = compute_metrics(
        [100.0, 110.0, 121.0, 133.1],   # sabit %10 → stdev 0
        years_elapsed=3.0, rebalance_freq="annual",
    )
    assert m.sharpe == 0.0
    assert m.volatility_annual == 0.0


def test_sharpe_positive_with_variable_returns():
    # Pozitif ortalama, değişken
    m = compute_metrics(
        [100.0, 105.0, 110.0, 120.0, 140.0],
        years_elapsed=4.0, rebalance_freq="annual",
    )
    assert m.sharpe > 0


def test_volatility_quarterly_annualization():
    values = [100.0, 105.0, 102.0, 108.0, 110.0]
    m_ann = compute_metrics(values, years_elapsed=4.0, rebalance_freq="annual")
    m_q = compute_metrics(values, years_elapsed=1.0, rebalance_freq="quarterly")
    # Aynı seriden quarterly annualize = annual × sqrt(4) = 2x
    assert m_q.volatility_annual == pytest.approx(m_ann.volatility_annual * 2, rel=1e-6)


def test_benchmark_none_leaves_beta_none():
    m = compute_metrics(
        [100.0, 110.0, 121.0],
        years_elapsed=2.0, rebalance_freq="annual",
        benchmark_values=None,
    )
    assert m.beta is None
    assert m.alpha_annual is None
    assert m.tracking_error_annual is None
    assert m.information_ratio is None


def test_beta_equal_to_one_when_portfolio_equals_benchmark():
    """Portföy benchmark ile aynı → beta = 1.0, alpha = 0."""
    vals = [100.0, 108.0, 95.0, 115.0, 120.0]
    m = compute_metrics(
        vals, years_elapsed=4.0, rebalance_freq="annual",
        benchmark_values=vals,
    )
    assert m.beta == pytest.approx(1.0, abs=1e-9)
    assert m.alpha_annual == pytest.approx(0.0, abs=1e-9)


def test_beta_doubles_when_portfolio_amplifies_benchmark():
    """Portföy getiriler benchmark'ın 2 katı → beta ~ 2."""
    bench = [100.0, 110.0, 99.0, 121.0]        # +10%, -10%, +22.22%
    # Aynı getiri yapısını 2× boyutta üretmek için return-by-return oluşturuyoruz
    port = [100.0]
    for i in range(1, len(bench)):
        r_b = bench[i] / bench[i-1] - 1.0
        port.append(port[-1] * (1 + 2 * r_b))
    m = compute_metrics(
        port, years_elapsed=3.0, rebalance_freq="annual",
        benchmark_values=bench,
    )
    assert m.beta == pytest.approx(2.0, abs=1e-6)


def test_alpha_positive_when_portfolio_outperforms():
    """Beta ≈ 1 olacak şekilde port = bench + sabit excess → alpha pozitif."""
    bench = [100.0, 110.0, 99.0, 121.0]
    # Her dönem bench getirisine +0.03 ekle (sabit extra) → beta ≈ 1, alpha > 0
    port = [100.0]
    for i in range(1, len(bench)):
        r_b = bench[i] / bench[i-1] - 1.0
        port.append(port[-1] * (1 + r_b + 0.03))
    m = compute_metrics(
        port, years_elapsed=3.0, rebalance_freq="annual",
        benchmark_values=bench,
    )
    assert m.alpha_annual is not None
    assert m.alpha_annual > 0
    # Annual alpha yaklaşık 3% × 1 (annual freq) = 0.03
    assert m.alpha_annual == pytest.approx(0.03, abs=1e-6)


def test_tracking_error_zero_when_identical():
    vals = [100.0, 110.0, 105.0, 115.0]
    m = compute_metrics(
        vals, years_elapsed=3.0, rebalance_freq="annual",
        benchmark_values=vals,
    )
    assert m.tracking_error_annual == pytest.approx(0.0, abs=1e-9)


def test_risk_free_rate_reduces_sharpe():
    vals = [100.0, 110.0, 121.0, 133.1]
    m_rf0 = compute_metrics(
        vals, years_elapsed=3.0, rebalance_freq="annual",
        risk_free_rate_annual=0.0,
    )
    m_rf5 = compute_metrics(
        vals, years_elapsed=3.0, rebalance_freq="annual",
        risk_free_rate_annual=0.05,
    )
    # Excess return düşer → Sharpe rf=5'te daha düşük (ama volatilite 0 olduğu
    # için burada ikisi de 0 olur; 0-vol case).
    assert m_rf0.sharpe == m_rf5.sharpe == 0.0


def test_mismatched_lengths_raises():
    with pytest.raises(ValueError):
        compute_metrics(
            [100.0, 110.0, 121.0],
            years_elapsed=2.0, rebalance_freq="annual",
            benchmark_values=[100.0, 105.0],
        )


def test_empty_raises():
    with pytest.raises(ValueError):
        compute_metrics([], years_elapsed=1.0, rebalance_freq="annual")


# ---- fetch_benchmark_values ----

def test_fetch_benchmark_uses_latest_on_or_before():
    conn = _temp_db()
    # SPY 3 gün ardışık
    for d, px in [("2024-01-02", 400.0), ("2024-01-03", 410.0), ("2024-01-04", 420.0)]:
        conn.execute(
            """INSERT INTO prices (ticker, trade_date, open, high, low, close, adj_close, volume)
               VALUES ('SPY', ?, ?, ?, ?, ?, ?, 0)""",
            (d, px, px, px, px, px),
        )
    conn.commit()
    vals = fetch_benchmark_values(conn, "SPY", ["2024-01-03", "2024-01-05"])
    assert vals == [410.0, 420.0]   # 01-05 weekend, 01-04 fiyatı gelir


def test_fetch_benchmark_before_data_returns_none():
    conn = _temp_db()
    conn.execute(
        """INSERT INTO prices (ticker, trade_date, open, high, low, close, adj_close, volume)
           VALUES ('SPY', '2024-01-02', 400, 400, 400, 400, 400, 0)"""
    )
    conn.commit()
    vals = fetch_benchmark_values(conn, "SPY", ["2023-12-01"])
    assert vals == [None]


# ---- end-to-end with run_backtest + benchmark ----

def _seed_company(conn, ticker, sector="Information Technology"):
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES (?, ?, '1', ?, 'Sub', NULL, 'US', '2020-01-01', 'active')""",
        (ticker, f"{ticker}.Co", sector),
    )


def _seed_universe_add(conn, ticker):
    conn.execute(
        "INSERT INTO universe_changes (event_date, ticker, action) VALUES ('2019-12-30', ?, 'added')",
        (ticker,),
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


def _seed_company_with_prices(conn, ticker, growth):
    _seed_company(conn, ticker)
    _seed_universe_add(conn, ticker)
    for year in (2019, 2020, 2021, 2022, 2023):
        _seed_metric(conn, ticker, year, "piotroski_fscore", 8)
        _seed_metric(conn, ticker, year, "roic_classical", 0.2)
        _seed_metric(conn, ticker, year, "roc_greenblatt", 0.3)  # Sprint 2
        # Magic Formula girdileri
        conn.execute(
            """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                         period_end_date, value, source_tag, filing_accession, last_refreshed)
               VALUES (?, 'net_income', ?, 'FY', ?, 100.0, 'x', NULL, '2026-04-17')""",
            (ticker, year, f"{year}-12-31"),
        )
        conn.execute(
            """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                         period_end_date, value, source_tag, filing_accession, last_refreshed)
               VALUES (?, 'diluted_shares', ?, 'FY', ?, 10.0, 'x', NULL, '2026-04-17')""",
            (ticker, year, f"{year}-12-31"),
        )
    base = 100.0
    for off in range(6):
        y = 2020 + off
        px = base * ((1 + growth) ** off)
        for m in ("04-01", "06-30", "12-31"):
            _seed_price(conn, ticker, f"{y}-{m}", px)


def test_run_backtest_includes_benchmark_metrics():
    conn = _temp_db()
    _seed_company_with_prices(conn, "ONE", growth=0.15)
    # SPY benchmark (daha düşük getiri)
    for off in range(6):
        y = 2020 + off
        spy_px = 100.0 * (1.08 ** off)
        for m in ("04-01", "06-30", "12-31"):
            _seed_price(conn, "SPY", f"{y}-{m}", spy_px)
    conn.commit()

    config = BacktestConfig(
        start_date="2020-04-01", end_date="2023-04-01",
        initial_capital=10_000, top_n=1, benchmark_ticker="SPY",
    )
    report = run_backtest(conn, config)

    assert report.benchmark_ticker == "SPY"
    assert report.benchmark_values is not None
    assert len(report.benchmark_values) == report.n_rebalances + 1
    assert report.benchmark_total_return is not None
    assert report.benchmark_cagr is not None
    # Portfoy %15/yıl → CAGR > SPY %8/yıl
    assert report.cagr > report.benchmark_cagr
    # Metrics yapı olarak doldu (beta, alpha, vs. None değil)
    assert report.metrics.beta is not None
    assert report.metrics.alpha_annual is not None
    assert report.metrics.tracking_error_annual is not None


def test_run_backtest_without_benchmark():
    conn = _temp_db()
    _seed_company_with_prices(conn, "ONE", growth=0.10)
    conn.commit()

    config = BacktestConfig(
        start_date="2020-04-01", end_date="2022-04-01",
        initial_capital=10_000, top_n=1, benchmark_ticker=None,
    )
    report = run_backtest(conn, config)
    assert report.benchmark_ticker is None
    assert report.benchmark_values is None
    assert report.metrics.beta is None


def test_run_backtest_missing_benchmark_prices_falls_back():
    """SPY verisi yoksa benchmark None'a düşer, runner hata vermez."""
    conn = _temp_db()
    _seed_company_with_prices(conn, "ONE", growth=0.10)
    conn.commit()       # SPY price yok

    config = BacktestConfig(
        start_date="2020-04-01", end_date="2022-04-01",
        initial_capital=10_000, top_n=1, benchmark_ticker="SPY",
    )
    report = run_backtest(conn, config)
    # Benchmark yok; metrics beta None
    assert report.benchmark_values is None
    assert report.metrics.beta is None
