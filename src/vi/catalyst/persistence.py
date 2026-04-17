"""Catalyst persistence (catalysts tablosu)."""
from __future__ import annotations

import sqlite3
from typing import Optional

from vi.catalyst.schema import STATUSES, Catalyst


def save_catalyst(
    conn: sqlite3.Connection,
    c: Catalyst,
    *,
    commit: bool = True,
) -> int:
    """Yeni catalyst kaydeder veya mevcut bir catalyst_id varsa upsert eder.

    Yeni kayıt için catalyst_id None bırakılır (autoincrement atanır).
    Return: catalyst_id (atanmış veya verilmiş).
    """
    if c.catalyst_id is None:
        cur = conn.execute(
            """INSERT INTO catalysts
                (ticker, catalyst_type, description, expected_timeline_months,
                 value_realization_mechanism, probability, invalidation_conditions,
                 status, created_date, resolved_date, outcome_notes, assessed_by)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                c.ticker, c.catalyst_type, c.description, c.expected_timeline_months,
                c.value_realization_mechanism, c.probability, c.invalidation_conditions,
                c.status, c.created_date, c.resolved_date, c.outcome_notes, c.assessed_by,
            ),
        )
        c.catalyst_id = cur.lastrowid
    else:
        conn.execute(
            """UPDATE catalysts
               SET ticker = ?, catalyst_type = ?, description = ?,
                   expected_timeline_months = ?, value_realization_mechanism = ?,
                   probability = ?, invalidation_conditions = ?,
                   status = ?, created_date = ?,
                   resolved_date = ?, outcome_notes = ?, assessed_by = ?
               WHERE catalyst_id = ?""",
            (
                c.ticker, c.catalyst_type, c.description, c.expected_timeline_months,
                c.value_realization_mechanism, c.probability, c.invalidation_conditions,
                c.status, c.created_date, c.resolved_date, c.outcome_notes, c.assessed_by,
                c.catalyst_id,
            ),
        )
    if commit:
        conn.commit()
    return c.catalyst_id   # type: ignore[return-value]


def _row_to_catalyst(row) -> Catalyst:
    return Catalyst(
        catalyst_id=row["catalyst_id"],
        ticker=row["ticker"],
        catalyst_type=row["catalyst_type"],
        description=row["description"] or "",
        expected_timeline_months=int(row["expected_timeline_months"]),
        value_realization_mechanism=row["value_realization_mechanism"] or "",
        probability=float(row["probability"]) if row["probability"] is not None else 0.0,
        invalidation_conditions=row["invalidation_conditions"] or "",
        status=row["status"] or "active",
        created_date=row["created_date"],
        resolved_date=row["resolved_date"],
        outcome_notes=row["outcome_notes"],
        assessed_by=row["assessed_by"] or "",
    )


def get_catalyst(
    conn: sqlite3.Connection, catalyst_id: int,
) -> Optional[Catalyst]:
    row = conn.execute(
        "SELECT * FROM catalysts WHERE catalyst_id = ?", (catalyst_id,),
    ).fetchone()
    return _row_to_catalyst(row) if row else None


def get_catalysts_for_ticker(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    status: Optional[str] = None,
) -> list[Catalyst]:
    sql = "SELECT * FROM catalysts WHERE ticker = ?"
    params: list = [ticker.upper()]
    if status:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY created_date DESC, catalyst_id DESC"
    return [_row_to_catalyst(r) for r in conn.execute(sql, params).fetchall()]


def get_active_catalysts(
    conn: sqlite3.Connection,
    ticker: Optional[str] = None,
) -> list[Catalyst]:
    sql = "SELECT * FROM catalysts WHERE status IN ('active', 'extended')"
    params: list = []
    if ticker is not None:
        sql += " AND ticker = ?"
        params.append(ticker.upper())
    sql += " ORDER BY ticker, created_date DESC"
    return [_row_to_catalyst(r) for r in conn.execute(sql, params).fetchall()]


def update_catalyst_status(
    conn: sqlite3.Connection,
    catalyst_id: int,
    new_status: str,
    *,
    resolved_date: Optional[str] = None,
    outcome_notes: Optional[str] = None,
    commit: bool = True,
) -> None:
    if new_status not in STATUSES:
        raise ValueError(f"new_status must be one of {STATUSES}")
    if new_status in ("realized", "invalidated") and not resolved_date:
        raise ValueError(f"status={new_status!r} için resolved_date gerekli")

    conn.execute(
        """UPDATE catalysts
           SET status = ?, resolved_date = ?, outcome_notes = COALESCE(?, outcome_notes)
           WHERE catalyst_id = ?""",
        (new_status, resolved_date, outcome_notes, catalyst_id),
    )
    if commit:
        conn.commit()
