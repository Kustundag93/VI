"""CAPE collector (multpl.com scraper) testleri."""
from __future__ import annotations

import sqlite3

import pytest

from vi.collectors.cape import (
    CAPE_SERIES_ID, CapeObservation, _parse_date, _parse_value,
    latest_cape_date, parse_cape_html, refresh_cape, upsert_cape,
)
from vi.db.schema import SCHEMA_SQL


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


# ---- Low-level parsers ---------------------------------------------------

def test_parse_date_variants():
    assert _parse_date("Apr 1, 2026") == "2026-04-01"
    assert _parse_date("January 15, 2020") == "2020-01-15"
    # "Apr, 2026" fallback (nadir)
    assert _parse_date("Apr, 2026") == "2026-04-01"


def test_parse_date_invalid():
    assert _parse_date("banana") is None
    assert _parse_date("2026-04-01") is None  # bu format multpl'da değil


def test_parse_value_basic():
    assert _parse_value("31.45") == 31.45
    assert _parse_value("  28.12 ") == 28.12
    assert _parse_value("28.12\n") == 28.12


def test_parse_value_invalid():
    assert _parse_value("N/A") is None
    assert _parse_value("-") is None


# ---- HTML parser ---------------------------------------------------------

_SAMPLE_HTML = """
<html><body>
<table id="datatable">
  <thead><tr><th>Date</th><th>Value</th></tr></thead>
  <tbody>
    <tr><td>Apr 1, 2026</td><td>31.45</td></tr>
    <tr><td>Mar 1, 2026</td><td>30.87</td></tr>
    <tr><td>Feb 1, 2026</td><td>32.10</td></tr>
    <tr><td>Invalid row</td><td>xx</td></tr>
  </tbody>
</table>
</body></html>
"""


def test_parse_html_extracts_observations():
    obs = parse_cape_html(_SAMPLE_HTML)
    assert len(obs) == 3
    # ISO order sorted
    assert obs[0].observation_date == "2026-02-01"
    assert obs[-1].observation_date == "2026-04-01"
    assert obs[-1].value == 31.45


def test_parse_html_missing_table():
    obs = parse_cape_html("<html><body>no table</body></html>")
    assert obs == []


def test_parse_html_deduplicates_same_date():
    dup_html = """
    <table>
      <tr><td>Apr 1, 2026</td><td>31.45</td></tr>
      <tr><td>Apr 1, 2026</td><td>32.00</td></tr>
    </table>
    """
    obs = parse_cape_html(dup_html)
    assert len(obs) == 1
    assert obs[0].value == 32.00   # son kazanır (iteration order)


# ---- SQLite integration --------------------------------------------------

def test_upsert_writes_rows():
    conn = _temp_db()
    n = upsert_cape(conn, [
        CapeObservation("2026-04-01", 31.45),
        CapeObservation("2026-03-01", 30.87),
    ])
    assert n == 2

    rows = conn.execute(
        "SELECT observation_date, value FROM macro_series WHERE series_id = ?",
        (CAPE_SERIES_ID,),
    ).fetchall()
    assert len(rows) == 2
    assert {r["observation_date"] for r in rows} == {"2026-04-01", "2026-03-01"}


def test_upsert_replaces_same_date():
    conn = _temp_db()
    upsert_cape(conn, [CapeObservation("2026-04-01", 31.45)])
    upsert_cape(conn, [CapeObservation("2026-04-01", 32.00)])
    row = conn.execute(
        "SELECT value FROM macro_series WHERE series_id = ? AND observation_date='2026-04-01'",
        (CAPE_SERIES_ID,),
    ).fetchone()
    assert row["value"] == 32.00


def test_latest_cape_date_none_when_empty():
    conn = _temp_db()
    assert latest_cape_date(conn) is None


def test_latest_cape_date_returns_max():
    conn = _temp_db()
    upsert_cape(conn, [
        CapeObservation("2025-12-01", 30.0),
        CapeObservation("2026-04-01", 31.0),
        CapeObservation("2026-02-01", 32.0),
    ])
    assert latest_cape_date(conn) == "2026-04-01"


# ---- refresh_cape (with stubbed session) ---------------------------------

class _StubResp:
    def __init__(self, text: str, status: int = 200) -> None:
        self.text = text
        self.status_code = status

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _StubSession:
    def __init__(self, html: str) -> None:
        self.html = html
        self.calls = 0

    def get(self, url, **kwargs):     # type: ignore[override]
        self.calls += 1
        return _StubResp(self.html)


def test_refresh_cape_writes_all_on_empty_db():
    conn = _temp_db()
    sess = _StubSession(_SAMPLE_HTML)
    n = refresh_cape(conn, session=sess, incremental=True)      # type: ignore[arg-type]
    assert n == 3
    assert sess.calls == 1


def test_refresh_cape_incremental_skips_older():
    conn = _temp_db()
    upsert_cape(conn, [CapeObservation("2026-03-01", 30.87)])

    sess = _StubSession(_SAMPLE_HTML)
    n = refresh_cape(conn, session=sess, incremental=True)      # type: ignore[arg-type]
    # Sadece Apr 2026 yeni — 3 yerine 1
    assert n == 1
    row = conn.execute(
        "SELECT value FROM macro_series WHERE series_id=? AND observation_date='2026-04-01'",
        (CAPE_SERIES_ID,),
    ).fetchone()
    assert row["value"] == 31.45


def test_refresh_cape_full_when_not_incremental():
    conn = _temp_db()
    upsert_cape(conn, [CapeObservation("2026-03-01", 99.0)])   # ileride replace edilecek

    sess = _StubSession(_SAMPLE_HTML)
    n = refresh_cape(conn, session=sess, incremental=False)    # type: ignore[arg-type]
    assert n == 3
    # Replace oldu
    row = conn.execute(
        "SELECT value FROM macro_series WHERE series_id=? AND observation_date='2026-03-01'",
        (CAPE_SERIES_ID,),
    ).fetchone()
    assert row["value"] == 30.87
