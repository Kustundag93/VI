"""Reverse DCF / Market-Implied Growth (MIG) — Rappaport & Mauboussin.

Problem: Piyasa bu fiyatta hangi FCF büyüme varsayımını satın alıyor?
Çözüm: 2-aşamalı DCF modeli, PV = Market Cap olacak şekilde `g_explicit`
için bisection.

Model (2-stage):
    Stage 1: Yıl 1..N'de FCF `g` CAGR ile büyür.
    Stage 2: Yıl N+1..∞'da FCF `terminal_g` ile büyür.
    PV = Σ (FCF_t / (1+WACC)^t) + TerminalValue / (1+WACC)^N
    TerminalValue = FCF_N × (1 + terminal_g) / (WACC - terminal_g)

MIG = market-implied `g` (explicit stage büyümesi).
Gap score = MIG − analyst/historical_g.  Pozitif gap = piyasa aşırı iyimser.

Ders:
  MIG > 15% + sizin tahmininiz 10% → piyasa fazla bekliyor → PAS.
  MIG ≈ 6% + sizin tahmininiz 12% → piyasa ucuz tahmin → fırsat.

Notlar:
- WACC tarihsel snapshot'ımız yok (Damodaran sadece 2026-04-16). Sektör-level
  WACC kullanacağız ve "WACC drift" uyarısıyla.
- Şirket başına FCF = CFO − CapEx (her iki concept resolver'da mevcut).
- Shares outstanding: diluted_shares fallback chain (V/BRK.B için dei proxy).
- Market cap = diluted_shares × price.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional

from .metrics import _fy_value, price_on_or_before


DEFAULT_EXPLICIT_YEARS = 10
DEFAULT_TERMINAL_GROWTH = 0.025   # long-run real GDP + inflation proxy
BISECTION_LOW = -0.30
BISECTION_HIGH = 1.00            # 100% büyüme tavanı; fazlası "model dışı"
BISECTION_TOL = 1e-5
BISECTION_MAX_ITER = 100


# --- Yardımcılar ----------------------------------------------------------

def fcf_fy(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: int,
) -> Optional[float]:
    """FCF = CFO − CapEx (capex resolver pozitif magnitude döner)."""
    cfo = _fy_value(conn, ticker, "cfo", fiscal_year)
    capex = _fy_value(conn, ticker, "capex", fiscal_year)
    if cfo is None or capex is None:
        return None
    return cfo - capex


def diluted_shares_fy(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: int,
) -> Optional[float]:
    return _fy_value(conn, ticker, "diluted_shares", fiscal_year)


def latest_shares_before(
    conn: sqlite3.Connection,
    ticker: str,
    as_of_date: str,
) -> Optional[tuple[int, float]]:
    """`as_of_date`'ten önce raporlanmış en güncel FY diluted_shares.

    Returns (fiscal_year, shares) or None. Split-düzeltme gerektirmez çünkü
    adj_close zaten split-adjusted; en güncel FY shares genellikle post-split
    raporlanmıştır.
    """
    row = conn.execute(
        """
        SELECT fiscal_year, value FROM fundamentals
        WHERE ticker=? AND concept='diluted_shares' AND fiscal_period='FY'
          AND period_end_date <= ?
        ORDER BY fiscal_year DESC, filed_date DESC LIMIT 1
        """,
        (ticker, as_of_date),
    ).fetchone()
    if row is None or row[1] is None or row[1] <= 0:
        return None
    return int(row[0]), float(row[1])


def market_cap_at(
    conn: sqlite3.Connection,
    ticker: str,
    as_of_date: str,
) -> Optional[float]:
    """Market cap = latest_shares × adj_close(as_of_date).

    Stock-split mismatch sorunu: fiscal_year'a bağlı shares kullanmak yerine
    (ör. NVDA FY2024 pre-split 2.5B vs FY2025 post-split 24.8B), daima
    en güncel raporlanmış shares'ı kullanırız. Adj_close zaten split-adjusted.
    """
    ls = latest_shares_before(conn, ticker, as_of_date)
    price = price_on_or_before(conn, ticker, as_of_date)
    if ls is None or price is None or price <= 0:
        return None
    _, shares = ls
    return shares * price


# --- DCF matematik --------------------------------------------------------

def _pv_2stage(
    fcf0: float,
    g: float,
    wacc: float,
    explicit_years: int,
    terminal_g: float,
) -> float:
    """2-aşamalı DCF PV hesabı. g ≥ WACC durumunda terminal blow-up; clamp yok
    (bisection root-finder bu bölgelerden kaçar — caller aralık seçer).
    """
    if wacc <= terminal_g:
        # Model geçersiz — terminal fiyat tanımsız. Çağırıcı sektör WACC'ını kontrol etsin.
        raise ValueError(f"WACC ({wacc}) <= terminal_g ({terminal_g})")
    pv = 0.0
    fcf_t = fcf0
    for t in range(1, explicit_years + 1):
        fcf_t = fcf_t * (1 + g)
        pv += fcf_t / (1 + wacc) ** t
    # Terminal value: Gordon growth
    fcf_terminal_plus_1 = fcf_t * (1 + terminal_g)
    terminal_value = fcf_terminal_plus_1 / (wacc - terminal_g)
    pv += terminal_value / (1 + wacc) ** explicit_years
    return pv


def implied_growth(
    fcf0: float,
    market_cap: float,
    wacc: float,
    explicit_years: int = DEFAULT_EXPLICIT_YEARS,
    terminal_g: float = DEFAULT_TERMINAL_GROWTH,
) -> Optional[float]:
    """Market cap'i eşleyecek `g` değerini bisection ile bul.

    None dönerse: (a) fcf0 ≤ 0, (b) WACC ≤ terminal_g, veya (c) [LOW, HIGH]
    aralığında kök yok (piyasa -30%'dan az veya +100%'dan fazla büyüme
    fiyatlıyor — model uygulanmaz).
    """
    if fcf0 <= 0 or market_cap <= 0 or wacc <= terminal_g:
        return None

    def f(g: float) -> float:
        return _pv_2stage(fcf0, g, wacc, explicit_years, terminal_g) - market_cap

    lo, hi = BISECTION_LOW, BISECTION_HIGH
    f_lo, f_hi = f(lo), f(hi)
    if f_lo * f_hi > 0:
        return None  # aynı işaret → kök yok

    for _ in range(BISECTION_MAX_ITER):
        mid = (lo + hi) / 2
        f_mid = f(mid)
        if abs(f_mid) < BISECTION_TOL * market_cap:
            return mid
        if f_lo * f_mid < 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


# --- Gap skoru ------------------------------------------------------------

@dataclass(frozen=True)
class MIGResult:
    ticker: str
    fiscal_year: int
    as_of_date: str
    fcf0: float
    market_cap: float
    wacc: float
    implied_g: Optional[float]
    historical_g_5y: Optional[float]
    gap: Optional[float]          # implied_g − historical_g (pozitif = piyasa daha iyimser)


def historical_fcf_cagr(
    conn: sqlite3.Connection,
    ticker: str,
    end_fiscal_year: int,
    years: int = 5,
) -> Optional[float]:
    """Son `years` yılda FCF CAGR. Başlangıç/bitiş FCF pozitif olmalı."""
    end_fcf = fcf_fy(conn, ticker, end_fiscal_year)
    start_fcf = fcf_fy(conn, ticker, end_fiscal_year - years)
    if end_fcf is None or start_fcf is None:
        return None
    if start_fcf <= 0 or end_fcf <= 0:
        return None
    return (end_fcf / start_fcf) ** (1.0 / years) - 1.0


def mig_report(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: int,
    as_of_date: str,
    wacc: float,
    explicit_years: int = DEFAULT_EXPLICIT_YEARS,
    terminal_g: float = DEFAULT_TERMINAL_GROWTH,
    historical_window: int = 5,
) -> Optional[MIGResult]:
    fcf0 = fcf_fy(conn, ticker, fiscal_year)
    mcap = market_cap_at(conn, ticker, as_of_date)
    if fcf0 is None or mcap is None:
        return None
    mig = implied_growth(fcf0, mcap, wacc, explicit_years, terminal_g)
    hist = historical_fcf_cagr(conn, ticker, fiscal_year, historical_window)
    gap = mig - hist if (mig is not None and hist is not None) else None
    return MIGResult(
        ticker=ticker,
        fiscal_year=fiscal_year,
        as_of_date=as_of_date,
        fcf0=fcf0,
        market_cap=mcap,
        wacc=wacc,
        implied_g=mig,
        historical_g_5y=hist,
        gap=gap,
    )


__all__ = [
    "fcf_fy",
    "diluted_shares_fy",
    "market_cap_at",
    "implied_growth",
    "historical_fcf_cagr",
    "mig_report",
    "MIGResult",
]
