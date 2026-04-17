"""Altman Z-Score + Interest Coverage — Stage B Finansal Sağlık tamamlama.

**Altman Z (1968, public manufacturing):**
  Z = 1.2·A + 1.4·B + 3.3·C + 0.6·D + 1.0·E
    A = (Current Assets - Current Liabilities) / Total Assets   (working capital)
    B = Retained Earnings / Total Assets
    C = EBIT / Total Assets
    D = Market Value Equity / Total Liabilities
    E = Revenue / Total Assets

  Tier eşikleri:
    Z > 2.99  → 'safe'
    1.81-2.99 → 'grey'
    Z < 1.81  → 'distress'

  Not: Klasik formül manufacturing için kalibre edilmiş. Tech/services için
  Altman Z'' (1995) daha uygun ama spec "Altman Z" diyor; klasik yaklaşım v1.

**Interest Coverage:**
  EBIT / Interest Expense. Yüksek = sağlam cushion.
  > 3 healthy, 1.5-3 concerning, < 1.5 distress.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Optional

from vi.api.fundamentals import get_concept_series, get_fundamental
from vi.api.prices import get_latest_price


# Altman Z tier thresholds (classic 1968)
ALTMAN_SAFE_THRESHOLD: float = 2.99
ALTMAN_DISTRESS_THRESHOLD: float = 1.81

# Interest coverage tier thresholds
INTEREST_HEALTHY_THRESHOLD: float = 3.0
INTEREST_DISTRESS_THRESHOLD: float = 1.5


@dataclass(frozen=True)
class AltmanZResult:
    ticker: str
    fiscal_year: int
    z_score: float
    components: dict[str, float]    # A, B, C, D, E raw values
    tier: str                        # 'safe' | 'grey' | 'distress'


@dataclass(frozen=True)
class InterestCoverageResult:
    ticker: str
    fiscal_year: int
    ratio: float                     # EBIT / Interest Expense
    ebit: float
    interest_expense: float
    tier: str                        # 'healthy' | 'concerning' | 'distress'


def _altman_tier(z: float) -> str:
    if z > ALTMAN_SAFE_THRESHOLD:
        return "safe"
    if z >= ALTMAN_DISTRESS_THRESHOLD:
        return "grey"
    return "distress"


def _coverage_tier(ratio: float) -> str:
    if ratio > INTEREST_HEALTHY_THRESHOLD:
        return "healthy"
    if ratio >= INTEREST_DISTRESS_THRESHOLD:
        return "concerning"
    return "distress"


def _latest_fiscal_year(conn, ticker, concept: str) -> Optional[int]:
    series = get_concept_series(conn, ticker, concept)
    if not series:
        return None
    return max(series.keys())


def compute_altman_z(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    fiscal_year: Optional[int] = None,
    current_price: Optional[float] = None,
) -> Optional[AltmanZResult]:
    """Altman Z-Score hesabı. Gerekli 5 bilanço + revenue kalemi eksikse None.

    current_price verilmemişse latest prices tablosundan alınır.
    """
    ticker = ticker.upper()
    fy = fiscal_year if fiscal_year is not None else _latest_fiscal_year(
        conn, ticker, "total_assets"
    )
    if fy is None:
        return None

    ta = get_fundamental(conn, ticker, "total_assets", fy)
    ca = get_fundamental(conn, ticker, "current_assets", fy)
    cl = get_fundamental(conn, ticker, "current_liabilities", fy)
    re = get_fundamental(conn, ticker, "retained_earnings", fy)
    ebit = get_fundamental(conn, ticker, "ebit", fy)
    rev = get_fundamental(conn, ticker, "revenue", fy)
    te = get_fundamental(conn, ticker, "total_equity", fy)
    shares = get_fundamental(conn, ticker, "diluted_shares", fy)

    if any(v is None for v in (ta, ca, cl, re, ebit, rev, te, shares)):
        return None
    if ta <= 0 or shares <= 0:
        return None

    # D: Market value equity / Total liabilities
    # TL = TA - TE (accounting identity)
    tl = ta - te
    if tl <= 0:
        return None

    if current_price is None:
        latest = get_latest_price(conn, ticker)
        if latest is None:
            return None
        current_price = latest[1]

    mv_equity = current_price * shares

    # Bileşenler
    a = (ca - cl) / ta
    b = re / ta
    c = ebit / ta
    d = mv_equity / tl
    e = rev / ta

    z = 1.2 * a + 1.4 * b + 3.3 * c + 0.6 * d + 1.0 * e

    return AltmanZResult(
        ticker=ticker, fiscal_year=fy, z_score=z,
        components={"A": a, "B": b, "C": c, "D": d, "E": e},
        tier=_altman_tier(z),
    )


def compute_interest_coverage(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    fiscal_year: Optional[int] = None,
) -> Optional[InterestCoverageResult]:
    """EBIT / Interest Expense."""
    ticker = ticker.upper()
    fy = fiscal_year if fiscal_year is not None else _latest_fiscal_year(
        conn, ticker, "ebit"
    )
    if fy is None:
        return None

    ebit = get_fundamental(conn, ticker, "ebit", fy)
    interest = get_fundamental(conn, ticker, "interest_expense", fy)

    if ebit is None or interest is None:
        return None
    if interest <= 0:
        # Borç yok / faiz bildirmemiş → infinity coverage; pratikte yüksek skor ver
        return InterestCoverageResult(
            ticker=ticker, fiscal_year=fy,
            ratio=float("inf"), ebit=ebit, interest_expense=interest,
            tier="healthy",
        )

    ratio = ebit / interest
    return InterestCoverageResult(
        ticker=ticker, fiscal_year=fy,
        ratio=ratio, ebit=ebit, interest_expense=interest,
        tier=_coverage_tier(ratio),
    )
