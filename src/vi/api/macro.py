"""macro_series tablosu erişimi (FRED + CAPE)."""
from __future__ import annotations

import sqlite3
from typing import Optional


def get_macro(
    conn: sqlite3.Connection,
    series_id: str,
    observation_date: str,
) -> Optional[float]:
    """Belirli tarihte seri değeri. Observation yoksa None.

    observation_date: 'yyyy-mm-dd'.
    """
    row = conn.execute(
        """SELECT value FROM macro_series
           WHERE series_id = ? AND observation_date = ?""",
        (series_id, observation_date),
    ).fetchone()
    if row is None or row["value"] is None:
        return None
    return float(row["value"])


def get_macro_latest(
    conn: sqlite3.Connection,
    series_id: str,
) -> Optional[tuple[str, float]]:
    """En son (observation_date, value) — veya None."""
    row = conn.execute(
        """SELECT observation_date, value FROM macro_series
           WHERE series_id = ? AND value IS NOT NULL
           ORDER BY observation_date DESC LIMIT 1""",
        (series_id,),
    ).fetchone()
    if row is None:
        return None
    return (row["observation_date"], float(row["value"]))


def get_macro_series(
    conn: sqlite3.Connection,
    series_id: str,
    *,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
) -> dict[str, float]:
    """Tarih aralığında {date: value}."""
    sql = """SELECT observation_date, value FROM macro_series
             WHERE series_id = ? AND value IS NOT NULL"""
    params: list = [series_id]
    if from_date:
        sql += " AND observation_date >= ?"
        params.append(from_date)
    if to_date:
        sql += " AND observation_date <= ?"
        params.append(to_date)
    sql += " ORDER BY observation_date"
    rows = conn.execute(sql, params).fetchall()
    return {r["observation_date"]: float(r["value"]) for r in rows}
