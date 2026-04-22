"""QARP (Quality At Reasonable Price) — bilgi katmanı sinyali.

Faz 2 araştırmasından (H5) doğan sinyal:
  - **GPA** = Gross Profit / Total Assets          (Novy-Marx 2013 kalite)
  - **E/P** = Net Income / Market Cap              (klasik değer)
  - `qarp_flag` = 1 ise ticker *hem* top-quintile GPA *hem* top-quintile E/P
    (yani kalite + makul fiyat) kesişiminde.

Kalibrasyon penceresi (2017-2025, yıllık rebalance):
  - +27.83%/yıl ortalama (SPY +15.37%), Sharpe 1.19, beats SPY 8/9 yıl
  - 5-14 ticker konsantrasyon, 9-yıl sample → istatistik güç düşük
  - 2023-2025'te 0/7 MAG7 üye QARP içine girmedi (E/P filtresi elemine ediyor)

Bu modül *bilgi* üretir — **karar değiştirmez**. Triangle MoS hâlâ birincil
karar kriteri. QARP flag sadece weekly raporda ek sinyal olarak görünür.

Karar motivasyonu: research/cheapness/FINAL_decision.md bölüm 4.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional

from vi.api import get_active_tickers, get_fundamental, get_latest_price


QARP_TOP_QUINTILE = 0.80      # 0.0-1.0 percentile; 0.80 = üst %20
QARP_EXCLUDE_SECTORS = ("Financials", "Real Estate")


@dataclass(frozen=True)
class QarpSnapshot:
    """Tek ticker için QARP bilgi kartı."""
    ticker: str
    fiscal_year: int              # GPA/EP hangi FY fundamentals'ına dayanıyor
    gpa: float                    # gross_profit / total_assets
    earnings_yield: float         # net_income / market_cap
    gpa_rank_pct: float           # 0.0-1.0; 1.0 = en kaliteli
    ey_rank_pct: float            # 0.0-1.0; 1.0 = en ucuz
    qarp_flag: bool               # hem gpa hem ey üst quintile


@dataclass(frozen=True)
class _RawRecord:
    ticker: str
    fiscal_year: int
    gpa: float
    earnings_yield: float


def _latest_revenue_fy(conn: sqlite3.Connection, ticker: str) -> Optional[int]:
    """FY revenue kaydedildiği en son fiscal year. Eksikse None."""
    row = conn.execute(
        """SELECT MAX(fiscal_year) AS y FROM fundamentals
           WHERE ticker=? AND concept='revenue' AND fiscal_period='FY'""",
        (ticker.upper(),),
    ).fetchone()
    return int(row["y"]) if row and row["y"] is not None else None


def _compute_components(
    conn: sqlite3.Connection, ticker: str,
) -> Optional[_RawRecord]:
    """Tek ticker için (GPA, E/P) ikilisini hesapla. Eksik/uygunsuz veri → None.

    - FY = en son revenue kayıtlı yıl
    - GPA = (revenue - cogs) / total_assets
    - E/P = net_income / market_cap (market_cap = latest_price × diluted_shares)
    - Tüm paydalar > 0, NI > 0 (QARP tanımı pozitif kârlılık ister)
    """
    fy = _latest_revenue_fy(conn, ticker)
    if fy is None:
        return None

    rev = get_fundamental(conn, ticker, "revenue", fy)
    cogs = get_fundamental(conn, ticker, "cogs", fy)
    total_assets = get_fundamental(conn, ticker, "total_assets", fy)
    ni = get_fundamental(conn, ticker, "net_income", fy)
    shares = get_fundamental(conn, ticker, "diluted_shares", fy)
    if any(v is None for v in (rev, cogs, total_assets, ni, shares)):
        return None
    if total_assets <= 0 or shares <= 0 or ni <= 0:
        return None

    price = get_latest_price(conn, ticker)
    if price is None:
        return None
    _, close = price
    mcap = close * shares
    if mcap <= 0:
        return None

    gpa = (rev - cogs) / total_assets
    ey = ni / mcap
    return _RawRecord(ticker=ticker, fiscal_year=fy, gpa=gpa, earnings_yield=ey)


def _rank_percentiles(values: list[float]) -> list[float]:
    """values[i] için 0.0-1.0 arası percentile rank (yüksek değer → yüksek rank).

    n=1 ise hepsi 0.5 (anlamsız ama güvenli). Ties: ortalama rank.
    """
    n = len(values)
    if n <= 1:
        return [0.5] * n

    indexed = sorted(range(n), key=lambda i: values[i])  # ascending
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and values[indexed[j + 1]] == values[indexed[i]]:
            j += 1
        avg_rank = (i + j) / 2
        for k in range(i, j + 1):
            ranks[indexed[k]] = avg_rank / (n - 1)
        i = j + 1
    return ranks


def compute_qarp_snapshot(
    conn: sqlite3.Connection,
    *,
    top_quintile: float = QARP_TOP_QUINTILE,
    exclude_sectors: tuple[str, ...] = QARP_EXCLUDE_SECTORS,
) -> dict[str, QarpSnapshot]:
    """S&P 500 aktif universe için QARP snapshot.

    Returns:
        {ticker: QarpSnapshot} — sadece GPA+E/P hesaplanabilen ticker'lar.
        Eksik veri veya Financials/REIT ticker'lar dönen dict'te **yok**.
    """
    tickers = get_active_tickers(
        conn, exclude_sectors=list(exclude_sectors),
    )
    recs: list[_RawRecord] = []
    for t in tickers:
        rec = _compute_components(conn, t)
        if rec is not None:
            recs.append(rec)

    if not recs:
        return {}

    gpa_ranks = _rank_percentiles([r.gpa for r in recs])
    ey_ranks = _rank_percentiles([r.earnings_yield for r in recs])

    out: dict[str, QarpSnapshot] = {}
    for r, gpa_pct, ey_pct in zip(recs, gpa_ranks, ey_ranks):
        out[r.ticker] = QarpSnapshot(
            ticker=r.ticker,
            fiscal_year=r.fiscal_year,
            gpa=r.gpa,
            earnings_yield=r.earnings_yield,
            gpa_rank_pct=gpa_pct,
            ey_rank_pct=ey_pct,
            qarp_flag=(gpa_pct >= top_quintile and ey_pct >= top_quintile),
        )
    return out


__all__ = [
    "QARP_TOP_QUINTILE",
    "QARP_EXCLUDE_SECTORS",
    "QarpSnapshot",
    "compute_qarp_snapshot",
]
