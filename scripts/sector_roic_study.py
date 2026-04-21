"""Sektör ROIC-WACC spread çalışması — sector_roic_spread kalibrasyonu için.

S&P 500 aktif universe üzerinde her GICS sektör için (ROIC - WACC) spread
dağılımını hesaplar. Markdown rapor + threshold önerisi üretir.

Kullanım:
    python scripts/sector_roic_study.py                  # tam rapor
    python scripts/sector_roic_study.py --percentile 0.10
    python scripts/sector_roic_study.py --min-size 10
    python scripts/sector_roic_study.py --out my.md

Mevcut threshold'larla karşılaştırma tablosu çıktının sonunda.
"""
from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import _bootstrap  # noqa: F401

from vi.config import DATA_DIR                                            # noqa: E402
from vi.config.thresholds import DEFAULT_STAGE_A                          # noqa: E402
from vi.db import connect                                      # noqa: E402
from vi.stats.sector_roic import (                                        # noqa: E402
    SectorRoicDistribution, compute_all_sector_roic_distributions,
    suggest_spread_thresholds,
)

log = logging.getLogger(__name__)


def _format_dist_block(d: SectorRoicDistribution) -> str:
    lines = [f"### {d.sector}\n"]
    if d.n_companies == 0:
        lines.append("_No data._\n")
        return "\n".join(lines)

    lines.append(f"- **N companies:** {d.n_companies}")
    lines.append(f"- **ROIC > WACC:** {d.n_positive} ({d.pct_positive:.1%})")
    lines.append(f"- **Mean ± std:** {d.mean_spread:.2%} ± {d.std_spread:.2%}")
    lines.append("")
    lines.append("**Spread (ROIC - WACC) percentiles:**")
    lines.append("")
    lines.append("| p10 | p25 | p50 (median) | p75 | p90 |")
    lines.append("|-----|-----|--------------|-----|-----|")
    lines.append(
        f"| {d.p10:.2%} | {d.p25:.2%} | {d.p50:.2%} | {d.p75:.2%} | {d.p90:.2%} |"
    )
    lines.append("")
    # Top 5 + bottom 5 spread
    sorted_pairs = sorted(d.raw_spreads, key=lambda x: x[1])
    lines.append("**Bottom 5 (worst spread):**")
    for t, s in sorted_pairs[:5]:
        lines.append(f"- {t}: {s:+.2%}")
    lines.append("")
    lines.append("**Top 5 (best spread):**")
    for t, s in sorted_pairs[-5:][::-1]:
        lines.append(f"- {t}: {s:+.2%}")
    lines.append("")
    return "\n".join(lines)


def _comparison_table(
    distributions: dict[str, SectorRoicDistribution],
    suggestions: dict[str, float],
) -> str:
    """Mevcut vs önerilen threshold tablosu."""
    lines = [
        "## Mevcut vs Önerilen Threshold (Kalibrasyon Tablosu)\n",
        "| Sector | N | Median spread | Current threshold | Suggested (p25) | Δ (bps) |",
        "|--------|---|---------------|-------------------|-----------------|---------|",
    ]
    current = DEFAULT_STAGE_A.sector_roic_spread
    for sec in sorted(distributions.keys()):
        d = distributions[sec]
        cur = current.get(sec)
        sug = suggestions.get(sec)
        cur_str = f"{cur:.2%}" if cur is not None else "—"
        sug_str = f"{sug:.2%}" if sug is not None else "—"
        if cur is not None and sug is not None:
            delta_bps = (sug - cur) * 10000
            delta_str = f"{delta_bps:+.0f}"
        else:
            delta_str = "—"
        lines.append(
            f"| {sec} | {d.n_companies} | {d.median_spread:.2%} | "
            f"{cur_str} | {sug_str} | {delta_str} |"
        )
    lines.append("")
    return "\n".join(lines)


def _build_report(
    distributions: dict[str, SectorRoicDistribution],
    suggestions: dict[str, float],
    *,
    now: datetime,
    percentile: float,
    min_size: int,
) -> str:
    lines = [
        "# Sector ROIC Spread Study",
        "",
        f"_Generated: {now.isoformat()}_",
        f"_Percentile for threshold suggestion: **p{int(percentile * 100)}**_",
        f"_Min sector size: {min_size}_",
        f"_Spread = latest ROIC (classical) - Damodaran sector WACC_",
        "",
        "---",
        "",
    ]

    lines.append(_comparison_table(distributions, suggestions))
    lines.append("---\n")
    lines.append("## Per-Sector Distributions\n")
    for sec in sorted(distributions.keys()):
        lines.append(_format_dist_block(distributions[sec]))
    lines.append("---\n")
    lines.append(
        "_Source: `vi.stats.sector_roic`. Suggested thresholds "
        "use `max(0, p_n)` — negatif spread'ler 0'a yuvarlanır._\n"
    )
    return "\n".join(lines)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--percentile", type=float, default=0.25,
                   help="Threshold önerisi için percentile (default 0.25)")
    p.add_argument("--min-size", type=int, default=5,
                   help="Sektör için min N (default 5)")
    p.add_argument("--out", type=Path, default=None,
                   help="Markdown çıktı yolu (default data/reports/sector_roic_<date>.md)")
    p.add_argument("--export-suggested-json", action="store_true",
                   help="Önerilen threshold'ları data/calibration/thresholds_suggested.json'a yaz. "
                   "Aktivasyon için elle `thresholds.json`'a rename edilmeli.")
    args = p.parse_args()

    now = datetime.now(timezone.utc)
    conn = connect()
    try:
        log.info("Computing sector ROIC-WACC distributions...")
        dists = compute_all_sector_roic_distributions(
            conn, min_sector_size=args.min_size,
        )
        log.info("  Sectors with N >= %d: %d", args.min_size, len(dists))
        suggestions = suggest_spread_thresholds(dists, percentile=args.percentile)
    finally:
        conn.close()

    # Console özet
    current = DEFAULT_STAGE_A.sector_roic_spread
    log.info("=== Sector ROIC Spread Summary ===")
    log.info("  %-30s %5s  %10s  %10s  %10s  %8s",
             "Sector", "N", "Median", "Current", "p25", "delta_bps")
    for sec in sorted(dists.keys()):
        d = dists[sec]
        cur = current.get(sec)
        sug = suggestions.get(sec)
        median_s = f"{d.median_spread:.2%}"
        cur_s = f"{cur:.2%}" if cur is not None else "-"
        sug_s = f"{sug:.2%}" if sug is not None else "-"
        delta = f"{(sug - cur) * 10000:+.0f}" if (cur is not None and sug is not None) else "-"
        log.info("  %-30s %5d  %10s  %10s  %10s  %8s",
                 sec, d.n_companies, median_s, cur_s, sug_s, delta)

    md = _build_report(
        dists, suggestions, now=now,
        percentile=args.percentile, min_size=args.min_size,
    )
    out_path = args.out or (
        DATA_DIR / "reports" /
        f"sector_roic_{now.strftime('%Y-%m-%d')}.md"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8")
    log.info("Report written: %s", out_path)

    if args.export_suggested_json:
        # Universe dışı sektörleri atla (Financials/Utilities/Real Estate)
        excluded = set(DEFAULT_STAGE_A.excluded_sectors)
        payload = {
            "stage_a": {
                "sector_roic_spread": {
                    k: round(v, 4) for k, v in suggestions.items()
                    if k not in excluded
                }
            }
        }
        calib_dir = DATA_DIR / "calibration"
        calib_dir.mkdir(parents=True, exist_ok=True)
        suggested_path = calib_dir / "thresholds_suggested.json"
        suggested_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        log.info("Suggested thresholds: %s", suggested_path)
        log.info("  Aktivasyon: bu dosyayı 'thresholds.json' olarak rename et")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
