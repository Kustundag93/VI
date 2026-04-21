"""yfinance beta collector.

Beta = S&P 500'e göre volatilite ölçüsü (CAPM'in β değişkeni).
- beta = 1.0 → piyasa ile aynı dalgalanma
- beta < 1.0 → defensive (KO 0.36, AEE 0.53 — utility/staple)
- beta > 1.0 → offensive (NVDA 2.3 — tech growth)

yfinance Ticker.info['beta'] ~5-yıl aylık regression (Yahoo Finance konvansiyonu).
Company-specific WACC hesabında CAPM cost-of-equity formülü için kritik:

    cost_of_equity = risk_free_rate + beta × equity_risk_premium

Bu sayede sektör ortalama WACC yerine şirket-bazlı WACC hesaplanabilir
(MSFT beta 1.1 vs küçük SaaS beta 1.8 → farklı WACC, aynı sektör).

Storage: company_metrics tablosuna `metric_name='beta_5y'` olarak yazılır,
fiscal_year = current calendar year (beta güncel değer, tarihsel değil).
"""
from __future__ import annotations

import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Callable, Iterable, Optional

from vi.collectors.rate_limit import RateLimiter
from vi.data_quality import collector_run

log = logging.getLogger(__name__)

# Beta fiyat endpoint'inden daha hafif — 2 req/sn yeterli.
_DEFAULT_RATE_LIMITER = RateLimiter(calls_per_second=2.0)


def default_fetcher(ticker: str) -> Optional[float]:
    """yfinance Ticker.info['beta'] → float (veya None eksikse)."""
    import yfinance as yf
    info = yf.Ticker(ticker).info
    beta = info.get("beta")
    if beta is None:
        return None
    try:
        return float(beta)
    except (TypeError, ValueError):
        return None


def _upsert_beta(
    conn: sqlite3.Connection, ticker: str, beta: float, as_of_year: int,
) -> None:
    """company_metrics tablosuna beta yaz — "latest" semantiği.

    Beta point-in-time bir metrik (5-yıl rolling regression); fiscal_year
    semantiği yok. Her refresh'te eski beta kaydı silinir, güncel yıl tek
    satır olarak yazılır. Böylece yıllar geçse bile ticker başına tek satır
    kalır, `get_company_wacc` fiscal_year DESC ORDER ile her zaman doğru
    "latest"i alır.
    """
    conn.execute(
        "DELETE FROM company_metrics WHERE ticker=? AND metric_name='beta_5y'",
        (ticker.upper(),),
    )
    conn.execute(
        """INSERT INTO company_metrics
           (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, 'beta_5y', ?, CURRENT_TIMESTAMP)""",
        (ticker.upper(), as_of_year, float(beta)),
    )


def collect_ticker(
    ticker: str,
    conn: sqlite3.Connection,
    *,
    fetcher: Callable[[str], Optional[float]] = default_fetcher,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
) -> int:
    """Tek ticker için beta çek ve yaz. Returns: 0 (yoksa) veya 1 (yazıldı)."""
    ticker = ticker.upper()
    with collector_run(conn, "yfinance_betas", ticker=ticker) as h:
        rate_limiter.wait()
        beta = fetcher(ticker)
        if beta is None:
            h.mark_skipped("no_beta")
            return 0
        as_of_year = datetime.now(timezone.utc).year
        _upsert_beta(conn, ticker, beta, as_of_year)
        h.set_records(1)
        return 1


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
    fetcher: Callable[[str], Optional[float]] = default_fetcher,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
    max_workers: int = 1,
) -> dict[str, int]:
    """Çoklu ticker beta collect. Hata log'lanır, devam edilir.

    max_workers > 1 ise ThreadPoolExecutor ile paralel çalışır. Her worker
    kendi SQLite connection'ını açar (WAL mode concurrent write güvenli).
    Rate limiter paylaşımlı ve thread-safe — toplam req/s tavanı korunur.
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
                log.exception("%s beta collect başarısız", t)
                results[t] = -1
        return results

    # Paralel mode: her worker kendi connection'ını açar.
    db_path = _db_path_of(conn)
    if not db_path:
        log.warning("beta: :memory: DB — paralel mode kapatıldı, seri çalışıyor")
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
                log.exception("%s beta collect başarısız", ticker)
                results[ticker] = -1
    return results
