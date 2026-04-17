"""SEC 8-K / NT event collector testleri."""
from __future__ import annotations

import sqlite3

from vi.collectors.rate_limit import RateLimiter
from vi.collectors.sec_events import (
    CRITICAL_8K_ITEMS, CRITICAL_FORMS, SUBMISSIONS_URL,
    collect_events, extract_events, latest_event_date, upsert_events,
)
from vi.db.schema import SCHEMA_SQL


def _no_wait() -> RateLimiter:
    return RateLimiter(10.0, clock=lambda: 9e9, sleep=lambda _: None)


def _submissions(forms, dates, items, accns, cik="0000320193"):
    return {
        "cik": cik,
        "name": "Apple Inc.",
        "tickers": ["AAPL"],
        "filings": {
            "recent": {
                "form": forms,
                "filingDate": dates,
                "items": items,
                "accessionNumber": accns,
            },
            "files": [],
        },
    }


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def test_extract_filters_only_critical_items():
    subs = _submissions(
        forms=["8-K", "8-K", "10-Q", "8-K"],
        dates=["2024-03-01", "2024-03-15", "2024-04-01", "2024-05-01"],
        items=["2.02", "4.02", "", "5.02,8.01"],
        accns=["a1", "a2", "a3", "a4"],
    )
    events = extract_events(subs, "AAPL")
    # 2.02 kritik değil; 10-Q kritik form değil; 4.02 ve 5.02 kritik
    assert [e.accession_number for e in events] == ["a2", "a4"]
    assert events[0].items == "4.02"
    assert events[1].items == "5.02,8.01"


def test_extract_matches_nt_forms():
    subs = _submissions(
        forms=["NT 10-K", "NT 10-Q", "10-K"],
        dates=["2024-03-01", "2024-05-01", "2024-11-01"],
        items=["", "", ""],
        accns=["nt1", "nt2", "reg1"],
    )
    events = extract_events(subs, "AAPL")
    assert {e.form for e in events} == {"NT 10-K", "NT 10-Q"}
    assert "reg1" not in {e.accession_number for e in events}


def test_extract_since_date_filter():
    subs = _submissions(
        forms=["8-K", "8-K", "8-K"],
        dates=["2024-01-15", "2024-06-15", "2024-12-15"],
        items=["4.02", "4.02", "4.02"],
        accns=["old", "mid", "new"],
    )
    events = extract_events(subs, "AAPL", since_date="2024-06-01")
    assert {e.accession_number for e in events} == {"mid", "new"}


def test_extract_items_parsing_handles_whitespace():
    subs = _submissions(
        forms=["8-K"], dates=["2024-03-01"],
        items=[" 4.02 , 5.02 "], accns=["a1"],
    )
    events = extract_events(subs, "AAPL")
    assert len(events) == 1


def test_upsert_writes_events():
    conn = _temp_db()
    subs = _submissions(
        forms=["8-K"], dates=["2024-03-15"],
        items=["4.02"], accns=["0000320193-24-000042"],
    )
    events = extract_events(subs, "AAPL")
    n = upsert_events(conn, events)
    assert n == 1
    row = conn.execute(
        "SELECT ticker, form, items FROM sec_events"
    ).fetchone()
    assert row["ticker"] == "AAPL"
    assert row["form"] == "8-K"
    assert row["items"] == "4.02"


def test_latest_event_date_returns_max():
    conn = _temp_db()
    assert latest_event_date(conn, "AAPL") is None
    subs = _submissions(
        forms=["8-K", "8-K"],
        dates=["2024-01-01", "2024-06-30"],
        items=["4.02", "5.02"],
        accns=["a", "b"],
    )
    upsert_events(conn, extract_events(subs, "AAPL"))
    assert latest_event_date(conn, "AAPL") == "2024-06-30"


def test_critical_constants_match_spec():
    # Bölüm 8.3
    assert CRITICAL_8K_ITEMS == frozenset({"4.01", "4.02", "5.02"})
    assert CRITICAL_FORMS == frozenset({"NT 10-K", "NT 10-Q"})


class _StubResp:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload

    def raise_for_status(self):
        if self.status_code >= 400 and self.status_code != 404:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


class _StubSession:
    def __init__(self, responses):
        self._responses = responses
        self.urls: list[str] = []

    def get(self, url, timeout=None):
        self.urls.append(url)
        return self._responses[url]


def test_collect_events_end_to_end():
    subs = _submissions(
        forms=["8-K", "10-Q"],
        dates=["2024-03-15", "2024-04-01"],
        items=["4.02", ""],
        accns=["a42", "a43"],
    )
    url = SUBMISSIONS_URL.format(cik=320193)
    session = _StubSession({url: _StubResp(200, subs)})
    conn = _temp_db()
    n = collect_events(
        "AAPL", 320193, conn,
        session=session, rate_limiter=_no_wait(),  # type: ignore[arg-type]
        incremental=False,
    )
    assert n == 1
    assert session.urls == [url]
