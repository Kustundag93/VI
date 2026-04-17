"""refresh_session context manager testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.scheduler.refresh_log import refresh_session


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def test_success_writes_success_row():
    conn = _temp_db()
    with refresh_session(conn, "fred") as state:
        state.records_updated = 42

    row = conn.execute("SELECT * FROM refresh_log").fetchone()
    assert row["dataset"] == "fred"
    assert row["status"] == "success"
    assert row["records_updated"] == 42
    assert row["finished_at"] is not None
    assert row["error_message"] is None


def test_exception_writes_failed_row_and_reraises():
    conn = _temp_db()
    with pytest.raises(RuntimeError, match="boom"):
        with refresh_session(conn, "prices"):
            raise RuntimeError("boom")

    row = conn.execute("SELECT * FROM refresh_log").fetchone()
    assert row["dataset"] == "prices"
    assert row["status"] == "failed"
    assert "boom" in row["error_message"]
    assert row["finished_at"] is not None


def test_running_status_before_completion():
    conn = _temp_db()
    with refresh_session(conn, "damodaran") as state:
        # Ortada kontrol et — session henüz finalize olmadı
        row = conn.execute(
            "SELECT status, finished_at FROM refresh_log WHERE refresh_id = ?",
            (state.refresh_id,),
        ).fetchone()
        assert row["status"] == "running"
        assert row["finished_at"] is None


def test_multiple_sessions_get_distinct_ids():
    conn = _temp_db()
    with refresh_session(conn, "a") as s1:
        pass
    with refresh_session(conn, "b") as s2:
        pass
    assert s1.refresh_id != s2.refresh_id


def test_long_error_is_truncated():
    conn = _temp_db()
    long_msg = "x" * 1000
    with pytest.raises(RuntimeError):
        with refresh_session(conn, "x"):
            raise RuntimeError(long_msg)

    row = conn.execute("SELECT error_message FROM refresh_log").fetchone()
    assert len(row["error_message"]) <= 500
