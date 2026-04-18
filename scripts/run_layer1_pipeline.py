"""Layer 1 end-to-end pipeline CLI.

Stage A + Layer 2 snapshot + ranked candidates tek komutla.

    python scripts/run_layer1_pipeline.py                   # top 30 triangle_median
    python scripts/run_layer1_pipeline.py --top 10
    python scripts/run_layer1_pipeline.py --rank dcf
    python scripts/run_layer1_pipeline.py --csv data/reports/layer1.csv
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

from vi.config import DATA_DIR                              # noqa: E402
from vi.db.connection import connect                        # noqa: E402
from vi.format import fmt_pct                                # noqa: E402
from vi.pipeline import DEFAULT_TOP_N, RANKING_METHODS, run_layer1_pipeline  # noqa: E402
from vi.scheduler.freshness import get_data_freshness       # noqa: E402

log = logging.getLogger(__name__)


def _fmt(v, fmt: str = "{:>8.2f}") -> str:
    return fmt.format(v) if v is not None else "  n/a   "


def _write_csv(path: Path, report) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "rank", "ticker", "sector", "spot",
            "dcf", "relative_preferred", "relative_median",
            "triangle_median", "triangle_floor",
            "mos_vs_dcf", "mos_vs_relative_preferred", "mos_vs_triangle_median",
            "piotroski", "red_flag_count", "roic_latest",
            "errors",
        ])
        for i, c in enumerate(report.candidates, 1):
            w.writerow([
                i, c.ticker, c.sector or "",
                c.spot_price, c.dcf_per_share,
                c.relative_preferred, c.relative_median,
                c.triangle_median, c.triangle_floor,
                c.mos_vs_dcf, c.mos_vs_relative_preferred, c.mos_vs_triangle_median,
                c.piotroski_fscore, c.red_flag_count, c.roic_latest,
                "|".join(c.errors),
            ])


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--top", type=int, default=DEFAULT_TOP_N,
                   help=f"Top N candidates (default {DEFAULT_TOP_N})")
    p.add_argument("--rank", choices=list(RANKING_METHODS), default="triangle_median",
                   help="Ranking method (default triangle_median)")
    p.add_argument("--include-failures", action="store_true",
                   help="Stage A failers'ı da raporla (debug)")
    p.add_argument("--stage-b", action="store_true",
                   help="Stage B composite scoring hesapla")
    p.add_argument("--stage-c", action="store_true",
                   help="Stage C deep anti-trap filter uygula (final ~10-15)")
    p.add_argument("--stage-b-top-n", type=int, default=50,
                   help="Stage C'ye girecek top Stage B ticker sayısı (default 50)")
    p.add_argument("--csv", type=Path, default=None,
                   help="CSV rapor yolu")
    args = p.parse_args()

    conn = connect()
    try:
        # Freshness uyarısı: stale dataset varsa göz önüne çıkar, karar eski veriyle
        # verilmesin
        freshness = get_data_freshness(conn)
        stale = [n for n, f in freshness.items() if f.is_stale]
        if stale:
            log.warning("=" * 50)
            log.warning("UYARI: %d dataset bayat (stale)!", len(stale))
            for n in stale:
                f = freshness[n]
                age = f"{f.age_days:.1f}g" if f.age_days is not None else "never"
                log.warning("  - %s (age=%s, last=%s)", n, age, f.last_status)
            log.warning("Öneri: 'python scripts/run_scheduled.py weekly' veya 'daily'")
            log.warning("=" * 50)

        log.info("Layer 1 pipeline çalışıyor...")
        # Full list for CSV, display kesilecek
        full_report = run_layer1_pipeline(
            conn, top_n=0, ranking_method=args.rank,
            include_failures=args.include_failures,
            include_stage_b=args.stage_b,
            include_stage_c=args.stage_c,
            stage_b_top_n=args.stage_b_top_n,
        )
    finally:
        conn.close()

    # Display için top N sınırla
    report = full_report
    report.candidates = report.candidates[:args.top]

    log.info("=== Layer 1 Pipeline Sonuç ===")
    log.info("  Universe size:    %d", report.universe_size)
    log.info("  Stage A passed:   %d", report.stage_a_passed)
    if full_report.stage_b_scored:
        log.info("  Stage B scored:   %d", full_report.stage_b_scored)
    if full_report.stage_c_passed:
        log.info("  Stage C passed:   %d", full_report.stage_c_passed)
    log.info("  Ranking method:   %s", report.ranking_method)
    log.info("  Candidates shown: %d", len(report.candidates))
    log.info("")

    if not report.candidates:
        log.info("Hic aday yok. (Fundamentals + metrics + Stage A state temiz mi?)")
        return 0

    # Header
    log.info(
        "  %-4s %-7s %-27s %9s %9s %9s %9s %8s %6s %4s",
        "#", "Ticker", "Sector",
        "Spot", "DCF", "Rel(P)", "Tri.med",
        "MoS%", "Pi", "RF",
    )
    log.info("  " + "-" * 110)
    for i, c in enumerate(report.candidates, 1):
        rank_mos = {
            "dcf": c.mos_vs_dcf,
            "relative_preferred": c.mos_vs_relative_preferred,
            "triangle_median": c.mos_vs_triangle_median,
        }[report.ranking_method]
        log.info(
            "  %-4d %-7s %-27s %s %s %s %s %s %s %s",
            i, c.ticker, (c.sector or "")[:27],
            _fmt(c.spot_price), _fmt(c.dcf_per_share),
            _fmt(c.relative_preferred), _fmt(c.triangle_median),
            fmt_pct(rank_mos, width=6, na="  n/a  "),
            f"{c.piotroski_fscore}" if c.piotroski_fscore is not None else " n/a",
            f"{c.red_flag_count}" if c.red_flag_count is not None else "n/a",
        )

    # CSV (tüm candidates, top N sınırlaması display için)
    csv_path = args.csv or (
        DATA_DIR / "reports" /
        f"layer1_pipeline_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}.csv"
    )
    _write_csv(csv_path, full_report)
    log.info("")
    log.info("CSV: %s  (%d total candidates)", csv_path, len(full_report.candidates))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
