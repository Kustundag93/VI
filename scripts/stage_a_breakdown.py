"""Stage A filtre breakdown raporu.

Hangi reason kaç şirketi eledi, en sık kombinasyonlar, pass/fail oranı.

Örnek:
    python scripts/stage_a_breakdown.py
    python scripts/stage_a_breakdown.py --date 2026-04-17
    python scripts/stage_a_breakdown.py --csv data/reports/stage_a_breakdown.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Optional

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.db.connection import connect   # noqa: E402


def run(eval_date: Optional[str] = None, csv_path: Optional[Path] = None) -> int:
    conn = connect()

    # Hangi evaluation_date kullanılacak
    if eval_date is None:
        row = conn.execute(
            "SELECT MAX(evaluation_date) FROM stage_a_results"
        ).fetchone()
        if row is None or row[0] is None:
            print("stage_a_results tablosunda kayıt yok.")
            return 1
        eval_date = row[0]

    print(f"=== Stage A Breakdown ({eval_date}) ===")
    print()

    total = conn.execute(
        "SELECT COUNT(*) FROM stage_a_results WHERE evaluation_date = ?",
        (eval_date,),
    ).fetchone()[0]
    passed = conn.execute(
        "SELECT COUNT(*) FROM stage_a_results WHERE evaluation_date = ? AND passed=1",
        (eval_date,),
    ).fetchone()[0]
    failed = total - passed

    if total == 0:
        print(f"'{eval_date}' tarihinde kayıt yok.")
        return 1

    print(f"Total evaluated:  {total}")
    print(f"  Passed:   {passed:>3}  ({passed/total*100:5.1f}%)")
    print(f"  Failed:   {failed:>3}  ({failed/total*100:5.1f}%)")
    print()

    # Reason histogram
    reasons_counter: Counter[str] = Counter()
    combo_counter: Counter[tuple[str, ...]] = Counter()
    for row in conn.execute(
        "SELECT reasons_failed FROM stage_a_results WHERE evaluation_date = ? AND passed=0",
        (eval_date,),
    ).fetchall():
        raw = json.loads(row["reasons_failed"])
        # Normalize: "red_flag_combo:..." → "red_flag_combo"
        canonical = [r.split(":", 1)[0] for r in raw]
        for c in canonical:
            reasons_counter[c] += 1
        combo_counter[tuple(sorted(set(canonical)))] += 1

    print("=== Reasons (non-disjoint — tek şirket birden fazla reason'la ölebilir) ===")
    print(f"{'reason':<30} {'count':>6}  {'%failed':>8}")
    print("-" * 50)
    for reason, count in reasons_counter.most_common():
        pct = count / failed * 100 if failed else 0
        print(f"  {reason:<28} {count:>6}  {pct:>7.1f}%")
    print()

    print("=== Top 10 reason combinations ===")
    print(f"{'count':>6}  combination")
    print("-" * 50)
    for combo, count in combo_counter.most_common(10):
        combo_str = " + ".join(combo) if combo else "(empty)"
        print(f"  {count:>4}  {combo_str}")
    print()

    # Funnel view
    print("=== Pass rate by major gate ===")
    pio_fail = reasons_counter.get("piotroski_below_min", 0)
    roic_fail = reasons_counter.get("roic_below_wacc", 0)
    cfo_fail = reasons_counter.get("cfo_ni_below", 0)
    missing = reasons_counter.get("metrics_not_computed", 0) + reasons_counter.get("roic_missing", 0)
    red_combo = reasons_counter.get("red_flag_combo", 0)

    print(f"  Data missing / not computed: {missing:>3}  ({missing/total*100:5.1f}% of universe)")
    print(f"  Piotroski < 5:               {pio_fail:>3}  ({pio_fail/total*100:5.1f}%)")
    print(f"  ROIC < WACC (3y):            {roic_fail:>3}  ({roic_fail/total*100:5.1f}%)")
    print(f"  CFO/NI < 0.85:               {cfo_fail:>3}  ({cfo_fail/total*100:5.1f}%)")
    print(f"  Red flag combo:              {red_combo:>3}  ({red_combo/total*100:5.1f}%)")
    print()

    # Optional CSV export
    if csv_path is not None:
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["reason", "count", "pct_of_failed"])
            for reason, count in reasons_counter.most_common():
                writer.writerow([reason, count, f"{count/failed*100:.2f}" if failed else "0"])
        print(f"Wrote: {csv_path}")

    conn.close()
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", help="evaluation_date (ISO); default = latest")
    p.add_argument("--csv", type=Path, help="Reason counts CSV path")
    args = p.parse_args()
    return run(eval_date=args.date, csv_path=args.csv)


if __name__ == "__main__":
    raise SystemExit(main())
