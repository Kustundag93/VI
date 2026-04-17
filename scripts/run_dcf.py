"""DCF CLI — tek ticker için deterministik valuation output + sensitivity.

Agent session içinde çağırırken gerçek değerler önerilir; override edilebilir:

    python scripts/run_dcf.py AAPL --moat wide
    python scripts/run_dcf.py AAPL --moat wide --growth 0.08 --wacc 0.09
    python scripts/run_dcf.py AAPL --terminal 0.025
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.api.sector import get_sector_wacc                   # noqa: E402
from vi.db.connection import connect                        # noqa: E402
from vi.valuation import (                                  # noqa: E402
    DCFAssumptions, MOAT_CAP_YEARS, compute_dcf,
    get_risk_free_rate, infer_base_fcf, infer_initial_growth,
    infer_net_debt, latest_diluted_shares, sensitivity_grid,
)

log = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("ticker")
    p.add_argument("--moat", choices=list(MOAT_CAP_YEARS), default="medium")
    p.add_argument("--growth", type=float, default=None,
                   help="Initial growth rate (decimal). None → inferred CAGR")
    p.add_argument("--terminal", type=float, default=None,
                   help="Terminal growth (decimal). None = min(DGS10, 0.025)")
    p.add_argument("--wacc", type=float, default=None,
                   help="Discount rate (decimal). None → Damodaran sector")
    p.add_argument("--fcf-method", choices=["latest", "avg_3y", "avg_5y"],
                   default="avg_3y")
    p.add_argument("--fallback-wacc", type=float, default=0.10)
    args = p.parse_args()

    ticker = args.ticker.upper()
    conn = connect()
    try:
        # Deterministik giriş değerleri
        base_fcf = infer_base_fcf(conn, ticker, method=args.fcf_method)
        net_debt = infer_net_debt(conn, ticker)
        shares = latest_diluted_shares(conn, ticker)
        if base_fcf is None or net_debt is None or shares is None:
            log.error("%s: fundamental veri eksik (capex, debt veya shares)", ticker)
            return 1

        inferred_growth = infer_initial_growth(conn, ticker)
        initial_growth = args.growth if args.growth is not None else (inferred_growth or 0.05)

        rf = get_risk_free_rate(conn)
        default_terminal = min(rf, 0.025) if rf is not None else 0.025
        terminal = args.terminal if args.terminal is not None else default_terminal

        sector_wacc = get_sector_wacc(conn, ticker)
        wacc = args.wacc if args.wacc is not None else (sector_wacc or args.fallback_wacc)

        cap = MOAT_CAP_YEARS[args.moat]

        a = DCFAssumptions(
            base_fcf=base_fcf, initial_growth_rate=initial_growth,
            cap_years=cap, terminal_growth=terminal, wacc=wacc,
            net_debt=net_debt, diluted_shares=shares,
        )

        log.info("=== DCF: %s ===", ticker)
        log.info("Inputs:")
        log.info("  base_fcf (%s):   %18.1f", args.fcf_method, base_fcf)
        log.info("  initial_growth:       %8.2f%%  %s",
                 initial_growth * 100,
                 "(inferred CAGR)" if args.growth is None else "(user)")
        log.info("  cap_years (%s):      %2d", args.moat, cap)
        log.info("  terminal_growth:      %8.2f%%", terminal * 100)
        log.info("  wacc:                 %8.2f%%  %s",
                 wacc * 100,
                 "(Damodaran)" if sector_wacc is not None and args.wacc is None
                 else "(fallback)" if args.wacc is None else "(user)")
        log.info("  net_debt:           %18.1f", net_debt)
        log.info("  diluted_shares:     %18.1f", shares)

        r = compute_dcf(a)
        log.info("")
        log.info("Result:")
        log.info("  Enterprise Value:  %18.1f", r.enterprise_value)
        log.info("  Equity Value:      %18.1f", r.equity_value)
        log.info("  Per-Share Value:   %18.2f", r.per_share_value)
        log.info("  PV Explicit:       %18.1f  (%.0f%%)",
                 r.pv_explicit, 100 * r.pv_explicit / r.enterprise_value)
        log.info("  PV Terminal:       %18.1f  (%.0f%%)",
                 r.pv_terminal, 100 * r.pv_terminal / r.enterprise_value)
        log.info("")
        log.info("Projected FCF (yıl → FCF, growth):")
        for i, (fcf, g) in enumerate(zip(r.projected_fcf, r.growth_rates), start=1):
            log.info("  Y%2d  %18.1f  %+.2f%%", i, fcf, g * 100)

        # Sensitivity grid
        log.info("")
        log.info("Sensitivity (WACC × Terminal, per-share value):")
        w_range = [wacc - 0.02, wacc - 0.01, wacc, wacc + 0.01, wacc + 0.02]
        t_range = [terminal - 0.01, terminal - 0.005, terminal,
                   terminal + 0.005, terminal + 0.01]
        grid = sensitivity_grid(a, wacc_range=w_range, terminal_range=t_range)
        log.info("  WACC\\g    " + "  ".join(f"{g*100:>6.2f}%" for g in t_range))
        for w in w_range:
            row_values = []
            for g in t_range:
                v = grid.get((round(w, 4), round(g, 4)))
                row_values.append(f"{v:>7.2f}" if v is not None else "   n/a ")
            log.info("  %5.2f%%   %s", w * 100, "  ".join(row_values))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
