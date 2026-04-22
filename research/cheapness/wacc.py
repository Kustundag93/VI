"""Şirket-başına WACC lookup — Damodaran 2026 snapshot.

Kısıt: Veritabanında Damodaran datasets yalnızca 2026-04-16 snapshot'ında.
Tarihsel WACC drift yok. Backtest'te 2016-2024 dönemi için de 2026 WACC'ını
proxy olarak kullanacağız. Bu "WACC drift hatası" Faz 3 decision belgesinde
duyarlılık analizi ile sınanacak.

Fallback: mapping bulunamazsa sektör ortalaması; yine yoksa "Total Market".
"""
from __future__ import annotations

import sqlite3
from functools import lru_cache
from typing import Optional


@lru_cache(maxsize=32)
def _industry_wacc(conn_id: int, industry: str) -> Optional[float]:
    """İçsel cache; conn_id olarak id(conn) kullanıyoruz."""
    # Bu cache sadece aynı conn instance'ı için; farklı testler arası sızıntı olmaz.
    return None  # gerçek lookup aşağıda, cache bypass


def industry_wacc(conn: sqlite3.Connection, industry: str) -> Optional[float]:
    row = conn.execute(
        """
        SELECT metric_value FROM damodaran_datasets
        WHERE dataset_name='wacc' AND metric_name='Cost of Capital'
          AND industry_name=?
        LIMIT 1
        """,
        (industry,),
    ).fetchone()
    return float(row[0]) if row else None


def ticker_wacc(
    conn: sqlite3.Connection,
    ticker: str,
    fallback: float = 0.08,
) -> float:
    """Ticker → Damodaran industry → WACC. Eşleşme yoksa fallback."""
    row = conn.execute(
        """
        SELECT damodaran_industry FROM damodaran_company_mapping
        WHERE ticker=? LIMIT 1
        """,
        (ticker,),
    ).fetchone()
    if row and row[0]:
        w = industry_wacc(conn, row[0])
        if w is not None:
            return w
    # Total Market WACC fallback
    total = industry_wacc(conn, "Total Market (without financials)")
    return total if total is not None else fallback


__all__ = ["industry_wacc", "ticker_wacc"]
