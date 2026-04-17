"""Universe (S&P 500) collector testleri."""
from __future__ import annotations

import sqlite3
from datetime import date

import pandas as pd

from vi.collectors.universe import upsert_universe
from vi.db.schema import SCHEMA_SQL


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _sample_df(rows):
    return pd.DataFrame(rows, columns=[
        "Symbol", "Security", "GICS Sector", "GICS Sub-Industry",
        "Headquarters Location", "Date added", "CIK", "Founded",
    ])


def test_first_load_marks_additions():
    conn = _temp_db()
    df = _sample_df([
        ["AAPL", "Apple Inc.", "Information Technology", "Technology Hardware", "Cupertino, CA", "1982-11-30", 320193, "1977"],
        ["MSFT", "Microsoft", "Information Technology", "Systems Software", "Redmond, WA", "1994-06-01", 789019, "1975"],
    ])
    diff = upsert_universe(conn, df, event_date=date(2026, 4, 17))
    assert set(diff.added) == {"AAPL", "MSFT"}
    assert diff.removed == []

    rows = conn.execute("SELECT ticker, cik, status FROM companies ORDER BY ticker").fetchall()
    assert [r["ticker"] for r in rows] == ["AAPL", "MSFT"]
    assert rows[0]["cik"] == "0000320193"  # 10-haneli zero-pad
    assert all(r["status"] == "active" for r in rows)


def test_second_load_detects_deletion():
    conn = _temp_db()
    initial = _sample_df([
        ["AAPL", "Apple Inc.", "IT", "HW", "", "", 320193, ""],
        ["XYZ", "Delisted Co.", "IT", "HW", "", "", 111, ""],
    ])
    upsert_universe(conn, initial, event_date=date(2026, 4, 10))

    updated = _sample_df([
        ["AAPL", "Apple Inc.", "IT", "HW", "", "", 320193, ""],
        # XYZ çıkarıldı
    ])
    diff = upsert_universe(conn, updated, event_date=date(2026, 4, 17))
    assert diff.added == []
    assert diff.removed == ["XYZ"]

    status_xyz = conn.execute(
        "SELECT status FROM companies WHERE ticker='XYZ'"
    ).fetchone()["status"]
    assert status_xyz == "removed"

    # universe_changes log'u yazılmış olmalı
    changes = conn.execute(
        "SELECT ticker, action FROM universe_changes ORDER BY event_date, action, ticker"
    ).fetchall()
    actions_by_ticker = {(c["ticker"], c["action"]) for c in changes}
    assert ("XYZ", "added") in actions_by_ticker       # ilk yüklemede
    assert ("XYZ", "removed") in actions_by_ticker     # ikincide


def test_reinstatement_flips_status_to_active():
    conn = _temp_db()
    upsert_universe(
        conn,
        _sample_df([["AAPL", "Apple", "IT", "HW", "", "", 320193, ""]]),
        event_date=date(2026, 1, 1),
    )
    # Çıkar
    upsert_universe(conn, _sample_df([]), event_date=date(2026, 2, 1))
    assert conn.execute(
        "SELECT status FROM companies WHERE ticker='AAPL'"
    ).fetchone()["status"] == "removed"

    # Tekrar ekle
    diff = upsert_universe(
        conn,
        _sample_df([["AAPL", "Apple", "IT", "HW", "", "", 320193, ""]]),
        event_date=date(2026, 3, 1),
    )
    assert "AAPL" in diff.added
    assert conn.execute(
        "SELECT status FROM companies WHERE ticker='AAPL'"
    ).fetchone()["status"] == "active"


def test_missing_required_columns_raises():
    import pytest
    conn = _temp_db()
    bad = pd.DataFrame([["AAPL"]], columns=["Symbol"])  # sector yok
    with pytest.raises(ValueError):
        upsert_universe(conn, bad)


def test_cik_zero_pad_handles_missing():
    conn = _temp_db()
    df = _sample_df([
        ["NOCIK", "No CIK", "IT", "HW", "", "", None, ""],
    ])
    upsert_universe(conn, df)
    row = conn.execute("SELECT cik FROM companies WHERE ticker='NOCIK'").fetchone()
    assert row["cik"] is None
