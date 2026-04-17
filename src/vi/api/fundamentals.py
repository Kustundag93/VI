"""Fundamentals tablosu erişimi (23 logical concept × fiscal year)."""
from __future__ import annotations

import sqlite3
from typing import Optional


def get_fundamental(
    conn: sqlite3.Connection,
    ticker: str,
    concept: str,
    fiscal_year: int,
    *,
    period: str = "FY",
) -> Optional[float]:
    """Tek bir (ticker, concept, year) için değer; yoksa None.

    concept örn: "revenue", "net_income", "total_assets", "ebit"...
    period: "FY" | "Q1" | "Q2" | "Q3".
    """
    row = conn.execute(
        """SELECT value FROM fundamentals
           WHERE ticker = ? AND concept = ?
             AND fiscal_year = ? AND fiscal_period = ?""",
        (ticker.upper(), concept, fiscal_year, period),
    ).fetchone()
    if row is None or row["value"] is None:
        return None
    return float(row["value"])


def get_annual_fundamentals(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: int,
) -> dict[str, float]:
    """Tek yıl için {concept: value} sözlüğü (FY period'ı).

    Hiç satır yoksa boş dict döner.
    """
    rows = conn.execute(
        """SELECT concept, value FROM fundamentals
           WHERE ticker = ? AND fiscal_year = ? AND fiscal_period = 'FY'""",
        (ticker.upper(), fiscal_year),
    ).fetchall()
    return {r["concept"]: float(r["value"]) for r in rows if r["value"] is not None}


def get_concept_series(
    conn: sqlite3.Connection,
    ticker: str,
    concept: str,
    *,
    period: str = "FY",
    from_year: Optional[int] = None,
    to_year: Optional[int] = None,
) -> dict[int, float]:
    """Bir concept için yıllık seri: {fiscal_year: value}.

    from_year / to_year: inclusive aralık filtresi.
    """
    sql = """SELECT fiscal_year, value FROM fundamentals
             WHERE ticker = ? AND concept = ? AND fiscal_period = ?"""
    params: list = [ticker.upper(), concept, period]
    if from_year is not None:
        sql += " AND fiscal_year >= ?"
        params.append(from_year)
    if to_year is not None:
        sql += " AND fiscal_year <= ?"
        params.append(to_year)
    sql += " ORDER BY fiscal_year"
    rows = conn.execute(sql, params).fetchall()
    return {int(r["fiscal_year"]): float(r["value"]) for r in rows if r["value"] is not None}
