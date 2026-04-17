"""SEC EDGAR collector testleri — gerçek ağ çağrısı yok; requests mock'lanır."""
from __future__ import annotations

import sqlite3

import pytest

from vi.collectors.rate_limit import RateLimiter
from vi.collectors.sec_edgar import (
    CompanyRef, COMPANYFACTS_URL, collect_company, extract_fundamentals,
    fetch_companyfacts, upsert_fundamentals,
)
from vi.db.schema import SCHEMA_SQL


class _StubResponse:
    def __init__(self, status_code: int, payload: dict | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {}

    def raise_for_status(self) -> None:
        if self.status_code >= 400 and self.status_code != 404:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> dict:
        return self._payload


class _StubSession:
    def __init__(self, response_by_url: dict[str, _StubResponse]) -> None:
        self._responses = response_by_url
        self.calls: list[str] = []

    def get(self, url: str, timeout: float = 30.0) -> _StubResponse:
        self.calls.append(url)
        if url not in self._responses:
            raise AssertionError(f"Beklenmeyen URL: {url}")
        return self._responses[url]


def _no_wait_limiter() -> RateLimiter:
    # Clock'u ileri saran fake — sleep çağrılmaz
    t = {"v": 0.0}
    return RateLimiter(10.0, clock=lambda: t["v"] + 999, sleep=lambda d: None)


def _minimal_facts() -> dict:
    return {
        "cik": 320193,
        "entityName": "APPLE INC.",
        "facts": {
            "us-gaap": {
                "Revenues": {"units": {"USD": [
                    {"val": 394328000000, "fy": 2023, "fp": "FY",
                     "end": "2023-09-30", "filed": "2023-11-03", "accn": "0000320193-23-000106"},
                ]}},
                "Assets": {"units": {"USD": [
                    {"val": 352755000000, "fy": 2023, "fp": "FY",
                     "end": "2023-09-30", "filed": "2023-11-03", "accn": "0000320193-23-000106"},
                ]}},
                "Goodwill": {"units": {"USD": []}},
            }
        }
    }


def test_fetch_404_raises_filenotfound():
    url = COMPANYFACTS_URL.format(cik=999)
    session = _StubSession({url: _StubResponse(404)})
    with pytest.raises(FileNotFoundError):
        fetch_companyfacts(999, session, rate_limiter=_no_wait_limiter())  # type: ignore[arg-type]


def test_fetch_returns_json():
    url = COMPANYFACTS_URL.format(cik=320193)
    facts = _minimal_facts()
    session = _StubSession({url: _StubResponse(200, facts)})
    result = fetch_companyfacts(320193, session, rate_limiter=_no_wait_limiter())  # type: ignore[arg-type]
    assert result == facts
    assert session.calls == [url]


def test_extract_fundamentals_happy_path():
    rows = extract_fundamentals(_minimal_facts(), years=[2023])
    # Revenue ve Total Assets resolve etmeli; ayrıca goodwill default=0
    by_concept = {r["concept"]: r for r in rows}
    assert by_concept["revenue"]["value"] == 394328000000
    assert by_concept["revenue"]["period_end_date"] == "2023-09-30"
    assert by_concept["revenue"]["source_tag"] == "Revenues"
    assert by_concept["revenue"]["filed_date"] == "2023-11-03"
    assert by_concept["total_assets"]["value"] == 352755000000
    assert by_concept["goodwill"]["value"] == 0.0   # default kicked in


def test_upsert_persists_filed_date():
    """filed_date collector'dan geçip SQLite'a yazılıyor mu."""
    conn = _temp_db()
    rows = extract_fundamentals(_minimal_facts(), years=[2023])
    upsert_fundamentals(conn, "AAPL", rows)
    row = conn.execute(
        "SELECT filed_date FROM fundamentals "
        "WHERE ticker='AAPL' AND concept='revenue' AND fiscal_year=2023"
    ).fetchone()
    assert row["filed_date"] == "2023-11-03"


def test_extract_fundamentals_skips_missing_years():
    rows = extract_fundamentals(_minimal_facts(), years=[2020, 2023])
    years = {r["fiscal_year"] for r in rows}
    assert 2023 in years
    assert 2020 not in years   # facts'te yok


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def test_upsert_writes_rows():
    conn = _temp_db()
    rows = extract_fundamentals(_minimal_facts(), years=[2023])
    n = upsert_fundamentals(conn, "AAPL", rows)
    assert n > 0
    stored = conn.execute(
        "SELECT concept, value FROM fundamentals WHERE ticker='AAPL' ORDER BY concept"
    ).fetchall()
    concepts = {r["concept"] for r in stored}
    assert "revenue" in concepts
    assert "total_assets" in concepts


def test_upsert_replaces_on_conflict():
    conn = _temp_db()
    first = [{"concept": "revenue", "fiscal_year": 2023, "fiscal_period": "FY",
              "period_end_date": "2023-09-30", "value": 100.0, "source_tag": "Revenues",
              "filing_accession": "a"}]
    second = [{"concept": "revenue", "fiscal_year": 2023, "fiscal_period": "FY",
               "period_end_date": "2023-09-30", "value": 110.0, "source_tag": "Revenues",
               "filing_accession": "a-amend"}]
    upsert_fundamentals(conn, "AAPL", first)
    upsert_fundamentals(conn, "AAPL", second)
    row = conn.execute(
        "SELECT value, filing_accession FROM fundamentals "
        "WHERE ticker='AAPL' AND concept='revenue'"
    ).fetchone()
    assert row["value"] == 110.0
    assert row["filing_accession"] == "a-amend"


def test_collect_company_end_to_end():
    url = COMPANYFACTS_URL.format(cik=320193)
    session = _StubSession({url: _StubResponse(200, _minimal_facts())})
    conn = _temp_db()
    n = collect_company(
        CompanyRef("AAPL", 320193),
        conn,
        session=session,              # type: ignore[arg-type]
        years=[2023],
        rate_limiter=_no_wait_limiter(),
    )
    assert n > 0
    count = conn.execute("SELECT COUNT(*) AS c FROM fundamentals").fetchone()["c"]
    assert count == n


def _facts_with_quarterly() -> dict:
    """FY2023 + Q1/Q2/Q3 2023 için synthetic companyfacts."""
    def entry(val, fy, fp, end, filed):
        return {
            "val": val, "fy": fy, "fp": fp,
            "end": end, "filed": filed,
            "accn": f"acc-{fp}-{fy}",
        }
    return {
        "cik": 1, "entityName": "X",
        "facts": {
            "us-gaap": {
                "Revenues": {"units": {"USD": [
                    entry(100, 2023, "Q1", "2023-03-31", "2023-04-15"),
                    entry(110, 2023, "Q2", "2023-06-30", "2023-07-15"),
                    entry(120, 2023, "Q3", "2023-09-30", "2023-10-15"),
                    entry(500, 2023, "FY", "2023-12-31", "2024-02-15"),
                ]}},
                "Assets": {"units": {"USD": [
                    entry(1000, 2023, "Q1", "2023-03-31", "2023-04-15"),
                    entry(1050, 2023, "Q2", "2023-06-30", "2023-07-15"),
                    entry(1100, 2023, "Q3", "2023-09-30", "2023-10-15"),
                    entry(1200, 2023, "FY", "2023-12-31", "2024-02-15"),
                ]}},
                "Goodwill": {"units": {"USD": []}},
            }
        }
    }


def test_collect_company_quarterly_periods_all_captured():
    """periods=['FY','Q1','Q2','Q3'] → her 4 period için satır yazılır."""
    facts = _facts_with_quarterly()
    url = COMPANYFACTS_URL.format(cik=1)
    session = _StubSession({url: _StubResponse(200, facts)})
    conn = _temp_db()

    n = collect_company(
        CompanyRef("X", 1),
        conn,
        session=session,              # type: ignore[arg-type]
        years=[2023],
        rate_limiter=_no_wait_limiter(),
        periods=("FY", "Q1", "Q2", "Q3"),
    )
    assert n > 0

    # fiscal_period bazında dağılımı kontrol et
    rows = conn.execute(
        """SELECT fiscal_period, COUNT(*) AS c FROM fundamentals
           WHERE ticker='X' GROUP BY fiscal_period"""
    ).fetchall()
    by_period = {r["fiscal_period"]: r["c"] for r in rows}
    # 4 period hepsi olmalı
    assert set(by_period.keys()) == {"FY", "Q1", "Q2", "Q3"}

    # Her period için revenue doğru değeri tuttu mu
    for p, expected in (("Q1", 100), ("Q2", 110), ("Q3", 120), ("FY", 500)):
        row = conn.execute(
            "SELECT value FROM fundamentals WHERE ticker='X' AND concept='revenue' "
            "AND fiscal_year=2023 AND fiscal_period=?",
            (p,),
        ).fetchone()
        assert row is not None, f"{p} revenue missing"
        assert row["value"] == expected


def test_collect_company_default_is_fy_only():
    """periods argümanı verilmezse yalnızca FY satırları yazılır (backward compat)."""
    facts = _facts_with_quarterly()
    url = COMPANYFACTS_URL.format(cik=1)
    session = _StubSession({url: _StubResponse(200, facts)})
    conn = _temp_db()

    collect_company(
        CompanyRef("X", 1), conn,
        session=session,            # type: ignore[arg-type]
        years=[2023],
        rate_limiter=_no_wait_limiter(),
    )
    rows = conn.execute(
        "SELECT DISTINCT fiscal_period FROM fundamentals WHERE ticker='X'"
    ).fetchall()
    assert [r["fiscal_period"] for r in rows] == ["FY"]


def test_collect_company_invalid_period_raises():
    conn = _temp_db()
    with pytest.raises(ValueError):
        collect_company(
            CompanyRef("X", 1), conn,
            periods=("Q4",),           # geçersiz
        )
