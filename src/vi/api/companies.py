"""Company metadata erişimi (companies tablosu)."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class CompanyInfo:
    ticker: str
    name: str
    cik: Optional[str]
    gics_sector: str
    gics_sub_industry: str
    damodaran_industry: Optional[str]
    country: str
    date_added_sp500: Optional[str]
    status: str


def get_company_info(conn: sqlite3.Connection, ticker: str) -> Optional[CompanyInfo]:
    """Ticker için metadata; bulunamazsa None."""
    row = conn.execute(
        """SELECT ticker, name, cik, gics_sector, gics_sub_industry,
                  damodaran_industry, country, date_added_sp500, status
           FROM companies WHERE ticker = ?""",
        (ticker.upper(),),
    ).fetchone()
    if row is None:
        return None
    return CompanyInfo(
        ticker=row["ticker"],
        name=row["name"] or "",
        cik=row["cik"],
        gics_sector=row["gics_sector"] or "",
        gics_sub_industry=row["gics_sub_industry"] or "",
        damodaran_industry=row["damodaran_industry"],
        country=row["country"] or "",
        date_added_sp500=row["date_added_sp500"],
        status=row["status"] or "",
    )


def get_cik(conn: sqlite3.Connection, ticker: str) -> Optional[int]:
    """Ticker için SEC EDGAR CIK (int)."""
    row = conn.execute(
        "SELECT cik FROM companies WHERE ticker = ?",
        (ticker.upper(),),
    ).fetchone()
    if row is None or row["cik"] is None:
        return None
    try:
        return int(row["cik"])
    except (TypeError, ValueError):
        return None


def get_active_tickers(
    conn: sqlite3.Connection,
    *,
    sector: Optional[str] = None,
    exclude_sectors: Optional[list[str]] = None,
) -> list[str]:
    """S&P 500'deki aktif ticker'lar.

    sector: yalnızca bu GICS sektörü.
    exclude_sectors: bu sektörler hariç (Stage A: Financials/Utilities/Real Estate).
    """
    sql = "SELECT ticker FROM companies WHERE status = 'active'"
    params: list = []
    if sector is not None:
        sql += " AND gics_sector = ?"
        params.append(sector)
    if exclude_sectors:
        placeholders = ",".join(["?"] * len(exclude_sectors))
        sql += f" AND gics_sector NOT IN ({placeholders})"
        params.extend(exclude_sectors)
    sql += " ORDER BY ticker"
    rows = conn.execute(sql, params).fetchall()
    return [r["ticker"] for r in rows]
