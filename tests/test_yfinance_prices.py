"""yfinance price collector testleri — gerçek ağ çağrısı yok; fetcher inject edilir."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from vi.collectors.rate_limit import RateLimiter
from vi.collectors.yfinance_prices import (
    _as_float, _as_int, _df_to_rows, _start_date_for,
    collect_all, collect_ticker, latest_trade_date, upsert_prices,
)
from vi.db.schema import SCHEMA_SQL


def _no_wait() -> RateLimiter:
    return RateLimiter(10.0, clock=lambda: 9e9, sleep=lambda _: None)


def _sample_df(rows):
    """rows = list of (date_str, open, high, low, close, adj_close, volume)"""
    data = {
        "Open": [r[1] for r in rows],
        "High": [r[2] for r in rows],
        "Low": [r[3] for r in rows],
        "Close": [r[4] for r in rows],
        "Adj Close": [r[5] for r in rows],
        "Volume": [r[6] for r in rows],
    }
    idx = pd.DatetimeIndex([r[0] for r in rows])
    return pd.DataFrame(data, index=idx)


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def test_as_float_handles_nan_none_and_numeric():
    assert _as_float(None) is None
    assert _as_float(float("nan")) is None
    assert _as_float("not-a-number") is None
    assert _as_float(1.5) == 1.5
    assert _as_float("2.25") == 2.25


def test_as_int_handles_nan():
    assert _as_int(None) is None
    assert _as_int(float("nan")) is None
    assert _as_int(12345) == 12345
    assert _as_int(12345.7) == 12345


def test_df_to_rows_converts_correctly():
    df = _sample_df([
        ("2024-01-02", 100.0, 105.0, 99.0, 103.0, 102.5, 1_000_000),
        ("2024-01-03", 103.5, 106.0, 102.0, 104.0, 103.5, 1_200_000),
    ])
    rows = _df_to_rows("AAPL", df)
    assert len(rows) == 2
    assert rows[0] == (
        "AAPL", "2024-01-02", 100.0, 105.0, 99.0, 103.0, 102.5, 1_000_000,
    )


def test_upsert_writes_rows():
    conn = _temp_db()
    rows = [
        ("AAPL", "2024-01-02", 100.0, 105.0, 99.0, 103.0, 102.5, 1_000_000),
        ("AAPL", "2024-01-03", 103.0, 106.0, 102.0, 104.0, 103.5, 1_200_000),
    ]
    n = upsert_prices(conn, rows)
    assert n == 2
    stored = conn.execute(
        "SELECT trade_date, close, adj_close FROM prices ORDER BY trade_date"
    ).fetchall()
    assert [r["trade_date"] for r in stored] == ["2024-01-02", "2024-01-03"]
    assert stored[0]["adj_close"] == 102.5


def test_upsert_replaces_on_conflict():
    conn = _temp_db()
    upsert_prices(conn, [
        ("AAPL", "2024-01-02", 100.0, 105.0, 99.0, 103.0, 102.5, 1_000_000),
    ])
    upsert_prices(conn, [
        ("AAPL", "2024-01-02", 101.0, 106.0, 100.0, 104.0, 103.5, 1_100_000),
    ])
    row = conn.execute("SELECT close FROM prices WHERE trade_date='2024-01-02'").fetchone()
    assert row["close"] == 104.0


def test_upsert_filters_all_none_rows():
    conn = _temp_db()
    rows = [
        ("AAPL", "2024-01-02", None, None, None, None, None, 0),   # all prices None
        ("AAPL", "2024-01-03", 100.0, 101.0, 99.0, 100.5, 100.3, 500),
    ]
    n = upsert_prices(conn, rows)
    assert n == 1
    stored = conn.execute("SELECT trade_date FROM prices").fetchall()
    assert [r["trade_date"] for r in stored] == ["2024-01-03"]


def test_latest_trade_date_returns_max():
    conn = _temp_db()
    assert latest_trade_date(conn, "AAPL") is None
    upsert_prices(conn, [
        ("AAPL", "2024-01-02", 100.0, 101.0, 99.0, 100.5, 100.3, 500),
        ("AAPL", "2024-01-10", 105.0, 106.0, 104.0, 105.5, 105.3, 600),
        ("AAPL", "2024-01-05", 102.0, 103.0, 101.0, 102.5, 102.3, 550),
    ])
    assert latest_trade_date(conn, "AAPL") == "2024-01-10"


def test_start_date_incremental_advances_one_day():
    conn = _temp_db()
    upsert_prices(conn, [
        ("AAPL", "2024-06-15", 100.0, 101.0, 99.0, 100.5, 100.3, 500),
    ])
    start = _start_date_for(conn, "AAPL", years=10, incremental=True)
    assert start == "2024-06-16"


def test_start_date_full_uses_years():
    conn = _temp_db()
    start = _start_date_for(conn, "AAPL", years=2, incremental=False)
    # ~2 yıl geri
    today = datetime.now(timezone.utc).date()
    expected_floor = (today - timedelta(days=int(365.25 * 2) + 2)).isoformat()
    expected_ceiling = (today - timedelta(days=int(365.25 * 2) - 2)).isoformat()
    assert expected_floor <= start <= expected_ceiling


def test_collect_ticker_end_to_end():
    conn = _temp_db()
    captured = {}

    def fake_fetcher(ticker, start, end):
        captured["ticker"] = ticker
        captured["start"] = start
        return _sample_df([
            ("2024-01-02", 100.0, 105.0, 99.0, 103.0, 102.5, 1_000_000),
            ("2024-01-03", 103.0, 106.0, 102.0, 104.0, 103.5, 1_200_000),
        ])

    n = collect_ticker(
        "AAPL", conn,
        fetcher=fake_fetcher, rate_limiter=_no_wait(), incremental=False,
    )
    assert n == 2
    assert captured["ticker"] == "AAPL"
    assert conn.execute("SELECT COUNT(*) c FROM prices").fetchone()["c"] == 2


def test_collect_ticker_incremental_passes_last_date_plus_one():
    conn = _temp_db()
    upsert_prices(conn, [("AAPL", "2024-06-15", 100.0, 101.0, 99.0, 100.5, 100.3, 500)])

    seen = {}

    def fake_fetcher(ticker, start, end):
        seen["start"] = start
        return _sample_df([])

    collect_ticker(
        "AAPL", conn,
        fetcher=fake_fetcher, rate_limiter=_no_wait(), incremental=True,
    )
    assert seen["start"] == "2024-06-16"


def test_collect_ticker_handles_empty_df():
    conn = _temp_db()
    n = collect_ticker(
        "AAPL", conn,
        fetcher=lambda t, s, e: pd.DataFrame(),
        rate_limiter=_no_wait(), incremental=False,
    )
    assert n == 0


def test_collect_all_continues_on_error():
    conn = _temp_db()
    calls = []

    def flaky_fetcher(ticker, start, end):
        calls.append(ticker)
        if ticker == "BAD":
            raise RuntimeError("yfinance blocked")
        return _sample_df([
            ("2024-01-02", 100.0, 101.0, 99.0, 100.5, 100.3, 500),
        ])

    results = collect_all(
        conn, ["AAPL", "BAD", "MSFT"],
        fetcher=flaky_fetcher, rate_limiter=_no_wait(),
    )
    assert results == {"AAPL": 1, "BAD": -1, "MSFT": 1}
    assert calls == ["AAPL", "BAD", "MSFT"]
