"""Deterministik evidence helper'ları — agent moat değerlendirmesini besler.

Bu fonksiyonlar Claude'a somut finansal sinyaller verir:
  - ROIC durability → Scale Economies, Process Power, Cornered Resource
  - Gross margin stability → Branding, Switching Costs, pricing power
  - Share count change → capital allocation kalitesi (kenar bilgi)

Agent bu sinyalleri okur, HelmerAssessment içinde benefit/barrier skorlarını
kalibre eder, evidence narrative'inde referans verir.
"""
from __future__ import annotations

import sqlite3
from statistics import mean, stdev
from typing import Optional


def get_roic_durability(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    n_years: int = 5,
) -> dict:
    """Son n_years'da ROIC > sektör WACC olan yıl sayısı + ortalama ROIC.

    Yüksek durability → sürdürülebilir rekabet avantajı → wide/medium moat sinyali.
    WACC Damodaran'dan, yoksa %10 fallback.
    """
    from vi.api.metrics import get_metric_series
    from vi.api.sector import get_sector_wacc

    ticker = ticker.upper()
    series = get_metric_series(conn, ticker, "roic_classical")
    if not series:
        return {
            "ticker": ticker, "years_analyzed": 0, "years_above_wacc": 0,
            "wacc_used": None, "mean_roic": None, "roic_values": {},
        }

    wacc = get_sector_wacc(conn, ticker)
    wacc_used = wacc if wacc is not None else 0.10
    wacc_source = "damodaran" if wacc is not None else "fallback"

    recent_years = sorted(series.keys(), reverse=True)[:n_years]
    above = sum(1 for y in recent_years if series[y] > wacc_used)
    roics = [series[y] for y in recent_years]

    return {
        "ticker": ticker,
        "years_analyzed": len(recent_years),
        "years_above_wacc": above,
        "wacc_used": wacc_used,
        "wacc_source": wacc_source,
        "mean_roic": mean(roics) if roics else None,
        "roic_values": {y: series[y] for y in recent_years},
    }


def get_gross_margin_stability(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    n_years: int = 5,
) -> dict:
    """Gross margin'ın coefficient of variation (CV = stdev/mean).

    Düşük CV → stable margin → pricing power sinyali → Branding/Switching Costs.
    """
    from vi.api.fundamentals import get_concept_series

    ticker = ticker.upper()
    revenue = get_concept_series(conn, ticker, "revenue")
    cogs = get_concept_series(conn, ticker, "cogs")
    common = sorted(set(revenue) & set(cogs), reverse=True)[:n_years]

    margins: dict[int, float] = {}
    for y in common:
        if revenue[y] > 0:
            margins[y] = (revenue[y] - cogs[y]) / revenue[y]

    if len(margins) < 2:
        return {
            "ticker": ticker, "years_analyzed": len(margins),
            "mean_margin": None, "stdev": None, "cv": None, "margins": margins,
        }

    m = mean(margins.values())
    sd = stdev(margins.values())
    cv = sd / abs(m) if m != 0 else None
    return {
        "ticker": ticker,
        "years_analyzed": len(margins),
        "mean_margin": m,
        "stdev": sd,
        "cv": cv,
        "margins": margins,
    }


def get_share_count_change(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    n_years: int = 5,
) -> dict:
    """Diluted share count'un n_years'lık değişimi (negatif = buybacks).

    SBC'ye rağmen net düşüş → sermaye tahsisi kalitesi; bu Thorndike-tarzı
    management quality sinyali (moat'a dolaylı destek).
    """
    from vi.api.fundamentals import get_concept_series

    ticker = ticker.upper()
    shares = get_concept_series(conn, ticker, "diluted_shares")
    years = sorted(shares.keys(), reverse=True)[:n_years]

    if len(years) < 2:
        return {
            "ticker": ticker, "years_analyzed": len(years), "pct_change": None,
        }

    latest = shares[years[0]]
    earliest = shares[years[-1]]
    pct = (latest - earliest) / earliest if earliest > 0 else None

    return {
        "ticker": ticker,
        "years_analyzed": len(years),
        "pct_change": pct,
        "annualized_pct": ((latest / earliest) ** (1 / (years[0] - years[-1])) - 1)
        if earliest > 0 and years[0] != years[-1] else None,
        "earliest_year": years[-1],
        "latest_year": years[0],
        "earliest_shares": earliest,
        "latest_shares": latest,
    }
