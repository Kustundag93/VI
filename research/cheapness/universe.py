"""Point-in-time universe yardımcıları — survivorship bias yönetimi.

Kısıtlar:
- `universe_changes` tablosu günümüzde yalnızca mevcut 503 S&P 500'ü içerir;
  tarihsel eklenti/çıkarma eventleri yok. Dolayısıyla gerçek PIT universe
  yok; "mevcut universe" ≠ 2016 universe.
- Bu modül **survivorship-biased proxy** üretir: her yıl, o yıl fundamentals'ı
  raporlanmış TÜM ticker'ları "eligible" sayar. Sonuçlar bias'lı olduğu için
  Faz 3 karar belgesinde açıkça raporlanacak.

Gerçek PIT universe sağlanırsa (ör. WRDS Compustat CRSP link), bu modül
yeniden çalıştırılmadan sadece SQL'deki `universe_changes` zenginleşir.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Iterable, Optional


@dataclass(frozen=True)
class PITCandidate:
    ticker: str
    fiscal_year: int
    period_end_date: str
    sector: str
    market_cap: Optional[float]    # diluted_shares × close(period_end_date)


def pit_universe(
    conn: sqlite3.Connection,
    fiscal_year: int,
    exclude_sectors: Optional[Iterable[str]] = None,
) -> list[PITCandidate]:
    """`fiscal_year` FY verisi raporlanmış şirketler + sektör filtresi.

    Novy-Marx konvansiyonu: Financials genellikle hariç. `exclude_sectors`
    parametresiyle liste kontrolü çağırıcıda.
    """
    excl = tuple(exclude_sectors or ())
    q = """
        SELECT f.ticker, f.fiscal_year, f.period_end_date,
               COALESCE(c.gics_sector, '') AS sector,
               d.value AS shares
        FROM fundamentals f
        JOIN companies c ON c.ticker = f.ticker
        LEFT JOIN fundamentals d
          ON d.ticker=f.ticker AND d.concept='diluted_shares'
             AND d.fiscal_year=f.fiscal_year AND d.fiscal_period='FY'
        WHERE f.concept='total_assets' AND f.fiscal_period='FY'
          AND f.fiscal_year=?
          AND c.status='active'
    """
    params: list = [fiscal_year]
    if excl:
        placeholders = ",".join("?" for _ in excl)
        q += f" AND c.gics_sector NOT IN ({placeholders})"
        params.extend(excl)

    rows = conn.execute(q, params).fetchall()

    out: list[PITCandidate] = []
    for r in rows:
        ticker = r[0]
        ped = r[2]
        shares = r[4]
        # period_end_date'te veya önceki adj_close
        price_row = conn.execute(
            """
            SELECT adj_close FROM prices
            WHERE ticker=? AND trade_date <= ?
            ORDER BY trade_date DESC LIMIT 1
            """,
            (ticker, ped),
        ).fetchone()
        mcap = None
        if shares is not None and price_row and price_row[0] is not None:
            mcap = float(shares) * float(price_row[0])
        out.append(
            PITCandidate(
                ticker=ticker,
                fiscal_year=r[1],
                period_end_date=r[2],
                sector=r[3],
                market_cap=mcap,
            )
        )
    return out


def size_deciles(
    candidates: list[PITCandidate],
    min_market_cap: float = 1e9,
) -> dict[int, list[PITCandidate]]:
    """Market cap'e göre 10 decile. `min_market_cap` altı elenir.

    Novy-Marx (2013): küçük-cap "micro" şirketleri hariç tutmak gelenek
    (liquidity + data quality). Default $1B — S&P 500 için hepsi üzerinde
    olmalı ama sanity floor.
    """
    eligible = [c for c in candidates if c.market_cap and c.market_cap >= min_market_cap]
    eligible.sort(key=lambda c: c.market_cap or 0)
    n = len(eligible)
    if n == 0:
        return {}
    deciles: dict[int, list[PITCandidate]] = {i: [] for i in range(1, 11)}
    for idx, c in enumerate(eligible):
        d = min(10, 1 + (idx * 10) // n)
        deciles[d].append(c)
    return deciles


def sector_deciles(
    candidates: list[PITCandidate],
    min_market_cap: float = 1e9,
) -> dict[str, dict[int, list[PITCandidate]]]:
    """Her sektör içi market cap decile'ları. Sector-neutral normalizasyon için."""
    by_sector: dict[str, list[PITCandidate]] = {}
    for c in candidates:
        by_sector.setdefault(c.sector, []).append(c)
    out: dict[str, dict[int, list[PITCandidate]]] = {}
    for s, cs in by_sector.items():
        out[s] = size_deciles(cs, min_market_cap)
    return out


__all__ = ["PITCandidate", "pit_universe", "size_deciles", "sector_deciles"]
