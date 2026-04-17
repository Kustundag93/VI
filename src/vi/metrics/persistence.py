"""Metric → SQLite persistence layer.

company_metrics tablosu flat format: (ticker, fiscal_year, metric_name, value).
Her metric ailesi hem toplam skoru hem sub-component'leri ayrı satır yazar —
debug edilebilirlik önemli (Bölüm 12.3 backfill/rekalibrasyon için).

Naming convention:
  - piotroski_fscore, piotroski_f_roa, ..., piotroski_f_dturn
  - beneish_m_score, beneish_dsri, beneish_gmi, ..., beneish_tata
  - roc_greenblatt, roc_ebit, roc_nwc, roc_net_fixed
  - roic_classical, roic_nopat, roic_avg_ic, roic_effective_tax_rate
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Iterable

from vi.metrics.beneish import BeneishResult
from vi.metrics.greenblatt import GreenblattResult, RoicResult
from vi.metrics.piotroski import PiotroskiResult


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write_rows(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: int,
    metric_values: Iterable[tuple[str, float]],
) -> int:
    now = _now_iso()
    rows = [
        (ticker, fiscal_year, name, float(value), now)
        for name, value in metric_values
        if value is not None
    ]
    if not rows:
        return 0
    conn.executemany(
        """
        INSERT OR REPLACE INTO company_metrics
            (ticker, fiscal_year, metric_name, value, computed_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        rows,
    )
    return len(rows)


def upsert_piotroski(conn: sqlite3.Connection, ticker: str, result: PiotroskiResult) -> int:
    values: list[tuple[str, float]] = [("piotroski_fscore", float(result.total))]
    values.extend((f"piotroski_{k}", float(v)) for k, v in result.components.items())
    return _write_rows(conn, ticker, result.fiscal_year, values)


def upsert_beneish(conn: sqlite3.Connection, ticker: str, result: BeneishResult) -> int:
    values: list[tuple[str, float]] = [("beneish_m_score", result.m_score)]
    values.extend((f"beneish_{k}", v) for k, v in result.indices.items())
    return _write_rows(conn, ticker, result.fiscal_year, values)


def upsert_greenblatt(conn: sqlite3.Connection, ticker: str, result: GreenblattResult) -> int:
    values = [
        ("roc_greenblatt", result.roc),
        ("roc_ebit", result.ebit),
        ("roc_nwc", result.nwc),
        ("roc_net_fixed", result.net_fixed_assets),
    ]
    return _write_rows(conn, ticker, result.fiscal_year, values)


def upsert_roic(conn: sqlite3.Connection, ticker: str, result: RoicResult) -> int:
    values = [
        ("roic_classical", result.roic),
        ("roic_nopat", result.nopat),
        ("roic_avg_ic", result.avg_invested_capital),
        ("roic_effective_tax_rate", result.effective_tax_rate),
    ]
    return _write_rows(conn, ticker, result.fiscal_year, values)


def upsert_company_metrics(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    piotroski: PiotroskiResult | None = None,
    beneish: BeneishResult | None = None,
    greenblatt: GreenblattResult | None = None,
    roic: RoicResult | None = None,
) -> int:
    total = 0
    if piotroski is not None:
        total += upsert_piotroski(conn, ticker, piotroski)
    if beneish is not None:
        total += upsert_beneish(conn, ticker, beneish)
    if greenblatt is not None:
        total += upsert_greenblatt(conn, ticker, greenblatt)
    if roic is not None:
        total += upsert_roic(conn, ticker, roic)
    return total
