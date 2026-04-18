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
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from vi.collectors import damodaran, fred, market_data, sec_edgar, sec_events, universe, yfinance_prices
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
        # Batch fetcher: tek HTTP round-trip ile 100 ticker (~30 sn vs ~8 dk).
        # Yeni eklenmiş / 60 günden eski start'lı ticker'lar otomatik tek-tek path'e düşer.
        results = yfinance_prices.collect_all(
            conn, tickers,
            batch_fetcher=yfinance_prices.default_batch_fetcher,
            incremental=True,
        )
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


def _refresh_market_data(conn: sqlite3.Connection) -> int:
    """PM market_context: VIX term + SPY/ETF forward P/E.

    Not: Sektör ETF'leri daily `yfinance_prices.collect_all()` call'ında
    zaten çekiliyor — çift çekilişi önlemek için burada kaldırıldı.
    Earnings calendar ayrı çalıştırılır (holdings bazında, PM run'da).
    """
    total = 0
    with refresh_session(conn, "market_data") as state:
        try:
            total += market_data.refresh_vix_term(conn)
        except Exception:
            log.exception("VIX3M refresh başarısız")

        try:
            pe_results = market_data.refresh_forward_pe(conn)
            total += _sum_positive(pe_results)
        except Exception:
            log.exception("forward P/E refresh başarısız")

        state.records_updated = total
    return total


def _refresh_stage_c(conn: sqlite3.Connection) -> int:
    """Stage C results'ı invalidate (sec_events update sonrası) ve yeniden hesapla.

    sec_events tablosu güncellendiğinde, stage_c_results cache invalidate edilmelidir
    çünkü red_flag_count count_red_flags() fonksiyonunda 8-K events'e bağlıdır.
    """
    from vi.layer1.stage_c import run_stage_c

    with refresh_session(conn, "stage_c") as state:
        # 1. Eski cache'i temizle
        conn.execute("DELETE FROM stage_c_results")
        conn.commit()
        log.info("stage_c_results truncated")

        # 2. Stage A passers'i al
        stage_a_rows = conn.execute(
            "SELECT DISTINCT ticker FROM stage_a_results WHERE passed = 1"
        ).fetchall()
        stage_a_tickers = [row[0] for row in stage_a_rows]

        if not stage_a_tickers:
            log.warning("stage_c: Stage A result yok")
            state.records_updated = 0
            return 0

        # 3. Stage C yeniden hesapla
        try:
            results = run_stage_c(conn, stage_a_tickers, persist=True)
            state.records_updated = len(results)
            log.info("stage_c recomputed: %d candidates", len(results))
        except Exception as e:
            log.exception("stage_c recompute başarısız: %s", e)
            state.records_updated = -1

        conn.commit()

    return state.records_updated


# --- Bundled jobs ---------------------------------------------------------

def _job_daily(conn: sqlite3.Connection) -> dict[str, int]:
    """Her gün 09:00 UTC: FRED + yfinance + PM market_data."""
    out: dict[str, int] = {}
    jobs = (
        ("fred", _refresh_fred),
        ("prices", _refresh_prices),
        ("market_data", _refresh_market_data),
    )
    for name, fn in jobs:
        try:
            out[name] = fn(conn)
        except Exception:
            log.exception("%s günlük job başarısız", name)
            out[name] = -1
    return out


def _open_secondary_conn() -> sqlite3.Connection:
    """sec_events için ayrı SQLite connection (WAL mode → paralel write güvenli)."""
    from vi.config import DB_PATH
    c = sqlite3.connect(DB_PATH, timeout=30.0)
    c.row_factory = sqlite3.Row
    return c


def _job_weekly(conn: sqlite3.Connection) -> dict[str, int]:
    """Pazartesi 06:00 UTC: universe → (companyfacts ‖ sec_events) → stage_c → metrics.

    companyfacts ve sec_events bağımsız tablolar, aynı SEC endpoint'ine vurur;
    paylaşılan SEC_RATE_LIMITER ile paralel akış toplam 5 req/s'in altında kalır.
    """
    out: dict[str, int] = {}

    try:
        out["universe"] = _refresh_universe(conn)
    except Exception:
        log.exception("universe haftalık job başarısız")
        out["universe"] = -1

    # Paralel: companyfacts (mevcut conn) + sec_events (yeni conn)
    def _events_in_own_conn() -> int:
        c2 = _open_secondary_conn()
        try:
            return _refresh_sec_events(c2)
        finally:
            c2.close()

    with ThreadPoolExecutor(max_workers=2) as ex:
        f_events = ex.submit(_events_in_own_conn)
        try:
            out["companyfacts"] = _refresh_companyfacts(conn)
        except Exception:
            log.exception("companyfacts haftalık job başarısız")
            out["companyfacts"] = -1
        try:
            out["sec_events"] = f_events.result()
        except Exception:
            log.exception("sec_events haftalık job başarısız")
            out["sec_events"] = -1

    # stage_c, sec_events sonrası mutlaka rebuild edilmeli (cache invalidation)
    for name, fn in (
        ("stage_c", _refresh_stage_c),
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
