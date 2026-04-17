"""get_data_freshness testleri."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from vi.db.schema import SCHEMA_SQL
from vi.scheduler.freshness import get_data_freshness
from vi.scheduler.refresh_log import refresh_session


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _insert_entry(conn, dataset, finished_at, status, error=None):
    conn.execute(
        """INSERT INTO refresh_log
           (dataset, started_at, finished_at, status, records_updated, error_message)
           VALUES (?, ?, ?, ?, 0, ?)""",
        (dataset, finished_at, finished_at, status, error),
    )
    conn.commit()


def test_empty_log_returns_empty_dict():
    conn = _temp_db()
    assert get_data_freshness(conn) == {}


def test_successful_run_not_stale():
    conn = _temp_db()
    now = datetime(2026, 4, 17, 10, 0, tzinfo=timezone.utc)
    _insert_entry(conn, "fred", (now.isoformat(timespec="seconds")), "success")

    result = get_data_freshness(conn, now=now)
    f = result["fred"]
    assert f.last_status == "success"
    assert f.is_stale is False
    assert f.age_hours == 0.0


def test_stale_detected_after_threshold():
    conn = _temp_db()
    now = datetime(2026, 4, 17, 10, 0, tzinfo=timezone.utc)
    # 15 gün öncesi
    old = datetime(2026, 4, 2, 10, 0, tzinfo=timezone.utc)
    _insert_entry(conn, "fred", old.isoformat(timespec="seconds"), "success")

    result = get_data_freshness(conn, now=now, stale_threshold_days=10.0)
    assert result["fred"].is_stale is True
    assert result["fred"].age_days > 10


def test_last_status_reflects_most_recent_attempt():
    conn = _temp_db()
    now = datetime(2026, 4, 17, 10, 0, tzinfo=timezone.utc)
    # Başarılı yükle
    _insert_entry(conn, "fred", "2026-04-16T09:00:00+00:00", "success")
    # Sonra başarısız
    _insert_entry(conn, "fred", "2026-04-17T09:00:00+00:00", "failed", error="boom")

    result = get_data_freshness(conn, now=now)
    f = result["fred"]
    assert f.last_status == "failed"
    # Ama last_success hala önceki başarıya işaret etsin
    assert f.last_success_at == "2026-04-16T09:00:00+00:00"


def test_never_successful_marks_stale():
    conn = _temp_db()
    now = datetime(2026, 4, 17, 10, 0, tzinfo=timezone.utc)
    _insert_entry(conn, "broken", "2026-04-17T09:00:00+00:00", "failed", error="x")

    result = get_data_freshness(conn, now=now)
    f = result["broken"]
    assert f.last_success_at is None
    assert f.age_days is None
    assert f.is_stale is True


def test_dataset_filter():
    conn = _temp_db()
    _insert_entry(conn, "fred", "2026-04-17T09:00:00+00:00", "success")
    _insert_entry(conn, "prices", "2026-04-17T09:00:00+00:00", "success")

    only_fred = get_data_freshness(conn, dataset="fred")
    assert list(only_fred.keys()) == ["fred"]


def test_integrates_with_refresh_session():
    conn = _temp_db()
    with refresh_session(conn, "universe") as s:
        s.records_updated = 503

    result = get_data_freshness(conn)
    assert "universe" in result
    assert result["universe"].last_status == "success"
