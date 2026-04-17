"""refresh_log tablosu için context manager.

Her `refresh_session` tek bir dataset refresh'i için:
  - INSERT'te başlangıç kaydı (status='running')
  - Başarıyla biterse status='success' + records_updated
  - Exception atarsa status='failed' + error_message, exception re-raise edilir
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterator


@dataclass
class RefreshState:
    """Context içinde doldurulur. records_updated burada set edilir."""
    refresh_id: int
    dataset: str
    records_updated: int = 0


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def refresh_session(
    conn: sqlite3.Connection,
    dataset: str,
) -> Iterator[RefreshState]:
    """Dataset refresh'ini refresh_log tablosuna kaydeder.

    Kullanım:
        with refresh_session(conn, "fred") as state:
            n = fred.refresh_all(conn)
            state.records_updated = sum(v for v in n.values() if v > 0)
    """
    cur = conn.execute(
        """
        INSERT INTO refresh_log (dataset, started_at, status)
        VALUES (?, ?, 'running')
        """,
        (dataset, _now_iso()),
    )
    refresh_id = cur.lastrowid
    conn.commit()

    state = RefreshState(refresh_id=refresh_id, dataset=dataset)
    try:
        yield state
    except Exception as exc:
        conn.execute(
            """
            UPDATE refresh_log
            SET finished_at = ?, status = 'failed',
                records_updated = ?, error_message = ?
            WHERE refresh_id = ?
            """,
            (_now_iso(), state.records_updated, str(exc)[:500], refresh_id),
        )
        conn.commit()
        raise
    else:
        conn.execute(
            """
            UPDATE refresh_log
            SET finished_at = ?, status = 'success',
                records_updated = ?, error_message = NULL
            WHERE refresh_id = ?
            """,
            (_now_iso(), state.records_updated, refresh_id),
        )
        conn.commit()
