"""prices tablosu erişimi."""
from __future__ import annotations

import sqlite3
from typing import Optional


def get_latest_price(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    adjusted: bool = True,
) -> Optional[tuple[str, float]]:
    """En son (trade_date, close) — adjusted=True adj_close, False raw close."""
    col = "adj_close" if adjusted else "close"
    row = conn.execute(
        f"""SELECT trade_date, {col} AS price FROM prices
            WHERE ticker = ? AND {col} IS NOT NULL
            ORDER BY trade_date DESC LIMIT 1""",
        (ticker.upper(),),
    ).fetchone()
    if row is None:
        return None
    return (row["trade_date"], float(row["price"]))


def get_price(
    conn: sqlite3.Connection,
    ticker: str,
    trade_date: str,
    *,
    adjusted: bool = True,
) -> Optional[float]:
    """Belirli bir tarihteki close. trade_date: 'yyyy-mm-dd'."""
    col = "adj_close" if adjusted else "close"
    row = conn.execute(
        f"SELECT {col} AS price FROM prices WHERE ticker = ? AND trade_date = ?",
        (ticker.upper(), trade_date),
    ).fetchone()
    if row is None or row["price"] is None:
        return None
    return float(row["price"])


def get_price_series(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    adjusted: bool = True,
) -> dict[str, float]:
    """Tarih → close. from_date / to_date inclusive."""
    col = "adj_close" if adjusted else "close"
    sql = f"SELECT trade_date, {col} AS price FROM prices WHERE ticker = ? AND {col} IS NOT NULL"
    params: list = [ticker.upper()]
    if from_date:
        sql += " AND trade_date >= ?"
        params.append(from_date)
    if to_date:
        sql += " AND trade_date <= ?"
        params.append(to_date)
    sql += " ORDER BY trade_date"
    rows = conn.execute(sql, params).fetchall()
    return {r["trade_date"]: float(r["price"]) for r in rows}
