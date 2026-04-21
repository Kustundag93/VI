"""S&P 500 SEC event base rate çalışması — threshold kalibrasyonu için.

Bu script `vi.stats.base_rates`'i kullanarak ampirik dağılım raporları üretir.
Çıktı: konsol + `data/reports/base_rates_<date>.md` markdown.

Kullanım:
    python scripts/base_rate_study.py                   # 5.02 overall + sektör + size
    python scripts/base_rate_study.py --event 4.02       # sadece restatement
    python scripts/base_rate_study.py --window 3         # 3 yıl pencere
    python scripts/base_rate_study.py --no-sector --no-size
    python scripts/base_rate_study.py --out custom.md

Rapor her event için:
  - Dağılım histogramı (count: şirket sayısı)
  - Percentile özet (p25, p50, p75, p90, p95, p99)
  - Threshold önerisi: round(p90) / round(p95)
"""
from __future__ import annotations

import argparse
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import _bootstrap  # noqa: F401

from vi.config import DATA_DIR                                              # noqa: E402
from vi.db import connect                                        # noqa: E402
from vi.stats.base_rates import (                                           # noqa: E402
    EventBaseRate, compute_5_02_base_rate, compute_5_02_base_rate_by_sector,
    compute_5_02_base_rate_by_size, compute_auditor_change_base_rate,
    compute_restatement_base_rate,
)

log = logging.getLogger(__name__)


_EVENT_LABELS = {
    "5.02": "Officer/Director Change (8-K Item 5.02)",
    "4.02": "Accounting Restatement (8-K Item 4.02)",
    "4.01": "Auditor Change (8-K Item 4.01)",
}


def _format_histogram(dist: dict[int, int], *, bar_width: int = 40) -> str:
    """ASCII histogram — count → N companies."""
    if not dist:
        return "  (empty)\n"
    max_count = max(dist.keys())
    max_n = max(dist.values())
    lines = []
    for c in range(max_count + 1):
        n = dist.get(c, 0)
        bar = "█" * int(bar_width * n / max_n) if max_n else ""
        lines.append(f"  {c:>3}: {n:>4} {bar}")
    return "\n".join(lines) + "\n"


def _format_rate_block(r: EventBaseRate, *, title: str) -> str:
    """Tek bir EventBaseRate → markdown section."""
    lines = [f"### {title}\n"]
    if r.n_companies == 0:
        lines.append("_No companies in this bucket._\n")
        return "\n".join(lines)

    lines.append(f"- **N companies:** {r.n_companies}")
    lines.append(f"- **Total events:** {r.total_events}")
    lines.append(f"- **Max count (single company):** {r.max_count}")
    lines.append(f"- **Mean ± std:** {r.mean:.2f} ± {r.std:.2f}")
    lines.append("")
    lines.append("**Percentiles:**")
    lines.append("")
    lines.append("| p25 | p50 (median) | p75 | p90 | p95 | p99 |")
    lines.append("|-----|--------------|-----|-----|-----|-----|")
    pcts = r.percentiles
    lines.append(
        f"| {pcts.get(0.25, 0):.1f} | {r.median:.1f} | "
        f"{pcts.get(0.75, 0):.1f} | {r.p90:.1f} | {r.p95:.1f} | {r.p99:.1f} |"
    )
    lines.append("")
    lines.append("**Distribution (count → N companies):**")
    lines.append("")
    lines.append("```")
    lines.append(_format_histogram(r.distribution).rstrip())
    lines.append("```")
    lines.append("")
    # Threshold önerisi
    if r.event_type == "5.02":
        lines.append("**Threshold suggestions (for freq-based red flag):**")
        lines.append(f"- Round(p90) = **{round(r.p90)}** (flags ~top 10%)")
        lines.append(f"- Round(p95) = **{round(r.p95)}** (flags ~top 5%)")
        lines.append(f"- Round(p99) = **{round(r.p99)}** (flags ~top 1%)")
        lines.append("")
    return "\n".join(lines)


def _build_report(
    conn,
    *,
    event: str,
    window_years: int,
    include_sector: bool,
    include_size: bool,
    now: datetime,
    min_sector_size: int,
) -> str:
    """Full markdown report for a given event type."""
    title = _EVENT_LABELS.get(event, f"Event {event}")
    lines = [
        f"# Base Rate Study — {title}",
        "",
        f"_Generated: {now.isoformat()}_",
        f"_Window: last **{window_years} years**_",
        f"_Universe: active S&P 500 (status='active')_",
        "",
        "---",
        "",
    ]

    # Overall
    if event == "5.02":
        overall = compute_5_02_base_rate(conn, window_years=window_years, now=now)
    elif event == "4.02":
        overall = compute_restatement_base_rate(conn, window_years=window_years, now=now)
    elif event == "4.01":
        overall = compute_auditor_change_base_rate(conn, window_years=window_years, now=now)
    else:
        raise ValueError(f"Unknown event: {event}")

    lines.append(_format_rate_block(overall, title="Overall (all sectors)"))
    lines.append("---\n")

    # Sector breakdown (5.02 only)
    if include_sector and event == "5.02":
        lines.append("## By GICS Sector\n")
        by_sec = compute_5_02_base_rate_by_sector(
            conn, window_years=window_years, now=now,
            min_sector_size=min_sector_size,
        )
        if not by_sec:
            lines.append(f"_No sector has N >= {min_sector_size}._\n")
        else:
            # Tablo ile özet
            lines.append("| Sector | N | Median | p90 | p95 | p99 | Max |")
            lines.append("|--------|---|--------|-----|-----|-----|-----|")
            for sec_name, r in sorted(by_sec.items()):
                lines.append(
                    f"| {sec_name} | {r.n_companies} | {r.median:.1f} | "
                    f"{r.p90:.1f} | {r.p95:.1f} | {r.p99:.1f} | {r.max_count} |"
                )
            lines.append("")
            # Her sektör için detay
            for sec_name, r in sorted(by_sec.items()):
                lines.append(_format_rate_block(r, title=sec_name))
        lines.append("---\n")

    # Size breakdown (5.02 only)
    if include_size and event == "5.02":
        lines.append("## By Market Cap Quartile\n")
        lines.append(
            "_Q1=small ... Q4=mega; Q0=unknown (no price/shares data)._\n"
        )
        by_sz = compute_5_02_base_rate_by_size(
            conn, window_years=window_years, now=now,
        )
        if not by_sz:
            lines.append("_No data._\n")
        else:
            lines.append("| Bucket | N | Median | p90 | p95 | p99 | Max |")
            lines.append("|--------|---|--------|-----|-----|-----|-----|")
            order = ["Q1_small", "Q2_mid", "Q3_large", "Q4_mega", "Q0_unknown"]
            for key in order:
                if key not in by_sz:
                    continue
                r = by_sz[key]
                lines.append(
                    f"| {key} | {r.n_companies} | {r.median:.1f} | "
                    f"{r.p90:.1f} | {r.p95:.1f} | {r.p99:.1f} | {r.max_count} |"
                )
            lines.append("")
        lines.append("---\n")

    lines.append("")
    lines.append("_Source: `vi.stats.base_rates` — computed from `sec_events` "
                 "table (form='8-K'). Read-only analysis._\n")
    return "\n".join(lines)


def _print_console_summary(r: EventBaseRate, *, event: str) -> None:
    log.info("=== %s — Overall ===", event)
    log.info("  N companies:      %d", r.n_companies)
    log.info("  Total events:     %d", r.total_events)
    log.info("  Max (single co):  %d", r.max_count)
    log.info("  Mean ± std:       %.2f ± %.2f", r.mean, r.std)
    log.info("  p25 / p50 / p75:  %.1f / %.1f / %.1f",
             r.percentiles.get(0.25, 0), r.median, r.percentiles.get(0.75, 0))
    log.info("  p90 / p95 / p99:  %.1f / %.1f / %.1f", r.p90, r.p95, r.p99)
    if event == "5.02":
        log.info("  → round(p90) = %d (threshold suggestion)", round(r.p90))
        log.info("  → round(p95) = %d (threshold suggestion)", round(r.p95))


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--event", choices=["5.02", "4.02", "4.01", "all"],
                   default="5.02", help="SEC item kodu (default 5.02)")
    p.add_argument("--window", type=int, default=2,
                   help="Lookback pencere yılı (default 2)")
    p.add_argument("--no-sector", action="store_true",
                   help="Sektör breakdown'ı atla")
    p.add_argument("--no-size", action="store_true",
                   help="Mcap quartile breakdown'ı atla")
    p.add_argument("--min-sector-size", type=int, default=5,
                   help="Sektör için min N (default 5)")
    p.add_argument("--out", type=Path, default=None,
                   help="Markdown çıktı yolu (default data/reports/base_rates_<date>.md)")
    args = p.parse_args()

    now = datetime.now(timezone.utc)
    events = ["5.02", "4.02", "4.01"] if args.event == "all" else [args.event]

    conn = connect()
    try:
        all_markdown = []
        for event in events:
            log.info("Computing base rate for %s (window=%dy)...",
                     event, args.window)
            md = _build_report(
                conn,
                event=event,
                window_years=args.window,
                include_sector=not args.no_sector,
                include_size=not args.no_size,
                now=now,
                min_sector_size=args.min_sector_size,
            )
            all_markdown.append(md)

            # Console özet
            if event == "5.02":
                overall = compute_5_02_base_rate(conn, window_years=args.window, now=now)
            elif event == "4.02":
                overall = compute_restatement_base_rate(conn, window_years=args.window, now=now)
            else:
                overall = compute_auditor_change_base_rate(conn, window_years=args.window, now=now)
            _print_console_summary(overall, event=event)
    finally:
        conn.close()

    # Markdown yaz
    out_path = args.out or (
        DATA_DIR / "reports" /
        f"base_rates_{now.strftime('%Y-%m-%d')}.md"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n\n".join(all_markdown), encoding="utf-8")
    log.info("Report written: %s", out_path)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
