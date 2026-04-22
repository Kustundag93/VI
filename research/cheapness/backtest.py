"""Backtest altyapısı — Priority 1 hipotez testleri için ortak iskelet.

Konvansiyon:
- Evaluation date: her yılın Nisan 30'u (10-K filing'ler genelde mart-nisan'da
  dosyalanır; Nisan 30'a kadar FY−1 verisi raporlanmış varsayılır).
- Forward return horizon: 252 trading day (~1 yıl).
- Portfolio: eşit ağırlıklı, 1 yıl hold, yeniden dengeleme yıllık.
- Benchmark: SPY (S&P 500 toplam getiri proxy).

Survivorship bias: PIT universe yok; mevcut universe kullanılıyor —
biased OPTIMISTICALLY (hayatta kalmış olanlar). Sonuç ham alfa değil;
"top vs bottom spread" testi robust bias altında da çalışır.
"""
from __future__ import annotations

import math
import sqlite3
import statistics
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional


@dataclass(frozen=True)
class EvalDate:
    eval_iso: str         # 2019-04-30 gibi
    fundamentals_fy: int  # kullanılacak FY (genellikle eval_year − 1)


def yearly_eval_dates(
    start_year: int = 2017,
    end_year: int = 2025,
    month: int = 4,
    day: int = 30,
) -> list[EvalDate]:
    """Her yılın MM-DD'si. fundamentals_fy = year − 1."""
    return [
        EvalDate(eval_iso=f"{y}-{month:02d}-{day:02d}", fundamentals_fy=y - 1)
        for y in range(start_year, end_year + 1)
    ]


def forward_return(
    conn: sqlite3.Connection,
    ticker: str,
    start_iso: str,
    end_iso: str,
) -> Optional[float]:
    """(end/start) − 1 adj_close-bazlı toplam getiri."""
    s = conn.execute(
        "SELECT adj_close FROM prices WHERE ticker=? AND trade_date<=? ORDER BY trade_date DESC LIMIT 1",
        (ticker, start_iso),
    ).fetchone()
    e = conn.execute(
        "SELECT adj_close FROM prices WHERE ticker=? AND trade_date<=? ORDER BY trade_date DESC LIMIT 1",
        (ticker, end_iso),
    ).fetchone()
    if not s or not e or not s[0] or not e[0] or s[0] <= 0:
        return None
    return float(e[0]) / float(s[0]) - 1.0


def add_year(iso: str) -> str:
    """2019-04-30 → 2020-04-30 (basit +1 yıl, ay/gün sabit)."""
    y, m, d = iso.split("-")
    return f"{int(y)+1}-{m}-{d}"


# --- Portfolio construction -----------------------------------------------

@dataclass(frozen=True)
class Ranked:
    ticker: str
    score: float
    sector: str = ""


@dataclass(frozen=True)
class PortfolioResult:
    eval_date: str
    bucket: str                  # 'top', 'bottom', 'spy', 'custom'
    mean_return: float
    median_return: float
    n: int
    tickers: list[str]
    returns: list[float] = field(default_factory=list)


def decile_portfolios(
    ranked: list[Ranked],
    top_n: int = 10,
    bottom_n: int = 10,
) -> tuple[list[Ranked], list[Ranked]]:
    """Yüksek skor = top; düşük skor = bottom. NaN/None skorlar dışarıda."""
    clean = [r for r in ranked if r.score is not None and not math.isnan(r.score)]
    clean.sort(key=lambda r: r.score, reverse=True)
    if len(clean) < top_n + bottom_n:
        # esnek: orantısal kesim
        top_n = max(1, len(clean) // 10)
        bottom_n = top_n
    return clean[:top_n], clean[-bottom_n:]


def equal_weight_return(
    conn: sqlite3.Connection,
    tickers: Iterable[str],
    start_iso: str,
    end_iso: str,
) -> tuple[Optional[float], list[float], list[str]]:
    """Eşit ağırlıklı ortalama getiri + per-ticker returns + gerçekleşen ticker'lar.

    Delisting / price eksik ticker'lar dışarıda. Portfolio boyutu azalır
    ama ortalama yine tanımlı.
    """
    rets: list[float] = []
    kept: list[str] = []
    for t in tickers:
        r = forward_return(conn, t, start_iso, end_iso)
        if r is None:
            continue
        rets.append(r)
        kept.append(t)
    if not rets:
        return None, [], []
    return statistics.fmean(rets), rets, kept


# --- Statistics -----------------------------------------------------------

def annualized_sharpe(returns: list[float], rf: float = 0.02) -> float:
    """Annual returns listesinden Sharpe (yıllık). Basit: mean / stdev."""
    if len(returns) < 2:
        return float("nan")
    excess = [r - rf for r in returns]
    s = statistics.stdev(excess)
    if s == 0:
        return float("nan")
    return statistics.fmean(excess) / s


def t_statistic(returns: list[float], null: float = 0.0) -> float:
    """One-sample t-statistic for mean vs null."""
    n = len(returns)
    if n < 2:
        return float("nan")
    m = statistics.fmean(returns)
    s = statistics.stdev(returns)
    if s == 0:
        return float("nan")
    return (m - null) / (s / math.sqrt(n))


def max_drawdown_from_annual(returns: list[float]) -> float:
    """Compound edilmiş toplam getiri serisinde max drawdown."""
    if not returns:
        return 0.0
    cum = 1.0
    peak = 1.0
    mdd = 0.0
    for r in returns:
        cum *= 1.0 + r
        peak = max(peak, cum)
        mdd = min(mdd, cum / peak - 1.0)
    return mdd


__all__ = [
    "EvalDate", "yearly_eval_dates", "forward_return", "add_year",
    "Ranked", "PortfolioResult",
    "decile_portfolios", "equal_weight_return",
    "annualized_sharpe", "t_statistic", "max_drawdown_from_annual",
]
