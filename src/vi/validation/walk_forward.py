"""Walk-forward cohort validation — filter quality analizi için forward returns.

Bu modül "Y yılı cohort'u için filter'dan geçenler N yıl sonra benchmark'ı
ne kadar yendi?" sorusunu cevaplar. Portföy simülasyonu (vi.backtest.runner)
değil; filter **teşhisi**.

Kullanım:
    from vi.validation.walk_forward import build_cohort_returns, summarize_cohort
    returns = build_cohort_returns(
        conn, tickers=["AAPL", "MSFT"],
        entry_date="2020-12-31", horizons_years=(1, 2, 3),
    )
    summary = summarize_cohort(conn, returns, benchmark="SPY")
    print(f"1y median: {summary.median_fwd_1y:.1%}")
    print(f"1y hit rate vs SPY: {summary.hit_rate_vs_bench_1y:.1%}")

Forward return hesabı adjusted close kullanır (dividend-reinvest proxy).
Benchmark SPY'dir (same method). Giriş ve çıkış fiyatları `visible_latest_price`
ile alınır — look-ahead bias yok.
"""
from __future__ import annotations

import sqlite3
import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from vi.backtest import PointInTimeContext, visible_latest_price


def _first_price_on_or_after(
    conn: sqlite3.Connection, ticker: str, target_date: str,
) -> Optional[tuple[str, float]]:
    """İleri lookup: trade_date >= target_date olan ilk kayıt.

    Exit fiyatı için: "1 yıl sonra" = target_date; hafta sonu/tatil düşerse
    ilk sonraki işlem günü alınır.
    """
    row = conn.execute(
        """SELECT trade_date, adj_close FROM prices
           WHERE ticker = ? AND adj_close IS NOT NULL AND trade_date >= ?
           ORDER BY trade_date ASC LIMIT 1""",
        (ticker.upper(), target_date),
    ).fetchone()
    if row is None or row["adj_close"] is None:
        return None
    return (row["trade_date"], float(row["adj_close"]))


@dataclass(frozen=True)
class CohortReturn:
    """Tek şirketin cohort'u için forward getiri."""
    ticker: str
    entry_date: str
    entry_price: Optional[float]
    fwd_1y: Optional[float]       # return 1 yıl sonra (decimal, 0.15 = +%15)
    fwd_2y: Optional[float]
    fwd_3y: Optional[float]

    @property
    def any_data(self) -> bool:
        return any(r is not None for r in (self.fwd_1y, self.fwd_2y, self.fwd_3y))


@dataclass(frozen=True)
class CohortSummary:
    """Cohort özetleyici — filter'ın kalitesi hakkında istatistik."""
    cohort_entry_date: str
    n_tickers: int
    n_with_1y: int
    n_with_2y: int
    n_with_3y: int

    median_fwd_1y: Optional[float]
    median_fwd_2y: Optional[float]
    median_fwd_3y: Optional[float]

    mean_fwd_1y: Optional[float]
    mean_fwd_2y: Optional[float]
    mean_fwd_3y: Optional[float]

    benchmark: str
    bench_1y: Optional[float]
    bench_2y: Optional[float]
    bench_3y: Optional[float]

    # Cohort içindeki kaç şirket benchmark'ı yendi (hit rate)
    hit_rate_vs_bench_1y: Optional[float]
    hit_rate_vs_bench_2y: Optional[float]
    hit_rate_vs_bench_3y: Optional[float]

    # Excess returns (cohort median - benchmark)
    excess_1y: Optional[float]
    excess_2y: Optional[float]
    excess_3y: Optional[float]


def _years_later_iso(entry_date: str, years: int) -> str:
    d = date.fromisoformat(entry_date)
    # Trading days complexity'den kaçınmak için 365*n gün sonrası,
    # ileride ilk işlem günü visible_latest_price ile bulunur (PIT).
    target = d + timedelta(days=int(365.25 * years))
    return target.isoformat()


def compute_forward_return(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    entry_date: str,
    horizon_years: int,
    filing_lag_days: int = 0,  # Fiyatlar için filing lag uygulanmaz
) -> Optional[float]:
    """Tek ticker için forward getiri.

    entry_date'te (en yakın işlem günü) al, horizon_years sonra en yakın
    işlem gününde sat. Return = (exit_price - entry) / entry, decimal.

    Adjusted close kullanılır — dividend-reinvest proxy.
    """
    entry_ctx = PointInTimeContext(as_of_date=entry_date, filing_lag_days=filing_lag_days)
    entry = visible_latest_price(conn, ticker, ctx=entry_ctx, adjusted=True)
    if entry is None or entry[1] is None or entry[1] <= 0:
        return None

    exit_target = _years_later_iso(entry_date, horizon_years)
    exit_pair = _first_price_on_or_after(conn, ticker, exit_target)
    if exit_pair is None or exit_pair[1] is None or exit_pair[1] <= 0:
        return None

    # Exit trade_date entry'den eski değilse (zaten entry günü) None
    if exit_pair[0] <= entry[0]:
        return None

    return (exit_pair[1] - entry[1]) / entry[1]


def build_cohort_returns(
    conn: sqlite3.Connection,
    *,
    tickers: list[str],
    entry_date: str,
    horizons_years: tuple[int, ...] = (1, 2, 3),
) -> list[CohortReturn]:
    """Cohort listesi için forward returns hesapla."""
    if not horizons_years:
        raise ValueError("horizons_years boş olamaz")

    out: list[CohortReturn] = []
    # Entry price'ı bir kez al (re-use)
    entry_ctx = PointInTimeContext(as_of_date=entry_date, filing_lag_days=0)

    for t in tickers:
        entry = visible_latest_price(conn, t, ctx=entry_ctx, adjusted=True)
        entry_price = entry[1] if entry else None

        horizons_map: dict[int, Optional[float]] = {}
        for h in (1, 2, 3):
            if h in horizons_years:
                horizons_map[h] = compute_forward_return(
                    conn, t, entry_date=entry_date, horizon_years=h,
                )
            else:
                horizons_map[h] = None

        out.append(CohortReturn(
            ticker=t,
            entry_date=entry_date,
            entry_price=entry_price,
            fwd_1y=horizons_map[1],
            fwd_2y=horizons_map[2],
            fwd_3y=horizons_map[3],
        ))
    return out


def _median_or_none(vals: list[float]) -> Optional[float]:
    return statistics.median(vals) if vals else None


def _mean_or_none(vals: list[float]) -> Optional[float]:
    return statistics.mean(vals) if vals else None


def _hit_rate(vals: list[float], bench: Optional[float]) -> Optional[float]:
    if not vals or bench is None:
        return None
    hits = sum(1 for v in vals if v > bench)
    return hits / len(vals)


def summarize_cohort(
    conn: sqlite3.Connection,
    cohort: list[CohortReturn],
    *,
    benchmark: str = "SPY",
) -> CohortSummary:
    """Cohort için özet: median/mean returns, benchmark, hit rate, excess."""
    if not cohort:
        raise ValueError("boş cohort özetlenemez")

    entry_date = cohort[0].entry_date

    vals_1y = [c.fwd_1y for c in cohort if c.fwd_1y is not None]
    vals_2y = [c.fwd_2y for c in cohort if c.fwd_2y is not None]
    vals_3y = [c.fwd_3y for c in cohort if c.fwd_3y is not None]

    bench_1y = compute_forward_return(conn, benchmark, entry_date=entry_date, horizon_years=1)
    bench_2y = compute_forward_return(conn, benchmark, entry_date=entry_date, horizon_years=2)
    bench_3y = compute_forward_return(conn, benchmark, entry_date=entry_date, horizon_years=3)

    med_1 = _median_or_none(vals_1y)
    med_2 = _median_or_none(vals_2y)
    med_3 = _median_or_none(vals_3y)

    def excess(m: Optional[float], b: Optional[float]) -> Optional[float]:
        if m is None or b is None:
            return None
        return m - b

    return CohortSummary(
        cohort_entry_date=entry_date,
        n_tickers=len(cohort),
        n_with_1y=len(vals_1y),
        n_with_2y=len(vals_2y),
        n_with_3y=len(vals_3y),
        median_fwd_1y=med_1,
        median_fwd_2y=med_2,
        median_fwd_3y=med_3,
        mean_fwd_1y=_mean_or_none(vals_1y),
        mean_fwd_2y=_mean_or_none(vals_2y),
        mean_fwd_3y=_mean_or_none(vals_3y),
        benchmark=benchmark,
        bench_1y=bench_1y,
        bench_2y=bench_2y,
        bench_3y=bench_3y,
        hit_rate_vs_bench_1y=_hit_rate(vals_1y, bench_1y),
        hit_rate_vs_bench_2y=_hit_rate(vals_2y, bench_2y),
        hit_rate_vs_bench_3y=_hit_rate(vals_3y, bench_3y),
        excess_1y=excess(med_1, bench_1y),
        excess_2y=excess(med_2, bench_2y),
        excess_3y=excess(med_3, bench_3y),
    )
