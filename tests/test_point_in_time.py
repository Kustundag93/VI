"""Point-in-time data access testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.backtest import (
    DEFAULT_FILING_LAG_DAYS, PointInTimeContext,
    active_tickers_at, visible_concept_series, visible_fundamental,
    visible_latest_price, visible_metric, visible_metric_series,
    visible_sec_events_since,
)
from vi.db.schema import SCHEMA_SQL


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _seed_fund(conn, ticker, year, concept, value, *, period_end=None):
    pe = period_end or f"{year}-12-31"
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
        (ticker, concept, year, pe, value),
    )


def _seed_price(conn, ticker, date_str, close):
    conn.execute(
        """INSERT INTO prices (ticker, trade_date, open, high, low, close, adj_close, volume)
           VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
        (ticker, date_str, close, close, close, close, close),
    )


def _seed_metric(conn, ticker, year, name, value):
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, ?, ?, '2026-04-17')""",
        (ticker, year, name, value),
    )


def _seed_event(conn, ticker, filing_date, items):
    conn.execute(
        """INSERT INTO sec_events (cik, ticker, filing_date, form, items, accession_number)
           VALUES ('1', ?, ?, '8-K', ?, ?)""",
        (ticker, filing_date, items, f"{ticker}-{filing_date}"),
    )


# ---- Context helpers ----

def test_fiscal_year_visibility_90_lag():
    # FY2023 → fy_end 2023-12-31 + 90 = 2024-03-30 (2024 leap)
    ctx = PointInTimeContext("2024-03-29")
    assert ctx.is_fiscal_year_visible(2023) is False

    ctx = PointInTimeContext("2024-03-30")
    assert ctx.is_fiscal_year_visible(2023) is True

    ctx = PointInTimeContext("2024-04-01")
    assert ctx.is_fiscal_year_visible(2023) is True


def test_default_lag_constant():
    assert DEFAULT_FILING_LAG_DAYS == 90


def test_custom_lag():
    ctx = PointInTimeContext("2024-02-01", filing_lag_days=30)
    # FY2023 + 30 days = 2024-01-30 — visible by 2024-02-01
    assert ctx.is_fiscal_year_visible(2023) is True


# ---- Fundamentals ----

def test_visible_fundamental_respects_period_end_lag():
    conn = _temp_db()
    _seed_fund(conn, "X", 2023, "revenue", 1000.0, period_end="2023-12-31")
    conn.commit()

    # as_of = 2024-01-15, period_end + 90 = 2024-03-31 → not yet visible
    ctx = PointInTimeContext("2024-01-15")
    assert visible_fundamental(conn, "X", "revenue", 2023, ctx=ctx) is None

    # as_of = 2024-04-01 → visible
    ctx = PointInTimeContext("2024-04-01")
    assert visible_fundamental(conn, "X", "revenue", 2023, ctx=ctx) == 1000.0


def test_visible_fundamental_missing_period_end():
    conn = _temp_db()
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES ('NOPEND', 'revenue', 2023, 'FY', NULL, 1000, 'x', NULL, '2026-04-17')"""
    )
    conn.commit()
    ctx = PointInTimeContext("2024-06-01")
    # period_end_date NULL → IS NOT NULL filter'ı dışarda tutar
    assert visible_fundamental(conn, "NOPEND", "revenue", 2023, ctx=ctx) is None


def test_visible_fundamental_uses_filed_date_when_available():
    """filed_date varsa period_end+lag yerine gerçek filed_date kullanılır."""
    conn = _temp_db()
    # period_end 2023-12-31, filed 2024-02-15 (hızlı filer)
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, filed_date,
                                     value, source_tag, filing_accession, last_refreshed)
           VALUES ('FAST', 'revenue', 2023, 'FY', '2023-12-31', '2024-02-15',
                   1000, 'x', NULL, '2026-04-17')"""
    )
    conn.commit()
    # Lag-fallback 2024-03-31 diyor "görünmez", ama filed_date 2024-02-15 → görünür
    ctx = PointInTimeContext("2024-02-20")
    assert visible_fundamental(conn, "FAST", "revenue", 2023, ctx=ctx) == 1000.0

    # Filed tarihinden önce görünmez
    ctx = PointInTimeContext("2024-02-14")
    assert visible_fundamental(conn, "FAST", "revenue", 2023, ctx=ctx) is None


def test_visible_fundamental_fallback_when_filed_date_null():
    """Eski kayıtlarda filed_date=NULL → period_end+lag fallback çalışmalı."""
    conn = _temp_db()
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, filed_date,
                                     value, source_tag, filing_accession, last_refreshed)
           VALUES ('OLD', 'revenue', 2023, 'FY', '2023-12-31', NULL,
                   1000, 'x', NULL, '2026-04-17')"""
    )
    conn.commit()
    # 2023-12-31 + 90 = 2024-03-30 → 2024-04-01'den önce görünmemeli
    ctx = PointInTimeContext("2024-03-01")
    assert visible_fundamental(conn, "OLD", "revenue", 2023, ctx=ctx) is None
    ctx = PointInTimeContext("2024-04-01")
    assert visible_fundamental(conn, "OLD", "revenue", 2023, ctx=ctx) == 1000.0


def test_visible_concept_series_filters_future_years():
    conn = _temp_db()
    for y in (2020, 2021, 2022, 2023):
        _seed_fund(conn, "A", y, "revenue", 100 * y, period_end=f"{y}-12-31")
    conn.commit()

    # as_of = 2023-06-01, lag 90 → 2020, 2021, 2022 visible; 2023 not yet
    ctx = PointInTimeContext("2023-06-01")
    series = visible_concept_series(conn, "A", "revenue", ctx=ctx)
    assert set(series.keys()) == {2020, 2021, 2022}


def test_visible_fiscal_year_apple_fy_september():
    """Apple FY ends Sep 30; period_end_date = fiscal year's Sep 30."""
    conn = _temp_db()
    _seed_fund(conn, "AAPL", 2023, "revenue", 383285, period_end="2023-09-30")
    conn.commit()

    # as_of = 2023-12-29, period_end + 90 = 2023-12-29 → eşik (<=)
    ctx = PointInTimeContext("2023-12-29")
    val = visible_fundamental(conn, "AAPL", "revenue", 2023, ctx=ctx)
    assert val == 383285


# ---- Prices ----

def test_visible_latest_price_uses_cutoff():
    conn = _temp_db()
    _seed_price(conn, "X", "2023-01-15", 100.0)
    _seed_price(conn, "X", "2023-06-30", 120.0)
    _seed_price(conn, "X", "2023-12-30", 150.0)
    conn.commit()

    # as_of = 2023-07-01 → en son 2023-06-30 = 120
    ctx = PointInTimeContext("2023-07-01")
    result = visible_latest_price(conn, "X", ctx=ctx)
    assert result == ("2023-06-30", 120.0)


def test_visible_latest_price_before_any_data_returns_none():
    conn = _temp_db()
    _seed_price(conn, "X", "2023-01-15", 100.0)
    conn.commit()
    ctx = PointInTimeContext("2022-01-01")
    assert visible_latest_price(conn, "X", ctx=ctx) is None


def test_visible_latest_price_adjusted_vs_raw():
    conn = _temp_db()
    conn.execute(
        """INSERT INTO prices (ticker, trade_date, open, high, low, close, adj_close, volume)
           VALUES ('X', '2023-06-15', 100, 105, 99, 102, 95, 0)"""
    )
    conn.commit()
    ctx = PointInTimeContext("2024-01-01")
    raw = visible_latest_price(conn, "X", ctx=ctx, adjusted=False)
    adj = visible_latest_price(conn, "X", ctx=ctx, adjusted=True)
    assert raw == ("2023-06-15", 102.0)
    assert adj == ("2023-06-15", 95.0)


# ---- Metrics ----

def test_visible_metric_respects_fiscal_year_cutoff():
    conn = _temp_db()
    _seed_metric(conn, "X", 2023, "piotroski_fscore", 8)
    conn.commit()

    # FY2023 + 90 = 2024-03-31
    ctx = PointInTimeContext("2024-02-01")
    assert visible_metric(conn, "X", "piotroski_fscore", 2023, ctx=ctx) is None

    ctx = PointInTimeContext("2024-04-01")
    assert visible_metric(conn, "X", "piotroski_fscore", 2023, ctx=ctx) == 8.0


def test_visible_metric_series_filters_future():
    conn = _temp_db()
    for y in (2020, 2021, 2022, 2023):
        _seed_metric(conn, "X", y, "roic_classical", 0.15 + 0.01 * y)
    conn.commit()

    ctx = PointInTimeContext("2023-06-01")
    series = visible_metric_series(conn, "X", "roic_classical", ctx=ctx)
    # 2023 not visible yet (FY end 2023-12-31 + 90 days > 2023-06-01)
    assert set(series.keys()) == {2020, 2021, 2022}


# ---- SEC events ----

def test_visible_events_respect_as_of():
    conn = _temp_db()
    _seed_event(conn, "X", "2023-03-15", "4.02")
    _seed_event(conn, "X", "2023-08-10", "5.02")
    _seed_event(conn, "X", "2024-01-05", "4.02")
    conn.commit()

    ctx = PointInTimeContext("2023-12-31")
    events = visible_sec_events_since(conn, "X", ctx=ctx)
    dates = [e["filing_date"] for e in events]
    assert "2024-01-05" not in dates
    assert len(events) == 2


def test_visible_events_with_since_filter():
    conn = _temp_db()
    _seed_event(conn, "X", "2023-01-01", "4.02")
    _seed_event(conn, "X", "2023-07-01", "4.02")
    conn.commit()
    ctx = PointInTimeContext("2024-01-01")
    events = visible_sec_events_since(conn, "X", since_date="2023-06-01", ctx=ctx)
    assert len(events) == 1
    assert events[0]["filing_date"] == "2023-07-01"


# ---- Universe ----

def test_active_tickers_at_date():
    conn = _temp_db()
    conn.executemany(
        """INSERT INTO universe_changes (event_date, ticker, action) VALUES (?, ?, ?)""",
        [
            ("2020-01-01", "A", "added"),
            ("2020-01-01", "B", "added"),
            ("2022-06-15", "A", "removed"),   # A çıktı 2022-06-15'te
            ("2023-03-20", "C", "added"),     # C 2023'te eklendi
        ],
    )
    conn.commit()

    # Pre-2020: no one active
    ctx = PointInTimeContext("2019-12-31")
    assert active_tickers_at(conn, ctx=ctx) == []

    # 2020-2022 Jun: A ve B aktif
    ctx = PointInTimeContext("2022-01-01")
    assert set(active_tickers_at(conn, ctx=ctx)) == {"A", "B"}

    # 2022-Jul: A çıktı, sadece B
    ctx = PointInTimeContext("2022-12-01")
    assert set(active_tickers_at(conn, ctx=ctx)) == {"B"}

    # 2024: B + C
    ctx = PointInTimeContext("2024-01-01")
    assert set(active_tickers_at(conn, ctx=ctx)) == {"B", "C"}


def test_active_tickers_exclude_sectors():
    conn = _temp_db()
    conn.execute(
        """INSERT INTO universe_changes (event_date, ticker, action)
           VALUES ('2020-01-01', 'TECH', 'added'),
                  ('2020-01-01', 'BANK', 'added')"""
    )
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES
             ('TECH', 'T', '1', 'Information Technology', 'x', NULL, 'US', '2020-01-01', 'active'),
             ('BANK', 'B', '2', 'Financials', 'x', NULL, 'US', '2020-01-01', 'active')"""
    )
    conn.commit()

    ctx = PointInTimeContext("2023-01-01")
    without_filter = set(active_tickers_at(conn, ctx=ctx))
    assert without_filter == {"TECH", "BANK"}

    with_filter = set(active_tickers_at(
        conn, ctx=ctx, exclude_sectors=["Financials"],
    ))
    assert with_filter == {"TECH"}


def test_active_tickers_empty_universe_changes():
    conn = _temp_db()
    ctx = PointInTimeContext("2024-01-01")
    assert active_tickers_at(conn, ctx=ctx) == []
