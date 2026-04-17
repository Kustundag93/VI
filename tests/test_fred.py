"""FRED collector testleri — gerçek HTTP yok."""
from __future__ import annotations

import sqlite3

from vi.collectors.fred import (
    FredObservation, SERIES, fetch_series, latest_observation_date,
    refresh_series, upsert_observations,
)
from vi.db.schema import SCHEMA_SQL


class _StubResponse:
    def __init__(self, status: int, payload: dict) -> None:
        self.status_code = status
        self._payload = payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> dict:
        return self._payload


class _StubSession:
    def __init__(self, payload: dict) -> None:
        self._payload = payload
        self.requested_params: list[dict] = []

    def get(self, url: str, params=None, timeout=None):
        self.requested_params.append(params or {})
        return _StubResponse(200, self._payload)


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def test_spec_series_are_defined():
    # Bölüm 7.1 tam listesi
    expected = {
        "DGS10", "DGS2", "T10Y2Y", "VIXCLS",
        "BAMLH0A0HYM2", "BAMLC0A0CM",
        "DFF", "FEDFUNDS", "GDPC1", "GDP", "WILL5000IND",
    }
    assert expected.issubset(SERIES.keys())


def test_fetch_parses_observations_and_skips_missing():
    payload = {
        "observations": [
            {"date": "2024-01-01", "value": "4.12"},
            {"date": "2024-01-02", "value": "."},       # FRED missing marker
            {"date": "2024-01-03", "value": "4.20"},
            {"date": "2024-01-04", "value": ""},        # boş
            {"date": "2024-01-05", "value": "not-a-number"},
        ]
    }
    session = _StubSession(payload)
    obs = fetch_series("DGS10", api_key="x", session=session)  # type: ignore[arg-type]
    assert len(obs) == 2
    assert obs[0] == FredObservation("DGS10", "2024-01-01", 4.12)
    assert obs[1] == FredObservation("DGS10", "2024-01-03", 4.20)


def test_fetch_passes_start_date_param():
    session = _StubSession({"observations": []})
    fetch_series("DGS10", api_key="x", start_date="2024-06-01", session=session)  # type: ignore[arg-type]
    assert session.requested_params[0]["observation_start"] == "2024-06-01"
    assert session.requested_params[0]["series_id"] == "DGS10"
    assert session.requested_params[0]["api_key"] == "x"


def test_upsert_writes_observations():
    conn = _temp_db()
    obs = [
        FredObservation("DGS10", "2024-01-01", 4.12),
        FredObservation("DGS10", "2024-01-02", 4.15),
    ]
    n = upsert_observations(conn, obs)
    assert n == 2
    rows = conn.execute(
        "SELECT observation_date, value FROM macro_series WHERE series_id='DGS10' ORDER BY observation_date"
    ).fetchall()
    assert [r["observation_date"] for r in rows] == ["2024-01-01", "2024-01-02"]
    assert rows[1]["value"] == 4.15


def test_upsert_replaces_on_conflict():
    conn = _temp_db()
    upsert_observations(conn, [FredObservation("DGS10", "2024-01-01", 4.12)])
    upsert_observations(conn, [FredObservation("DGS10", "2024-01-01", 4.20)])
    row = conn.execute(
        "SELECT value FROM macro_series WHERE series_id='DGS10' AND observation_date='2024-01-01'"
    ).fetchone()
    assert row["value"] == 4.20


def test_latest_observation_date_returns_max():
    conn = _temp_db()
    assert latest_observation_date(conn, "DGS10") is None
    upsert_observations(conn, [
        FredObservation("DGS10", "2024-01-01", 4.0),
        FredObservation("DGS10", "2024-01-05", 4.1),
        FredObservation("DGS10", "2024-01-03", 4.2),
    ])
    assert latest_observation_date(conn, "DGS10") == "2024-01-05"


def test_refresh_series_uses_incremental_start():
    conn = _temp_db()
    upsert_observations(conn, [FredObservation("DGS10", "2024-01-01", 4.0)])
    session = _StubSession({"observations": [{"date": "2024-01-05", "value": "4.3"}]})
    n = refresh_series(conn, "DGS10", api_key="x", session=session)  # type: ignore[arg-type]
    assert n == 1
    # Incremental: start_date = '2024-01-01'
    assert session.requested_params[0]["observation_start"] == "2024-01-01"
