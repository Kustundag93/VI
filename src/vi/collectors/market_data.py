"""PM (Portfolio Manager) market_context data collectors.

Dört katman:
  - Katman 1: FRED makro (DGS10/DGS2/T10Y2Y/BAMLH0A0HYM2/DTWEXBGS/FEDFUNDS) → vi.collectors.fred
  - Katman 2: SPY forward P/E → equity_forward_metrics
  - Katman 3: VIX term structure (^VIX3M) → macro_series; sektör ETF returns → prices
  - Katman 4: earnings calendar → earnings_calendar; 8-K events → mevcut sec_events

Bu modül VIX3M + sektör ETF + forward P/E + earnings calendar collect'ini sağlar.
FRED kısmı `vi.collectors.fred.refresh_all` ile hâlihazırda akıyor.

Tasarım:
  - yfinance ext API dependency (flaky olabilir) — graceful degrade
  - Rate limit: yfinance_prices'ın RateLimiter'ı ile uyumlu (1 req/s)
  - Test için fetcher injectable
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timezone
from typing import Callable, Iterable, Optional

from vi.collectors.rate_limit import RateLimiter
from vi.utils import coerce_float as _coerce_float

log = logging.getLogger(__name__)

# --- Sabitler -------------------------------------------------------------

# S&P 500 sektör SPDR ETF'leri — 11 sektör
# PM Katman 3: sektör rotasyonu + defensive/cyclical ratio için 30D return
SECTOR_ETFS: tuple[str, ...] = (
    "XLK",   # Technology
    "XLF",   # Financials
    "XLV",   # Health Care
    "XLY",   # Consumer Discretionary
    "XLP",   # Consumer Staples
    "XLE",   # Energy
    "XLI",   # Industrials
    "XLU",   # Utilities
    "XLB",   # Materials
    "XLRE",  # Real Estate
    "XLC",   # Communication Services
)

# Defensive vs cyclical sınıflandırma (PM ratio için)
DEFENSIVE_SECTORS: tuple[str, ...] = ("XLP", "XLU", "XLV")
CYCLICAL_SECTORS: tuple[str, ...] = ("XLY", "XLI", "XLK")

# VIX term structure — spot VIX (FRED'de VIXCLS) vs 3-month (^VIX3M yfinance)
VIX_TERM_TICKER = "^VIX3M"

# Forward P/E çekilecek endeksler + sektör ETF'leri
FORWARD_PE_TICKERS: tuple[str, ...] = ("SPY",) + SECTOR_ETFS

_DEFAULT_RATE_LIMITER = RateLimiter(calls_per_second=1.0)


# --- yfinance wrappers (test için injectable) -----------------------------

def _default_history_fetcher(ticker: str, period: str = "3mo"):
    """yfinance history — tek ticker, kısa pencere (VIX3M için yeterli)."""
    import yfinance as yf
    return yf.Ticker(ticker).history(period=period, auto_adjust=False, actions=False)


def _default_info_fetcher(ticker: str) -> dict:
    """yfinance .info — forward_pe + earnings date için."""
    import yfinance as yf
    return yf.Ticker(ticker).info or {}


def _default_calendar_fetcher(ticker: str):
    """yfinance .calendar — sonraki earnings date."""
    import yfinance as yf
    return yf.Ticker(ticker).calendar


# --- VIX term structure ---------------------------------------------------

def refresh_vix_term(
    conn: sqlite3.Connection,
    *,
    fetcher: Callable = _default_history_fetcher,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
    period: str = "3mo",
) -> int:
    """^VIX3M close değerlerini macro_series'e yazar (series_id='VIX3M').

    PM term structure: VIXCLS (spot) < VIX3M → contango (normal);
                        VIXCLS > VIX3M → backwardation (stres).
    """
    rate_limiter.wait()
    try:
        df = fetcher(VIX_TERM_TICKER, period)
    except Exception:   # noqa: BLE001
        log.exception("VIX3M fetch başarısız")
        return 0
    if df is None or len(df) == 0:
        return 0

    rows: list[tuple[str, str, float]] = []
    for ts, row in df.iterrows():
        close = row.get("Close")
        if close is None or (isinstance(close, float) and close != close):
            continue
        try:
            close_f = float(close)
        except (TypeError, ValueError):
            continue
        date_str = ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)[:10]
        rows.append(("VIX3M", date_str, close_f))

    if not rows:
        return 0
    conn.executemany(
        "INSERT OR REPLACE INTO macro_series (series_id, observation_date, value) VALUES (?, ?, ?)",
        rows,
    )
    return len(rows)


# --- Sektör ETF fiyatları ------------------------------------------------

def refresh_sector_etfs(
    conn: sqlite3.Connection,
    *,
    fetcher: Optional[Callable] = None,
    batch_fetcher: Optional[Callable] = None,
    incremental: bool = True,
) -> dict[str, int]:
    """11 sektör ETF'sini prices tablosuna çeker.

    Mevcut yfinance_prices.collect_all'u kullanır (batch path + incremental).
    """
    from vi.collectors import yfinance_prices
    fetcher = fetcher or yfinance_prices.default_fetcher
    batch_fetcher = batch_fetcher or yfinance_prices.default_batch_fetcher
    return yfinance_prices.collect_all(
        conn, list(SECTOR_ETFS),
        fetcher=fetcher, batch_fetcher=batch_fetcher,
        incremental=incremental,
    )


# --- Forward P/E ---------------------------------------------------------

def refresh_forward_pe(
    conn: sqlite3.Connection,
    tickers: Iterable[str] = FORWARD_PE_TICKERS,
    *,
    fetcher: Callable[[str], dict] = _default_info_fetcher,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
    now: Optional[datetime] = None,
) -> dict[str, int]:
    """yfinance .info içinden forwardPE + trailingPE'yi equity_forward_metrics'e yazar.

    Dönüş: {ticker: metric_count_written}.
    """
    now = now or datetime.now(timezone.utc)
    as_of = now.strftime("%Y-%m-%d")
    refreshed = now.strftime("%Y-%m-%d %H:%M:%S")
    results: dict[str, int] = {}

    for t in tickers:
        rate_limiter.wait()
        try:
            info = fetcher(t) or {}
        except Exception:   # noqa: BLE001
            log.exception("%s forward_pe fetch başarısız", t)
            results[t] = -1
            continue

        rows: list[tuple[str, str, str, float, str]] = []
        for src_key, metric_name in (
            ("forwardPE", "forward_pe"),
            ("trailingPE", "trailing_pe"),
            ("forwardEps", "forward_eps"),
        ):
            raw = info.get(src_key)
            val = _coerce_float(raw)
            if val is None:
                continue
            rows.append((t, metric_name, as_of, val, refreshed))

        if not rows:
            results[t] = 0
            continue

        conn.executemany(
            """INSERT OR REPLACE INTO equity_forward_metrics
               (ticker, metric_name, as_of_date, value, last_refreshed)
               VALUES (?, ?, ?, ?, ?)""",
            rows,
        )
        results[t] = len(rows)

    return results


# --- Earnings calendar ---------------------------------------------------

def refresh_earnings_calendar(
    conn: sqlite3.Connection,
    tickers: Iterable[str],
    *,
    fetcher: Callable = _default_calendar_fetcher,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
    now: Optional[datetime] = None,
) -> dict[str, Optional[str]]:
    """Her ticker için sonraki earnings date'i earnings_calendar tablosuna yazar.

    yfinance `.calendar` dönen nesne sürüm bazında değişebiliyor:
      - DataFrame (eski): columns=['Value'], index='Earnings Date'
      - dict (yeni): {'Earnings Date': [date, date]}
    Test için fetcher injectable.
    """
    now = now or datetime.now(timezone.utc)
    refreshed = now.strftime("%Y-%m-%d %H:%M:%S")
    results: dict[str, Optional[str]] = {}

    for t in tickers:
        rate_limiter.wait()
        try:
            cal = fetcher(t)
        except Exception:   # noqa: BLE001
            log.exception("%s earnings calendar fetch başarısız", t)
            results[t] = None
            continue

        next_date = _extract_next_earnings_date(cal)
        results[t] = next_date
        conn.execute(
            """INSERT OR REPLACE INTO earnings_calendar
               (ticker, next_earnings_date, last_refreshed) VALUES (?, ?, ?)""",
            (t, next_date, refreshed),
        )

    return results


# --- Helpers -------------------------------------------------------------

def _extract_next_earnings_date(cal) -> Optional[str]:
    """yfinance calendar (dict veya DataFrame) → ISO earnings date."""
    if isinstance(cal, dict):
        val = cal.get("Earnings Date")
    else:
        try:
            import pandas as pd
            if not (isinstance(cal, pd.DataFrame) and "Earnings Date" in cal.index):
                return None
            val = cal.loc["Earnings Date"].iloc[0]
        except Exception:   # noqa: BLE001
            return None
    if isinstance(val, (list, tuple)):
        val = val[0] if val else None
    return _to_iso(val)


def _to_iso(v) -> Optional[str]:
    if v is None:
        return None
    if hasattr(v, "strftime"):
        try:
            return v.strftime("%Y-%m-%d")
        except Exception:   # noqa: BLE001
            return None
    return str(v)[:10] or None
