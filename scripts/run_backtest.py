"""Backtest CLI — gerçek tarihsel replay + SPY benchmark.

Örnek:
    # Default: 2016-04 → bugün, annual rebalance, top 10, SPY benchmark
    python scripts/run_backtest.py

    # Quarterly rebalance, top 15
    python scripts/run_backtest.py --freq quarterly --top-n 15

    # Özel tarih aralığı
    python scripts/run_backtest.py --start 2020-01-02 --end 2024-12-31

    # Benchmark kapat
    python scripts/run_backtest.py --no-benchmark
"""
from __future__ import annotations

import argparse
import logging
from datetime import date, timedelta

import _bootstrap  # noqa: F401

from vi.db import connect                          # noqa: E402
from vi.backtest import BacktestConfig, run_backtest           # noqa: E402

log = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    p = argparse.ArgumentParser()
    p.add_argument("--start", default="2016-04-18", help="Start date (ISO)")
    p.add_argument(
        "--end",
        default=(date.today() - timedelta(days=2)).isoformat(),
        help="End date (ISO)",
    )
    p.add_argument("--capital", type=float, default=50_000.0)
    p.add_argument("--top-n", type=int, default=10)
    p.add_argument(
        "--freq", choices=["annual", "quarterly"], default="annual",
    )
    p.add_argument("--min-piotroski", type=int, default=5)
    p.add_argument("--benchmark", default="SPY")
    p.add_argument("--no-benchmark", action="store_true")
    p.add_argument("--strict-pit", action="store_true",
                   help="universe_fallback_to_current'ı kapat (boş seçim olabilir)")
    p.add_argument(
        "--ranking-mode",
        choices=["sector_internal", "universe"],
        default="sector_internal",
        help="Magic Formula rank sektör içinde mi evren genelinde mi (default sector_internal)",
    )
    p.add_argument("--min-sector-size", type=int, default=5,
                   help="sector_internal için minimum peer sayısı (altı universe fallback)")
    args = p.parse_args()

    config = BacktestConfig(
        start_date=args.start,
        end_date=args.end,
        initial_capital=args.capital,
        top_n=args.top_n,
        rebalance_freq=args.freq,
        min_piotroski=args.min_piotroski,
        ranking_mode=args.ranking_mode,
        min_sector_size=args.min_sector_size,
        benchmark_ticker=None if args.no_benchmark else args.benchmark,
        universe_fallback_to_current=not args.strict_pit,
    )

    conn = connect()
    try:
        log.info("=== Backtest %s → %s (%s, top %d, ranking=%s) ===",
                 args.start, args.end, args.freq, args.top_n, args.ranking_mode)
        report = run_backtest(conn, config)
    finally:
        conn.close()

    print()
    print(f"Initial:  ${report.initial_value:12,.0f}")
    print(f"Final:    ${report.final_value:12,.0f}")
    print(f"Total:    {report.total_return_pct*100:+8.1f}%")
    print(f"CAGR:     {report.cagr*100:+8.2f}%")
    print(f"Years:    {report.years_elapsed:.1f}  ({report.n_rebalances} rebalances)")
    print()

    if report.benchmark_values:
        print(f"{report.benchmark_ticker} Total: {report.benchmark_total_return*100:+8.1f}%")
        print(f"{report.benchmark_ticker} CAGR:  {report.benchmark_cagr*100:+8.2f}%")
        excess_cagr = report.cagr - report.benchmark_cagr
        print(f"Excess CAGR: {excess_cagr*100:+.2f}%")
        print()

    m = report.metrics
    if m:
        print(f"Volatility (ann):    {m.volatility_annual*100:6.1f}%")
        print(f"Max drawdown:        {m.max_drawdown_pct*100:6.1f}%")
        print(f"Sharpe:              {m.sharpe:6.2f}")
        if m.beta is not None:
            print(f"Beta vs {report.benchmark_ticker:<4}:        {m.beta:6.2f}")
            print(f"Alpha (CAPM, ann):   {(m.alpha_annual or 0)*100:+6.2f}%")
            print(f"Tracking error ann:  {(m.tracking_error_annual or 0)*100:6.1f}%")
            if m.information_ratio is not None:
                print(f"Information ratio:   {m.information_ratio:6.2f}")
        print()

    print("=== Holdings timeline ===")
    for d, tks in zip(report.rebalance_dates, report.tickers_held):
        if not tks:
            print(f"  {d}: (empty — PIT'te qualifying ticker yok)")
        else:
            sample = ", ".join(tks[:5])
            more = f" +{len(tks)-5}" if len(tks) > 5 else ""
            print(f"  {d}: {sample}{more}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
