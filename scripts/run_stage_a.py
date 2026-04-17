"""Layer 1 Stage A runner.

Kullanım:
    python scripts/run_stage_a.py                        # aktif universe
    python scripts/run_stage_a.py --ticker AAPL MSFT
    python scripts/run_stage_a.py --fallback-wacc 0.09
    python scripts/run_stage_a.py --csv data/reports/stage_a.csv
"""
from __future__ import annotations

import argparse
import csv
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.config import DATA_DIR                                   # noqa: E402
from vi.db.connection import connect                             # noqa: E402
from vi.layer1.stage_a import DEFAULT_WACC_FALLBACK, run_stage_a  # noqa: E402

log = logging.getLogger(__name__)


def _write_csv(path: Path, results) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "ticker", "passed", "eval_year",
            "piotroski", "wacc", "wacc_source",
            "roic_t", "roic_tm1", "roic_tm2",
            "cfo_ni_ratio_3y", "red_flag_combo",
            "reasons_failed", "warnings",
        ])
        for r in results:
            roic_t = r.roic_by_year.get(r.evaluation_year) if r.evaluation_year else None
            roic_tm1 = r.roic_by_year.get((r.evaluation_year or 0) - 1)
            roic_tm2 = r.roic_by_year.get((r.evaluation_year or 0) - 2)
            w.writerow([
                r.ticker, 1 if r.passed else 0, r.evaluation_year,
                r.piotroski_fscore, r.wacc, r.wacc_source,
                roic_t, roic_tm1, roic_tm2,
                r.cfo_ni_ratio_3y, 1 if r.has_red_flag_combo else 0,
                "|".join(r.reasons_failed), "|".join(r.warnings),
            ])


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--ticker", nargs="+", help="Belirli ticker'lar")
    p.add_argument("--fallback-wacc", type=float, default=DEFAULT_WACC_FALLBACK,
                   help=f"Damodaran WACC yoksa kullanılacak fallback (default {DEFAULT_WACC_FALLBACK})")
    p.add_argument("--csv", type=Path, default=None,
                   help="CSV rapor yolu (default data/reports/stage_a_YYYY-MM-DD.csv)")
    p.add_argument("--no-persist", action="store_true",
                   help="stage_a_results tablosuna yazma, sadece raporla")
    args = p.parse_args()

    conn = connect()
    try:
        tickers = [t.upper() for t in args.ticker] if args.ticker else None
        log.info("Stage A çalışıyor%s...",
                 f" ({len(tickers)} ticker)" if tickers else " (tüm universe)")
        results = run_stage_a(
            conn,
            tickers=tickers,
            fallback_wacc=args.fallback_wacc,
            persist=not args.no_persist,
        )
    finally:
        conn.close()

    passed = sum(1 for r in results if r.passed)
    failed = len(results) - passed
    log.info("=== Stage A sonuç ===")
    log.info("  Geçen:    %d / %d", passed, len(results))
    log.info("  Elenen:   %d / %d", failed, len(results))

    # Elenme sebebi histogramı
    from collections import Counter
    reason_histogram: Counter = Counter()
    for r in results:
        for reason in r.reasons_failed:
            # "prefix:detail" → prefix'i say
            prefix = reason.split(":", 1)[0]
            reason_histogram[prefix] += 1
    if reason_histogram:
        log.info("  Sebep dağılımı:")
        for reason, n in reason_histogram.most_common():
            log.info("    %-25s %d", reason, n)

    # CSV çıktısı
    csv_path = args.csv or (
        DATA_DIR / "reports" / f"stage_a_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}.csv"
    )
    _write_csv(csv_path, results)
    log.info("  CSV: %s", csv_path)

    # İlk 15 geçeni göster
    passers = [r for r in results if r.passed]
    if passers:
        log.info("  İlk geçen ticker'lar: %s",
                 ", ".join(r.ticker for r in passers[:15]) + ("..." if len(passers) > 15 else ""))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
