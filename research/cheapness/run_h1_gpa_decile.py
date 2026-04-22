"""H1 test — Novy-Marx GPA decile spread.

Hipotez: S&P 500 non-financial universe'te yüksek-GPA decile, düşük-GPA
decile'dan 1Y forward'da üstün performans gösterir.

Başarı kriteri (07_hypotheses.md Priority 1+2 set):
- Top-bottom spread > 0 her yıl > 60% (5/8 yıl)
- Spread t-statistic > 1.5 (8 yıl için marginal, low power beklentisi)
- Spread ortalaması > %3/yıl

Çıktı:
    data/research/cheapness/h1_gpa_results.csv
    stdout: yıllık tablo + özet
"""
from __future__ import annotations

import csv
import statistics
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT))

from vi.api import vi_db  # noqa: E402
from research.cheapness.backtest import (  # noqa: E402
    Ranked,
    add_year,
    annualized_sharpe,
    decile_portfolios,
    equal_weight_return,
    forward_return,
    max_drawdown_from_annual,
    t_statistic,
    yearly_eval_dates,
)
from research.cheapness.metrics import (  # noqa: E402
    gross_profitability_asset_yield_fy,
)
from research.cheapness.universe import pit_universe  # noqa: E402


OUTPUT_PATH = _ROOT / "data" / "research" / "cheapness" / "h1_gpa_results.csv"
EXCLUDE_SECTORS = ("Financials", "Real Estate")   # Novy-Marx konvansiyonu


def main() -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, object]] = []

    with vi_db() as conn:
        for ed in yearly_eval_dates(start_year=2017, end_year=2025):
            cands = pit_universe(conn, ed.fundamentals_fy, exclude_sectors=EXCLUDE_SECTORS)
            ranked: list[Ranked] = []
            for c in cands:
                gpa = gross_profitability_asset_yield_fy(conn, c.ticker, ed.fundamentals_fy)
                if gpa is None:
                    continue
                ranked.append(Ranked(ticker=c.ticker, score=gpa, sector=c.sector))

            # Decile: ~10% top, ~10% bottom
            top_n = max(10, len(ranked) // 10)
            top, bottom = decile_portfolios(ranked, top_n=top_n, bottom_n=top_n)

            end_iso = add_year(ed.eval_iso)
            top_mean, _, top_kept = equal_weight_return(
                conn, [r.ticker for r in top], ed.eval_iso, end_iso
            )
            bot_mean, _, bot_kept = equal_weight_return(
                conn, [r.ticker for r in bottom], ed.eval_iso, end_iso
            )
            spy_ret = forward_return(conn, "SPY", ed.eval_iso, end_iso)

            spread = top_mean - bot_mean if (top_mean is not None and bot_mean is not None) else None
            results.append({
                "eval_date": ed.eval_iso,
                "fy": ed.fundamentals_fy,
                "n_universe": len(ranked),
                "top_n": len(top_kept),
                "bot_n": len(bot_kept),
                "top_mean": top_mean,
                "bot_mean": bot_mean,
                "spread": spread,
                "spy": spy_ret,
                "top_vs_spy": (top_mean - spy_ret) if (top_mean is not None and spy_ret is not None) else None,
                "top_tickers": ",".join(r.ticker for r in top[:10]),
                "bot_tickers": ",".join(r.ticker for r in bottom[:10]),
            })

    # Write CSV
    headers = [
        "eval_date", "fy", "n_universe", "top_n", "bot_n",
        "top_mean", "bot_mean", "spread", "spy", "top_vs_spy",
        "top_tickers", "bot_tickers",
    ]
    with OUTPUT_PATH.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=headers)
        w.writeheader()
        for r in results:
            w.writerow(r)

    # Console report
    print(f"{'EvalDate':<12} {'FY':<5} {'N':<5} {'Top':>8} {'Bot':>8} {'Spread':>8} {'SPY':>8} {'Top-SPY':>8}")
    def fmt(v: object) -> str:
        if v is None: return "n/a"
        return f"{float(v):+.2%}" if isinstance(v, (int, float)) else str(v)

    for r in results:
        print(
            f"{r['eval_date']:<12} {r['fy']:<5} {r['n_universe']:<5} "
            f"{fmt(r['top_mean']):>8} {fmt(r['bot_mean']):>8} "
            f"{fmt(r['spread']):>8} {fmt(r['spy']):>8} {fmt(r['top_vs_spy']):>8}"
        )

    # Summary stats
    spreads = [r["spread"] for r in results if r["spread"] is not None]
    top_vs_spy = [r["top_vs_spy"] for r in results if r["top_vs_spy"] is not None]
    top_rets = [r["top_mean"] for r in results if r["top_mean"] is not None]
    bot_rets = [r["bot_mean"] for r in results if r["bot_mean"] is not None]
    spy_rets = [r["spy"] for r in results if r["spy"] is not None]

    print()
    print("--- Summary ---")
    if spreads:
        n_pos = sum(1 for s in spreads if s > 0)
        print(f"Years with spread > 0:  {n_pos}/{len(spreads)}  ({n_pos/len(spreads):.0%})")
        print(f"Mean spread:            {statistics.fmean(spreads):+.2%}")
        print(f"Spread t-statistic:     {t_statistic(spreads):+.2f}")
        print(f"Top Sharpe (annual):    {annualized_sharpe(top_rets):+.2f}")
        print(f"SPY Sharpe (annual):    {annualized_sharpe(spy_rets):+.2f}")
        print(f"Top MDD (annual cum):   {max_drawdown_from_annual(top_rets):.2%}")
        print(f"SPY MDD (annual cum):   {max_drawdown_from_annual(spy_rets):.2%}")
    if top_vs_spy:
        n_beat = sum(1 for x in top_vs_spy if x > 0)
        print(f"Top beats SPY:          {n_beat}/{len(top_vs_spy)}  ({n_beat/len(top_vs_spy):.0%})")
        print(f"Mean top - SPY:         {statistics.fmean(top_vs_spy):+.2%}")

    print(f"\nWrote {len(results)} rows to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
