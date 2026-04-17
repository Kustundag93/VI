"""Full S&P 500 backfill CLI.

    # Full 3-5 saat backfill
    python scripts/run_backfill.py

    # Tek ticker smoke test (debug)
    python scripts/run_backfill.py --tickers AAPL

    # Freshness guard'ı atla, her şeyi yeniden çek
    python scripts/run_backfill.py --force

    # Sadece metrics + Stage A/B/C (verisi zaten güncel)
    python scripts/run_backfill.py --skip-universe --skip-companyfacts --skip-prices
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.db.connection import connect                                 # noqa: E402
from vi.pipeline import BackfillConfig, StepResult, run_full_backfill  # noqa: E402

log = logging.getLogger(__name__)


def _print_progress(result: StepResult) -> None:
    """Her step bittiğinde log line yaz."""
    status_char = {
        "success": "OK", "failed": "FAIL", "skipped": "SKIP",
    }.get(result.status, "??")
    mins, secs = divmod(int(result.duration_sec), 60)
    dur = f"{mins}m {secs}s" if mins else f"{secs}s"
    log.info("  [%-4s] %-15s (%s, %d records)",
             status_char, result.name, dur, result.records)
    if result.error:
        log.warning("         error: %s", result.error[:80])


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    p = argparse.ArgumentParser()
    p.add_argument("--tickers", nargs="+", help="Belirli ticker'larla sınırla")
    p.add_argument("--force", action="store_true",
                   help="Freshness guard'ı atla")
    p.add_argument("--skip-universe", action="store_true")
    p.add_argument("--skip-companyfacts", action="store_true")
    p.add_argument("--skip-prices", action="store_true")
    p.add_argument("--skip-metrics", action="store_true")
    p.add_argument("--skip-stage-a", action="store_true")
    p.add_argument("--skip-stage-b", action="store_true")
    p.add_argument("--skip-stage-c", action="store_true")
    args = p.parse_args()

    config = BackfillConfig(
        tickers=args.tickers,
        force_refresh=args.force,
        skip_universe=args.skip_universe,
        skip_companyfacts=args.skip_companyfacts,
        skip_prices=args.skip_prices,
        skip_metrics=args.skip_metrics,
        skip_stage_a=args.skip_stage_a,
        skip_stage_b=args.skip_stage_b,
        skip_stage_c=args.skip_stage_c,
    )

    log.info("=== Full Backfill Started ===")
    if args.tickers:
        log.info("Tickers: %s", ", ".join(args.tickers))
    else:
        log.info("Universe: all S&P 500 active")
    log.info("")

    conn = connect()
    try:
        report = run_full_backfill(conn, config, progress=_print_progress)
    finally:
        conn.close()

    total_min = int(report.total_duration_sec) // 60
    total_sec = int(report.total_duration_sec) % 60
    log.info("")
    log.info("=== Done (%dm %ds) ===", total_min, total_sec)
    log.info("All successful: %s", report.all_successful)
    failed = report.failed_steps
    if failed:
        log.warning("Failed steps:")
        for s in failed:
            log.warning("  %s: %s", s.name, s.error[:80] if s.error else "")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
