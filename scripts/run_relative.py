"""Relative valuation CLI — Damodaran sektör multiples × şirket driver'ları.

    python scripts/run_relative.py AAPL
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.api.prices import get_latest_price                 # noqa: E402
from vi.db.connection import connect                       # noqa: E402
from vi.valuation.relative import compute_relative_valuation  # noqa: E402

log = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("ticker")
    p.add_argument("--fiscal-year", type=int, default=None)
    args = p.parse_args()

    ticker = args.ticker.upper()
    conn = connect()
    try:
        r = compute_relative_valuation(conn, ticker, fiscal_year=args.fiscal_year)
        log.info("=== Relative Valuation: %s ===", ticker)
        log.info("  Industry: %s", r.industry or "(missing)")
        log.info("  Fiscal Year: %d", r.fiscal_year)

        if not r.methods:
            log.info("  No methods evaluable.")
            for k, v in r.failed_methods.items():
                log.info("    FAIL %-15s %s", k, v)
            return 1

        spot = get_latest_price(conn, ticker)
        if spot:
            log.info("  Spot (latest close): %.2f   (as of %s)", spot[1], spot[0])
        log.info("")
        log.info("  %-12s %-18s %-12s %-15s %-15s  %-s",
                 "method", "multiple(col)", "mult", "driver_value", "implied_equity", "per_share")
        for method_name, m in sorted(r.methods.items(),
                                      key=lambda kv: kv[1].implied_per_share):
            marker = " ★" if method_name == r.preferred_method else ""
            log.info("  %-12s %-18s %-12.2f %-15.1f %-15.1f  %8.2f%s",
                     method_name, m.multiple_column, m.sector_multiple,
                     m.driver_value, m.implied_equity, m.implied_per_share, marker)

        log.info("")
        log.info("  Summary:")
        log.info("    Preferred method (sector): %s", r.preferred_method or "(none)")
        log.info("    Preferred per-share:   %.2f", r.preferred_per_share or float("nan"))
        log.info("    Median per-share:      %.2f", r.median_per_share or float("nan"))
        log.info("    Min / Max:             %.2f / %.2f",
                 r.min_per_share or float("nan"), r.max_per_share or float("nan"))

        if spot:
            spot_price = spot[1]
            for label, val in (
                ("Preferred", r.preferred_per_share),
                ("Median", r.median_per_share),
                ("Min", r.min_per_share),
            ):
                if val is None or val <= 0:
                    continue
                mos = 1 - (spot_price / val)
                log.info("    MoS vs %s: %+.1f%% (spot %.2f vs %.2f)",
                         label, mos * 100, spot_price, val)

        if r.failed_methods:
            log.info("")
            log.info("  Failed:")
            for k, v in r.failed_methods.items():
                log.info("    FAIL %-15s %s", k, v)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
