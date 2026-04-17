"""Scheduler job registry.

Her job bir veya birden fazla refresh_session sarmalar; hepsi refresh_log'a yazar.
Spec Bölüm 11.1 zamanlaması:

  weekly     → Pazartesi 06:00 UTC: universe + companyfacts + 8-K + metrics
  daily      → Her gün 09:00 UTC: FRED + yfinance prices
  damodaran  → 15 Ocak 06:00 UTC: Damodaran full refresh
  monthly    → Ayın 1'i (FEDFUNDS/CAPE — CAPE Phase 2)
  metrics    → Manuel: fundamentals güncellendikten sonra company_metrics rebuild

Bir job başarısız olursa diğer sub-task'ler devam eder (gracefully degraded).
"""
from __future__ import annotations

import logging
import sqlite3
from typing import Callable

from vi.collectors import damodaran, fred, sec_edgar, sec_events, universe, yfinance_prices
from vi.scheduler.refresh_log import refresh_session

log = logging.getLogger(__name__)


def _active_companies(conn: sqlite3.Connection) -> list[tuple[str, int]]:
    rows = conn.execute(
        "SELECT ticker, cik FROM companies "
        "WHERE status = 'active' AND cik IS NOT NULL "
        "ORDER BY ticker"
    ).fetchall()
    return [(r["ticker"], int(r["cik"])) for r in rows]


def _sum_positive(results: dict[str, int]) -> int:
    return sum(n for n in results.values() if n > 0)


# --- Individual datasets --------------------------------------------------

def _refresh_fred(conn: sqlite3.Connection) -> int:
    with refresh_session(conn, "fred") as state:
        results = fred.refresh_all(conn, incremental=True)
        state.records_updated = _sum_positive(results)
    return state.records_updated


def _refresh_prices(conn: sqlite3.Connection) -> int:
    with refresh_session(conn, "prices") as state:
        tickers = [t for t, _cik in _active_companies(conn)]
        if not tickers:
            log.warning("prices: aktif ticker yok, atlandı")
            return 0
        results = yfinance_prices.collect_all(conn, tickers, incremental=True)
        state.records_updated = _sum_positive(results)
    return state.records_updated


def _refresh_universe(conn: sqlite3.Connection) -> int:
    with refresh_session(conn, "universe") as state:
        diff = universe.refresh_universe(conn)
        state.records_updated = len(diff.added) + len(diff.removed)
    return state.records_updated


def _refresh_companyfacts(conn: sqlite3.Connection) -> int:
    with refresh_session(conn, "companyfacts") as state:
        targets = _active_companies(conn)
        if not targets:
            log.warning("companyfacts: aktif ticker yok, atlandı")
            return 0
        session = sec_edgar.make_sec_session()
        total = 0
        try:
            for ticker, cik in targets:
                try:
                    n = sec_edgar.collect_company(
                        sec_edgar.CompanyRef(ticker, cik), conn, session=session,
                    )
                    conn.commit()
                    total += n
                except FileNotFoundError:
                    log.warning("%s (CIK %d): SEC'te yok", ticker, cik)
                except Exception:
                    log.exception("%s companyfacts başarısız", ticker)
        finally:
            session.close()
        state.records_updated = total
    return total


def _refresh_sec_events(conn: sqlite3.Connection) -> int:
    with refresh_session(conn, "sec_events") as state:
        targets = _active_companies(conn)
        if not targets:
            return 0
        session = sec_events.make_sec_session()
        total = 0
        try:
            for ticker, cik in targets:
                try:
                    n = sec_events.collect_events(
                        ticker, cik, conn, session=session, incremental=True,
                    )
                    conn.commit()
                    total += n
                except FileNotFoundError:
                    log.warning("%s (CIK %d): submissions yok", ticker, cik)
                except Exception:
                    log.exception("%s events başarısız", ticker)
        finally:
            session.close()
        state.records_updated = total
    return total


def _refresh_damodaran(conn: sqlite3.Connection) -> int:
    from pathlib import Path
    from vi.config import DATA_DIR
    with refresh_session(conn, "damodaran") as state:
        dest = DATA_DIR / "cache" / "damodaran"
        results = damodaran.refresh_all(dest, conn)
        state.records_updated = _sum_positive(results)
    return state.records_updated


def _refresh_metrics(conn: sqlite3.Connection) -> int:
    """company_metrics tablosunu fundamentals'dan yeniden hesapla."""
    from vi.metrics.runner import process_all

    with refresh_session(conn, "metrics") as state:
        results = process_all(conn)
        state.records_updated = _sum_positive(results)
    return state.records_updated


# --- Bundled jobs ---------------------------------------------------------

def _job_daily(conn: sqlite3.Connection) -> dict[str, int]:
    """Her gün 09:00 UTC: FRED + yfinance."""
    out: dict[str, int] = {}
    for name, fn in (("fred", _refresh_fred), ("prices", _refresh_prices)):
        try:
            out[name] = fn(conn)
        except Exception:
            log.exception("%s günlük job başarısız", name)
            out[name] = -1
    return out


def _job_weekly(conn: sqlite3.Connection) -> dict[str, int]:
    """Pazartesi 06:00 UTC: universe → companyfacts → 8-K → metrics."""
    out: dict[str, int] = {}
    # Sıra kritik: önce universe (companies tablosu dolsun), sonra per-CIK pull.
    for name, fn in (
        ("universe", _refresh_universe),
        ("companyfacts", _refresh_companyfacts),
        ("sec_events", _refresh_sec_events),
        ("metrics", _refresh_metrics),
    ):
        try:
            out[name] = fn(conn)
        except Exception:
            log.exception("%s haftalık job başarısız", name)
            out[name] = -1
    return out


def _job_damodaran(conn: sqlite3.Connection) -> dict[str, int]:
    """15 Ocak: Damodaran full refresh."""
    try:
        return {"damodaran": _refresh_damodaran(conn)}
    except Exception:
        log.exception("Damodaran job başarısız")
        return {"damodaran": -1}


def _job_metrics(conn: sqlite3.Connection) -> dict[str, int]:
    """Manuel: company_metrics yeniden hesapla."""
    try:
        return {"metrics": _refresh_metrics(conn)}
    except Exception:
        log.exception("Metrics job başarısız")
        return {"metrics": -1}


JOBS: dict[str, Callable[[sqlite3.Connection], dict[str, int]]] = {
    "daily": _job_daily,
    "weekly": _job_weekly,
    "damodaran": _job_damodaran,
    "metrics": _job_metrics,
}


def run_job(conn: sqlite3.Connection, job_name: str) -> dict[str, int]:
    if job_name not in JOBS:
        raise KeyError(f"Bilinmeyen job: {job_name!r}. Geçerli: {sorted(JOBS)}")
    return JOBS[job_name](conn)
