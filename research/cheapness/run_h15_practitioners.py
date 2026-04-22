"""H15 test — Practitioner benchmark.

Hipotez: Terry Smith/Akre/Sleep/Kantesaria'nın çokça tuttuğu compounder
listesi (MA, V, MCO, MSFT, SPGI, INTU + AAPL, GOOGL, META) her eval
yılda GPA + (varsa) ROIC-bazlı kalite skoruna göre top-decile'da yer alır.

Başarı kriteri: Bu 9 tickerdan ≥6'sı her yıl top-3 decile'da (D8-D10).

Çıktı:
    data/research/cheapness/h15_practitioner_ranks.csv
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT))

from vi.api import vi_db  # noqa: E402
from research.cheapness.backtest import yearly_eval_dates  # noqa: E402
from research.cheapness.metrics import (  # noqa: E402
    gross_profitability_asset_yield_fy,
)
from research.cheapness.universe import pit_universe  # noqa: E402


OUTPUT_PATH = _ROOT / "data" / "research" / "cheapness" / "h15_practitioner_ranks.csv"

PRACTITIONER_SET = ["MA", "V", "MCO", "MSFT", "SPGI", "INTU", "AAPL", "GOOGL", "META"]
EXCLUDE_SECTORS = ("Real Estate",)   # Financials dışarıda bırakmıyoruz çünkü MA/V/MCO/SPGI bu kategoride


def percentile_rank(scores: list[float], value: float) -> float:
    """Value scores içinde hangi percentile'da (0.0-1.0)?"""
    n = len(scores)
    if n == 0:
        return float("nan")
    below = sum(1 for s in scores if s < value)
    return below / n


def main() -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, object]] = []

    with vi_db() as conn:
        for ed in yearly_eval_dates(start_year=2017, end_year=2025):
            cands = pit_universe(conn, ed.fundamentals_fy, exclude_sectors=EXCLUDE_SECTORS)
            gpa_by_ticker: dict[str, float] = {}
            for c in cands:
                gpa = gross_profitability_asset_yield_fy(conn, c.ticker, ed.fundamentals_fy)
                if gpa is not None:
                    gpa_by_ticker[c.ticker] = gpa

            all_scores = list(gpa_by_ticker.values())
            n_universe = len(all_scores)

            row: dict[str, object] = {"eval_date": ed.eval_iso, "fy": ed.fundamentals_fy, "n_universe": n_universe}
            top3_decile_count = 0
            for t in PRACTITIONER_SET:
                gpa = gpa_by_ticker.get(t)
                if gpa is None:
                    row[f"{t}_pct"] = None
                    row[f"{t}_decile"] = None
                    continue
                pct = percentile_rank(all_scores, gpa)
                decile = min(10, 1 + int(pct * 10))
                row[f"{t}_pct"] = round(pct, 3)
                row[f"{t}_decile"] = decile
                if decile >= 8:
                    top3_decile_count += 1
            row["top3_decile_hit"] = top3_decile_count
            row["top3_pass"] = 1 if top3_decile_count >= 6 else 0
            results.append(row)

    headers = ["eval_date", "fy", "n_universe"] + sum(
        [[f"{t}_pct", f"{t}_decile"] for t in PRACTITIONER_SET], []
    ) + ["top3_decile_hit", "top3_pass"]
    with OUTPUT_PATH.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=headers)
        w.writeheader()
        for r in results:
            w.writerow(r)

    # Console: compact table
    print(f"H15 — Practitioner GPA ranks across {len(PRACTITIONER_SET)} tickers × {len(results)} eval years")
    print()
    print(f"{'EvalDate':<12} " + " ".join(f"{t:>6}" for t in PRACTITIONER_SET) + "  Hit/9  Pass?")
    for r in results:
        vals = []
        for t in PRACTITIONER_SET:
            d = r.get(f"{t}_decile")
            vals.append(f"D{d}" if d is not None else "n/a")
        print(f"{r['eval_date']:<12} " + " ".join(f"{v:>6}" for v in vals)
              + f"  {r['top3_decile_hit']}/9   {'PASS' if r['top3_pass'] else 'FAIL'}")

    n_pass = sum(1 for r in results if r["top3_pass"])
    print()
    print(f"Years with >=6 of 9 practitioners in top-3 decile: {n_pass}/{len(results)}")
    print(f"Success threshold: >=5 years (~55%)")
    print(f"\nWrote {len(results)} rows to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
