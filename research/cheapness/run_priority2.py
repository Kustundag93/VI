"""Priority 2 hipotezleri (4 test) tek script'te.

H2  — Sector-neutral GPA: her sektör içi z-score, üst decile.
H3  — Two-sided GPA + Book-to-Price: intersection (hem quality hem value).
H5  — QARP (Quality At Reasonable Price): top-quintile GPA ∩ top-quintile E/P.
H14 — FCF yield spread: (FCF/MCap) − 10Y Treasury yield > threshold.

Hepsi için 1Y forward eşit-ağırlık getiri; baseline = SPY.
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
    Ranked, add_year, annualized_sharpe, decile_portfolios,
    equal_weight_return, forward_return, max_drawdown_from_annual,
    t_statistic, yearly_eval_dates,
)
from research.cheapness.metrics import (  # noqa: E402
    _fy_value, gross_profitability_asset_yield_fy,
)
from research.cheapness.reverse_dcf import (  # noqa: E402
    fcf_fy, market_cap_at,
)
from research.cheapness.universe import pit_universe  # noqa: E402


OUTPUT_PATH = _ROOT / "data" / "research" / "cheapness" / "priority2_results.csv"
EXCLUDE_SECTORS = ("Financials", "Real Estate")


def zscore_within(values: list[float]) -> list[float]:
    if len(values) < 2:
        return [0.0] * len(values)
    mu = statistics.fmean(values); sd = statistics.pstdev(values)
    return [(v - mu) / sd if sd > 0 else 0.0 for v in values]


def ten_year_yield(conn, iso_date) -> float | None:
    row = conn.execute(
        "SELECT value FROM macro_series WHERE series_id='DGS10' AND observation_date<=? ORDER BY observation_date DESC LIMIT 1",
        (iso_date,),
    ).fetchone()
    return float(row[0]) / 100.0 if row else None


def book_to_price(conn, ticker, fy, as_of_date):
    equity = _fy_value(conn, ticker, "total_equity", fy)
    mcap = market_cap_at(conn, ticker, as_of_date)
    if equity is None or mcap is None or mcap <= 0 or equity <= 0:
        return None
    return equity / mcap


def earnings_yield(conn, ticker, fy, as_of_date):
    ni = _fy_value(conn, ticker, "net_income", fy)
    mcap = market_cap_at(conn, ticker, as_of_date)
    if ni is None or mcap is None or mcap <= 0 or ni <= 0:
        return None
    return ni / mcap


def fcf_yield(conn, ticker, fy, as_of_date):
    fcf = fcf_fy(conn, ticker, fy)
    mcap = market_cap_at(conn, ticker, as_of_date)
    if fcf is None or mcap is None or mcap <= 0 or fcf <= 0:
        return None
    return fcf / mcap


def main() -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    rows_out: list[dict[str, object]] = []

    with vi_db() as conn:
        for ed in yearly_eval_dates(start_year=2017, end_year=2025):
            cands = pit_universe(conn, ed.fundamentals_fy, exclude_sectors=EXCLUDE_SECTORS)
            end_iso = add_year(ed.eval_iso)
            dgs10 = ten_year_yield(conn, ed.eval_iso)

            # Komponentleri topla
            recs: list[dict] = []
            for c in cands:
                gpa = gross_profitability_asset_yield_fy(conn, c.ticker, ed.fundamentals_fy)
                bp = book_to_price(conn, c.ticker, ed.fundamentals_fy, ed.eval_iso)
                ey = earnings_yield(conn, c.ticker, ed.fundamentals_fy, ed.eval_iso)
                fcy = fcf_yield(conn, c.ticker, ed.fundamentals_fy, ed.eval_iso)
                if gpa is None or bp is None or ey is None or fcy is None:
                    continue
                recs.append({
                    "ticker": c.ticker, "sector": c.sector,
                    "gpa": gpa, "bp": bp, "ey": ey, "fcy": fcy,
                })
            if len(recs) < 50:
                rows_out.append({"eval_date": ed.eval_iso, "n": len(recs), "note": "insufficient"})
                continue

            # H2 — Sector-neutral GPA z-score
            by_sec: dict[str, list[int]] = {}
            for i, r in enumerate(recs):
                by_sec.setdefault(r["sector"], []).append(i)
            for sec, idxs in by_sec.items():
                vals = [recs[i]["gpa"] for i in idxs]
                zs = zscore_within(vals)
                for i, z in zip(idxs, zs):
                    recs[i]["gpa_sec_z"] = z

            # H3 — Two-sided: high GPA AND high B/P (intersection)
            sorted_by_gpa = sorted(range(len(recs)), key=lambda i: recs[i]["gpa"], reverse=True)
            sorted_by_bp = sorted(range(len(recs)), key=lambda i: recs[i]["bp"], reverse=True)
            top_n = max(10, len(recs) // 5)  # quintile
            top_gpa_set = set(sorted_by_gpa[:top_n])
            top_bp_set = set(sorted_by_bp[:top_n])
            h3_tickers = [recs[i]["ticker"] for i in (top_gpa_set & top_bp_set)]

            # H5 — QARP: top-quintile GPA ∩ top-quintile E/P
            sorted_by_ey = sorted(range(len(recs)), key=lambda i: recs[i]["ey"], reverse=True)
            top_ey_set = set(sorted_by_ey[:top_n])
            h5_tickers = [recs[i]["ticker"] for i in (top_gpa_set & top_ey_set)]

            # H2 — sector-neutral GPA top decile
            ranked_h2 = [Ranked(ticker=r["ticker"], score=r["gpa_sec_z"]) for r in recs]
            h2_top, _ = decile_portfolios(ranked_h2, top_n=len(recs) // 10, bottom_n=len(recs) // 10)
            h2_tickers = [r.ticker for r in h2_top]

            # H14 — FCF yield spread ≥ threshold (2%)
            h14_tickers = [r["ticker"] for r in recs if (r["fcy"] - (dgs10 or 0.0)) >= 0.02]

            # Getiriler
            h2_mean, _, _ = equal_weight_return(conn, h2_tickers, ed.eval_iso, end_iso)
            h3_mean, _, _ = equal_weight_return(conn, h3_tickers, ed.eval_iso, end_iso)
            h5_mean, _, _ = equal_weight_return(conn, h5_tickers, ed.eval_iso, end_iso)
            h14_mean, _, _ = equal_weight_return(conn, h14_tickers, ed.eval_iso, end_iso)
            spy_ret = forward_return(conn, "SPY", ed.eval_iso, end_iso)

            rows_out.append({
                "eval_date": ed.eval_iso, "fy": ed.fundamentals_fy,
                "n": len(recs), "dgs10": dgs10,
                "h2_n": len(h2_tickers), "h2_ret": h2_mean,
                "h3_n": len(h3_tickers), "h3_ret": h3_mean,
                "h5_n": len(h5_tickers), "h5_ret": h5_mean,
                "h14_n": len(h14_tickers), "h14_ret": h14_mean,
                "spy": spy_ret,
            })

    headers = ["eval_date","fy","n","dgs10",
               "h2_n","h2_ret","h3_n","h3_ret","h5_n","h5_ret","h14_n","h14_ret","spy"]
    with OUTPUT_PATH.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=headers, extrasaction="ignore")
        w.writeheader()
        for r in rows_out:
            w.writerow(r)

    def fmt(v):
        return f"{v:+.2%}" if isinstance(v, (int, float)) else "n/a"

    print(f"{'EvalDate':<12} {'N':>4} {'DGS10':>6}  {'H2n':>4} {'H2ret':>8} {'H3n':>4} {'H3ret':>8} {'H5n':>4} {'H5ret':>8} {'H14n':>5} {'H14ret':>8}  {'SPY':>7}")
    for r in rows_out:
        if r.get("note") == "insufficient":
            print(f"{r['eval_date']:<12} insufficient data (n={r['n']})"); continue
        dgs = f"{(r['dgs10'] or 0)*100:.2f}%" if r.get("dgs10") else "n/a"
        print(
            f"{r['eval_date']:<12} {r['n']:>4} {dgs:>6}  "
            f"{r['h2_n']:>4} {fmt(r['h2_ret']):>8} "
            f"{r['h3_n']:>4} {fmt(r['h3_ret']):>8} "
            f"{r['h5_n']:>4} {fmt(r['h5_ret']):>8} "
            f"{r['h14_n']:>5} {fmt(r['h14_ret']):>8}  "
            f"{fmt(r['spy']):>7}"
        )

    print("\n--- Summary ---")
    def summarize(label, key):
        rets = [r.get(key) for r in rows_out if r.get(key) is not None]
        spy = [r.get("spy") for r in rows_out if r.get(key) is not None and r.get("spy") is not None]
        if not rets:
            print(f"{label}: n/a"); return
        vs_spy = [rets[i] - spy[i] for i in range(len(rets))]
        beats = sum(1 for x in vs_spy if x > 0)
        print(f"{label:8}: n={len(rets)}  mean={statistics.fmean(rets):+.2%}  "
              f"Sharpe={annualized_sharpe(rets):+.2f}  "
              f"beats_SPY={beats}/{len(vs_spy)}  "
              f"mean_vs_SPY={statistics.fmean(vs_spy):+.2%}")

    summarize("H2 SecN",  "h2_ret")
    summarize("H3 2side", "h3_ret")
    summarize("H5 QARP",  "h5_ret")
    summarize("H14 Bond", "h14_ret")
    spy_rets = [r.get("spy") for r in rows_out if r.get("spy") is not None]
    print(f"{'SPY':<8}: n={len(spy_rets)}  mean={statistics.fmean(spy_rets):+.2%}  Sharpe={annualized_sharpe(spy_rets):+.2f}")

    print(f"\nWrote {len(rows_out)} rows to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
