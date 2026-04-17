"""Backtest performance metrics.

Rebalance-tarihi bazlı portfolio ve benchmark değerlerinden türetilen
performans istatistikleri:

    - total_return, cagr
    - annualized volatility
    - sharpe (risk-free=0 default)
    - beta, alpha (CAPM regression)
    - max drawdown

Notlar:
    - v1: rebalance-to-rebalance returns kullanılır. Annual rebalance'da
      çok az data point olur → Sharpe / beta yorumlaması gürültülüdür.
      Günlük mark-to-market phase 2.
    - Annualization factor: annual=1, quarterly=4.
    - Alpha annualized fazlalık getiri (CAPM): α = r_p − (rf + β(r_m − rf)).
"""
from __future__ import annotations

import math
import sqlite3
import statistics
from dataclasses import dataclass
from datetime import date
from typing import Optional


_FREQ_PERIODS_PER_YEAR: dict[str, float] = {
    "annual": 1.0,
    "quarterly": 4.0,
}

# Float precision eşiği — sabit return serilerinde stdev ≈ 1e-17 olur,
# bu Sharpe'ı patlatır. Bu eşiğin altı "effectively zero volatility".
_VOL_EPSILON: float = 1e-12


@dataclass(frozen=True)
class PerformanceMetrics:
    total_return_pct: float                       # (final/initial) - 1
    cagr: float
    volatility_annual: float                      # stdev × sqrt(periods/yıl)
    sharpe: float                                 # (mean - rf) / stdev × sqrt(periods/yıl)
    max_drawdown_pct: float                       # peak-to-trough max düşüş (pozitif sayı)
    beta: Optional[float]                         # benchmark vs None
    alpha_annual: Optional[float]                 # CAPM residual, annualized
    tracking_error_annual: Optional[float]        # std(port-bench), annualized
    information_ratio: Optional[float]            # alpha / tracking_error


def _periodic_returns(values: list[float]) -> list[float]:
    """V_{i+1}/V_i - 1. Zero/neg başlangıç değerleri skip."""
    if len(values) < 2:
        return []
    out: list[float] = []
    for i in range(len(values) - 1):
        v0, v1 = values[i], values[i + 1]
        if v0 <= 0:
            continue
        out.append(v1 / v0 - 1.0)
    return out


def _cagr(initial: float, final: float, years: float) -> float:
    if initial <= 0 or final <= 0 or years <= 0:
        return 0.0
    return (final / initial) ** (1.0 / years) - 1.0


def _max_drawdown(values: list[float]) -> float:
    """En yüksek peak'den sonraki en düşük trough'a düşüş, pozitif sayı."""
    if not values:
        return 0.0
    peak = values[0]
    max_dd = 0.0
    for v in values:
        if v > peak:
            peak = v
        if peak > 0:
            dd = (peak - v) / peak
            if dd > max_dd:
                max_dd = dd
    return max_dd


def _covariance(xs: list[float], ys: list[float]) -> float:
    """Sample covariance (N-1)."""
    n = len(xs)
    if n < 2 or n != len(ys):
        return 0.0
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    return sum((xs[i] - mx) * (ys[i] - my) for i in range(n)) / (n - 1)


def _variance(xs: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    return statistics.variance(xs)


def _stdev(xs: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    return statistics.stdev(xs)


def compute_metrics(
    portfolio_values: list[float],
    *,
    years_elapsed: float,
    rebalance_freq: str,
    benchmark_values: Optional[list[float]] = None,
    risk_free_rate_annual: float = 0.0,
) -> PerformanceMetrics:
    """Portfolio (ve opsiyonel benchmark) değerlerinden metrikleri çıkarır.

    portfolio_values: rebalance öncesi + final (uzunluk = n_rebalances + 1).
    benchmark_values: aynı uzunlukta; yoksa beta/alpha/TE/IR None.
    """
    if len(portfolio_values) < 2:
        raise ValueError("portfolio_values en az 2 nokta içermeli (baş + son)")
    if benchmark_values is not None and len(benchmark_values) != len(portfolio_values):
        raise ValueError("benchmark_values uzunluğu portfolio_values ile eşit olmalı")

    periods_per_year = _FREQ_PERIODS_PER_YEAR.get(rebalance_freq, 1.0)

    initial, final = portfolio_values[0], portfolio_values[-1]
    total_return = (final / initial - 1.0) if initial > 0 else 0.0
    cagr = _cagr(initial, final, years_elapsed)

    port_rets = _periodic_returns(portfolio_values)

    period_vol = _stdev(port_rets)
    if period_vol < _VOL_EPSILON:
        # Effectively sabit return — Sharpe tanımsız, 0 döndür
        period_vol = 0.0
    vol_annual = period_vol * math.sqrt(periods_per_year)

    rf_period = risk_free_rate_annual / periods_per_year
    mean_excess = statistics.fmean(port_rets) - rf_period if port_rets else 0.0
    sharpe = (
        (mean_excess / period_vol) * math.sqrt(periods_per_year)
        if period_vol > 0 else 0.0
    )

    max_dd = _max_drawdown(portfolio_values)

    beta: Optional[float] = None
    alpha_annual: Optional[float] = None
    te_annual: Optional[float] = None
    ir: Optional[float] = None

    if benchmark_values is not None:
        bench_rets = _periodic_returns(benchmark_values)
        if len(bench_rets) == len(port_rets) and len(port_rets) >= 2:
            bench_var = _variance(bench_rets)
            if bench_var > 0:
                beta = _covariance(port_rets, bench_rets) / bench_var
                # CAPM alpha annualized
                port_mean = statistics.fmean(port_rets)
                bench_mean = statistics.fmean(bench_rets)
                alpha_period = (
                    (port_mean - rf_period)
                    - beta * (bench_mean - rf_period)
                )
                alpha_annual = alpha_period * periods_per_year

            # Active return: port - bench period returns
            active = [p - b for p, b in zip(port_rets, bench_rets)]
            active_std = _stdev(active)
            if active_std < _VOL_EPSILON:
                active_std = 0.0
            te_annual = active_std * math.sqrt(periods_per_year)
            if te_annual > 0 and alpha_annual is not None:
                ir = alpha_annual / te_annual

    return PerformanceMetrics(
        total_return_pct=total_return,
        cagr=cagr,
        volatility_annual=vol_annual,
        sharpe=sharpe,
        max_drawdown_pct=max_dd,
        beta=beta,
        alpha_annual=alpha_annual,
        tracking_error_annual=te_annual,
        information_ratio=ir,
    )


def fetch_benchmark_values(
    conn: sqlite3.Connection,
    ticker: str,
    dates: list[str],
) -> list[Optional[float]]:
    """Verilen rebalance tarihlerinde benchmark price'ını getirir.

    Tam-tarih eşleşmesi olmadığında o tarih <= olan son fiyatı alır
    (weekend / holiday gap).
    """
    out: list[Optional[float]] = []
    for d in dates:
        row = conn.execute(
            """SELECT adj_close FROM prices
               WHERE ticker = ? AND trade_date <= ?
               ORDER BY trade_date DESC LIMIT 1""",
            (ticker, d),
        ).fetchone()
        if row is None or row[0] is None:
            out.append(None)
        else:
            out.append(float(row[0]))
    return out
