"""Data Quality Audit CLI — manuel trigger sonrası completeness + gap raporu.

Kullanım:
    python scripts/data_audit.py                  # özet
    python scripts/data_audit.py --detail TICKER  # tek ticker
    python scripts/data_audit.py --threshold 0.90 # kritik eşik altı

Programatik API için `vi.data_quality.run_audit()` kullan.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))

from vi.data_quality import run_audit
from vi.data_quality.audit import (
    CORE_CONCEPTS, DERIVED_METRICS, TickerAudit, _audit_single,
)
from vi.db import connect


def _print_summary(report) -> None:
    total = report.total_tickers
    print("=" * 72)
    print("DATA QUALITY AUDIT — 503 TICKER")
    print("=" * 72)
    print(f"\nToplam ticker: {total}")
    print("\nDQI dağılımı:")
    buckets = [
        ("≥0.95", report.dqi_ge_95),
        ("0.80-0.95", report.dqi_80_95),
        ("0.50-0.80", report.dqi_50_80),
        ("<0.50", report.dqi_lt_50),
    ]
    for bucket, n in buckets:
        pct = n / total * 100 if total else 0
        bar = "█" * int(pct / 2)
        print(f"  DQI {bucket:<11}: {n:>3d} ({pct:>5.1f}%)  {bar}")

    print("\nReal gap concept leaderboard (resolver genişletilmeli):")
    for concept, n in report.real_gap_counts.most_common(10):
        pct = n / total * 100
        print(f"  {concept:30s}: {n:>3d} ticker ({pct:>5.1f}%)")

    print("\nExpected gap (sektör accounting normali, bug değil):")
    for concept, n in report.expected_gap_counts.most_common(5):
        pct = n / total * 100
        print(f"  {concept:30s}: {n:>3d} ticker ({pct:>5.1f}%)")

    print("\nDerived metrics coverage:")
    for m, n in report.derived_coverage.items():
        pct = n / total * 100
        print(f"  {m:30s}: {n:>3d}/{total} ({pct:>5.1f}%)")

    print(f"\nStage pipeline:")
    print(f"  Stage A evaluated: {report.stage_a_count}/{total} "
          f"({report.stage_a_count/total*100:.1f}%)")
    print(f"  Stage B scored:    {report.stage_b_count}/{total} "
          f"({report.stage_b_count/total*100:.1f}%)")


def _print_low_dqi_tickers(report, threshold: float) -> None:
    flagged = sorted(
        [a for a in report.audits if a.dqi < threshold],
        key=lambda a: a.dqi,
    )
    if not flagged:
        print(f"\n✓ Hiçbir ticker DQI < {threshold} değil — hepsi geçti")
        return
    print(f"\n⚠ DQI < {threshold} ticker'lar ({len(flagged)} adet):")
    print(f"\n{'Ticker':<8}{'Sector':<20}{'DQI':>6}  Real gaps / Stage status")
    print("-" * 85)
    for a in flagged[:30]:
        stage_note = []
        if not a.stage_a_evaluated:
            stage_note.append("no Stage A")
        if not a.beta_available:
            stage_note.append("no beta")
        real_gap_str = ", ".join(sorted(a.real_gaps)[:4])
        if len(a.real_gaps) > 4:
            real_gap_str += f" (+{len(a.real_gaps)-4})"
        notes = "; ".join(stage_note) if stage_note else ""
        gap_display = real_gap_str if real_gap_str else "(only expected gaps)"
        suffix = f" [{notes}]" if notes else ""
        sector_short = (a.sector or "?")[:18]
        print(f"{a.ticker:<8}{sector_short:<20}{a.dqi:>6.2f}  {gap_display}{suffix}")


def _print_detail(conn, ticker: str) -> None:
    a: TickerAudit = _audit_single(conn, ticker.upper())
    print("=" * 72)
    print(f"TICKER DETAIL: {a.ticker}")
    print("=" * 72)
    print(f"  Sector: {a.sector}")
    print(f"  DQI: {a.dqi:.3f}")
    print(f"\n  Fundamentals coverage: {len(a.fundamentals_present)}/{len(CORE_CONCEPTS)}")
    if a.real_gaps:
        print(f"  Real gaps (resolver should extend):")
        for c in sorted(a.real_gaps):
            print(f"    ❌ {c}")
    if a.expected_gaps:
        print(f"  Expected gaps (sector accounting normal):")
        for c in sorted(a.expected_gaps):
            print(f"    ∙  {c}")
    if not a.real_gaps and not a.expected_gaps:
        print(f"    ✓ Tam coverage")

    print(f"\n  Derived metrics: {len(a.derived_present)}/{len(DERIVED_METRICS)}")
    for m in sorted(DERIVED_METRICS):
        mark = "✓" if m in a.derived_present else "❌"
        print(f"    {mark} {m}")

    print(f"\n  Pipeline status:")
    print(f"    Stage A evaluated: {'✓' if a.stage_a_evaluated else '❌'}")
    print(f"    Stage B scored:    {'✓' if a.stage_b_scored else '❌'}")
    print(f"    Beta available:    {'✓' if a.beta_available else '❌'}")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--detail", help="Tek ticker detay raporu")
    p.add_argument("--threshold", type=float, default=0.90,
                   help="Low-DQI flag eşiği (default 0.90)")
    args = p.parse_args()

    conn = connect()
    try:
        if args.detail:
            _print_detail(conn, args.detail)
            return 0
        report = run_audit(conn)
        _print_summary(report)
        _print_low_dqi_tickers(report, args.threshold)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
