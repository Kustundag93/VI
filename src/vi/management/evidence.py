"""Deterministik evidence helper'ları — agent management quality'yi besler.

Bu fonksiyonlar hesaplanabilir finansal sinyalleri dönüştürür. Agent:
  - Bu değerleri okur
  - Spec threshold'larına göre 1-5 skor verir
  - Kalitatif boyutları (M&A track record, dividend policy, vs.) kendi judgement'ıyla skor eder

Ayrıca `count_red_flags()` otomatik clustering yapar (3+/5+ spec threshold'ı).
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Optional

from vi.api.fundamentals import get_concept_series
from vi.api.metrics import get_metric_series


def get_cfo_ni_ratio_3y(
    conn: sqlite3.Connection,
    ticker: str,
) -> dict:
    """CFO/NI ratio of sums son 3 FY için. Spec eşiği: >= 0.85 sağlıklı."""
    ticker = ticker.upper()
    cfo_series = get_concept_series(conn, ticker, "cfo")
    ni_series = get_concept_series(conn, ticker, "net_income")
    common = sorted(set(cfo_series) & set(ni_series), reverse=True)[:3]
    if len(common) < 3:
        return {"ticker": ticker, "years": len(common), "ratio": None,
                "reason": "insufficient_years"}
    sum_cfo = sum(cfo_series[y] for y in common)
    sum_ni = sum(ni_series[y] for y in common)
    if sum_ni <= 0:
        return {"ticker": ticker, "years": 3, "ratio": None,
                "reason": "cumulative_ni_non_positive",
                "sum_cfo": sum_cfo, "sum_ni": sum_ni}
    return {
        "ticker": ticker, "years": 3,
        "ratio": sum_cfo / sum_ni,
        "sum_cfo": sum_cfo, "sum_ni": sum_ni,
        "years_used": common,
    }


def get_dso_trend(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    n_years: int = 5,
) -> dict:
    """DSO = AR / (Revenue/365). Artış → revenue kalitesi bozuluyor sinyali.

    >20% artış son n_years'da → red flag (spec).
    """
    ticker = ticker.upper()
    ar = get_concept_series(conn, ticker, "accounts_receivable")
    rev = get_concept_series(conn, ticker, "revenue")
    common = sorted(set(ar) & set(rev), reverse=True)[:n_years]
    if len(common) < 2:
        return {"ticker": ticker, "years": len(common),
                "dso_values": {}, "pct_change": None}

    dso: dict[int, float] = {}
    for y in common:
        if rev[y] > 0:
            dso[y] = ar[y] / (rev[y] / 365.0)

    if len(dso) < 2:
        return {"ticker": ticker, "years": len(dso),
                "dso_values": dso, "pct_change": None}

    years_sorted = sorted(dso.keys())
    earliest = dso[years_sorted[0]]
    latest = dso[years_sorted[-1]]
    pct = (latest - earliest) / earliest if earliest > 0 else None
    return {
        "ticker": ticker,
        "years": len(dso),
        "dso_values": dso,
        "earliest_year": years_sorted[0],
        "latest_year": years_sorted[-1],
        "earliest_dso": earliest,
        "latest_dso": latest,
        "pct_change": pct,
    }


def get_inventory_days_trend(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    n_years: int = 5,
) -> dict:
    """Inventory days = Inventory / (COGS/365). Artış → satış stok'u yakalayamıyor."""
    ticker = ticker.upper()
    inv = get_concept_series(conn, ticker, "inventory")
    cogs = get_concept_series(conn, ticker, "cogs")
    common = sorted(set(inv) & set(cogs), reverse=True)[:n_years]
    if len(common) < 2:
        return {"ticker": ticker, "years": len(common), "values": {}, "pct_change": None}

    vals: dict[int, float] = {}
    for y in common:
        if cogs[y] > 0:
            vals[y] = inv[y] / (cogs[y] / 365.0)

    if len(vals) < 2:
        return {"ticker": ticker, "years": len(vals), "values": vals, "pct_change": None}

    years_sorted = sorted(vals.keys())
    earliest = vals[years_sorted[0]]
    latest = vals[years_sorted[-1]]
    pct = (latest - earliest) / earliest if earliest > 0 else None
    return {
        "ticker": ticker,
        "years": len(vals),
        "values": vals,
        "earliest_year": years_sorted[0],
        "latest_year": years_sorted[-1],
        "earliest_days": earliest,
        "latest_days": latest,
        "pct_change": pct,
    }


def get_incremental_roic(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    n_years: int = 3,
) -> dict:
    """Incremental ROIC = ΔNOPAT / ΔInvested Capital over n years.

    Marjinal sermayenin ne kadar getiri ürettiği — yüksek = discipline'lı capex.
    NOPAT ve avg_IC vi.metrics.runner tarafından company_metrics'a yazılır.
    """
    ticker = ticker.upper()
    nopat = get_metric_series(conn, ticker, "roic_nopat")
    ic = get_metric_series(conn, ticker, "roic_avg_ic")
    common = sorted(set(nopat) & set(ic), reverse=True)[:n_years]
    if len(common) < 2:
        return {"ticker": ticker, "years": len(common), "incremental_roic": None}

    years_sorted = sorted(common)
    earliest, latest = years_sorted[0], years_sorted[-1]
    d_nopat = nopat[latest] - nopat[earliest]
    d_ic = ic[latest] - ic[earliest]

    if d_ic <= 0:
        return {
            "ticker": ticker, "years": len(common),
            "incremental_roic": None,
            "reason": "delta_ic_non_positive",
            "delta_nopat": d_nopat, "delta_ic": d_ic,
            "period": f"{earliest}-{latest}",
        }
    return {
        "ticker": ticker,
        "years": len(common),
        "incremental_roic": d_nopat / d_ic,
        "delta_nopat": d_nopat,
        "delta_ic": d_ic,
        "period": f"{earliest}-{latest}",
    }


def count_red_flags(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    event_window_years: int = 2,
    trend_years: int = 3,
    now: Optional[datetime] = None,
) -> dict:
    """Spec red flag clustering — dict{flags, count, severity}.

    Severity (vi.management.schema.RedFlagCluster):
      clean:      count <= 2
      concerning: count 3-4
      toxic:      count >= 5
    """
    from vi.api.events import (
        has_auditor_change_since, has_cfo_departure_since, has_restatement_since,
    )

    ticker = ticker.upper()
    flags: list[str] = []

    # Event-driven flags
    if has_restatement_since(conn, ticker, years=event_window_years, now=now):
        flags.append("restatement_8k_4.02")
    if has_auditor_change_since(conn, ticker, years=event_window_years, now=now):
        flags.append("auditor_change_8k_4.01")
    if has_cfo_departure_since(conn, ticker, years=event_window_years, now=now):
        flags.append("exec_departure_8k_5.02")

    # Quantitative flags
    cfo_ni = get_cfo_ni_ratio_3y(conn, ticker)
    if cfo_ni["ratio"] is not None and cfo_ni["ratio"] < 0.85:
        flags.append(f"cfo_ni_below:{cfo_ni['ratio']:.2f}")

    # Beneish M-Score (latest)
    m_series = get_metric_series(conn, ticker, "beneish_m_score")
    if m_series:
        latest_y = max(m_series.keys())
        m_val = m_series[latest_y]
        if m_val > -1.49:
            flags.append(f"beneish_m_flagged:{m_val:.2f}")

    # DSO rising >20%
    dso = get_dso_trend(conn, ticker, n_years=trend_years)
    if dso["pct_change"] is not None and dso["pct_change"] > 0.20:
        flags.append(f"dso_rising:{dso['pct_change']:.0%}")

    # Inventory days rising >20%
    inv = get_inventory_days_trend(conn, ticker, n_years=trend_years)
    if inv["pct_change"] is not None and inv["pct_change"] > 0.20:
        flags.append(f"inventory_rising:{inv['pct_change']:.0%}")

    count = len(flags)
    if count >= 5:
        severity = "toxic"
    elif count >= 3:
        severity = "concerning"
    else:
        severity = "clean"

    return {"ticker": ticker, "flags": flags, "count": count, "severity": severity}
