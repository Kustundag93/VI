"""Positions CRUD + thesis status propagation.

Pozisyon açıldığında thesis → 'acted_on'; kapandığında thesis → 'closed'.
"""
from __future__ import annotations

import sqlite3
from typing import Optional

from vi.portfolio.schema import Position, SELL_REASONS


def _row_to_position(row) -> Position:
    return Position(
        position_id=row["position_id"],
        ticker=row["ticker"],
        thesis_id=row["thesis_id"],
        entry_date=row["entry_date"],
        entry_price=float(row["entry_price"]),
        shares=float(row["shares"]),
        status=row["status"],
        exit_date=row["exit_date"],
        exit_price=float(row["exit_price"]) if row["exit_price"] is not None else None,
        realized_pnl=float(row["realized_pnl"]) if row["realized_pnl"] is not None else None,
        close_reason=row["close_reason"],
        notes=row["notes"] or "",
    )


def open_position(
    conn: sqlite3.Connection,
    *,
    ticker: str,
    entry_date: str,
    entry_price: float,
    shares: float,
    thesis_id: Optional[int] = None,
    notes: str = "",
    commit: bool = True,
) -> int:
    """Yeni pozisyon aç. Geçerli bir thesis_id verilirse thesis → 'acted_on'."""
    if entry_price <= 0:
        raise ValueError(f"entry_price > 0 olmalı, got {entry_price}")
    if shares <= 0:
        raise ValueError(f"shares > 0 olmalı, got {shares}")

    # Thesis doğrulaması (varsa)
    if thesis_id is not None:
        t_row = conn.execute(
            "SELECT status FROM theses WHERE thesis_id = ?", (thesis_id,),
        ).fetchone()
        if t_row is None:
            raise ValueError(f"thesis_id={thesis_id} bulunamadı")
        if t_row["status"] != "complete":
            raise ValueError(
                f"thesis_id={thesis_id} status={t_row['status']!r} (yalnızca 'complete' pozisyona dönüşebilir)"
            )

    cur = conn.execute(
        """INSERT INTO positions
            (ticker, thesis_id, entry_date, entry_price, shares, status, notes)
           VALUES (?, ?, ?, ?, ?, 'open', ?)""",
        (ticker.upper(), thesis_id, entry_date, entry_price, shares, notes),
    )
    position_id = cur.lastrowid

    # Thesis lifecycle propagate
    if thesis_id is not None:
        conn.execute(
            "UPDATE theses SET status = 'acted_on' WHERE thesis_id = ?",
            (thesis_id,),
        )

    if commit:
        conn.commit()
    return position_id   # type: ignore[return-value]


def close_position(
    conn: sqlite3.Connection,
    position_id: int,
    *,
    exit_date: str,
    exit_price: float,
    close_reason: str,
    notes: Optional[str] = None,
    commit: bool = True,
) -> None:
    if close_reason not in SELL_REASONS:
        raise ValueError(
            f"close_reason must be one of {SELL_REASONS}, got {close_reason!r}"
        )
    if exit_price <= 0:
        raise ValueError(f"exit_price > 0 olmalı, got {exit_price}")

    pos = get_position(conn, position_id)
    if pos is None:
        raise ValueError(f"position_id={position_id} bulunamadı")
    if not pos.is_open:
        raise ValueError(f"position_id={position_id} zaten kapalı")

    realized_pnl = (exit_price - pos.entry_price) * pos.shares

    conn.execute(
        """UPDATE positions
           SET status = 'closed',
               exit_date = ?,
               exit_price = ?,
               realized_pnl = ?,
               close_reason = ?,
               notes = COALESCE(?, notes)
           WHERE position_id = ?""",
        (exit_date, exit_price, realized_pnl, close_reason, notes, position_id),
    )

    # Thesis lifecycle: acted_on → closed
    if pos.thesis_id is not None:
        conn.execute(
            """UPDATE theses
               SET status = 'closed',
                   closed_date = ?,
                   closed_reason = COALESCE(?, closed_reason)
               WHERE thesis_id = ? AND status = 'acted_on'""",
            (exit_date, close_reason, pos.thesis_id),
        )

    if commit:
        conn.commit()


def get_position(
    conn: sqlite3.Connection, position_id: int,
) -> Optional[Position]:
    row = conn.execute(
        "SELECT * FROM positions WHERE position_id = ?", (position_id,),
    ).fetchone()
    return _row_to_position(row) if row else None


def get_positions_for_ticker(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    status: Optional[str] = None,
) -> list[Position]:
    sql = "SELECT * FROM positions WHERE ticker = ?"
    params: list = [ticker.upper()]
    if status is not None:
        if status not in ("open", "closed"):
            raise ValueError("status must be 'open' or 'closed'")
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY entry_date DESC, position_id DESC"
    return [_row_to_position(r) for r in conn.execute(sql, params).fetchall()]


def get_open_positions(conn: sqlite3.Connection) -> list[Position]:
    rows = conn.execute(
        "SELECT * FROM positions WHERE status = 'open' ORDER BY ticker"
    ).fetchall()
    return [_row_to_position(r) for r in rows]
