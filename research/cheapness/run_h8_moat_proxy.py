"""H8 test — Moat proxy (ROIC persistence) splitleştirilmiş portföy.

Hipotez: "Wide moat" proxy = ROIC(fy) − WACC > +3% ≥5 son yılda.
Bu gruptaki top-GPA subset, "narrow moat" (ROIC−WACC < 3%) ile GPA
nötr kontrol (sadece üst decile GPA) karşısında üstün Sharpe ve lower
drawdown verir.

Bu test Mauboussin'in ROIC persistence tezi ile Novy-Marx GPA'yı
birleştirir. Moat-scaled DCF'in tam implementasyonu yok — sadece
"moat ≠ gösterge" hipotezini universe seviyesinde test ediyoruz.

Başarı (07_hypotheses.md):
  - Wide-moat decile Sharpe > GPA-alone decile Sharpe
  - Wide-moat MDD < GPA-alone MDD
  - Wide-moat beats SPY ≥6/9 yıl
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
    _fy_value,
    gross_profitability_asset_yield_fy,
)
from research.cheapness.universe import pit_universe  # noqa: E402
from research.cheapness.wacc import ticker_wacc  # noqa: E402


OUTPUT_PATH = _ROOT / "data" / "research" / "cheapness" / "h8_moat_results.csv"
EXCLUDE_SECTORS = ("Financials", "Real Estate")
ROIC_SPREAD_THRESHOLD = 0.03     # WACC + 3%
PERSISTENCE_YEARS = 5


def simple_roic(conn, ticker, fy):
    """Basit ROIC = EBIT × (1-0.21) / (Total Equity + Long-term Debt).
    Damodaran spec; 21% corporate tax assumption."""
    ebit = _fy_value(conn, ticker, "ebit", fy)
    equity = _fy_value(conn, ticker, "total_equity", fy)
    lt_debt = _fy_value(conn, ticker, "long_term_debt", fy)
    if ebit is None or equity is None:
        return None
    invested = (equity or 0) + (lt_debt or 0)
    if invested <= 0:
        return None
    return ebit * 0.79 / invested


def is_wide_moat(conn, ticker, end_fy, years=PERSISTENCE_YEARS, spread_threshold=ROIC_SPREAD_THRESHOLD) -> bool:
    """Son `years` yılın HEPSİNDE ROIC > WACC + threshold."""
    wacc = ticker_wacc(conn, ticker)
    for y in range(end_fy - years + 1, end_fy + 1):
        roic = simple_roic(conn, ticker, y)
        if roic is None or roic < wacc + spread_threshold:
            return False
    return True


def main() -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    all_rows: list[dict[str, object]] = []

    with vi_db() as conn:
        for ed in yearly_eval_dates(start_year=2021, end_year=2025):
            # Needs at least PERSISTENCE_YEARS history (2016..eval_fy)
            cands = pit_universe(conn, ed.fundamentals_fy, exclude_sectors=EXCLUDE_SECTORS)
            wide_moat_ranked: list[Ranked] = []
            all_ranked: list[Ranked] = []
            for c in cands:
                gpa = gross_profitability_asset_yield_fy(conn, c.ticker, ed.fundamentals_fy)
                if gpa is None:
                    continue
                all_ranked.append(Ranked(ticker=c.ticker, score=gpa))
                if is_wide_moat(conn, c.ticker, ed.fundamentals_fy):
                    wide_moat_ranked.append(Ranked(ticker=c.ticker, score=gpa))

            if not wide_moat_ranked:
                all_rows.append({"eval_date": ed.eval_iso, "fy": ed.fundamentals_fy, "n_wide": 0})
                continue

            # Wide-moat portföy — tüm wide-moat üyeler eşit ağırlıklı
            # (top decile filtrelemesi çok azaltabilir; wide-moat filtresi
            # zaten seçkin)
            end_iso = add_year(ed.eval_iso)
            wide_tickers = [r.ticker for r in wide_moat_ranked]
            wide_mean, _, _ = equal_weight_return(conn, wide_tickers, ed.eval_iso, end_iso)

            # GPA-only top decile (kontrol)
            top_n = max(10, len(all_ranked) // 10)
            gpa_top, _ = decile_portfolios(all_ranked, top_n=top_n, bottom_n=top_n)
            gpa_top_mean, _, _ = equal_weight_return(conn, [r.ticker for r in gpa_top], ed.eval_iso, end_iso)

            spy_ret = forward_return(conn, "SPY", ed.eval_iso, end_iso)

            all_rows.append({
                "eval_date": ed.eval_iso,
                "fy": ed.fundamentals_fy,
                "n_universe": len(all_ranked),
                "n_wide": len(wide_moat_ranked),
                "wide_moat_ret": wide_mean,
                "gpa_top_ret": gpa_top_mean,
                "spy": spy_ret,
                "wide_vs_spy": (wide_mean - spy_ret) if (wide_mean is not None and spy_ret is not None) else None,
                "wide_vs_gpa": (wide_mean - gpa_top_mean) if (wide_mean is not None and gpa_top_mean is not None) else None,
                "wide_sample": ",".join(wide_tickers[:15]),
            })

    headers = ["eval_date","fy","n_universe","n_wide","wide_moat_ret","gpa_top_ret","spy","wide_vs_spy","wide_vs_gpa","wide_sample"]
    with OUTPUT_PATH.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=headers, extrasaction="ignore")
        w.writeheader()
        for r in all_rows:
            w.writerow(r)

    def fmt(v):
        return f"{v:+.2%}" if isinstance(v, (int, float)) else "n/a"

    print(f"{'EvalDate':<12} {'N':>4} {'Wide':>5}  {'WideRet':>8} {'GPATop':>8} {'SPY':>7}  {'Wide-SPY':>9} {'Wide-GPA':>9}")
    for r in all_rows:
        print(
            f"{r['eval_date']:<12} {r.get('n_universe','?'):>4} {r['n_wide']:>5}  "
            f"{fmt(r.get('wide_moat_ret')):>8} {fmt(r.get('gpa_top_ret')):>8} {fmt(r.get('spy')):>7}  "
            f"{fmt(r.get('wide_vs_spy')):>9} {fmt(r.get('wide_vs_gpa')):>9}"
        )

    wide_rets = [r.get("wide_moat_ret") for r in all_rows if r.get("wide_moat_ret") is not None]
    gpa_tops = [r.get("gpa_top_ret") for r in all_rows if r.get("gpa_top_ret") is not None]
    spy_rets = [r.get("spy") for r in all_rows if r.get("spy") is not None]
    w_vs_spy = [r.get("wide_vs_spy") for r in all_rows if r.get("wide_vs_spy") is not None]
    w_vs_gpa = [r.get("wide_vs_gpa") for r in all_rows if r.get("wide_vs_gpa") is not None]

    print()
    print("--- Summary ---")
    if wide_rets:
        print(f"Wide-moat Sharpe:  {annualized_sharpe(wide_rets):+.2f}  MDD={max_drawdown_from_annual(wide_rets):+.2%}")
        print(f"GPA-top   Sharpe:  {annualized_sharpe(gpa_tops):+.2f}  MDD={max_drawdown_from_annual(gpa_tops):+.2%}")
        print(f"SPY       Sharpe:  {annualized_sharpe(spy_rets):+.2f}  MDD={max_drawdown_from_annual(spy_rets):+.2%}")
        n_bs = sum(1 for x in w_vs_spy if x > 0)
        n_bg = sum(1 for x in w_vs_gpa if x > 0)
        print(f"Wide beats SPY:    {n_bs}/{len(w_vs_spy)} mean={statistics.fmean(w_vs_spy):+.2%}")
        print(f"Wide beats GPA-top:{n_bg}/{len(w_vs_gpa)} mean={statistics.fmean(w_vs_gpa):+.2%}")
    print(f"\nWrote {len(all_rows)} rows to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
