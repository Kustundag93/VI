"""company_metrics tablosu erişimi — Piotroski, Beneish, ROC, ROIC."""
from __future__ import annotations

import sqlite3
from typing import Optional


def get_metric(
    conn: sqlite3.Connection,
    ticker: str,
    metric_name: str,
    fiscal_year: int,
) -> Optional[float]:
    """Tek bir (ticker, metric, year) için değer; yoksa None."""
    row = conn.execute(
        """SELECT value FROM company_metrics
           WHERE ticker = ? AND metric_name = ? AND fiscal_year = ?""",
        (ticker.upper(), metric_name, fiscal_year),
    ).fetchone()
    if row is None or row["value"] is None:
        return None
    return float(row["value"])


def get_metric_series(
    conn: sqlite3.Connection,
    ticker: str,
    metric_name: str,
    *,
    from_year: Optional[int] = None,
    to_year: Optional[int] = None,
) -> dict[int, float]:
    """Bir metrik için yıllık seri: {fiscal_year: value}."""
    sql = """SELECT fiscal_year, value FROM company_metrics
             WHERE ticker = ? AND metric_name = ?"""
    params: list = [ticker.upper(), metric_name]
    if from_year is not None:
        sql += " AND fiscal_year >= ?"
        params.append(from_year)
    if to_year is not None:
        sql += " AND fiscal_year <= ?"
        params.append(to_year)
    sql += " ORDER BY fiscal_year"
    rows = conn.execute(sql, params).fetchall()
    return {int(r["fiscal_year"]): float(r["value"]) for r in rows if r["value"] is not None}


# --- Convenience wrappers (yaygın kullanım için isimli API) ----------------

def get_piotroski_fscore(
    conn: sqlite3.Connection, ticker: str, fiscal_year: int,
) -> Optional[int]:
    """Piotroski F-Score (0-9). Bulunamazsa None."""
    v = get_metric(conn, ticker, "piotroski_fscore", fiscal_year)
    return int(v) if v is not None else None


def get_beneish_m_score(
    conn: sqlite3.Connection, ticker: str, fiscal_year: int,
) -> Optional[float]:
    """Beneish M-Score. Manipülasyon eşiği: M > -1.49."""
    return get_metric(conn, ticker, "beneish_m_score", fiscal_year)


def get_roc_greenblatt(
    conn: sqlite3.Connection, ticker: str, fiscal_year: int,
) -> Optional[float]:
    """Greenblatt ROC = EBIT / (NWC + Net Fixed Assets)."""
    return get_metric(conn, ticker, "roc_greenblatt", fiscal_year)


def get_roic_classical(
    conn: sqlite3.Connection, ticker: str, fiscal_year: int,
) -> Optional[float]:
    """Klasik ROIC = NOPAT / Avg Invested Capital."""
    return get_metric(conn, ticker, "roic_classical", fiscal_year)
