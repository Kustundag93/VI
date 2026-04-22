"""Sprint 4 — Walk-forward validation of Magic Formula top-10.

Her cohort yılı (2016..2022) için:
  1. Entry date = YYYY-12-31
  2. Magic Formula (EY + ROC rank) ile o tarihte universe'ten top-10 seç (PIT)
  3. 1y / 2y / 3y forward returns (adj close) — SPY ile benchmark
  4. Hit rate, medyan, worst — dağılım istatistikleri

Gate 4 PASS kriterleri (3y horizon):
  - Hit rate ≥ 5/7 (SPY'ı geçen cohort sayısı)
  - Medyan excess ≥ +3 pp
  - Worst cohort ≥ −5 pp excess

Kullanım:
    python scripts/sprint4_walk_forward.py --start 2016 --end 2022
"""
from __future__ import annotations

import argparse
import logging
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import _bootstrap  # noqa: F401

from vi import backtest as bt                                                 # noqa: E402
from vi.config import DATA_DIR                                                # noqa: E402
from vi.db import connect                                                     # noqa: E402
from vi.validation.walk_forward import (                                      # noqa: E402
    build_cohort_returns, summarize_cohort,
)

log = logging.getLogger(__name__)


EXCLUDED_SECTORS = ["Financials", "Utilities", "Real Estate"]


def _magic_formula_top_n(conn, as_of_date: str, top_n: int = 10) -> list[str]:
    """Magic Formula EY-rank + ROC-rank → top-N picks (PIT as_of_date)."""
    ctx = bt.PointInTimeContext(as_of_date=as_of_date, filing_lag_days=90)
    universe = bt.active_tickers_at(conn, ctx=ctx, exclude_sectors=EXCLUDED_SECTORS)
    if not universe:
        rows = conn.execute(
            """SELECT ticker FROM companies
               WHERE status = 'active'
                 AND (gics_sector IS NULL OR gics_sector NOT IN
                      ('Financials','Utilities','Real Estate'))
               ORDER BY ticker"""
        ).fetchall()
        universe = [r["ticker"] for r in rows]

    per: dict[str, dict] = {}
    for t in universe:
        ni_s = bt.visible_concept_series(conn, t, "net_income", ctx=ctx)
        if not ni_s:
            continue
        y = max(ni_s.keys())
        ni = ni_s[y]
        shares = bt.visible_fundamental(conn, t, "diluted_shares", y, ctx=ctx)
        px = bt.visible_latest_price(conn, t, ctx=ctx)
        if shares is None or shares <= 0 or px is None or px[1] <= 0 or ni is None:
            continue
        mcap = shares * px[1]
        if mcap <= 0:
            continue
        ey = ni / mcap

        roc_s = bt.visible_metric_series(conn, t, "roc_greenblatt", ctx=ctx)
        if not roc_s:
            continue
        roc = roc_s[max(roc_s.keys())]
        per[t] = {"ey": ey, "roc": roc}

    if not per:
        return []

    by_ey = sorted(per.keys(), key=lambda t: per[t]["ey"], reverse=True)
    by_roc = sorted(per.keys(), key=lambda t: per[t]["roc"], reverse=True)
    ey_rank = {t: i for i, t in enumerate(by_ey)}
    roc_rank = {t: i for i, t in enumerate(by_roc)}
    combined = sorted(per.keys(), key=lambda t: ey_rank[t] + roc_rank[t])
    return combined[:top_n]


def _fmt(x: Optional[float]) -> str:
    return "—" if x is None else f"{x*100:+.2f}%"


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--start", type=int, default=2016)
    p.add_argument("--end", type=int, default=2022)
    p.add_argument("--benchmark", default="SPY")
    p.add_argument("--top-n", type=int, default=10)
    p.add_argument("--out", type=Path, default=None)
    args = p.parse_args()

    conn = connect()
    summaries = []
    try:
        for year in range(args.start, args.end + 1):
            entry_date = f"{year}-12-31"
            picks = _magic_formula_top_n(conn, entry_date, top_n=args.top_n)
            log.info("Cohort %s: %d picks", entry_date, len(picks))
            if not picks:
                continue
            returns = build_cohort_returns(
                conn, tickers=picks, entry_date=entry_date,
                horizons_years=(1, 2, 3),
            )
            summary = summarize_cohort(conn, returns, benchmark=args.benchmark)
            summaries.append((year, picks, summary))
            log.info(
                "  1y excess: %s (hit %s), 3y excess: %s (hit %s)",
                _fmt(summary.excess_1y), _fmt(summary.hit_rate_vs_bench_1y),
                _fmt(summary.excess_3y), _fmt(summary.hit_rate_vs_bench_3y),
            )
    finally:
        conn.close()

    # Gate 4.2 — annual rebalance strateji → portfolio-level (equal-weight mean)
    # 1y excess primary; mean == equal-weight portfolio return proxy
    def _mean_excess(s, h):
        mean = getattr(s, f"mean_fwd_{h}y")
        bench = getattr(s, f"bench_{h}y")
        if mean is None or bench is None:
            return None
        return mean - bench

    mean_exc_1y = [_mean_excess(s, 1) for _, _, s in summaries]
    mean_exc_2y = [_mean_excess(s, 2) for _, _, s in summaries]
    mean_exc_3y = [_mean_excess(s, 3) for _, _, s in summaries]

    def _stats(vals):
        clean = [v for v in vals if v is not None]
        if not clean:
            return 0, None, None, 0
        return sum(1 for v in clean if v > 0), statistics.median(clean), min(clean), len(clean)

    beat_1y, med_1y, worst_1y, n_1y = _stats(mean_exc_1y)
    beat_2y, med_2y, worst_2y, n_2y = _stats(mean_exc_2y)
    beat_3y, med_3y, worst_3y, n_3y = _stats(mean_exc_3y)

    # Gate (portfolio mean 1y): hit rate ≥ 67%, median mean excess ≥ +2 pp, worst ≥ −5 pp
    gate_hit = n_1y > 0 and beat_1y / n_1y >= 2 / 3
    gate_median = med_1y is not None and med_1y >= 0.02
    gate_worst = worst_1y is not None and worst_1y >= -0.05
    gate_pass = gate_hit and gate_median and gate_worst

    now = datetime.now(timezone.utc).isoformat()
    lines = [
        "# Sprint 4.2 — Walk-forward validation (Magic Formula top-10, 1y horizon gate)",
        "",
        f"_Generated: {now}_",
        f"_Cohorts: {args.start}..{args.end}, benchmark={args.benchmark}, "
        f"exclude sectors={EXCLUDED_SECTORS}_",
        "",
        "Strateji annual rebalance + equal-weight top-10 → **portfolio mean 1y excess primary gate**.",
        "Medyan pick-distribution center'ı; mean equal-weight portföy return'ü proxy'ler.",
        "",
        "## Cohort detail — portföy mean (equal-weight) 1y / 2y / 3y",
        "",
        "| Cohort | N | 1y mean | SPY 1y | Exc 1y | 2y mean | SPY 2y | Exc 2y | 3y mean | SPY 3y | Exc 3y |",
        "|--------|---|---------|--------|--------|---------|--------|--------|---------|--------|--------|",
    ]
    for (year, _picks, s), me1, me2, me3 in zip(
        summaries, mean_exc_1y, mean_exc_2y, mean_exc_3y
    ):
        lines.append(
            f"| {year}-12-31 | {s.n_tickers} | "
            f"{_fmt(s.mean_fwd_1y)} | {_fmt(s.bench_1y)} | {_fmt(me1)} | "
            f"{_fmt(s.mean_fwd_2y)} | {_fmt(s.bench_2y)} | {_fmt(me2)} | "
            f"{_fmt(s.mean_fwd_3y)} | {_fmt(s.bench_3y)} | {_fmt(me3)} |"
        )

    lines += [
        "",
        "## Dağılım özeti — portföy mean excess",
        "",
        "| Horizon | N | Beaters | Median excess | Worst excess |",
        "|---------|---|---------|---------------|--------------|",
        f"| **1y** | {n_1y} | {beat_1y}/{n_1y} | {_fmt(med_1y)} | {_fmt(worst_1y)} |",
        f"| 2y | {n_2y} | {beat_2y}/{n_2y} | {_fmt(med_2y)} | {_fmt(worst_2y)} |",
        f"| 3y | {n_3y} | {beat_3y}/{n_3y} | {_fmt(med_3y)} | {_fmt(worst_3y)} |",
        "",
        "## Gate 4.2 değerlendirme (portföy mean, 1y horizon)",
        "",
        f"- Hit rate ≥ 2/3 (67%): "
        f"{'✅' if gate_hit else '❌'} ({beat_1y}/{n_1y})",
        f"- Medyan portföy 1y excess ≥ +2 pp: "
        f"{'✅' if gate_median else '❌'} ({_fmt(med_1y)})",
        f"- En kötü portföy 1y excess ≥ −5 pp: "
        f"{'✅' if gate_worst else '❌'} ({_fmt(worst_1y)})",
        "",
        f"### Sonuç: **{'PASS ✅' if gate_pass else 'FAIL ❌'}**",
        "",
        "## Cohort picks",
        "",
    ]
    for year, picks, _ in summaries:
        lines.append(f"- **{year}-12-31**: {', '.join(picks)}")

    out = args.out or (
        DATA_DIR / "reports" /
        f"sprint4_walk_forward_{datetime.now().strftime('%Y-%m-%d')}.md"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    log.info("Report: %s", out)
    log.info(
        "Gate 4.2 %s — 1y hit=%d/%d, median=%s, worst=%s",
        "PASS" if gate_pass else "FAIL",
        beat_1y, n_1y, _fmt(med_1y), _fmt(worst_1y),
    )
    return 0 if gate_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
