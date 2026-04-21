"""yfinance stock split collector.

SEC companyfacts API split-adjusted share count döndürmüyor; bu modül
eksik veriyi yfinance üzerinden doldurur.

Spec:
  - Split'ler nadir (bir ticker ortalama 0-3 split / 10 yıl). Full tarihçe
    bir request'te gelir (idempotent INSERT OR REPLACE).
  - yfinance 1.2.x: Ticker.splits → pandas Series (DatetimeIndex → ratio).
  - Fetcher callable inject edilebilir (test için).
  - collector_run ile audit trail.
"""
from __future__ import annotations

import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Iterable, Optional

import pandas as pd

from vi.collectors.rate_limit import RateLimiter
from vi.data_quality import collector_run
from vi.splits import upsert_splits

log = logging.getLogger(__name__)

# Split'ler fiyat endpoint'inden daha hafif — 2 req/sn nezaket yeterli.
_DEFAULT_RATE_LIMITER = RateLimiter(calls_per_second=2.0)


def default_fetcher(ticker: str) -> pd.Series:
    """yfinance.Ticker.splits — historical splits Series döner.

    Index: DatetimeIndex (UTC veya tz-naive). Values: float ratio (10-for-1 → 10.0).
    Split yoksa boş Series döner (hata değil).
    """
    import yfinance as yf
    return yf.Ticker(ticker).splits


def _series_to_rows(splits: pd.Series) -> list[tuple[str, float]]:
    """pandas Series → [(ex_date_iso, ratio), ...] liste."""
    if splits is None or len(splits) == 0:
        return []
    rows: list[tuple[str, float]] = []
    for ts, ratio in splits.items():
        if isinstance(ts, pd.Timestamp):
            date_iso = ts.strftime("%Y-%m-%d")
        else:
            date_iso = str(ts)[:10]
        try:
            r = float(ratio)
        except (TypeError, ValueError):
            continue
        if r <= 0.0 or r == 1.0:
            continue
        rows.append((date_iso, r))
    return rows


def collect_ticker(
    ticker: str,
    conn: sqlite3.Connection,
    *,
    fetcher: Callable[[str], pd.Series] = default_fetcher,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
) -> int:
    """Tek ticker için split tarihçesini çek ve stock_splits tablosuna yaz.

    Returns: yazılan satır sayısı (0 = ticker'ın split'i yok, hata değil).
    """
    ticker = ticker.upper()
    with collector_run(conn, "yfinance_splits", ticker=ticker) as h:
        rate_limiter.wait()
        splits = fetcher(ticker)
        rows = _series_to_rows(splits)
        if not rows:
            h.mark_skipped("no_splits")
            return 0
        n = upsert_splits(conn, ticker, rows, source="yfinance")
        h.set_records(n)
        return n


def _db_path_of(conn: sqlite3.Connection) -> Optional[str]:
    """Ana DB dosya yolunu çıkar (:memory: için None)."""
    for row in conn.execute("PRAGMA database_list").fetchall():
        try:
            name, path = row[1], row[2]
        except (IndexError, KeyError):
            continue
        if name == "main":
            return path or None
    return None


def collect_all(
    conn: sqlite3.Connection,
    tickers: Iterable[str],
    *,
    fetcher: Callable[[str], pd.Series] = default_fetcher,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
    max_workers: int = 1,
) -> dict[str, int]:
    """Çoklu ticker split collect. Hata alan ticker log'lanır, devam edilir.

    max_workers > 1 ise ThreadPoolExecutor ile paralel çalışır. Her worker
    kendi SQLite connection'ını açar (WAL mode). Rate limiter paylaşımlı.
    max_workers=1 (default) seri davranışı bozmaz.
    """
    tickers_list = list(tickers)
    if max_workers <= 1 or len(tickers_list) <= 1:
        results: dict[str, int] = {}
        for t in tickers_list:
            try:
                n = collect_ticker(
                    t, conn, fetcher=fetcher, rate_limiter=rate_limiter,
                )
                conn.commit()
                results[t] = n
            except Exception:   # noqa: BLE001
                log.exception("%s split collect başarısız", t)
                results[t] = -1
        return results

    db_path = _db_path_of(conn)
    if not db_path:
        log.warning("splits: :memory: DB — paralel mode kapatıldı, seri çalışıyor")
        return collect_all(conn, tickers_list, fetcher=fetcher, rate_limiter=rate_limiter, max_workers=1)

    from vi.db import connect as _db_connect

    def _worker(ticker: str) -> tuple[str, int]:
        worker_conn = _db_connect(path=db_path)
        try:
            n = collect_ticker(
                ticker, worker_conn, fetcher=fetcher, rate_limiter=rate_limiter,
            )
            worker_conn.commit()
            return ticker, n
        finally:
            worker_conn.close()

    results = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {pool.submit(_worker, t): t for t in tickers_list}
        for fut in as_completed(futs):
            ticker = futs[fut]
            try:
                t, n = fut.result()
                results[t] = n
            except Exception:  # noqa: BLE001
                log.exception("%s split collect başarısız", ticker)
                results[ticker] = -1
    return results
