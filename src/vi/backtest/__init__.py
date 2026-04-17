"""Backtest — point-in-time data access + historical replay.

5a: Point-in-time query helpers (look-ahead bias engelleyicisi)
5b: Backtest runner (annual rebalance, PIT scoring, equal-weight top-N)

Kullanım:
    from vi.backtest import BacktestConfig, run_backtest

    config = BacktestConfig(
        start_date="2020-01-02", end_date="2025-12-31",
        initial_capital=50_000, top_n=10,
    )
    report = run_backtest(conn, config)
    print(report.summary_line)
"""
from vi.backtest.metrics import (
    PerformanceMetrics, compute_metrics, fetch_benchmark_values,
)
from vi.backtest.point_in_time import (
    DEFAULT_FILING_LAG_DAYS,
    PointInTimeContext,
    active_tickers_at,
    visible_concept_series,
    visible_fundamental,
    visible_latest_price,
    visible_metric,
    visible_metric_series,
    visible_sec_events_since,
)
from vi.backtest.runner import (
    BacktestConfig, BacktestReport, run_backtest,
)

__all__ = [
    "BacktestConfig",
    "BacktestReport",
    "DEFAULT_FILING_LAG_DAYS",
    "PerformanceMetrics",
    "PointInTimeContext",
    "active_tickers_at",
    "compute_metrics",
    "fetch_benchmark_values",
    "run_backtest",
    "visible_concept_series",
    "visible_fundamental",
    "visible_latest_price",
    "visible_metric",
    "visible_metric_series",
    "visible_sec_events_since",
]
