"""Liquidation floor — NCAV (Graham) + Tangible Book.

Philosophy doc Layer 2a "Liquidation floor": worst-case senaryo pessimistic
anchor. İki bağımsız metrik:

**NCAV (Net Current Asset Value — Graham 1934):**
  NCAV = Current Assets − Total Liabilities
  Total Liabilities = Total Assets − Total Equity   (accounting identity)
  → Graham "net-net" bargain: price ≤ 2/3 × NCAV/share

**Tangible Book:**
  Tangible Equity = Total Equity − Goodwill − Intangibles_ex_Goodwill
  → Per-share = Tangible Equity / diluted_shares

Uyarı:
  - Modern çoğu şirkette NCAV negatif (LT borç > cari varlık). Bu Graham'ın
    derin-value uygulaması; Apple gibi wide-moat earnings-power şirketlerinde
    anlamsız floor değeri verir.
  - Tangible book benzer şekilde: high-ROIC asset-light şirketlerde piyasa
    değerinin çok küçük bir kısmı olur — floor değil, referans.
  - Agent: NCAV/tangible book yalnızca applicable olduğunda (asset-heavy,
    distressed, döngüsel dip) ciddiye alınır.
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Optional

from vi.api.fundamentals import get_concept_series, get_fundamental

log = logging.getLogger(__name__)

GRAHAM_BARGAIN_FRACTION: float = 2 / 3   # Graham "net-net" kural-ı baş parmağı


@dataclass(frozen=True)
class LiquidationResult:
    ticker: str
    fiscal_year: int

    # NCAV path
    current_assets: float
    total_assets: float
    total_equity: float
    total_liabilities: float          # türetilmiş
    ncav: float                       # current_assets - total_liabilities
    ncav_per_share: Optional[float]
    graham_bargain_price: Optional[float]  # 2/3 × NCAV/share; yalnızca NCAV>0 ise

    # Tangible book path
    goodwill: float
    intangibles_ex_goodwill: float
    tangible_equity: float
    tangible_book_per_share: Optional[float]

    diluted_shares: float


def _latest_complete_year(conn: sqlite3.Connection, ticker: str) -> Optional[int]:
    """Gerekli concept'lerin hepsinin olduğu en son FY."""
    required = ("current_assets", "total_assets", "total_equity", "diluted_shares")
    year_sets = []
    for c in required:
        s = get_concept_series(conn, ticker, c)
        if not s:
            return None
        year_sets.append(set(s.keys()))
    common = set.intersection(*year_sets)
    return max(common) if common else None


def compute_liquidation_floor(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    fiscal_year: Optional[int] = None,
) -> Optional[LiquidationResult]:
    """NCAV + tangible book; girdiler eksikse None."""
    ticker = ticker.upper()
    fy = fiscal_year if fiscal_year is not None else _latest_complete_year(conn, ticker)
    if fy is None:
        return None

    ca = get_fundamental(conn, ticker, "current_assets", fy)
    ta = get_fundamental(conn, ticker, "total_assets", fy)
    te = get_fundamental(conn, ticker, "total_equity", fy)
    shares = get_fundamental(conn, ticker, "diluted_shares", fy)
    if ca is None or ta is None or te is None or shares is None or shares <= 0:
        return None

    # Goodwill & intangibles default=0 zaten tag_resolver'da handle ediliyor
    goodwill = get_fundamental(conn, ticker, "goodwill", fy) or 0.0
    intangibles = get_fundamental(conn, ticker, "intangibles_ex_goodwill", fy) or 0.0

    total_liab = ta - te
    ncav = ca - total_liab

    ncav_ps = ncav / shares
    graham_price = GRAHAM_BARGAIN_FRACTION * ncav_ps if ncav > 0 else None

    tangible_equity = te - goodwill - intangibles
    tangible_bps = tangible_equity / shares

    return LiquidationResult(
        ticker=ticker,
        fiscal_year=fy,
        current_assets=ca,
        total_assets=ta,
        total_equity=te,
        total_liabilities=total_liab,
        ncav=ncav,
        ncav_per_share=ncav_ps,
        graham_bargain_price=graham_price,
        goodwill=goodwill,
        intangibles_ex_goodwill=intangibles,
        tangible_equity=tangible_equity,
        tangible_book_per_share=tangible_bps,
        diluted_shares=shares,
    )
