"""Valuation triangle CLI — DCF + Relative + Liquidation birleşik özet.

    python scripts/run_valuation.py AAPL --moat wide
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.api.prices import get_latest_price                   # noqa: E402
from vi.api.sector import get_sector_wacc                    # noqa: E402
from vi.db.connection import connect                         # noqa: E402
from vi.valuation import (                                   # noqa: E402
    DCFAssumptions, MOAT_CAP_YEARS,
    build_valuation_triangle, compute_dcf, compute_liquidation_floor,
    compute_relative_valuation, get_risk_free_rate,
    infer_base_fcf, infer_initial_growth, infer_net_debt,
    latest_diluted_shares,
)

log = logging.getLogger(__name__)


def _fmt(v, fmt: str = "{:>10.2f}") -> str:
    return fmt.format(v) if v is not None else "     n/a  "


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("ticker")
    p.add_argument("--moat", choices=list(MOAT_CAP_YEARS), default="medium")
    p.add_argument("--growth", type=float, default=None)
    p.add_argument("--terminal", type=float, default=None)
    p.add_argument("--wacc", type=float, default=None)
    p.add_argument("--fallback-wacc", type=float, default=0.10)
    p.add_argument("--no-dcf", action="store_true",
                   help="DCF'yi atla (yalnızca Relative + Liquidation)")
    args = p.parse_args()

    ticker = args.ticker.upper()
    conn = connect()
    try:
        # Spot
        spot = get_latest_price(conn, ticker)
        spot_price = spot[1] if spot else None

        # DCF
        dcf_result = None
        if not args.no_dcf:
            base_fcf = infer_base_fcf(conn, ticker, method="avg_3y")
            net_debt = infer_net_debt(conn, ticker)
            shares = latest_diluted_shares(conn, ticker)
            if base_fcf is not None and net_debt is not None and shares is not None:
                inferred_growth = infer_initial_growth(conn, ticker)
                growth = args.growth if args.growth is not None else (inferred_growth or 0.05)
                rf = get_risk_free_rate(conn)
                terminal = args.terminal if args.terminal is not None else (
                    min(rf, 0.025) if rf else 0.025
                )
                sector_wacc = get_sector_wacc(conn, ticker)
                wacc = args.wacc if args.wacc is not None else (sector_wacc or args.fallback_wacc)
                dcf_result = compute_dcf(DCFAssumptions(
                    base_fcf=base_fcf, initial_growth_rate=growth,
                    cap_years=MOAT_CAP_YEARS[args.moat],
                    terminal_growth=terminal, wacc=wacc,
                    net_debt=net_debt, diluted_shares=shares,
                ))

        # Relative
        rel_result = compute_relative_valuation(conn, ticker)
        if not rel_result.methods:
            rel_result = None

        # Liquidation
        liq_result = compute_liquidation_floor(conn, ticker)

        tri = build_valuation_triangle(
            ticker, spot_price=spot_price,
            dcf=dcf_result, relative=rel_result, liquidation=liq_result,
        )

        # Output
        log.info("=== Valuation Triangle: %s ===", ticker)
        if spot:
            log.info("  Spot: %.2f (%s)", spot[1], spot[0])
        log.info("")
        log.info("  %-28s %-s", "Method", "Per-Share")
        log.info("  %-28s %-s", "------", "---------")
        log.info("  %-28s %s", "DCF", _fmt(tri.dcf_per_share))
        log.info("  %-28s %s", "Relative (preferred)", _fmt(tri.relative_preferred_per_share))
        log.info("  %-28s %s", "Relative (median)", _fmt(tri.relative_median_per_share))
        log.info("  %-28s %s", "NCAV (Graham)", _fmt(tri.ncav_per_share))
        log.info("  %-28s %s", "Tangible Book", _fmt(tri.tangible_book_per_share))
        log.info("  %-28s %s", "", "-" * 10)
        src = f" ({tri.floor_source})" if tri.floor_source else ""
        log.info("  %-28s %s%s", "Pessimistic Floor", _fmt(tri.pessimistic_floor), src)

        if spot_price is not None:
            log.info("")
            log.info("  Margin of Safety vs Spot (%.2f):", spot_price)
            log.info("    vs DCF:                %s",
                     f"{tri.mos_vs_dcf*100:+.1f}%" if tri.mos_vs_dcf is not None else "  n/a")
            log.info("    vs Relative (pref):    %s",
                     f"{tri.mos_vs_relative_preferred*100:+.1f}%"
                     if tri.mos_vs_relative_preferred is not None else "  n/a")
            log.info("    vs Relative (median):  %s",
                     f"{tri.mos_vs_median_relative*100:+.1f}%"
                     if tri.mos_vs_median_relative is not None else "  n/a")
            log.info("    vs Pessimistic Floor:  %s",
                     f"{tri.mos_vs_floor*100:+.1f}%" if tri.mos_vs_floor is not None else "  n/a")

        if dcf_result:
            log.info("")
            log.info("  DCF inputs: moat=%s  wacc=%.2f%%  growth=%.2f%%  terminal=%.2f%%",
                     args.moat, dcf_result.assumptions.wacc * 100,
                     dcf_result.assumptions.initial_growth_rate * 100,
                     dcf_result.assumptions.terminal_growth * 100)
        if liq_result:
            log.info("  Liquidation: NCAV=%.1f (CA %.0f, TL %.0f)  tangible_eq=%.1f",
                     liq_result.ncav, liq_result.current_assets,
                     liq_result.total_liabilities, liq_result.tangible_equity)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
