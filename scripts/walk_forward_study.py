"""Walk-forward cohort validation — "filter'ımız historik olarak doğru picking yapıyor mu?"

Her yıl Y için:
  1. PIT-aware sadeleştirilmiş Stage A'dan geçen ticker'ları çıkar (as-of Y-12-31)
  2. Y+1 başlangıcından itibaren 1/2/3 yıl forward returns hesapla
  3. SPY benchmark ile karşılaştır: median return, hit rate, excess

Kullanım:
    python scripts/walk_forward_study.py                         # 2018-2022 cohortları
    python scripts/walk_forward_study.py --start 2019 --end 2021
    python scripts/walk_forward_study.py --benchmark QQQ
    python scripts/walk_forward_study.py --out my_report.md
"""
from __future__ import annotations

import argparse
import logging
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.config import DATA_DIR                                              # noqa: E402
from vi.db.connection import connect                                        # noqa: E402
from vi.validation.pit_filter import pit_stage_a_passers                    # noqa: E402
from vi.validation.walk_forward import (                                    # noqa: E402
    CohortSummary, build_cohort_returns, summarize_cohort,
)

log = logging.getLogger(__name__)


def _compute_cohort_worker(
    year: int, benchmark: str, horizons: tuple[int, ...], filing_lag: int,
) -> Optional[tuple[int, int, CohortSummary]]:
    """Process pool için picklable worker — kendi DB conn'unu açar/kapatır.

    Her process kendi SQLite bağlantısını açmak zorunda (connection picklable değil).
    """
    conn = connect()
    try:
        as_of = f"{year}-12-31"
        entry_date = f"{year}-12-31"
        passers = pit_stage_a_passers(conn, as_of_date=as_of, filing_lag_days=filing_lag)
        if not passers:
            return None

        cohort_returns = build_cohort_returns(
            conn, tickers=passers, entry_date=entry_date, horizons_years=horizons,
        )
        summary = summarize_cohort(conn, cohort_returns, benchmark=benchmark)
        return (year, len(passers), summary)
    finally:
        conn.close()


def _pct(x):
    if x is None:
        return "—"
    return f"{x:+.1%}"


def _n(x):
    return str(x) if x is not None else "—"


def _format_summary_row(year: int, n_passers: int, s: CohortSummary) -> str:
    return (
        f"| {year} | {n_passers} | {_pct(s.median_fwd_1y)} | {_pct(s.bench_1y)} | "
        f"{_pct(s.excess_1y)} | {_pct(s.hit_rate_vs_bench_1y)} | "
        f"{_pct(s.median_fwd_3y)} | {_pct(s.bench_3y)} | "
        f"{_pct(s.excess_3y)} | {_pct(s.hit_rate_vs_bench_3y)} |"
    )


def _build_report(
    cohorts: list[tuple[int, int, CohortSummary]],
    *,
    benchmark: str,
    now: datetime,
) -> str:
    lines = [
        "# Walk-Forward Cohort Study",
        "",
        f"_Generated: {now.isoformat()}_",
        f"_Benchmark: **{benchmark}**_",
        "",
        "Her yıl sonunda (Y-12-31) sadeleştirilmiş PIT Stage A'dan geçen "
        "ticker'ların 1y / 3y forward returns'ü benchmark ile karşılaştırılır.",
        "",
        "- **hit** = o ufukta benchmark'ı yenen cohort üye yüzdesi",
        "- **excess** = cohort median return - benchmark return",
        "- **N** = o yılki cohort büyüklüğü (PIT filter'dan geçen)",
        "",
        "---",
        "",
        "## Özet Tablosu",
        "",
        "| Year | N | 1y median | 1y bench | 1y excess | 1y hit |"
        " 3y median | 3y bench | 3y excess | 3y hit |",
        "|------|---|-----------|----------|-----------|--------|"
        "-----------|----------|-----------|--------|",
    ]
    for year, n_passers, summary in cohorts:
        lines.append(_format_summary_row(year, n_passers, summary))
    lines.append("")

    # Aggregate across cohorts
    all_1y_medians = [s.median_fwd_1y for _, _, s in cohorts if s.median_fwd_1y is not None]
    all_3y_medians = [s.median_fwd_3y for _, _, s in cohorts if s.median_fwd_3y is not None]
    all_1y_hits = [s.hit_rate_vs_bench_1y for _, _, s in cohorts if s.hit_rate_vs_bench_1y is not None]
    all_3y_hits = [s.hit_rate_vs_bench_3y for _, _, s in cohorts if s.hit_rate_vs_bench_3y is not None]

    if all_1y_medians:
        lines.append("---\n")
        lines.append("## Aggregate (cohort-level)\n")
        lines.append(f"- **Avg 1y cohort median:** {sum(all_1y_medians)/len(all_1y_medians):+.1%}")
        if all_3y_medians:
            lines.append(
                f"- **Avg 3y cohort median:** {sum(all_3y_medians)/len(all_3y_medians):+.1%}"
            )
        if all_1y_hits:
            lines.append(
                f"- **Avg 1y hit rate:** {sum(all_1y_hits)/len(all_1y_hits):.1%}"
            )
        if all_3y_hits:
            lines.append(
                f"- **Avg 3y hit rate:** {sum(all_3y_hits)/len(all_3y_hits):.1%}"
            )
        lines.append("")

    lines.append("---\n")
    lines.append(
        "_Filter: `vi.validation.pit_filter.pit_stage_a_passers` — "
        "sadeleştirilmiş (Piotroski >=5, CFO/NI >= 0.85, sektör exclusion). "
        "Tam Stage A değil; direction/trend testi için kullanılır._\n"
    )
    return "\n".join(lines)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--start", type=int, default=2018, help="İlk cohort yılı (default 2018)")
    p.add_argument("--end", type=int, default=2022,
                   help="Son cohort yılı (default 2022 — 3y horizon için 2025 lazım)")
    p.add_argument("--benchmark", default="SPY", help="Benchmark ticker (default SPY)")
    p.add_argument("--horizons", type=int, nargs="+", default=[1, 2, 3],
                   help="Forward ufku yılları (default 1 2 3)")
    p.add_argument("--filing-lag", type=int, default=90,
                   help="Fundamental filing lag days (default 90)")
    p.add_argument("--out", type=Path, default=None,
                   help="Markdown çıktı yolu (default data/reports/walk_forward_<date>.md)")
    p.add_argument("--workers", type=int, default=4,
                   help="Parallel cohort worker sayısı (default 4; 1=sequential)")
    args = p.parse_args()

    now = datetime.now(timezone.utc)
    cohorts: list[tuple[int, int, CohortSummary]] = []
    horizons_t = tuple(args.horizons)

    years = list(range(args.start, args.end + 1))

    if args.workers > 1 and len(years) > 1:
        log.info("Parallel mode: %d worker, %d cohort", args.workers, len(years))
        with ProcessPoolExecutor(max_workers=args.workers) as executor:
            futures = {
                executor.submit(
                    _compute_cohort_worker, year, args.benchmark, horizons_t, args.filing_lag,
                ): year
                for year in years
            }
            for future in as_completed(futures):
                year = futures[future]
                result = future.result()
                if result is None:
                    log.info("Cohort %d: passers yok, atlandı", year)
                    continue
                _, n_passers, summary = result
                log.info(
                    "Cohort %d OK (N=%d): 1y=%s excess=%s hit=%s",
                    year, n_passers, _pct(summary.median_fwd_1y),
                    _pct(summary.excess_1y), _pct(summary.hit_rate_vs_bench_1y),
                )
                cohorts.append(result)
        cohorts.sort(key=lambda x: x[0])
    else:
        log.info("Sequential mode: %d cohort", len(years))
        for year in years:
            log.info("Cohort %d: PIT filter as-of %s-12-31...", year, year)
            result = _compute_cohort_worker(
                year, args.benchmark, horizons_t, args.filing_lag,
            )
            if result is None:
                continue
            _, n_passers, summary = result
            cohorts.append(result)
            log.info(
                "  1y: median=%s, bench=%s, excess=%s, hit=%s",
                _pct(summary.median_fwd_1y), _pct(summary.bench_1y),
                _pct(summary.excess_1y), _pct(summary.hit_rate_vs_bench_1y),
            )
            log.info(
                "  3y: median=%s, bench=%s, excess=%s, hit=%s",
                _pct(summary.median_fwd_3y), _pct(summary.bench_3y),
                _pct(summary.excess_3y), _pct(summary.hit_rate_vs_bench_3y),
            )

    if not cohorts:
        log.warning("Hiçbir cohort üretilemedi — universe_changes/prices eksik olabilir")
        return 1

    md = _build_report(cohorts, benchmark=args.benchmark, now=now)
    out_path = args.out or (
        DATA_DIR / "reports" /
        f"walk_forward_{now.strftime('%Y-%m-%d')}.md"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8")
    log.info("Report written: %s", out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
