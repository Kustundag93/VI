"""Triangle DCF-only MoS — 2017-2025 baseline backtest.

Her Nisan 30'da S&P 500 (Financials+REIT hariç) universe'ini PIT DCF MoS
ile tara; MoS ≥ %20 / %30 eşiklerini geçen ticker'ları eşit ağırlıklı 1-yıl
tut; yıllık getiriyi SPY ile karşılaştır.

Çıktı: data/research/triangle_baseline/backtest_results.csv

Caveats (00_plan.md'de detaylı): survivorship bias, moat=medium sabit,
current-snapshot WACC.
"""
from __future__ import annotations

import csv
import statistics
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT))

from vi.api import vi_db, get_active_tickers  # noqa: E402
from research.cheapness.backtest import (  # noqa: E402
    add_year,
    annualized_sharpe,
    equal_weight_return,
    forward_return,
    yearly_eval_dates,
)
from research.triangle_baseline.pit_triangle import pit_dcf_mos  # noqa: E402


MOS_THRESHOLDS = (0.20, 0.30)
OUT_CSV = _ROOT / "data" / "research" / "triangle_baseline" / "backtest_results.csv"


def run() -> None:
    eval_dates = yearly_eval_dates(2017, 2025)
    rows: list[dict] = []

    with vi_db() as conn:
        universe = get_active_tickers(
            conn, exclude_sectors=["Financials", "Real Estate"],
        )
        print(f"universe: {len(universe)} tickers, {len(eval_dates)} eval dates")

        for ed in eval_dates:
            end_iso = add_year(ed.eval_iso)
            mos_map: dict[str, float] = {}
            n_computed = 0
            for t in universe:
                r = pit_dcf_mos(conn, t, ed.eval_iso)
                if r is None:
                    continue
                n_computed += 1
                mos_map[t] = r.mos_vs_dcf

            spy_ret = forward_return(conn, "SPY", ed.eval_iso, end_iso)

            for thr in MOS_THRESHOLDS:
                picks = [t for t, m in mos_map.items() if m >= thr]
                mean_ret, _, kept = equal_weight_return(
                    conn, picks, ed.eval_iso, end_iso,
                )
                row = {
                    "eval_date": ed.eval_iso,
                    "threshold": thr,
                    "n_universe": len(universe),
                    "n_computed": n_computed,
                    "n_picks": len(picks),
                    "n_kept": len(kept),
                    "mean_return": mean_ret,
                    "spy_return": spy_ret,
                    "alpha": (
                        None if mean_ret is None or spy_ret is None
                        else mean_ret - spy_ret
                    ),
                    "picks": ",".join(sorted(kept)),
                }
                rows.append(row)
                print(
                    f"  {ed.eval_iso} thr={thr:.0%} "
                    f"picks={len(picks):3d} kept={len(kept):3d} "
                    f"ret={_fmt(mean_ret)} spy={_fmt(spy_ret)} "
                    f"alpha={_fmt(row['alpha'])}"
                )

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print(f"\nwrote {OUT_CSV}")

    _summary(rows)


def _fmt(x: float | None) -> str:
    return "  n/a" if x is None else f"{x*100:+6.1f}%"


def _summary(rows: list[dict]) -> None:
    print("\n=== Summary ===")
    for thr in MOS_THRESHOLDS:
        sub = [r for r in rows if r["threshold"] == thr
               and r["mean_return"] is not None and r["spy_return"] is not None]
        if not sub:
            print(f"thr={thr:.0%}: no data")
            continue
        rets = [r["mean_return"] for r in sub]
        spys = [r["spy_return"] for r in sub]
        alphas = [r["alpha"] for r in sub]
        beats = sum(1 for a in alphas if a > 0)
        mean_ret = statistics.fmean(rets)
        mean_spy = statistics.fmean(spys)
        print(
            f"thr={thr:.0%}: mean_ret={mean_ret*100:+.2f}% "
            f"spy={mean_spy*100:+.2f}% "
            f"mean_alpha={statistics.fmean(alphas)*100:+.2f}% "
            f"beats_spy={beats}/{len(sub)} "
            f"sharpe={annualized_sharpe(rets):.2f} (spy={annualized_sharpe(spys):.2f}) "
            f"avg_picks={statistics.fmean(r['n_picks'] for r in sub):.1f}"
        )


if __name__ == "__main__":
    run()
