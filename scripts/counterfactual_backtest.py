"""Counterfactual baselines — Faz 0.3.

Mevcut Stage A funnel'ını (Piotroski >= 5 + ROIC bonus scorer) aşağıdaki
basit alternatiflere karşı test eder:

  1. random_10            — her rebalance'ta universe'ten rastgele 10
  2. piotroski_only       — sadece Piotroski >= 5 filter + skor dışı random tiebreak
  3. equal_weight_all     — Piotroski >= 5 geçenlerin TÜMÜ (top-N yok)
  4. high_roic_only       — Piotroski filter yok, sadece en yüksek ROIC top-10

`vi.backtest._score_ticker` monkey-patch edilerek aynı PIT runner kullanılır.

Kullanım:
    python scripts/counterfactual_backtest.py --start 2016-04-18 --end 2026-04-15

Çıktı: data/reports/counterfactual_baselines_<date>.md
"""
from __future__ import annotations

import argparse
import logging
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

import _bootstrap  # noqa: F401

from vi import backtest as bt                                # noqa: E402
from vi.config import DATA_DIR                               # noqa: E402
from vi.db import connect                                    # noqa: E402

log = logging.getLogger(__name__)


# ─────────────────────────── counterfactual scorers ────────────────────────────
# signature: (conn, ticker, *, ctx, min_piotroski) -> Optional[float]
# None = exclude. Yüksek skor = öncelik.


def score_random(conn, ticker, *, ctx, min_piotroski):
    px = bt.visible_latest_price(conn, ticker, ctx=ctx)
    if px is None:
        return None
    return random.random()


def score_piotroski_only(conn, ticker, *, ctx, min_piotroski):
    s = bt.visible_metric_series(conn, ticker, "piotroski_fscore", ctx=ctx)
    if not s:
        return None
    v = s[max(s.keys())]
    if v < min_piotroski:
        return None
    px = bt.visible_latest_price(conn, ticker, ctx=ctx)
    if px is None:
        return None
    # Tiebreaker random — Piotroski'nin kendi başına ayırt edici gücü zayıf
    return v * 10 + random.random()


def score_equal_weight_passers(conn, ticker, *, ctx, min_piotroski):
    """Piotroski >= 5 geçen HERKES aynı skor (top_n'i universe kadar açarız)."""
    s = bt.visible_metric_series(conn, ticker, "piotroski_fscore", ctx=ctx)
    if not s:
        return None
    v = s[max(s.keys())]
    if v < min_piotroski:
        return None
    px = bt.visible_latest_price(conn, ticker, ctx=ctx)
    if px is None:
        return None
    return 1.0


def score_high_roic_only(conn, ticker, *, ctx, min_piotroski):
    """Piotroski filter yok; sadece en yüksek latest ROIC."""
    s = bt.visible_metric_series(conn, ticker, "roic_classical", ctx=ctx)
    if not s:
        return None
    px = bt.visible_latest_price(conn, ticker, ctx=ctx)
    if px is None:
        return None
    return s[max(s.keys())]


# ─────────────────────── Sprint 2: Greenblatt Magic Formula variants ───────────
# EY rank + ROC rank + (opsiyonel) moat multiplier + compounder bonus.
# Universe rank'ı pre-compute cache'lenir (her rebalance as_of_date için bir kez).

_mf_cache: dict[str, dict[str, dict]] = {}


def _build_mf_universe(conn, ctx) -> dict[str, dict]:
    """Ticker → {ey, roc, moat, ey_rank, roc_rank, combined_rank}."""
    key = ctx.as_of_date
    if key in _mf_cache:
        return _mf_cache[key]

    universe = bt.active_tickers_at(
        conn, ctx=ctx,
        exclude_sectors=["Financials", "Utilities", "Real Estate"],
    )
    if not universe:
        # universe_changes sadece 2026 seed'i içeriyor → companies tablosundan
        # fallback (bt.run_backtest ile aynı davranış).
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
        latest_y = max(ni_s.keys())
        ni = ni_s[latest_y]
        shares = bt.visible_fundamental(conn, t, "diluted_shares", latest_y, ctx=ctx)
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

        moat_s = bt.visible_metric_series(conn, t, "auto_moat_tier_score", ctx=ctx)
        moat = moat_s[max(moat_s.keys())] if moat_s else None

        comp_s = bt.visible_metric_series(conn, t, "incremental_roic_signal", ctx=ctx)
        comp = comp_s[max(comp_s.keys())] if comp_s else None

        per[t] = {"ey": ey, "roc": roc, "moat": moat, "comp": comp}

    by_ey = sorted(per.keys(), key=lambda t: per[t]["ey"], reverse=True)
    by_roc = sorted(per.keys(), key=lambda t: per[t]["roc"], reverse=True)
    for i, t in enumerate(by_ey, 1):
        per[t]["ey_rank"] = i
    for i, t in enumerate(by_roc, 1):
        per[t]["roc_rank"] = i
    for t in per:
        per[t]["combined_rank"] = per[t]["ey_rank"] + per[t]["roc_rank"]

    _mf_cache[key] = per
    return per


def score_magic_formula(conn, ticker, *, ctx, min_piotroski):
    """Greenblatt Magic Formula: düşük combined_rank = iyi, yüksek scorer = iyi."""
    u = _build_mf_universe(conn, ctx)
    d = u.get(ticker)
    if d is None:
        return None
    return -d["combined_rank"]


def score_magic_moat(conn, ticker, *, ctx, min_piotroski):
    """Magic Formula + auto moat tier bonus.

    auto_moat_tier_score 0-7 aralığında. Nötr=3 civarı. (score-3)*10 =
    -30 (none) .. +40 (wide) rank bonus.
    """
    u = _build_mf_universe(conn, ctx)
    d = u.get(ticker)
    if d is None:
        return None
    rank = d["combined_rank"]
    moat = d.get("moat")
    moat_bonus = (moat - 3.0) * 10.0 if moat is not None else 0.0
    return -rank + moat_bonus


def score_magic_moat_compounder(conn, ticker, *, ctx, min_piotroski):
    """Magic Formula + moat bonus + compounder signal bonus.

    Compounder: 2.0 capital-returning = +20, 1.5 reinvestment = +15,
    1.0 capital-light = +10, 0 normal = 0, -1 shrinking = -10.
    """
    u = _build_mf_universe(conn, ctx)
    d = u.get(ticker)
    if d is None:
        return None
    rank = d["combined_rank"]
    moat = d.get("moat")
    comp = d.get("comp")
    moat_bonus = (moat - 3.0) * 10.0 if moat is not None else 0.0
    comp_bonus = comp * 10.0 if comp is not None else 0.0
    return -rank + moat_bonus + comp_bonus


# ─────────────────────── Sprint 3: 200DMA entry filter + cyclical trap ──────────
# Value trap koruması — düşen bıçağı yakalama. Fiyat 200D MA üstündeyse geç,
# altındaysa (negatif momentum) skip. Ayrıca cyclical peak earnings flag'i.

_ma_cache: dict[tuple[str, str], Optional[float]] = {}


def _price_200dma(conn, ticker, *, ctx) -> Optional[float]:
    """ctx.as_of_date ve öncesindeki son 200 trading günü MA (adj_close)."""
    key = (ticker.upper(), ctx.as_of_date)
    if key in _ma_cache:
        return _ma_cache[key]
    rows = conn.execute(
        """SELECT adj_close FROM prices
           WHERE ticker = ? AND adj_close IS NOT NULL AND trade_date <= ?
           ORDER BY trade_date DESC LIMIT 200""",
        (ticker.upper(), ctx.as_of_date),
    ).fetchall()
    if len(rows) < 200:
        _ma_cache[key] = None
        return None
    ma = sum(float(r["adj_close"]) for r in rows) / len(rows)
    _ma_cache[key] = ma
    return ma


def _passes_200dma(conn, ticker, *, ctx) -> bool:
    """Fiyat >= 200D MA mı? Yeterli tarih yoksa konservatif olarak True döndür
    (MA'yı hesaplayamadığımız için filtreyi uygulamayalım — IPO'lar vb.)."""
    px = bt.visible_latest_price(conn, ticker, ctx=ctx)
    if px is None:
        return False
    ma = _price_200dma(conn, ticker, ctx=ctx)
    if ma is None:
        return True  # yeterli tarih yoksa filtreye takılma
    return px[1] >= ma


def _passes_cyclical_trap(conn, ticker, *, ctx) -> bool:
    """is_peak_cycle_earnings=True ise eleme. Yetersiz veri → geç."""
    try:
        from vi.valuation.cyclical_trap import detect_cyclical_trap
        rpt = detect_cyclical_trap(conn, ticker, ctx=ctx)
        return not rpt.is_peak_cycle_earnings
    except Exception:
        return True


def score_magic_formula_200dma(conn, ticker, *, ctx, min_piotroski):
    """Magic Formula + 200DMA entry filter."""
    if not _passes_200dma(conn, ticker, ctx=ctx):
        return None
    return score_magic_formula(conn, ticker, ctx=ctx, min_piotroski=min_piotroski)


def score_magic_formula_antitrap(conn, ticker, *, ctx, min_piotroski):
    """Magic Formula + 200DMA + cyclical trap eleme."""
    if not _passes_200dma(conn, ticker, ctx=ctx):
        return None
    if not _passes_cyclical_trap(conn, ticker, ctx=ctx):
        return None
    return score_magic_formula(conn, ticker, ctx=ctx, min_piotroski=min_piotroski)


SCENARIOS: dict[str, tuple[Callable, str, int]] = {
    # name: (scorer, description, top_n_override)
    "baseline_pio_roic":    (bt._score_ticker,          "Mevcut funnel: Piotroski>=5 + ROIC bonus", 10),
    "random_10":            (score_random,              "Universe'ten rastgele 10 (seed=42)", 10),
    "piotroski_only":       (score_piotroski_only,      "Piotroski>=5, skor dışı random tiebreak", 10),
    "equal_weight_passers": (score_equal_weight_passers, "Piotroski>=5 geçenlerin TÜMÜ (eq weight)", 0),  # 0=unlimited, runtime'da set
    "high_roic_only":       (score_high_roic_only,      "Piotroski filter yok, en yüksek ROIC 10", 10),
    "magic_formula":        (score_magic_formula,       "Greenblatt EY rank + ROC rank top-10", 10),
    "magic_moat":           (score_magic_moat,          "Magic Formula + auto moat multiplier", 10),
    "magic_moat_compounder": (score_magic_moat_compounder, "Magic + moat + compounder signal", 10),
    "magic_formula_200dma": (score_magic_formula_200dma, "Magic Formula + 200DMA entry filter", 10),
    "magic_formula_antitrap": (score_magic_formula_antitrap, "Magic + 200DMA + cyclical trap eleme", 10),
}


# ─────────────────────────── runner ────────────────────────────

def run_scenario(
    conn, name: str, scorer: Callable, top_n: int,
    *, start: str, end: str, capital: float, min_piotroski: int,
    seed: int = 42,
) -> bt.BacktestReport:
    random.seed(seed)
    _mf_cache.clear()  # her scenario taze başlasın
    _ma_cache.clear()
    original = bt._score_ticker
    bt._score_ticker = scorer
    try:
        config = bt.BacktestConfig(
            start_date=start, end_date=end,
            initial_capital=capital, top_n=top_n,
            rebalance_freq="annual",
            min_piotroski=min_piotroski,
            benchmark_ticker="SPY",
        )
        log.info("Running %s (top_n=%d)...", name, top_n)
        return bt.run_backtest(conn, config)
    finally:
        bt._score_ticker = original


def _fmt_pct(x: Optional[float]) -> str:
    return "—" if x is None else f"{x*100:+.2f}%"


def _report_row(name: str, desc: str, report: bt.BacktestReport) -> str:
    m = report.metrics
    excess_cagr = (
        (report.cagr - (report.benchmark_cagr or 0))
        if report.benchmark_cagr is not None else None
    )
    return (
        f"| {name} | {report.cagr*100:+.2f}% | "
        f"{(report.benchmark_cagr or 0)*100:+.2f}% | "
        f"{_fmt_pct(excess_cagr)} | "
        f"{_fmt_pct(m.alpha_annual) if m else '—'} | "
        f"{(m.sharpe if m else 0):.2f} | "
        f"{m.information_ratio if m and m.information_ratio else 0:+.2f} | "
        f"{len([p for p in report.tickers_held if p])} |"
    )


def build_report(
    results: dict[str, tuple[str, bt.BacktestReport]], *,
    start: str, end: str,
) -> str:
    now = datetime.now(timezone.utc).isoformat()
    lines = [
        "# Counterfactual Baseline Comparison — Faz 0.3",
        "",
        f"_Generated: {now}_",
        f"_Period: **{start} → {end}**, annual rebalance, $50k initial, SPY benchmark_",
        "",
        "Her senaryo aynı PIT runner + aynı rebalance tarihleri; sadece "
        "`_score_ticker` farklı. **Soru:** bizim mevcut funnel (baseline_pio_roic) "
        "bu alternatiflerden gerçekten daha iyi mi?",
        "",
        "---",
        "",
        "## Özet",
        "",
        "| Strateji | CAGR | SPY CAGR | Excess | Alpha | Sharpe | IR | Non-empty rebalances |",
        "|----------|------|----------|--------|-------|--------|-----|---------------------|",
    ]
    for name, (desc, rep) in results.items():
        lines.append(_report_row(name, desc, rep))

    lines += ["", "## Açıklamalar", ""]
    for name, (desc, _) in results.items():
        lines.append(f"- **{name}** — {desc}")

    lines += ["", "---", "", "## Holdings timeline (her strateji, son 3 rebalance)", ""]
    for name, (_, rep) in results.items():
        lines.append(f"### {name}")
        tail = list(zip(rep.rebalance_dates, rep.tickers_held))[-3:]
        for d, picks in tail:
            picks_s = ", ".join(picks[:10]) if picks else "(empty)"
            lines.append(f"- `{d}` → {picks_s}")
        lines.append("")

    return "\n".join(lines)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--start", default="2016-04-18")
    p.add_argument("--end", default=(date.today() - timedelta(days=2)).isoformat())
    p.add_argument("--capital", type=float, default=50_000.0)
    p.add_argument("--min-piotroski", type=int, default=5)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", type=Path, default=None)
    args = p.parse_args()

    conn = connect()
    results: dict[str, tuple[str, bt.BacktestReport]] = {}
    try:
        # equal_weight_passers için top_n'i universe size'a yakın tut
        from vi.backtest import PointInTimeContext, active_tickers_at
        ctx = PointInTimeContext(args.end)
        universe = active_tickers_at(
            conn, ctx=ctx,
            exclude_sectors=["Financials", "Utilities", "Real Estate"],
        )
        eqw_top_n = len(universe) or 300

        for name, (scorer, desc, top_n) in SCENARIOS.items():
            effective_top_n = top_n if top_n > 0 else eqw_top_n
            report = run_scenario(
                conn, name, scorer, effective_top_n,
                start=args.start, end=args.end, capital=args.capital,
                min_piotroski=args.min_piotroski, seed=args.seed,
            )
            results[name] = (desc, report)
            excess = (
                (report.cagr - (report.benchmark_cagr or 0)) * 100
                if report.benchmark_cagr else 0
            )
            log.info(
                "  %s: CAGR=%+.2f%% vs SPY %+.2f%% (excess %+.2f pp)",
                name, report.cagr*100,
                (report.benchmark_cagr or 0)*100, excess,
            )
    finally:
        conn.close()

    now = datetime.now(timezone.utc)
    out = args.out or (
        DATA_DIR / "reports" /
        f"counterfactual_baselines_{now.strftime('%Y-%m-%d')}.md"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_report(results, start=args.start, end=args.end), encoding="utf-8")
    log.info("Report: %s", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
