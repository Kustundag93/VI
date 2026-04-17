"""Fundamentals read-view: SQLite → dict[concept, value]."""
from __future__ import annotations

import sqlite3
from typing import Optional


def get_annual_fundamentals(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: int,
) -> Optional[dict[str, float]]:
    """Tek bir (ticker, fiscal_year) için FY concept → value dict'i döner.

    Hiç satır yoksa None. Kısmi veri varsa da dict döner (eksik concept'ler
    çağıran tarafta dict.get ile kontrol edilir).
    """
    rows = conn.execute(
        """
        SELECT concept, value FROM fundamentals
        WHERE ticker = ? AND fiscal_year = ? AND fiscal_period = 'FY'
        """,
        (ticker, fiscal_year),
    ).fetchall()
    if not rows:
        return None
    return {row["concept"]: float(row["value"]) for row in rows if row["value"] is not None}


def available_fiscal_years(conn: sqlite3.Connection, ticker: str) -> list[int]:
    rows = conn.execute(
        """
        SELECT DISTINCT fiscal_year FROM fundamentals
        WHERE ticker = ? AND fiscal_period = 'FY'
        ORDER BY fiscal_year
        """,
        (ticker,),
    ).fetchall()
    return [int(r["fiscal_year"]) for r in rows]
