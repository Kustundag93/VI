"""PM market_data collector testleri — gerçek HTTP yok, fetcher inject edilir."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pandas as pd

from vi.collectors.market_data import (
    DEFENSIVE_SECTORS,
    CYCLICAL_SECTORS,
    FORWARD_PE_TICKERS,
    SECTOR_ETFS,
    refresh_earnings_calendar,
    refresh_forward_pe,
    refresh_vix_term,
)
from vi.collectors.rate_limit import RateLimiter

from _helpers import make_temp_db as _temp_db


NOW = datetime(2026, 4, 18, 12, 0, tzinfo=timezone.utc)
_FAST_LIMITER = RateLimiter(calls_per_second=1000.0)


# --- Sabitler -----------------------------------------------------------

def test_sector_etfs_covers_11_gics_sectors():
    assert len(SECTOR_ETFS) == 11
    # Defensive/cyclical listeler SECTOR_ETFS alt kümesi
    assert set(DEFENSIVE_SECTORS).issubset(set(SECTOR_ETFS))
    assert set(CYCLICAL_SECTORS).issubset(set(SECTOR_ETFS))


def test_forward_pe_tickers_includes_spy_and_sectors():
    assert "SPY" in FORWARD_PE_TICKERS
    for etf in SECTOR_ETFS:
        assert etf in FORWARD_PE_TICKERS


# --- VIX term structure -------------------------------------------------

def test_refresh_vix_term_writes_macro_series():
    conn = _temp_db()
    # yfinance history taklit: DataFrame close değerleriyle
    idx = pd.DatetimeIndex(["2026-04-15", "2026-04-16", "2026-04-17"])
    df = pd.DataFrame({"Close": [19.2, 18.8, 18.5]}, index=idx)

    def _fetcher(ticker, period):
        assert ticker == "^VIX3M"
        return df

    n = refresh_vix_term(conn, fetcher=_fetcher, rate_limiter=_FAST_LIMITER)
    assert n == 3
    rows = conn.execute(
        "SELECT observation_date, value FROM macro_series "
        "WHERE series_id='VIX3M' ORDER BY observation_date"
    ).fetchall()
    assert [r["observation_date"] for r in rows] == [
        "2026-04-15", "2026-04-16", "2026-04-17",
    ]
    assert rows[-1]["value"] == 18.5


def test_refresh_vix_term_skips_nan_close():
    conn = _temp_db()
    idx = pd.DatetimeIndex(["2026-04-15", "2026-04-16"])
    df = pd.DataFrame({"Close": [float("nan"), 19.0]}, index=idx)

    def _fetcher(ticker, period):
        return df

    n = refresh_vix_term(conn, fetcher=_fetcher, rate_limiter=_FAST_LIMITER)
    assert n == 1
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM macro_series WHERE series_id='VIX3M'"
    ).fetchone()
    assert row["c"] == 1


def test_refresh_vix_term_returns_zero_on_empty():
    conn = _temp_db()

    def _fetcher(ticker, period):
        return pd.DataFrame()

    n = refresh_vix_term(conn, fetcher=_fetcher, rate_limiter=_FAST_LIMITER)
    assert n == 0


def test_refresh_vix_term_graceful_degrade_on_fetcher_error():
    conn = _temp_db()

    def _boom(ticker, period):
        raise RuntimeError("yfinance down")

    # Exception atmamalı; 0 dönmeli
    n = refresh_vix_term(conn, fetcher=_boom, rate_limiter=_FAST_LIMITER)
    assert n == 0


# --- Forward P/E --------------------------------------------------------

def test_refresh_forward_pe_writes_metrics():
    conn = _temp_db()
    fake_info = {
        "SPY":  {"forwardPE": 21.3, "trailingPE": 24.1, "forwardEps": 22.5},
        "XLK":  {"forwardPE": 28.2, "trailingPE": 30.5},
    }

    def _fetcher(t):
        return fake_info.get(t, {})

    results = refresh_forward_pe(
        conn, tickers=["SPY", "XLK"],
        fetcher=_fetcher, rate_limiter=_FAST_LIMITER, now=NOW,
    )
    assert results == {"SPY": 3, "XLK": 2}

    spy_pe = conn.execute(
        "SELECT value FROM equity_forward_metrics "
        "WHERE ticker='SPY' AND metric_name='forward_pe'"
    ).fetchone()
    assert spy_pe["value"] == 21.3

    xlk_fwd_eps = conn.execute(
        "SELECT COUNT(*) AS c FROM equity_forward_metrics "
        "WHERE ticker='XLK' AND metric_name='forward_eps'"
    ).fetchone()
    assert xlk_fwd_eps["c"] == 0  # fake_info'da yok


def test_refresh_forward_pe_skips_missing_keys():
    conn = _temp_db()

    def _fetcher(t):
        return {}   # boş info

    results = refresh_forward_pe(
        conn, tickers=["SPY"],
        fetcher=_fetcher, rate_limiter=_FAST_LIMITER, now=NOW,
    )
    assert results["SPY"] == 0


def test_refresh_forward_pe_graceful_on_fetcher_error():
    conn = _temp_db()

    def _boom(t):
        raise RuntimeError("yf down")

    results = refresh_forward_pe(
        conn, tickers=["SPY"],
        fetcher=_boom, rate_limiter=_FAST_LIMITER, now=NOW,
    )
    assert results["SPY"] == -1


# --- Earnings calendar --------------------------------------------------

def test_refresh_earnings_calendar_dict_format():
    """yfinance modern: .calendar dict döner."""
    from datetime import date
    conn = _temp_db()

    def _fetcher(t):
        return {"Earnings Date": [date(2026, 5, 2), date(2026, 5, 3)]}

    results = refresh_earnings_calendar(
        conn, tickers=["AAPL", "MSFT"],
        fetcher=_fetcher, rate_limiter=_FAST_LIMITER, now=NOW,
    )
    assert results == {"AAPL": "2026-05-02", "MSFT": "2026-05-02"}

    row = conn.execute(
        "SELECT next_earnings_date FROM earnings_calendar WHERE ticker='AAPL'"
    ).fetchone()
    assert row["next_earnings_date"] == "2026-05-02"


def test_refresh_earnings_calendar_none_when_no_date():
    conn = _temp_db()

    def _fetcher(t):
        return {}   # Earnings Date yok

    results = refresh_earnings_calendar(
        conn, tickers=["XYZ"],
        fetcher=_fetcher, rate_limiter=_FAST_LIMITER, now=NOW,
    )
    assert results["XYZ"] is None
    row = conn.execute(
        "SELECT next_earnings_date FROM earnings_calendar WHERE ticker='XYZ'"
    ).fetchone()
    assert row["next_earnings_date"] is None


def test_refresh_earnings_calendar_dataframe_format():
    """yfinance legacy: .calendar DataFrame döner (tek satır 'Earnings Date', çok kolon)."""
    from datetime import date
    conn = _temp_db()

    def _fetcher(t):
        # Real legacy: one row per metric, columns for multiple upcoming dates
        df = pd.DataFrame(
            [[date(2026, 5, 15), date(2026, 5, 16)]],
            index=["Earnings Date"], columns=[0, 1],
        )
        return df

    results = refresh_earnings_calendar(
        conn, tickers=["T1"],
        fetcher=_fetcher, rate_limiter=_FAST_LIMITER, now=NOW,
    )
    assert results["T1"] == "2026-05-15"
