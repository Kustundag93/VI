"""Damodaran sektör verisi erişimi (Bölüm 6.6).

Ticker → damodaran_company_mapping → damodaran_datasets lookup zinciri.
"""
from __future__ import annotations

import sqlite3
from typing import Optional


def get_damodaran_industry(
    conn: sqlite3.Connection, ticker: str,
) -> Optional[str]:
    """Ticker için Damodaran industry adı. Mapping yoksa None."""
    row = conn.execute(
        """SELECT damodaran_industry FROM damodaran_company_mapping
           WHERE ticker = ?
           ORDER BY as_of_date DESC LIMIT 1""",
        (ticker.upper(),),
    ).fetchone()
    if row is not None and row["damodaran_industry"]:
        return row["damodaran_industry"]
    # Fallback: companies tablosunda pre-populated olabilir
    row = conn.execute(
        "SELECT damodaran_industry FROM companies WHERE ticker = ?",
        (ticker.upper(),),
    ).fetchone()
    return row["damodaran_industry"] if row else None


def get_sector_metric(
    conn: sqlite3.Connection,
    ticker: str,
    dataset_name: str,
    metric_name: str,
    *,
    as_of_date: Optional[str] = None,
) -> Optional[float]:
    """Ticker'ın sektörü için Damodaran metriği.

    dataset_name: "wacc", "pedata", "margin", "vebitda", ...
    metric_name:  "WACC", "Cost of Equity", "Gross Margin", ...
    as_of_date: belirli snapshot. None → en son.
    """
    industry = get_damodaran_industry(conn, ticker)
    if industry is None:
        return None

    sql = """SELECT metric_value FROM damodaran_datasets
             WHERE dataset_name = ? AND industry_name = ? AND metric_name = ?"""
    params: list = [dataset_name, industry, metric_name]
    if as_of_date is not None:
        sql += " AND as_of_date = ?"
        params.append(as_of_date)
    sql += " ORDER BY as_of_date DESC LIMIT 1"
    row = conn.execute(sql, params).fetchone()
    if row is None or row["metric_value"] is None:
        return None
    return float(row["metric_value"])


def get_sector_wacc(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    as_of_date: Optional[str] = None,
) -> Optional[float]:
    """Ticker sektörü için Damodaran WACC. Stage A filter: ROIC > WACC.

    Damodaran'ın WACC dosyasındaki standart kolon adı "Cost of Capital".
    Aynı anlamlı varyantlar sırayla denenir.
    """
    industry = get_damodaran_industry(conn, ticker)
    if industry is None:
        return None

    # Damodaran yıldan yıla kolon adını oynatır; olası varyantları dene.
    for metric_variant in ("Cost of Capital", "WACC", "Cost of Capital (local $)"):
        v = get_sector_metric(
            conn, ticker, "wacc", metric_variant, as_of_date=as_of_date,
        )
        if v is not None:
            return v
    return None
