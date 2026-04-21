"""FRED (St. Louis Fed) makro serileri.

Spec Bölüm 7.1 — 10 seri. Direct HTTP (fred REST API), fredapi kütüphanesiz.
Endpoint: https://api.stlouisfed.org/fred/series/observations

Incremental: son observation_date'ten itibaren çekilir (full-scan tek seferlik
backfill için kullanılır).
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Iterable, Optional

import requests

from vi.config import require_fred_api_key

log = logging.getLogger(__name__)

FRED_BASE = "https://api.stlouisfed.org/fred/series/observations"

# Bölüm 7.1 — seriler ve dokümantasyonel frekans
SERIES: dict[str, str] = {
    "DGS10": "daily",        # 10Y Treasury yield
    "DGS2": "daily",         # 2Y Treasury yield
    "T10Y2Y": "daily",       # 10Y-2Y spread
    "VIXCLS": "daily",       # VIX
    "BAMLH0A0HYM2": "daily", # HY credit spread OAS
    "BAMLC0A0CM": "daily",   # IG credit spread OAS
    "DFF": "daily",          # Federal Funds Rate (daily)
    "FEDFUNDS": "monthly",   # Fed Funds Rate (monthly avg)
    "GDPC1": "quarterly",    # Real GDP
    "GDP": "quarterly",      # Nominal GDP (Buffett Indicator paydası)
    "WILL5000IND": "daily",  # Wilshire 5000 (Buffett Indicator payı)
    # PM market_context Katman 1 — makro rejim
    "DTWEXBGS": "daily",     # DXY — Broad US Dollar Index (trade-weighted)
}


@dataclass(frozen=True)
class FredObservation:
    series_id: str
    observation_date: str   # ISO yyyy-mm-dd
    value: float


def fetch_series(
    series_id: str,
    *,
    api_key: Optional[str] = None,
    start_date: Optional[str] = None,
    session: Optional[requests.Session] = None,
    timeout: float = 30.0,
) -> list[FredObservation]:
    """FRED'den bir seriyi çeker. Missing değerler (.) atlanır.

    start_date: 'yyyy-mm-dd'. None → tüm tarihçe.
    """
    params = {
        "series_id": series_id,
        "api_key": api_key or require_fred_api_key(),
        "file_type": "json",
    }
    if start_date:
        params["observation_start"] = start_date

    owns_session = session is None
    if owns_session:
        session = requests.Session()
    try:
        r = session.get(FRED_BASE, params=params, timeout=timeout)
        r.raise_for_status()
        payload = r.json()
    finally:
        if owns_session:
            session.close()

    obs: list[FredObservation] = []
    for row in payload.get("observations", []):
        raw = row.get("value", ".")
        if raw in (".", "", None):
            continue
        try:
            val = float(raw)
        except (TypeError, ValueError):
            continue
        obs.append(FredObservation(
            series_id=series_id,
            observation_date=row["date"],
            value=val,
        ))
    return obs


def latest_observation_date(conn: sqlite3.Connection, series_id: str) -> Optional[str]:
    row = conn.execute(
        "SELECT MAX(observation_date) AS d FROM macro_series WHERE series_id = ?",
        (series_id,),
    ).fetchone()
    return row["d"] if row and row["d"] else None


def upsert_observations(
    conn: sqlite3.Connection,
    observations: Iterable[FredObservation],
) -> int:
    payload = [(o.series_id, o.observation_date, o.value) for o in observations]
    if not payload:
        return 0
    conn.executemany(
        """
        INSERT OR REPLACE INTO macro_series (series_id, observation_date, value)
        VALUES (?, ?, ?)
        """,
        payload,
    )
    return len(payload)


def refresh_series(
    conn: sqlite3.Connection,
    series_id: str,
    *,
    api_key: Optional[str] = None,
    session: Optional[requests.Session] = None,
    incremental: bool = True,
) -> int:
    """Bir seriyi FRED'den çekip macro_series tablosuna yazar.

    incremental=True ise son observation_date + 1'den başlar (faster).
    """
    start = None
    if incremental:
        last = latest_observation_date(conn, series_id)
        if last:
            # Aynı günü tekrar çekmek de sorun değil (REPLACE) ama start'ı kullan
            start = last

    obs = fetch_series(series_id, api_key=api_key, start_date=start, session=session)
    return upsert_observations(conn, obs)


def refresh_all(
    conn: sqlite3.Connection,
    *,
    series: Iterable[str] = SERIES.keys(),
    api_key: Optional[str] = None,
    incremental: bool = True,
) -> dict[str, int]:
    session = requests.Session()
    results: dict[str, int] = {}
    try:
        for series_id in series:
            try:
                results[series_id] = refresh_series(
                    conn, series_id,
                    api_key=api_key, session=session, incremental=incremental,
                )
            except Exception:  # noqa: BLE001
                log.exception("FRED %s başarısız", series_id)
                results[series_id] = -1
    finally:
        session.close()
    return results
