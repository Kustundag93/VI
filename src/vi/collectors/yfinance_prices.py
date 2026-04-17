"""yfinance daily OHLCV + adj_close collector.

Spec:
  - Bölüm 1.2: Daily, 10 yıl, OHLCV + adj_close
  - Bölüm 2.4: yfinance birincil; Stooq yedek (burada implement edilmedi)
  - Bölüm 2.6: Rate limit belirsiz, blocking riski; yaymalı + incremental
  - Market cap / EV türetilmiş (price × diluted_shares) — ayrı query'de hesaplanır

Tasarım:
  - `fetcher` callable inject edilebilir (test için)
  - Incremental: son trade_date + 1'den başla
  - Retry yok — başarısız ticker'ı log'la, devam et; user re-run edebilir
  - RateLimiter ile tickler arası nezaket bekleme
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Iterable, Optional

import pandas as pd

from vi.collectors.rate_limit import RateLimiter

log = logging.getLogger(__name__)

DEFAULT_HISTORY_YEARS = 10
# Bölüm 2.6: yfinance için daha muhafazakar (ikinci başına bir istek = 400 ticker ~7 dk)
_DEFAULT_RATE_LIMITER = RateLimiter(calls_per_second=1.0)


def default_fetcher(ticker: str, start: str, end: Optional[str] = None) -> pd.DataFrame:
    """yfinance.Ticker().history() — auto_adjust=False, OHLCV + Adj Close döner."""
    import yfinance as yf
    return yf.Ticker(ticker).history(
        start=start, end=end, auto_adjust=False, actions=False,
    )


def latest_trade_date(conn: sqlite3.Connection, ticker: str) -> Optional[str]:
    row = conn.execute(
        "SELECT MAX(trade_date) AS d FROM prices WHERE ticker = ?",
        (ticker,),
    ).fetchone()
    return row["d"] if row and row["d"] else None


def _as_float(v) -> Optional[float]:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:   # NaN check (NaN != NaN)
        return None
    return f


def _as_int(v) -> Optional[int]:
    f = _as_float(v)
    if f is None:
        return None
    return int(f)


def _df_to_rows(ticker: str, df: pd.DataFrame) -> list[tuple]:
    rows: list[tuple] = []
    for ts, row in df.iterrows():
        if isinstance(ts, pd.Timestamp):
            date_str = ts.strftime("%Y-%m-%d")
        else:
            date_str = str(ts)[:10]
        rows.append((
            ticker,
            date_str,
            _as_float(row.get("Open")),
            _as_float(row.get("High")),
            _as_float(row.get("Low")),
            _as_float(row.get("Close")),
            _as_float(row.get("Adj Close")),
            _as_int(row.get("Volume")),
        ))
    return rows


def upsert_prices(conn: sqlite3.Connection, rows: list[tuple]) -> int:
    if not rows:
        return 0
    # Tamamen None olan satırları atla (yfinance bazen halted günler için boş basar)
    valid = [r for r in rows if any(v is not None for v in r[2:7])]
    if not valid:
        return 0
    conn.executemany(
        """
        INSERT OR REPLACE INTO prices
            (ticker, trade_date, open, high, low, close, adj_close, volume)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        valid,
    )
    return len(valid)


def _start_date_for(conn, ticker, *, years, incremental) -> str:
    if incremental:
        last = latest_trade_date(conn, ticker)
        if last:
            return (date.fromisoformat(last) + timedelta(days=1)).isoformat()
    return (datetime.now(timezone.utc).date() - timedelta(days=int(365.25 * years))).isoformat()


def collect_ticker(
    ticker: str,
    conn: sqlite3.Connection,
    *,
    fetcher: Callable[..., pd.DataFrame] = default_fetcher,
    years: int = DEFAULT_HISTORY_YEARS,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
    incremental: bool = True,
) -> int:
    start = _start_date_for(conn, ticker, years=years, incremental=incremental)

    rate_limiter.wait()
    df = fetcher(ticker, start, None)
    if df is None or df.empty:
        return 0

    rows = _df_to_rows(ticker, df)
    return upsert_prices(conn, rows)


def collect_all(
    conn: sqlite3.Connection,
    tickers: Iterable[str],
    *,
    fetcher: Callable[..., pd.DataFrame] = default_fetcher,
    years: int = DEFAULT_HISTORY_YEARS,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
    incremental: bool = True,
) -> dict[str, int]:
    results: dict[str, int] = {}
    for t in tickers:
        try:
            n = collect_ticker(
                t, conn,
                fetcher=fetcher, years=years,
                rate_limiter=rate_limiter, incremental=incremental,
            )
            conn.commit()
            results[t] = n
        except Exception:   # noqa: BLE001
            log.exception("%s başarısız", t)
            results[t] = -1
    return results
