"""H11 test — Ensemble (MIG gap + GPA + FCF yield) vs classic cheapness.

Hipotez: Üç kalite+değer sinyali birlikte (ensemble) tek başına Triangle MoS
veya Earnings Yield'den daha tutarlı top-bottom spread üretir.

Üç komponent (z-score normalize, eval-date-içi):
  - **FCF yield** = FCF / MCap  (yüksek = ucuz)
  - **GPA** = Gross Profit / Total Assets  (yüksek = kalite)
  - **-MIG_gap** = −(implied_g − historical_g)  (negatif gap = piyasa fazla iyimser; low/negative = bad)

Ensemble score = mean(z_FCFY, z_GPA, z_(-MIG_gap)).

Karşılaştırma:
  - Ensemble top decile spread ve SPY outperformance
  - Baseline: Earnings Yield (NI/MCap) top decile (klasik value proxy)

Başarı (07_hypotheses.md):
  - Ensemble Sharpe > E/P Sharpe
  - Ensemble top > SPY: ≥6/9 yıl
  - Mean spread > +3%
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
from research.cheapness.reverse_dcf import (  # noqa: E402
    fcf_fy,
    historical_fcf_cagr,
    implied_growth,
    market_cap_at,
)
from research.cheapness.universe import pit_universe  # noqa: E402
from research.cheapness.wacc import ticker_wacc  # noqa: E402


OUTPUT_PATH = _ROOT / "data" / "research" / "cheapness" / "h11_ensemble_results.csv"
EXCLUDE_SECTORS = ("Financials", "Real Estate")


def zscore(values: list[float]) -> dict[int, float]:
    """index -> z-score. Boş/tek değer → 0."""
    n = len(values)
    if n < 2:
        return {i: 0.0 for i in range(n)}
    mu = statistics.fmean(values)
    sd = statistics.pstdev(values)
    if sd == 0:
        return {i: 0.0 for i in range(n)}
    return {i: (v - mu) / sd for i, v in enumerate(values)}


def earnings_yield(conn, ticker, fy, as_of_date):
    ni = _fy_value(conn, ticker, "net_income", fy)
    mcap = market_cap_at(conn, ticker, as_of_date)
    if ni is None or mcap is None or mcap <= 0:
        return None
    return ni / mcap


def fcf_yield(conn, ticker, fy, as_of_date):
    fcf = fcf_fy(conn, ticker, fy)
    mcap = market_cap_at(conn, ticker, as_of_date)
    if fcf is None or mcap is None or mcap <= 0 or fcf <= 0:
        return None
    return fcf / mcap


def mig_gap(conn, ticker, fy, as_of_date):
    """MIG gap = implied_g − historical_g_5y. None = hesaplanamıyor."""
    fcf = fcf_fy(conn, ticker, fy)
    mcap = market_cap_at(conn, ticker, as_of_date)
    if fcf is None or mcap is None or fcf <= 0:
        return None
    wacc = ticker_wacc(conn, ticker)
    mig = implied_growth(fcf, mcap, wacc)
    hist = historical_fcf_cagr(conn, ticker, fy, years=3)
    if mig is None or hist is None:
        return None
    return mig - hist


def main() -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    all_rows: list[dict[str, object]] = []

    with vi_db() as conn:
        for ed in yearly_eval_dates(start_year=2017, end_year=2025):
            cands = pit_universe(conn, ed.fundamentals_fy, exclude_sectors=EXCLUDE_SECTORS)

            # Bütün komponentler birden var olan ticker'lar
            records: list[tuple[str, float, float, float, float]] = []
            for c in cands:
                gpa = gross_profitability_asset_yield_fy(conn, c.ticker, ed.fundamentals_fy)
                fcy = fcf_yield(conn, c.ticker, ed.fundamentals_fy, ed.eval_iso)
                gap = mig_gap(conn, c.ticker, ed.fundamentals_fy, ed.eval_iso)
                ey = earnings_yield(conn, c.ticker, ed.fundamentals_fy, ed.eval_iso)
                if gpa is None or fcy is None or gap is None or ey is None:
                    continue
                records.append((c.ticker, gpa, fcy, gap, ey))

            if len(records) < 20:
                all_rows.append({
                    "eval_date": ed.eval_iso, "fy": ed.fundamentals_fy,
                    "n_universe": len(records), "note": "insufficient"
                })
                continue

            # z-score her komponent
            z_gpa = zscore([r[1] for r in records])
            z_fcy = zscore([r[2] for r in records])
            z_gap_neg = zscore([-r[3] for r in records])  # düşük gap = iyi
            z_ey = zscore([r[4] for r in records])

            ensemble: list[Ranked] = []
            ep_ranked: list[Ranked] = []
            for i, rec in enumerate(records):
                t, gpa, fcy, gap, ey = rec
                ens_score = (z_gpa[i] + z_fcy[i] + z_gap_neg[i]) / 3
                ensemble.append(Ranked(ticker=t, score=ens_score))
                ep_ranked.append(Ranked(ticker=t, score=z_ey[i]))

            top_n = max(10, len(ensemble) // 10)
            ens_top, ens_bot = decile_portfolios(ensemble, top_n=top_n, bottom_n=top_n)
            ep_top, ep_bot = decile_portfolios(ep_ranked, top_n=top_n, bottom_n=top_n)

            end_iso = add_year(ed.eval_iso)
            ens_top_mean, _, _ = equal_weight_return(conn, [r.ticker for r in ens_top], ed.eval_iso, end_iso)
            ens_bot_mean, _, _ = equal_weight_return(conn, [r.ticker for r in ens_bot], ed.eval_iso, end_iso)
            ep_top_mean, _, _ = equal_weight_return(conn, [r.ticker for r in ep_top], ed.eval_iso, end_iso)
            ep_bot_mean, _, _ = equal_weight_return(conn, [r.ticker for r in ep_bot], ed.eval_iso, end_iso)
            spy_ret = forward_return(conn, "SPY", ed.eval_iso, end_iso)

            all_rows.append({
                "eval_date": ed.eval_iso,
                "fy": ed.fundamentals_fy,
                "n_universe": len(records),
                "ens_top": ens_top_mean,
                "ens_bot": ens_bot_mean,
                "ens_spread": (ens_top_mean - ens_bot_mean) if (ens_top_mean and ens_bot_mean is not None) else None,
                "ep_top": ep_top_mean,
                "ep_bot": ep_bot_mean,
                "ep_spread": (ep_top_mean - ep_bot_mean) if (ep_top_mean and ep_bot_mean is not None) else None,
                "spy": spy_ret,
                "ens_vs_spy": (ens_top_mean - spy_ret) if (ens_top_mean and spy_ret) else None,
                "ep_vs_spy": (ep_top_mean - spy_ret) if (ep_top_mean and spy_ret) else None,
                "ens_top_tickers": ",".join(r.ticker for r in ens_top[:10]),
            })

    headers = ["eval_date","fy","n_universe","ens_top","ens_bot","ens_spread",
               "ep_top","ep_bot","ep_spread","spy","ens_vs_spy","ep_vs_spy","ens_top_tickers"]
    with OUTPUT_PATH.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=headers, extrasaction="ignore")
        w.writeheader()
        for r in all_rows:
            w.writerow(r)

    def fmt(v):
        return f"{v:+.2%}" if isinstance(v, (int, float)) else "n/a"

    print(f"{'EvalDate':<12} {'N':>4}  {'EnsTop':>8} {'EnsBot':>8} {'EnsSpd':>8}  {'E/PTop':>8} {'E/PSpd':>8}  {'SPY':>7}  {'EnsSPY':>8} {'E/PSPY':>8}")
    for r in all_rows:
        print(
            f"{r['eval_date']:<12} {r['n_universe']:>4}  "
            f"{fmt(r.get('ens_top')):>8} {fmt(r.get('ens_bot')):>8} {fmt(r.get('ens_spread')):>8}  "
            f"{fmt(r.get('ep_top')):>8} {fmt(r.get('ep_spread')):>8}  "
            f"{fmt(r.get('spy')):>7}  "
            f"{fmt(r.get('ens_vs_spy')):>8} {fmt(r.get('ep_vs_spy')):>8}"
        )

    # Summary
    ens_spreads = [r.get("ens_spread") for r in all_rows if r.get("ens_spread") is not None]
    ep_spreads = [r.get("ep_spread") for r in all_rows if r.get("ep_spread") is not None]
    ens_vs_spy = [r.get("ens_vs_spy") for r in all_rows if r.get("ens_vs_spy") is not None]
    ep_vs_spy = [r.get("ep_vs_spy") for r in all_rows if r.get("ep_vs_spy") is not None]
    ens_tops = [r.get("ens_top") for r in all_rows if r.get("ens_top") is not None]
    ep_tops = [r.get("ep_top") for r in all_rows if r.get("ep_top") is not None]
    spy_rets = [r.get("spy") for r in all_rows if r.get("spy") is not None]

    print()
    print("--- Summary ---")
    def positive_rate(series):
        if not series: return 0, 0
        return sum(1 for x in series if x > 0), len(series)

    ep_pos, n = positive_rate(ep_spreads)
    ens_pos, n2 = positive_rate(ens_spreads)
    print(f"Ensemble spread > 0:   {ens_pos}/{n2}  mean={statistics.fmean(ens_spreads):+.2%} t={t_statistic(ens_spreads):+.2f}")
    print(f"E/P       spread > 0:  {ep_pos}/{n}   mean={statistics.fmean(ep_spreads):+.2%} t={t_statistic(ep_spreads):+.2f}")
    print(f"Ensemble top Sharpe:   {annualized_sharpe(ens_tops):+.2f}  MDD={max_drawdown_from_annual(ens_tops):+.2%}")
    print(f"E/P      top Sharpe:   {annualized_sharpe(ep_tops):+.2f}  MDD={max_drawdown_from_annual(ep_tops):+.2%}")
    print(f"SPY          Sharpe:   {annualized_sharpe(spy_rets):+.2f}  MDD={max_drawdown_from_annual(spy_rets):+.2%}")
    ens_beat = sum(1 for x in ens_vs_spy if x > 0)
    ep_beat = sum(1 for x in ep_vs_spy if x > 0)
    print(f"Ensemble beats SPY: {ens_beat}/{len(ens_vs_spy)}  mean={statistics.fmean(ens_vs_spy):+.2%}")
    print(f"E/P      beats SPY: {ep_beat}/{len(ep_vs_spy)}  mean={statistics.fmean(ep_vs_spy):+.2%}")
    print(f"\nWrote {len(all_rows)} rows to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
