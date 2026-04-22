"""Backtest — point-in-time data access + performance metrics + historical replay.

5a: Point-in-time query helpers (look-ahead bias engelleyicisi)
5b: Performance metrics (CAPM, Sharpe, max drawdown)
5c: Annual rebalance runner (PIT scoring, equal-weight top-N)

Kullanım:
    from vi.backtest import BacktestConfig, run_backtest
    report = run_backtest(conn, BacktestConfig(
        start_date="2020-01-02", end_date="2025-12-31",
        initial_capital=50_000, top_n=10,
    ))
"""
from __future__ import annotations

import logging
import math
import sqlite3
import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

log = logging.getLogger(__name__)


# ─────────────────────────── point-in-time ────────────────────────────

DEFAULT_FILING_LAG_DAYS: int = 90


@dataclass(frozen=True)
class PointInTimeContext:
    as_of_date: str
    filing_lag_days: int = DEFAULT_FILING_LAG_DAYS

    def as_date(self) -> date:
        return date.fromisoformat(self.as_of_date)

    def lag_cutoff_iso(self) -> str:
        return (self.as_date() - timedelta(days=self.filing_lag_days)).isoformat()

    def is_fiscal_year_visible(self, fiscal_year: int) -> bool:
        """FY YYYY verisi as_of'ta görülebilir mi (takvim yılı varsayımı + lag)."""
        fy_end = date(fiscal_year, 12, 31)
        return (fy_end + timedelta(days=self.filing_lag_days)) <= self.as_date()


# filed_date varsa gerçek tarih, yoksa period_end_date + lag fallback.
_PIT_VISIBILITY_CLAUSE: str = (
    "COALESCE(filed_date, date(period_end_date, ? || ' days')) <= ?"
)


def visible_fundamental(
    conn: sqlite3.Connection, ticker: str, concept: str, fiscal_year: int,
    *, ctx: PointInTimeContext, period: str = "FY",
) -> Optional[float]:
    row = conn.execute(
        f"""SELECT value FROM fundamentals
            WHERE ticker = ? AND concept = ?
              AND fiscal_year = ? AND fiscal_period = ?
              AND period_end_date IS NOT NULL
              AND {_PIT_VISIBILITY_CLAUSE}""",
        (ticker.upper(), concept, fiscal_year, period,
         f"+{ctx.filing_lag_days}", ctx.as_of_date),
    ).fetchone()
    if row is None or row["value"] is None:
        return None
    return float(row["value"])


def visible_concept_series(
    conn: sqlite3.Connection, ticker: str, concept: str,
    *, ctx: PointInTimeContext, period: str = "FY",
) -> dict[int, float]:
    rows = conn.execute(
        f"""SELECT fiscal_year, value FROM fundamentals
            WHERE ticker = ? AND concept = ? AND fiscal_period = ?
              AND period_end_date IS NOT NULL
              AND {_PIT_VISIBILITY_CLAUSE}
            ORDER BY fiscal_year""",
        (ticker.upper(), concept, period,
         f"+{ctx.filing_lag_days}", ctx.as_of_date),
    ).fetchall()
    return {int(r["fiscal_year"]): float(r["value"]) for r in rows if r["value"] is not None}


def visible_latest_price(
    conn: sqlite3.Connection, ticker: str, *,
    ctx: PointInTimeContext, adjusted: bool = True,
) -> Optional[tuple[str, float]]:
    col = "adj_close" if adjusted else "close"
    row = conn.execute(
        f"""SELECT trade_date, {col} AS price FROM prices
            WHERE ticker = ? AND {col} IS NOT NULL AND trade_date <= ?
            ORDER BY trade_date DESC LIMIT 1""",
        (ticker.upper(), ctx.as_of_date),
    ).fetchone()
    if row is None:
        return None
    return (row["trade_date"], float(row["price"]))


def visible_metric(
    conn: sqlite3.Connection, ticker: str, metric_name: str, fiscal_year: int,
    *, ctx: PointInTimeContext,
) -> Optional[float]:
    if not ctx.is_fiscal_year_visible(fiscal_year):
        return None
    row = conn.execute(
        """SELECT value FROM company_metrics
           WHERE ticker = ? AND metric_name = ? AND fiscal_year = ?""",
        (ticker.upper(), metric_name, fiscal_year),
    ).fetchone()
    if row is None or row["value"] is None:
        return None
    return float(row["value"])


def visible_metric_series(
    conn: sqlite3.Connection, ticker: str, metric_name: str,
    *, ctx: PointInTimeContext,
) -> dict[int, float]:
    rows = conn.execute(
        """SELECT fiscal_year, value FROM company_metrics
           WHERE ticker = ? AND metric_name = ?
           ORDER BY fiscal_year""",
        (ticker.upper(), metric_name),
    ).fetchall()
    return {
        int(r["fiscal_year"]): float(r["value"]) for r in rows
        if r["value"] is not None and ctx.is_fiscal_year_visible(int(r["fiscal_year"]))
    }


def visible_sec_events_since(
    conn: sqlite3.Connection, ticker: str, *,
    since_date: Optional[str] = None, ctx: PointInTimeContext,
    item_contains: Optional[str] = None, form: Optional[str] = None,
) -> list[dict]:
    """filing_date temiz; since_date ≤ x ≤ as_of."""
    sql = "SELECT * FROM sec_events WHERE ticker = ? AND filing_date <= ?"
    params: list = [ticker.upper(), ctx.as_of_date]
    if since_date:
        sql += " AND filing_date >= ?"
        params.append(since_date)
    if form:
        sql += " AND form = ?"
        params.append(form)
    if item_contains:
        sql += " AND items LIKE ?"
        params.append(f"%{item_contains}%")
    sql += " ORDER BY filing_date DESC"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def active_tickers_at(
    conn: sqlite3.Connection, *,
    ctx: PointInTimeContext, exclude_sectors: Optional[list[str]] = None,
) -> list[str]:
    """universe_changes log'undan as-of aktif ticker'lar. Her ticker için son
    event 'added' ise aktif, 'removed' ise değil.
    """
    rows = conn.execute(
        """WITH latest AS (
            SELECT ticker, action,
                   ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY event_date DESC) AS rn
            FROM universe_changes
            WHERE event_date <= ?
        )
        SELECT ticker FROM latest WHERE rn = 1 AND action = 'added'
        ORDER BY ticker""",
        (ctx.as_of_date,),
    ).fetchall()
    active = [r["ticker"] for r in rows]

    if not exclude_sectors or not active:
        return active

    placeholders = ",".join(["?"] * len(active))
    excl_placeholders = ",".join(["?"] * len(exclude_sectors))
    rows = conn.execute(
        f"""SELECT ticker FROM companies
            WHERE ticker IN ({placeholders})
              AND gics_sector NOT IN ({excl_placeholders})""",
        active + list(exclude_sectors),
    ).fetchall()
    return [r["ticker"] for r in rows]


# ─────────────────────────── performance metrics ────────────────────────────

_FREQ_PERIODS_PER_YEAR: dict[str, float] = {"annual": 1.0, "quarterly": 4.0}
_VOL_EPSILON: float = 1e-12


@dataclass(frozen=True)
class PerformanceMetrics:
    total_return_pct: float
    cagr: float
    volatility_annual: float
    sharpe: float
    max_drawdown_pct: float
    beta: Optional[float]
    alpha_annual: Optional[float]
    tracking_error_annual: Optional[float]
    information_ratio: Optional[float]


def _periodic_returns(values: list[float]) -> list[float]:
    out: list[float] = []
    for i in range(len(values) - 1):
        v0, v1 = values[i], values[i + 1]
        if v0 > 0:
            out.append(v1 / v0 - 1.0)
    return out


def _cagr(initial: float, final: float, years: float) -> float:
    if initial <= 0 or final <= 0 or years <= 0:
        return 0.0
    return (final / initial) ** (1.0 / years) - 1.0


def _max_drawdown(values: list[float]) -> float:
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
    n = len(xs)
    if n < 2 or n != len(ys):
        return 0.0
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    return sum((xs[i] - mx) * (ys[i] - my) for i in range(n)) / (n - 1)


def compute_metrics(
    portfolio_values: list[float], *,
    years_elapsed: float, rebalance_freq: str,
    benchmark_values: Optional[list[float]] = None,
    risk_free_rate_annual: float = 0.0,
) -> PerformanceMetrics:
    """Portfolio (+ optional benchmark) değerlerinden performans metrikleri."""
    if len(portfolio_values) < 2:
        raise ValueError("portfolio_values en az 2 nokta içermeli (baş + son)")
    if benchmark_values is not None and len(benchmark_values) != len(portfolio_values):
        raise ValueError("benchmark_values uzunluğu portfolio_values ile eşit olmalı")

    periods_per_year = _FREQ_PERIODS_PER_YEAR.get(rebalance_freq, 1.0)
    initial, final = portfolio_values[0], portfolio_values[-1]
    total_return = (final / initial - 1.0) if initial > 0 else 0.0
    cagr = _cagr(initial, final, years_elapsed)

    port_rets = _periodic_returns(portfolio_values)
    period_vol = statistics.stdev(port_rets) if len(port_rets) >= 2 else 0.0
    if period_vol < _VOL_EPSILON:
        period_vol = 0.0
    vol_annual = period_vol * math.sqrt(periods_per_year)

    rf_period = risk_free_rate_annual / periods_per_year
    mean_excess = statistics.fmean(port_rets) - rf_period if port_rets else 0.0
    sharpe = (
        (mean_excess / period_vol) * math.sqrt(periods_per_year)
        if period_vol > 0 else 0.0
    )

    max_dd = _max_drawdown(portfolio_values)

    beta = alpha_annual = te_annual = ir = None
    if benchmark_values is not None:
        bench_rets = _periodic_returns(benchmark_values)
        if len(bench_rets) == len(port_rets) and len(port_rets) >= 2:
            bench_var = statistics.variance(bench_rets)
            if bench_var > 0:
                beta = _covariance(port_rets, bench_rets) / bench_var
                port_mean = statistics.fmean(port_rets)
                bench_mean = statistics.fmean(bench_rets)
                alpha_period = (port_mean - rf_period) - beta * (bench_mean - rf_period)
                alpha_annual = alpha_period * periods_per_year

            active = [p - b for p, b in zip(port_rets, bench_rets)]
            active_std = statistics.stdev(active) if len(active) >= 2 else 0.0
            if active_std < _VOL_EPSILON:
                active_std = 0.0
            te_annual = active_std * math.sqrt(periods_per_year)
            if te_annual > 0 and alpha_annual is not None:
                ir = alpha_annual / te_annual

    return PerformanceMetrics(
        total_return_pct=total_return, cagr=cagr,
        volatility_annual=vol_annual, sharpe=sharpe,
        max_drawdown_pct=max_dd,
        beta=beta, alpha_annual=alpha_annual,
        tracking_error_annual=te_annual, information_ratio=ir,
    )


def fetch_benchmark_values(
    conn: sqlite3.Connection, ticker: str, dates: list[str],
) -> list[Optional[float]]:
    """Verilen tarihlerde benchmark price (<=D son fiyat)."""
    out: list[Optional[float]] = []
    for d in dates:
        row = conn.execute(
            """SELECT adj_close FROM prices
               WHERE ticker = ? AND trade_date <= ?
               ORDER BY trade_date DESC LIMIT 1""",
            (ticker, d),
        ).fetchone()
        out.append(float(row[0]) if row and row[0] is not None else None)
    return out


# ─────────────────────────── runner ────────────────────────────

_EXCLUDED_SECTORS_DEFAULT: tuple[str, ...] = ("Financials", "Utilities", "Real Estate")
_REBALANCE_FREQS: frozenset[str] = frozenset({"annual", "quarterly"})


@dataclass
class BacktestConfig:
    start_date: str
    end_date: str
    initial_capital: float = 50_000.0
    top_n: int = 10
    rebalance_freq: str = "annual"
    min_piotroski: int = 5
    # Sprint 3: Magic Formula rank'ı sektör içinde mi evren genelinde mi?
    # 'sector_internal' (default) = apple-to-apple peer karşılaştırma.
    # 'universe' = Sprint 2 baseline (tüm evren tek havuz).
    ranking_mode: str = "sector_internal"
    min_sector_size: int = 5
    exclude_sectors: list[str] = field(
        default_factory=lambda: list(_EXCLUDED_SECTORS_DEFAULT)
    )
    filing_lag_days: int = DEFAULT_FILING_LAG_DAYS
    benchmark_ticker: Optional[str] = "SPY"
    risk_free_rate_annual: float = 0.0
    # universe_changes log tarihsel değilse (tek snapshot) current universe'e
    # düş. Survivorship bias getirir — açıkça işaretli.
    universe_fallback_to_current: bool = True

    def __post_init__(self) -> None:
        if self.rebalance_freq not in _REBALANCE_FREQS:
            raise ValueError(
                f"rebalance_freq must be one of {_REBALANCE_FREQS}, "
                f"got {self.rebalance_freq!r}"
            )
        if self.ranking_mode not in ("sector_internal", "universe"):
            raise ValueError(
                "ranking_mode must be 'sector_internal' or 'universe', "
                f"got {self.ranking_mode!r}"
            )
        if self.initial_capital <= 0:
            raise ValueError("initial_capital > 0 olmalı")
        if self.top_n <= 0:
            raise ValueError("top_n > 0 olmalı")
        if date.fromisoformat(self.start_date) >= date.fromisoformat(self.end_date):
            raise ValueError("start_date < end_date olmalı")


@dataclass
class BacktestReport:
    config: BacktestConfig
    rebalance_dates: list[str]
    portfolio_values: list[float]
    tickers_held: list[list[str]]
    initial_value: float
    final_value: float
    final_date: str
    total_return_pct: float
    cagr: float
    years_elapsed: float
    n_rebalances: int
    metrics: Optional[PerformanceMetrics] = None
    benchmark_ticker: Optional[str] = None
    benchmark_values: Optional[list[float]] = None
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
                cur = date(cur.year + 1, cur.month, 28)  # Feb 29 leap fallback
        else:
            cur = cur + timedelta(days=91)
    return out


def _score_ticker(
    conn: sqlite3.Connection, ticker: str, *,
    ctx: PointInTimeContext,
    ranking_mode: str = "sector_internal",
    min_sector_size: int = 5,
    exclude_sectors: tuple[str, ...] = ("Financials", "Utilities", "Real Estate"),
) -> Optional[float]:
    """Sprint 2 + Sprint 3: Greenblatt Magic Formula tek-ticker skoru.

    Universe-wide veya sektör-içi EY + ROC rank'ı her
    (conn, as_of_date, mode) için lazy compute edip cache'ler.
    Yüksek skor = iyi. Moat/compounder overlay skor birimindedir
    (rank-space): moat±4, compounder±2.
    """
    u = _build_magic_formula_cache(
        conn, ctx,
        ranking_mode=ranking_mode,
        min_sector_size=min_sector_size,
        exclude_sectors=exclude_sectors,
    )
    return u.get(ticker)


# Magic Formula cache: (id(conn), as_of_date, mode, min_sector_size) → {ticker: composite}
_mf_cache: dict[tuple[int, str, str, int], dict[str, float]] = {}


def _rank_group_bt(tickers: list[str], per: dict[str, dict]) -> dict[str, float]:
    """Backtest için bir grup içinde rank-space skor hesapla.

    Tek ticker için nötr 0 + overlay (skor sıralama için yeterli; cache
    key ile karışmaz). 2+ ticker için -combined_rank + overlay.
    """
    if not tickers:
        return {}
    if len(tickers) == 1:
        t = tickers[0]
        moat = per[t].get("moat")
        comp = per[t].get("comp")
        moat_bonus = (moat - 3.0) * 2.0 if moat is not None else 0.0
        comp_bonus = comp * 2.0 if comp is not None else 0.0
        return {t: moat_bonus + comp_bonus}
    by_ey = sorted(tickers, key=lambda t: per[t]["ey"], reverse=True)
    by_roc = sorted(tickers, key=lambda t: per[t]["roc"], reverse=True)
    ey_rank = {t: i for i, t in enumerate(by_ey)}
    roc_rank = {t: i for i, t in enumerate(by_roc)}
    N = len(tickers)

    scored: dict[str, float] = {}
    for t in tickers:
        combined = ey_rank[t] + roc_rank[t]
        moat = per[t].get("moat")
        comp = per[t].get("comp")
        moat_bonus = (moat - 3.0) * 2.0 if moat is not None else 0.0
        comp_bonus = comp * 2.0 if comp is not None else 0.0
        # Sprint 3 not: sektör boyutu farklı olunca -combined_rank mutlak
        # ölçekte karşılaştırılamaz (5-ticker'lık grupta max combined=8,
        # 50-ticker'lık grupta max combined=98). Normalize et:
        # normalized = -combined / max_combined → [-1, 0] → overlay ekle.
        max_combined = 2 * (N - 1)
        normalized = -combined / max_combined
        # Overlay değerleri rank-space'ten normalize-space'e ölçekle
        # (~+8 / ~-6 rank → ±0.1 normalize). Pragmatik 1/20 ölçek.
        scored[t] = normalized + (moat_bonus + comp_bonus) / 20.0

    return scored


def _build_magic_formula_cache(
    conn: sqlite3.Connection, ctx: PointInTimeContext,
    *,
    ranking_mode: str = "sector_internal",
    min_sector_size: int = 5,
    exclude_sectors: tuple[str, ...] = ("Financials", "Utilities", "Real Estate"),
) -> dict[str, float]:
    """PIT universe için Magic Formula composite (ticker → score).

    Score semantiği: yüksek = iyi. Sprint 3 itibarıyla iki mod:
      - ranking_mode='sector_internal' (default): ticker'lar GICS sektöre
        göre bucket'lanır, her bucket içinde normalize rank. Küçük sektörler
        (< min_sector_size) universe fallback havuzunda rank'lenir.
      - ranking_mode='universe': tüm evren tek havuz (Sprint 2 baseline).

    Cache key ranking_mode + min_sector_size içerir; aynı run içinde
    farklı modları karşılaştırma (A/B) mümkün.
    """
    key = (id(conn), ctx.as_of_date, ranking_mode, min_sector_size)
    if key in _mf_cache:
        return _mf_cache[key]

    universe = active_tickers_at(
        conn, ctx=ctx,
        exclude_sectors=list(exclude_sectors),
    )
    if not universe:
        # universe_changes seed'i tarihsel değilse companies tablosundan fallback.
        excl_placeholders = ",".join(["?"] * len(exclude_sectors)) or "''"
        rows = conn.execute(
            f"""SELECT ticker FROM companies
               WHERE status = 'active'
                 AND (gics_sector IS NULL OR gics_sector NOT IN ({excl_placeholders}))
               ORDER BY ticker""",
            list(exclude_sectors),
        ).fetchall()
        universe = [r["ticker"] for r in rows]

    # Sektör map (tek sorgu)
    sector_map: dict[str, Optional[str]] = {}
    if universe:
        placeholders = ",".join(["?"] * len(universe))
        rows = conn.execute(
            f"SELECT ticker, gics_sector FROM companies WHERE ticker IN ({placeholders})",
            universe,
        ).fetchall()
        sector_map = {r["ticker"]: r["gics_sector"] for r in rows}

    per: dict[str, dict] = {}
    for t in universe:
        ni_s = visible_concept_series(conn, t, "net_income", ctx=ctx)
        if not ni_s:
            continue
        latest_y = max(ni_s.keys())
        ni = ni_s[latest_y]
        shares = visible_fundamental(conn, t, "diluted_shares", latest_y, ctx=ctx)
        px = visible_latest_price(conn, t, ctx=ctx)
        if shares is None or shares <= 0 or px is None or px[1] <= 0 or ni is None:
            continue
        mcap = shares * px[1]
        if mcap <= 0:
            continue
        ey = ni / mcap

        roc_s = visible_metric_series(conn, t, "roc_greenblatt", ctx=ctx)
        if not roc_s:
            continue
        roc = roc_s[max(roc_s.keys())]

        moat_s = visible_metric_series(conn, t, "auto_moat_tier_score", ctx=ctx)
        moat = moat_s[max(moat_s.keys())] if moat_s else None
        comp_s = visible_metric_series(conn, t, "incremental_roic_signal", ctx=ctx)
        comp = comp_s[max(comp_s.keys())] if comp_s else None

        per[t] = {"ey": ey, "roc": roc, "moat": moat, "comp": comp}

    if not per:
        _mf_cache[key] = {}
        return {}

    if ranking_mode == "universe":
        scored = _rank_group_bt(list(per.keys()), per)
        _mf_cache[key] = scored
        return scored

    # sector_internal: bucket per sector, small ones fallback to universe pool.
    by_sector: dict[Optional[str], list[str]] = {}
    for t in per:
        sec = sector_map.get(t)
        by_sector.setdefault(sec, []).append(t)

    large_buckets: list[list[str]] = []
    fallback_pool: list[str] = []
    for sec, tks in by_sector.items():
        if sec is not None and len(tks) >= min_sector_size:
            large_buckets.append(tks)
        else:
            fallback_pool.extend(tks)

    scored: dict[str, float] = {}
    for bucket in large_buckets:
        scored.update(_rank_group_bt(bucket, per))
    if fallback_pool:
        scored.update(_rank_group_bt(fallback_pool, per))

    _mf_cache[key] = scored
    return scored


def _mark_to_market(
    conn: sqlite3.Connection, holdings: dict[str, float], cash: float,
    *, ctx: PointInTimeContext,
) -> float:
    total = cash
    for ticker, shares in holdings.items():
        px = visible_latest_price(conn, ticker, ctx=ctx)
        if px is not None:
            total += px[1] * shares
    return total


def _rebalance(
    conn: sqlite3.Connection, holdings: dict[str, float], cash: float,
    picks: list[str], *, ctx: PointInTimeContext,
) -> tuple[dict[str, float], float]:
    total_value = _mark_to_market(conn, holdings, cash, ctx=ctx)

    new_holdings: dict[str, float] = {}
    for ticker, shares in holdings.items():
        if ticker in picks:
            new_holdings[ticker] = shares
        else:
            px = visible_latest_price(conn, ticker, ctx=ctx)
            if px is not None:
                cash += px[1] * shares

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
    conn: sqlite3.Connection, config: BacktestConfig,
) -> BacktestReport:
    """Tarihsel replay — her rebalance'da PIT score → top-N equal-weight."""
    dates = _rebalance_dates(config)
    if not dates:
        raise ValueError("rebalance_dates boş — start/end aralığı uygun değil")

    cash = config.initial_capital
    holdings: dict[str, float] = {}
    portfolio_values: list[float] = []
    tickers_held: list[list[str]] = []

    for D in dates:
        ctx = PointInTimeContext(D, filing_lag_days=config.filing_lag_days)
        portfolio_values.append(_mark_to_market(conn, holdings, cash, ctx=ctx))

        universe = active_tickers_at(
            conn, ctx=ctx, exclude_sectors=config.exclude_sectors,
        )
        if not universe and config.universe_fallback_to_current:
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
                conn, t, ctx=ctx,
                ranking_mode=config.ranking_mode,
                min_sector_size=config.min_sector_size,
                exclude_sectors=tuple(config.exclude_sectors),
            )
            if s is not None:
                scored.append((t, s))
        scored.sort(key=lambda x: x[1], reverse=True)
        picks = [t for t, _ in scored[:config.top_n]]
        tickers_held.append(picks)

        holdings, cash = _rebalance(conn, holdings, cash, picks, ctx=ctx)

    final_ctx = PointInTimeContext(config.end_date, filing_lag_days=config.filing_lag_days)
    final_value = _mark_to_market(conn, holdings, cash, ctx=final_ctx)

    s = date.fromisoformat(config.start_date)
    e = date.fromisoformat(config.end_date)
    years = (e - s).days / 365.25
    total_return = (
        (final_value / config.initial_capital) - 1 if config.initial_capital > 0 else 0
    )
    cagr = (
        (final_value / config.initial_capital) ** (1 / years) - 1
        if years > 0 and config.initial_capital > 0 and final_value > 0 else 0.0
    )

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
        all_port_values, years_elapsed=years,
        rebalance_freq=config.rebalance_freq,
        benchmark_values=bench_values_aligned,
        risk_free_rate_annual=config.risk_free_rate_annual,
    )

    return BacktestReport(
        config=config, rebalance_dates=dates,
        portfolio_values=portfolio_values, tickers_held=tickers_held,
        initial_value=config.initial_capital,
        final_value=final_value, final_date=config.end_date,
        total_return_pct=total_return, cagr=cagr,
        years_elapsed=years, n_rebalances=len(dates),
        metrics=metrics,
        benchmark_ticker=config.benchmark_ticker if bench_values_aligned else None,
        benchmark_values=bench_values_aligned,
        benchmark_total_return=bench_total_return,
        benchmark_cagr=bench_cagr,
    )
