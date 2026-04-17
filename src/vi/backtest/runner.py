"""Backtest runner — basit tarihsel replay.

v1 kapsamı:
  - Annual rebalance (default)
  - Her rebalance tarihinde: PIT universe + basit quality score
  - Top-N equal-weight allocation (fractional shares)
  - Arası mark-to-market, rebalance'da trade

Scoring (v1): Piotroski F-Score >= min_piotroski + ROIC bonusu
  Score = piotroski + min(roic_classical, 0.5) * 20

Stage A/B/C'nin full PIT versiyonları bu runner'a entegre değil (phase 2).
v1 amacı: pipeline framework'u canlı + "ucuz" dataset üzerinde test edilebilir.

CAGR = (final/initial)^(1/years) - 1
Total return = (final/initial) - 1
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from vi.backtest.metrics import (
    PerformanceMetrics, compute_metrics, fetch_benchmark_values,
)
from vi.backtest.point_in_time import (
    DEFAULT_FILING_LAG_DAYS, PointInTimeContext,
    active_tickers_at, visible_latest_price, visible_metric_series,
)

log = logging.getLogger(__name__)


_EXCLUDED_SECTORS_DEFAULT: tuple[str, ...] = ("Financials", "Utilities", "Real Estate")
_REBALANCE_FREQS: frozenset[str] = frozenset({"annual", "quarterly"})


@dataclass
class BacktestConfig:
    start_date: str                             # ISO yyyy-mm-dd
    end_date: str
    initial_capital: float = 50_000.0
    top_n: int = 10
    rebalance_freq: str = "annual"
    min_piotroski: int = 5
    exclude_sectors: list[str] = field(
        default_factory=lambda: list(_EXCLUDED_SECTORS_DEFAULT)
    )
    filing_lag_days: int = DEFAULT_FILING_LAG_DAYS
    benchmark_ticker: Optional[str] = "SPY"    # None → skip benchmark metrics
    risk_free_rate_annual: float = 0.0          # Sharpe rf (default 0)
    # universe_changes log'u tarihsel değilse (tek snapshot), PIT'te boş
    # dönerse current aktif universe'e düş. Survivorship bias getirir;
    # açıkça işaretli. False → strict PIT (boş seçim olabilir).
    universe_fallback_to_current: bool = True

    def __post_init__(self) -> None:
        if self.rebalance_freq not in _REBALANCE_FREQS:
            raise ValueError(
                f"rebalance_freq must be one of {_REBALANCE_FREQS}, got {self.rebalance_freq!r}"
            )
        if self.initial_capital <= 0:
            raise ValueError("initial_capital > 0 olmalı")
        if self.top_n <= 0:
            raise ValueError("top_n > 0 olmalı")
        s = date.fromisoformat(self.start_date)
        e = date.fromisoformat(self.end_date)
        if s >= e:
            raise ValueError("start_date < end_date olmalı")


@dataclass
class BacktestReport:
    config: BacktestConfig
    rebalance_dates: list[str]
    portfolio_values: list[float]               # her rebalance başında + final (N+1)
    tickers_held: list[list[str]]               # her rebalance'da seçilen
    initial_value: float
    final_value: float
    final_date: str
    total_return_pct: float
    cagr: float
    years_elapsed: float
    n_rebalances: int
    # Performance metrics
    metrics: Optional[PerformanceMetrics] = None
    # Benchmark (opsiyonel, BacktestConfig.benchmark_ticker None ise yok)
    benchmark_ticker: Optional[str] = None
    benchmark_values: Optional[list[float]] = None   # aynı tarihlerde price
    benchmark_total_return: Optional[float] = None
    benchmark_cagr: Optional[float] = None

    @property
    def summary_line(self) -> str:
        base = (
            f"Start ${self.initial_value:,.0f} -> Final ${self.final_value:,.0f} "
            f"({self.total_return_pct*100:+.1f}%, CAGR {self.cagr*100:+.2f}%), "
            f"{self.n_rebalances} rebalances over {self.years_elapsed:.1f} years"
        )
        if self.benchmark_total_return is not None:
            base += (
                f" | {self.benchmark_ticker} total {self.benchmark_total_return*100:+.1f}%"
                f" CAGR {(self.benchmark_cagr or 0)*100:+.2f}%"
            )
        if self.metrics and self.metrics.beta is not None:
            base += (
                f" | alpha {self.metrics.alpha_annual*100:+.2f}%"
                f" beta {self.metrics.beta:.2f}"
                f" sharpe {self.metrics.sharpe:.2f}"
                f" maxDD {self.metrics.max_drawdown_pct*100:.1f}%"
            )
        return base


def _rebalance_dates(config: BacktestConfig) -> list[str]:
    start = date.fromisoformat(config.start_date)
    end = date.fromisoformat(config.end_date)
    out: list[str] = []
    cur = start
    while cur <= end:
        out.append(cur.isoformat())
        if config.rebalance_freq == "annual":
            try:
                cur = date(cur.year + 1, cur.month, cur.day)
            except ValueError:
                # Feb 29 leap → fall back
                cur = date(cur.year + 1, cur.month, 28)
        else:  # quarterly
            cur = cur + timedelta(days=91)
    return out


def _score_ticker(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    ctx: PointInTimeContext,
    min_piotroski: int,
) -> Optional[float]:
    """Basit quality score. Piotroski minimum + ROIC bonusu."""
    piotroski_series = visible_metric_series(
        conn, ticker, "piotroski_fscore", ctx=ctx,
    )
    if not piotroski_series:
        return None
    latest_year = max(piotroski_series.keys())
    piotroski = piotroski_series[latest_year]
    if piotroski < min_piotroski:
        return None

    roic_series = visible_metric_series(conn, ticker, "roic_classical", ctx=ctx)
    roic = roic_series[max(roic_series.keys())] if roic_series else 0.0

    return piotroski + min(roic, 0.5) * 20.0


def _mark_to_market(
    conn: sqlite3.Connection,
    holdings: dict[str, float],
    cash: float,
    *,
    ctx: PointInTimeContext,
) -> float:
    total = cash
    for ticker, shares in holdings.items():
        px = visible_latest_price(conn, ticker, ctx=ctx)
        if px is not None:
            total += px[1] * shares
        # Price yoksa pozisyon "değersiz" sayılır (exit imkansız — veri yok)
    return total


def _rebalance(
    conn: sqlite3.Connection,
    holdings: dict[str, float],
    cash: float,
    picks: list[str],
    *,
    ctx: PointInTimeContext,
) -> tuple[dict[str, float], float]:
    """Mevcut holdings'i picks'e göre equal-weight rebalance et."""
    # 1. Total value mark-to-market
    total_value = _mark_to_market(conn, holdings, cash, ctx=ctx)

    # 2. Seçilmeyen pozisyonları kapat
    new_holdings: dict[str, float] = {}
    for ticker, shares in holdings.items():
        if ticker in picks:
            new_holdings[ticker] = shares
        else:
            px = visible_latest_price(conn, ticker, ctx=ctx)
            if px is not None:
                cash += px[1] * shares
            # else: price yok, pozisyon düştü (zarar kabul)

    # 3. Picks'e equal-weight alloc
    if picks:
        per_pick_target = total_value / len(picks)
        for ticker in picks:
            px = visible_latest_price(conn, ticker, ctx=ctx)
            if px is None:
                continue
            target_shares = per_pick_target / px[1]
            current_shares = new_holdings.get(ticker, 0.0)
            delta = target_shares - current_shares
            cash -= delta * px[1]
            new_holdings[ticker] = target_shares

    return new_holdings, cash


def run_backtest(
    conn: sqlite3.Connection,
    config: BacktestConfig,
) -> BacktestReport:
    """Tarihsel replay. Her rebalance'da PIT score → top-N equal-weight."""
    dates = _rebalance_dates(config)
    if not dates:
        raise ValueError("rebalance_dates boş — start/end aralığı uygun değil")

    cash = config.initial_capital
    holdings: dict[str, float] = {}
    portfolio_values: list[float] = []
    tickers_held: list[list[str]] = []

    for D in dates:
        ctx = PointInTimeContext(D, filing_lag_days=config.filing_lag_days)

        # Rebalance öncesi değer snapshot'ı
        total_before = _mark_to_market(conn, holdings, cash, ctx=ctx)
        portfolio_values.append(total_before)

        # Universe + scoring
        universe = active_tickers_at(
            conn, ctx=ctx, exclude_sectors=config.exclude_sectors,
        )
        if not universe and config.universe_fallback_to_current:
            # universe_changes log'u tarihsel değil → current aktif
            # companies'e düş. Survivorship bias — log'la.
            excl = ",".join(["?"] * len(config.exclude_sectors)) or "''"
            rows = conn.execute(
                f"""SELECT ticker FROM companies
                    WHERE status = 'active'
                      AND (gics_sector IS NULL OR gics_sector NOT IN ({excl}))
                    ORDER BY ticker""",
                list(config.exclude_sectors),
            ).fetchall()
            universe = [r["ticker"] for r in rows]
        scored: list[tuple[str, float]] = []
        for t in universe:
            s = _score_ticker(
                conn, t, ctx=ctx, min_piotroski=config.min_piotroski,
            )
            if s is not None:
                scored.append((t, s))
        scored.sort(key=lambda x: x[1], reverse=True)
        picks = [t for t, _ in scored[:config.top_n]]
        tickers_held.append(picks)

        holdings, cash = _rebalance(
            conn, holdings, cash, picks, ctx=ctx,
        )

    # Final değer (end_date'te mark-to-market)
    final_ctx = PointInTimeContext(
        config.end_date, filing_lag_days=config.filing_lag_days,
    )
    final_value = _mark_to_market(conn, holdings, cash, ctx=final_ctx)

    s = date.fromisoformat(config.start_date)
    e = date.fromisoformat(config.end_date)
    years = (e - s).days / 365.25
    total_return = (
        (final_value / config.initial_capital) - 1
        if config.initial_capital > 0 else 0
    )
    cagr = (
        (final_value / config.initial_capital) ** (1 / years) - 1
        if years > 0 and config.initial_capital > 0 and final_value > 0
        else 0.0
    )

    # Performance metrics (full time series rebalance values + final)
    all_port_values = [*portfolio_values, final_value]
    all_dates = [*dates, config.end_date]

    bench_values_aligned: Optional[list[float]] = None
    bench_total_return: Optional[float] = None
    bench_cagr: Optional[float] = None
    if config.benchmark_ticker:
        raw = fetch_benchmark_values(conn, config.benchmark_ticker, all_dates)
        if all(v is not None and v > 0 for v in raw):
            bench_values_aligned = [float(v) for v in raw]  # type: ignore[arg-type]
            b0, bN = bench_values_aligned[0], bench_values_aligned[-1]
            bench_total_return = (bN / b0 - 1.0) if b0 > 0 else None
            bench_cagr = (
                (bN / b0) ** (1.0 / years) - 1.0
                if years > 0 and b0 > 0 and bN > 0 else None
            )

    metrics = compute_metrics(
        all_port_values,
        years_elapsed=years,
        rebalance_freq=config.rebalance_freq,
        benchmark_values=bench_values_aligned,
        risk_free_rate_annual=config.risk_free_rate_annual,
    )

    return BacktestReport(
        config=config,
        rebalance_dates=dates,
        portfolio_values=portfolio_values,
        tickers_held=tickers_held,
        initial_value=config.initial_capital,
        final_value=final_value,
        final_date=config.end_date,
        total_return_pct=total_return,
        cagr=cagr,
        years_elapsed=years,
        n_rebalances=len(dates),
        metrics=metrics,
        benchmark_ticker=config.benchmark_ticker if bench_values_aligned else None,
        benchmark_values=bench_values_aligned,
        benchmark_total_return=bench_total_return,
        benchmark_cagr=bench_cagr,
    )
