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
from vi.data_quality import collector_run
from vi.utils import coerce_float as _as_float

log = logging.getLogger(__name__)

DEFAULT_HISTORY_YEARS = 10
# Bölüm 2.6: yfinance için daha muhafazakar (ikinci başına bir istek = 400 ticker ~7 dk)
_DEFAULT_RATE_LIMITER = RateLimiter(calls_per_second=1.0)
DEFAULT_BATCH_SIZE = 100
# Incremental mod batch path için cutoff: ticker'ın start'ı son N gün içindeyse batch'e dahil et;
# daha eski (yeni eklenen ticker, full backfill) → tek tek fallback (gereksiz fazla data çekmemek için).
_BATCH_RECENT_DAYS = 60


def default_fetcher(ticker: str, start: str, end: Optional[str] = None) -> pd.DataFrame:
    """yfinance.Ticker().history() — auto_adjust=False, OHLCV + Adj Close döner."""
    import yfinance as yf
    return yf.Ticker(ticker).history(
        start=start, end=end, auto_adjust=False, actions=False,
    )


def default_batch_fetcher(
    tickers: list[str], start: str, end: Optional[str] = None,
) -> pd.DataFrame:
    """yfinance.download() — tek HTTP round-trip ile çoklu ticker.

    Multi-ticker'da columns MultiIndex döner: (ticker, field).
    Tek ticker'da flat columns döner — `_split_batch_df` her iki durumu normalize eder.
    """
    import yfinance as yf
    return yf.download(
        tickers=tickers,
        start=start,
        end=end,
        auto_adjust=False,
        actions=False,
        group_by="ticker",
        threads=True,
        progress=False,
    )


def _split_batch_df(
    batch_df: pd.DataFrame, tickers: list[str],
) -> dict[str, pd.DataFrame]:
    """Multi-ticker yf.download çıktısını ticker → DataFrame map'ine ayrıştır.

    yfinance tek ticker'da flat, çoklu ticker'da (ticker, field) MultiIndex columns döner.
    """
    out: dict[str, pd.DataFrame] = {}
    if batch_df is None or batch_df.empty:
        return out
    if len(tickers) == 1:
        df = batch_df.dropna(how="all")
        if isinstance(df.columns, pd.MultiIndex):
            t = tickers[0]
            if t in df.columns.get_level_values(0):
                df = df[t]
        out[tickers[0]] = df
        return out
    if not isinstance(batch_df.columns, pd.MultiIndex):
        # yfinance bazen tek-ticker davranışı sergiler (örn. tüm batch boş)
        return out
    available = set(batch_df.columns.get_level_values(0))
    for t in tickers:
        if t not in available:
            continue
        sub = batch_df[t].dropna(how="all")
        if not sub.empty:
            out[t] = sub
    return out


def _filter_from(df: pd.DataFrame, start_iso: str) -> pd.DataFrame:
    """Index'i string-ISO seviyesinde filtrele (tz-agnostic)."""
    if df.empty:
        return df
    idx = df.index
    if isinstance(idx, pd.DatetimeIndex):
        keys = idx.strftime("%Y-%m-%d")
    else:
        keys = pd.Index([str(x)[:10] for x in idx])
    mask = keys >= start_iso
    return df.loc[mask]


def latest_trade_date(conn: sqlite3.Connection, ticker: str) -> Optional[str]:
    row = conn.execute(
        "SELECT MAX(trade_date) AS d FROM prices WHERE ticker = ?",
        (ticker,),
    ).fetchone()
    return row["d"] if row and row["d"] else None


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
    with collector_run(
        conn, "yfinance_prices", ticker=ticker,
        incremental=incremental, years=years,
    ) as h:
        start = _start_date_for(conn, ticker, years=years, incremental=incremental)
        rate_limiter.wait()
        df = fetcher(ticker, start, None)
        if df is None or df.empty:
            h.mark_skipped("empty_response")
            return 0
        rows = _df_to_rows(ticker, df)
        written = upsert_prices(conn, rows)
        h.set_records(written)
        return written


def collect_all(
    conn: sqlite3.Connection,
    tickers: Iterable[str],
    *,
    fetcher: Callable[..., pd.DataFrame] = default_fetcher,
    batch_fetcher: Optional[Callable[..., pd.DataFrame]] = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    years: int = DEFAULT_HISTORY_YEARS,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
    incremental: bool = True,
) -> dict[str, int]:
    """Çoklu ticker price collect.

    `batch_fetcher` verilmezse eski tek-tek davranış (geriye dönük uyum).
    Verilirse: incremental ticker'lar (start son 60 gün içinde) chunk'lar
    halinde tek HTTP çağrısıyla indirilir; eski/yeni-eklenen ticker'lar tek tek.
    Batch çağrısı başarısız olursa o chunk için ticker bazına fallback yapılır.
    """
    tickers = list(tickers)
    if batch_fetcher is None:
        return _collect_all_serial(
            conn, tickers,
            fetcher=fetcher, years=years,
            rate_limiter=rate_limiter, incremental=incremental,
        )
    return _collect_all_batched(
        conn, tickers,
        fetcher=fetcher, batch_fetcher=batch_fetcher, batch_size=batch_size,
        years=years, rate_limiter=rate_limiter, incremental=incremental,
    )


def _collect_all_serial(
    conn: sqlite3.Connection,
    tickers: list[str],
    *,
    fetcher: Callable[..., pd.DataFrame],
    years: int,
    rate_limiter: RateLimiter,
    incremental: bool,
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


def _collect_all_batched(
    conn: sqlite3.Connection,
    tickers: list[str],
    *,
    fetcher: Callable[..., pd.DataFrame],
    batch_fetcher: Callable[..., pd.DataFrame],
    batch_size: int,
    years: int,
    rate_limiter: RateLimiter,
    incremental: bool,
) -> dict[str, int]:
    results: dict[str, int] = {}
    starts = {
        t: _start_date_for(conn, t, years=years, incremental=incremental)
        for t in tickers
    }
    cutoff = (
        datetime.now(timezone.utc).date() - timedelta(days=_BATCH_RECENT_DAYS)
    ).isoformat()
    batch_tickers = [t for t in tickers if starts[t] >= cutoff]
    serial_tickers = [t for t in tickers if starts[t] < cutoff]

    for i in range(0, len(batch_tickers), batch_size):
        chunk = batch_tickers[i:i + batch_size]
        chunk_start = min(starts[t] for t in chunk)
        rate_limiter.wait()
        try:
            df = batch_fetcher(chunk, chunk_start, None)
        except Exception:   # noqa: BLE001
            log.exception(
                "batch download başarısız (%d ticker), tek-tek fallback", len(chunk),
            )
            results.update(_collect_all_serial(
                conn, chunk,
                fetcher=fetcher, years=years,
                rate_limiter=rate_limiter, incremental=incremental,
            ))
            continue

        per_ticker = _split_batch_df(df, chunk)
        for t in chunk:
            ticker_df = per_ticker.get(t)
            if ticker_df is None or ticker_df.empty:
                # Batch'te yok → tek tek dene (yfinance bazen halted/delisted olarak düşer)
                try:
                    n = collect_ticker(
                        t, conn,
                        fetcher=fetcher, years=years,
                        rate_limiter=rate_limiter, incremental=incremental,
                    )
                    conn.commit()
                    results[t] = n
                except Exception:   # noqa: BLE001
                    log.exception("%s fallback başarısız", t)
                    results[t] = -1
                continue
            filtered = _filter_from(ticker_df, starts[t])
            rows = _df_to_rows(t, filtered)
            results[t] = upsert_prices(conn, rows)
            conn.commit()

    if serial_tickers:
        results.update(_collect_all_serial(
            conn, serial_tickers,
            fetcher=fetcher, years=years,
            rate_limiter=rate_limiter, incremental=incremental,
        ))
    return results
