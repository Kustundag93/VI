"""QARP × Triangle (DCF-only) örtüşme tablosu — bugünkü snapshot.

Soru: QARP flag'li 13 ticker, Triangle DCF MoS ne diyor?
- Aynı yönde (ucuz diyorsa örtüşme) → QARP redundant sinyal olabilir.
- Farklı yönde (pahalı diyorsa çatışma) → QARP gerçek bağımsız sinyal.

Çıktı: data/research/triangle_baseline/qarp_overlap.csv
"""
from __future__ import annotations

import csv
import sys
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT))

from vi.api import vi_db  # noqa: E402
from vi.metrics.qarp import compute_qarp_snapshot  # noqa: E402
from research.triangle_baseline.pit_triangle import pit_dcf_mos  # noqa: E402


OUT_CSV = _ROOT / "data" / "research" / "triangle_baseline" / "qarp_overlap.csv"


def run() -> None:
    today = date.today().isoformat()
    rows: list[dict] = []

    with vi_db() as conn:
        qarp = compute_qarp_snapshot(conn)
        flagged = [t for t, s in qarp.items() if s.qarp_flag]
        print(f"QARP flagged today: {len(flagged)} tickers")

        for t in sorted(flagged):
            snap = qarp[t]
            tri = pit_dcf_mos(conn, t, today)
            row = {
                "ticker": t,
                "qarp_gpa": round(snap.gpa, 4),
                "qarp_ey": round(snap.earnings_yield, 4),
                "gpa_pct": round(snap.gpa_rank_pct, 3),
                "ey_pct": round(snap.ey_rank_pct, 3),
                "tri_spot": None if tri is None else round(tri.spot_price, 2),
                "tri_dcf": None if tri is None else round(tri.dcf_per_share, 2),
                "tri_mos": None if tri is None else round(tri.mos_vs_dcf, 4),
                "tri_status": (
                    "n/a" if tri is None
                    else ("ucuz" if tri.mos_vs_dcf >= 0.20
                          else ("nötr" if tri.mos_vs_dcf >= 0 else "pahalı"))
                ),
                "overlap": (
                    "no_dcf" if tri is None
                    else ("both_cheap" if tri.mos_vs_dcf >= 0.20
                          else ("qarp_only" if tri.mos_vs_dcf < 0 else "fair"))
                ),
            }
            rows.append(row)

    # Print table
    print(f"\n{'ticker':<7} {'gpa':>6} {'ey':>5} "
          f"{'spot':>8} {'dcf':>8} {'mos':>7}  {'tri':<7} {'overlap':<12}")
    print("-" * 68)
    for r in rows:
        mos = "n/a" if r["tri_mos"] is None else f"{r['tri_mos']*100:+5.1f}%"
        print(f"{r['ticker']:<7} {r['qarp_gpa']:>6.3f} {r['qarp_ey']*100:>4.1f}% "
              f"{_f(r['tri_spot']):>8} {_f(r['tri_dcf']):>8} {mos:>7}  "
              f"{r['tri_status']:<7} {r['overlap']:<12}")

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"\nwrote {OUT_CSV}")

    # Summary
    both = sum(1 for r in rows if r["overlap"] == "both_cheap")
    fair = sum(1 for r in rows if r["overlap"] == "fair")
    qarp_only = sum(1 for r in rows if r["overlap"] == "qarp_only")
    no_dcf = sum(1 for r in rows if r["overlap"] == "no_dcf")
    print(f"\nboth_cheap={both} fair={fair} qarp_only={qarp_only} no_dcf={no_dcf}")


def _f(v) -> str:
    return "n/a" if v is None else f"{v:.2f}"


if __name__ == "__main__":
    run()
