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
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from vi.collectors import damodaran, fred, market_data, sec_edgar, sec_events, universe, yfinance_prices, yfinance_splits, yfinance_betas
from vi.collectors.rate_limit import RateLimiter
from vi.scheduler.refresh_log import refresh_session

log = logging.getLogger(__name__)

# yfinance paralel worker sayısı. yfinance Ticker.info per-call ~300-600ms,
# 8 worker × 500ms = 4s / batch → 500 ticker ~30-45 sn (seri 6-7 dk yerine).
# Yahoo Finance sert rate limit uygulamıyor; 429 retry yfinance kütüphanesinin
# kendi backoff'u ile yönetiliyor. Env ile override edilebilir (tuning).
_YFINANCE_WORKERS = int(os.environ.get("VI_YFINANCE_WORKERS", "8"))
_YFINANCE_RPS = float(os.environ.get("VI_YFINANCE_RPS", "8"))
# Paralel worker'ların ortak kullandığı rate limiter. Default 2 req/s'lik
# modül-level limiter seri davranışa göre ayarlanmıştı; paralel modda 8 req/s
# yfinance'in soft tavanında güvenli kalıyor (429 retry library-level).
_YFINANCE_PARALLEL_LIMITER = RateLimiter(calls_per_second=_YFINANCE_RPS)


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


def _refresh_sec_per_ticker(
    conn: sqlite3.Connection,
    name: str,
    session_factory,
    collect,
    *,
    skip_msg: str,
) -> int:
    """Her aktif ticker için SEC collector çağıran ortak iskelet."""
    with refresh_session(conn, name) as state:
        targets = _active_companies(conn)
        if not targets:
            log.warning("%s: aktif ticker yok, atlandı", name)
            return 0
        session = session_factory()
        total = 0
        try:
            for ticker, cik in targets:
                try:
                    total += collect(ticker, cik, conn, session)
                    conn.commit()
                except FileNotFoundError:
                    log.warning("%s (CIK %d): %s", ticker, cik, skip_msg)
                except Exception:
                    log.exception("%s %s başarısız", ticker, name)
        finally:
            session.close()
        state.records_updated = total
    return total


def _refresh_companyfacts(conn: sqlite3.Connection, *, incremental: bool = False) -> int:
    return _refresh_sec_per_ticker(
        conn, "companyfacts", sec_edgar.make_sec_session,
        lambda t, cik, c, s: sec_edgar.collect_company(
            sec_edgar.CompanyRef(t, cik), c, session=s, incremental=incremental,
        ),
        skip_msg="SEC'te yok",
    )


def _refresh_sec_events(conn: sqlite3.Connection, *, write_cache: bool = False) -> int:
    return _refresh_sec_per_ticker(
        conn, "sec_events", sec_events.make_sec_session,
        lambda t, cik, c, s: sec_events.collect_events(
            t, cik, c, session=s, incremental=True,
            write_submissions_cache=write_cache,
        ),
        skip_msg="submissions yok",
    )


def _refresh_damodaran(conn: sqlite3.Connection) -> int:
    from pathlib import Path
    from vi.config import DATA_DIR
    with refresh_session(conn, "damodaran") as state:
        dest = DATA_DIR / "cache" / "damodaran"
        results = damodaran.refresh_all(dest, conn)
        state.records_updated = _sum_positive(results)
    return state.records_updated


def _refresh_splits(conn: sqlite3.Connection) -> int:
    """Stock splits — yfinance historical splits, haftalık sync.

    Nadir eventler (yılda 1-2 ticker). yfinance no-op'ları hızlı döner.
    Paralel 8 worker ile full S&P 500 ~30-60 sn (seri 3-5 dk yerine).
    Metrics/stage_c'den ÖNCE çalıştırılır ki Piotroski eq_offer ve buyback
    skorları split-adjusted beslenebilsin.
    """
    with refresh_session(conn, "splits") as state:
        tickers = [t for t, _cik in _active_companies(conn)]
        if not tickers:
            log.warning("splits: aktif ticker yok, atlandı")
            return 0
        results = yfinance_splits.collect_all(
            conn, tickers,
            max_workers=_YFINANCE_WORKERS,
            rate_limiter=_YFINANCE_PARALLEL_LIMITER,
        )
        state.records_updated = _sum_positive(results)
    return state.records_updated


def _refresh_betas(conn: sqlite3.Connection) -> int:
    """yfinance beta (5-yıl) — haftalık refresh.

    Beta pazar koşullarına göre değişir (NVDA 2020: 1.4, 2025: 2.3).
    Metrics'ten ÖNCE çalıştırılır ki CAPM WACC hesabı güncel beta kullansın.
    "Latest" semantiği: her refresh eski satırı siler, tek güncel kayıt tutar.
    Paralel 8 worker ile full S&P 500 ~30-60 sn (seri 6-7 dk yerine).
    """
    with refresh_session(conn, "betas") as state:
        tickers = [t for t, _cik in _active_companies(conn)]
        if not tickers:
            log.warning("betas: aktif ticker yok, atlandı")
            return 0
        results = yfinance_betas.collect_all(
            conn, tickers,
            max_workers=_YFINANCE_WORKERS,
            rate_limiter=_YFINANCE_PARALLEL_LIMITER,
        )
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


def _db_path_of(conn: sqlite3.Connection) -> str | None:
    """Ana DB dosya yolunu çıkar (:memory: için None)."""
    for row in conn.execute("PRAGMA database_list").fetchall():
        try:
            name, path = row[1], row[2]
        except (IndexError, KeyError):
            continue
        if name == "main":
            return path or None
    return None


def _run_sec_chain(db_path: str) -> dict[str, int]:
    """SEC grubu: sec_events → companyfacts (seri; submissions cache paylaşımı).

    İkisi aynı SEC rate limiter'ını paylaşır, paralel çalışamazlar (toplam
    5 req/s zaten tek thread'de doluyor). Ayrı thread'de paket halinde koşar.
    """
    from vi.db import connect as _db_connect
    out: dict[str, int] = {}
    conn = _db_connect(path=db_path)
    try:
        try:
            out["sec_events"] = _refresh_sec_events(conn, write_cache=True)
        except Exception:
            log.exception("sec_events haftalık job başarısız")
            out["sec_events"] = -1
        try:
            out["companyfacts"] = _refresh_companyfacts(conn, incremental=True)
        except Exception:
            log.exception("companyfacts haftalık job başarısız")
            out["companyfacts"] = -1
    finally:
        conn.close()
    return out


def _run_yfinance_chain(db_path: str) -> dict[str, int]:
    """yfinance grubu: splits → betas (seri outer; her biri inner 8-worker paralel).

    Yahoo Finance soft rate limit'i bir chain içinde 8 concurrent ile doyurulur;
    iki chain'i outer paralel yapmak contention riski getirir.
    """
    from vi.db import connect as _db_connect
    out: dict[str, int] = {}
    conn = _db_connect(path=db_path)
    try:
        try:
            out["splits"] = _refresh_splits(conn)
        except Exception:
            log.exception("splits haftalık job başarısız")
            out["splits"] = -1
        try:
            out["betas"] = _refresh_betas(conn)
        except Exception:
            log.exception("betas haftalık job başarısız")
            out["betas"] = -1
    finally:
        conn.close()
    return out


def _job_weekly(conn: sqlite3.Connection) -> dict[str, int]:
    """Pazartesi 06:00 UTC: universe → [SEC ∥ yfinance] → stage_c → metrics.

    Paralel yapı:
      1. universe (kısa, seri)
      2. Eşzamanlı iki grup:
         - SEC grubu: sec_events → companyfacts (ortak rate limiter, seri)
         - yfinance grubu: splits → betas (her biri inner 8-worker paralel)
      3. stage_c + metrics (fundamentals'a bağımlı, seri)

    companyfacts'te `incremental=True` ile ~%95 ticker skip edilir (yeni 10-K
    yoksa fetch atlanır). yfinance chain'i SEC ile aynı anda çalıştığı için
    sec_events + companyfacts süresinin altında kalır (toplam = max(SEC, yfin)).
    """
    out: dict[str, int] = {}

    try:
        out["universe"] = _refresh_universe(conn)
    except Exception:
        log.exception("universe haftalık job başarısız")
        out["universe"] = -1

    db_path = _db_path_of(conn)
    if db_path:
        # İki grup paralel. Her biri kendi connection'ını açar (WAL OK).
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="vi-weekly") as pool:
            futures = {
                pool.submit(_run_sec_chain, db_path): "sec",
                pool.submit(_run_yfinance_chain, db_path): "yfin",
            }
            for fut in as_completed(futures):
                group = futures[fut]
                try:
                    out.update(fut.result())
                except Exception:
                    log.exception("%s grubu başarısız", group)
    else:
        # :memory: veya path bulunamadı — seri fallback.
        log.warning("weekly: DB path bulunamadı, seri fallback")
        out.update(_run_sec_chain_serial(conn))
        out.update(_run_yfinance_chain_serial(conn))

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

    # DQI audit özeti — weekly trigger sonunda production readiness sinyali.
    try:
        from vi.data_quality import format_summary, run_audit
        report = run_audit(conn)
        log.info("[DQI] %s", format_summary(report))
        out["dqi_ready"] = report.dqi_ge_95
    except Exception:
        log.exception("DQI audit başarısız (non-critical)")
        out["dqi_ready"] = -1
    return out


def _run_sec_chain_serial(conn: sqlite3.Connection) -> dict[str, int]:
    """Fallback: ana connection üzerinden seri SEC refresh."""
    out: dict[str, int] = {}
    try:
        out["sec_events"] = _refresh_sec_events(conn, write_cache=True)
    except Exception:
        log.exception("sec_events haftalık job başarısız")
        out["sec_events"] = -1
    try:
        out["companyfacts"] = _refresh_companyfacts(conn, incremental=True)
    except Exception:
        log.exception("companyfacts haftalık job başarısız")
        out["companyfacts"] = -1
    return out


def _run_yfinance_chain_serial(conn: sqlite3.Connection) -> dict[str, int]:
    """Fallback: ana connection üzerinden seri yfinance refresh."""
    out: dict[str, int] = {}
    try:
        out["splits"] = _refresh_splits(conn)
    except Exception:
        log.exception("splits haftalık job başarısız")
        out["splits"] = -1
    try:
        out["betas"] = _refresh_betas(conn)
    except Exception:
        log.exception("betas haftalık job başarısız")
        out["betas"] = -1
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
