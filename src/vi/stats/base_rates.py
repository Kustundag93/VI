"""S&P 500 SEC event frequency dağılımları — threshold kalibrasyonu için.

Bu modül yan etkisiz (read-only) SQL sorgularıyla sec_events tablosundan
ampirik dağılımlar üretir. F1 spec'inde kapsananlar:

  - compute_5_02_base_rate: exec/board change frequency dağılımı
  - compute_restatement_base_rate: 4.02 restatement
  - compute_auditor_change_base_rate: 4.01 auditor change

Her sonuç EventBaseRate dataclass'ıdır: dağılım dict'i + percentile özetleri.

Threshold kalibrasyon kullanımı (F3):
    >>> rate = compute_5_02_base_rate(conn, window_years=2)
    >>> print(f"p90 = {rate.p90}, p95 = {rate.p95}")
    >>> # Threshold = round(p95) → false-positive %5 civarı

Sektör + büyüklük (mcap quartile) breakdown'lar da mevcut.
"""
from __future__ import annotations

import sqlite3
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Optional


@dataclass(frozen=True)
class EventBaseRate:
    """Bir event türünün S&P 500'deki dağılımı.

    Attributes
    ----------
    event_type : '5.02', '4.02', '4.01' gibi SEC item kodu
    window_years : kaç yıl geriye bakıldı (inclusive)
    n_companies : dağılıma dahil edilen şirket sayısı
    distribution : {event_count: n_companies_with_that_count}
    percentiles : {p: value} — p in {0.50, 0.75, 0.90, 0.95, 0.99}
    median, mean, std, p90, p95, p99 : özet istatistikler
    total_events : tüm event sayısı (sanity check)
    max_count : tek şirketteki max event sayısı
    label : opsiyonel (sektör/size bucket adı gibi)
    """
    event_type: str
    window_years: int
    n_companies: int
    distribution: dict[int, int]
    percentiles: dict[float, float]
    median: float
    mean: float
    std: float
    p90: float
    p95: float
    p99: float
    total_events: int
    max_count: int
    label: Optional[str] = None


# --- Helpers ----------------------------------------------------------------

def _n_years_ago(n: int, *, now: Optional[datetime] = None) -> str:
    today = (now or datetime.now(timezone.utc)).date()
    return (today - timedelta(days=int(365.25 * n))).isoformat()


def _percentile(sorted_values: list[float], p: float) -> float:
    """Linear interpolation percentile, p in [0, 1]. Empty → 0."""
    if not sorted_values:
        return 0.0
    if p <= 0:
        return sorted_values[0]
    if p >= 1:
        return sorted_values[-1]
    # Linear interpolation (numpy-style method='linear')
    idx = p * (len(sorted_values) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = idx - lo
    return sorted_values[lo] + frac * (sorted_values[hi] - sorted_values[lo])


def _summarize(
    counts_per_company: dict[str, int],
    *,
    event_type: str,
    window_years: int,
    label: Optional[str] = None,
) -> EventBaseRate:
    """Ticker→count dict'inden EventBaseRate oluştur."""
    values = sorted(counts_per_company.values())
    n = len(values)

    # Distribution: count → n companies with that count
    dist: dict[int, int] = {}
    for v in values:
        dist[v] = dist.get(v, 0) + 1

    if n == 0:
        return EventBaseRate(
            event_type=event_type, window_years=window_years,
            n_companies=0, distribution={}, percentiles={},
            median=0.0, mean=0.0, std=0.0, p90=0.0, p95=0.0, p99=0.0,
            total_events=0, max_count=0, label=label,
        )

    pcts = {p: _percentile([float(v) for v in values], p)
            for p in (0.25, 0.50, 0.75, 0.90, 0.95, 0.99)}
    mean = statistics.mean(values)
    std = statistics.pstdev(values) if n > 1 else 0.0

    return EventBaseRate(
        event_type=event_type,
        window_years=window_years,
        n_companies=n,
        distribution=dist,
        percentiles=pcts,
        median=pcts[0.50],
        mean=mean,
        std=std,
        p90=pcts[0.90],
        p95=pcts[0.95],
        p99=pcts[0.99],
        total_events=sum(values),
        max_count=max(values),
        label=label,
    )


def _query_event_counts(
    conn: sqlite3.Connection,
    item_code: str,
    *,
    window_years: int,
    now: Optional[datetime],
    sector: Optional[str] = None,
    extra_tickers: Optional[list[str]] = None,
) -> dict[str, int]:
    """Her aktif şirket için pencere içindeki event sayısı.

    0-event şirketler de dict'te (count=0) — dağılım tarafsız olsun diye.
    """
    since = _n_years_ago(window_years, now=now)

    # Aktif universe'e göre
    uni_sql = "SELECT ticker FROM companies WHERE status = 'active'"
    uni_params: list = []
    if sector is not None:
        uni_sql += " AND gics_sector = ?"
        uni_params.append(sector)
    if extra_tickers is not None:
        placeholders = ",".join("?" * len(extra_tickers))
        uni_sql += f" AND ticker IN ({placeholders})"
        uni_params.extend(extra_tickers)

    tickers = [row["ticker"] for row in conn.execute(uni_sql, uni_params)]

    # Event sayımı (form='8-K' implied; items LIKE '%item%')
    counts: dict[str, int] = {t: 0 for t in tickers}
    event_rows = conn.execute(
        """SELECT ticker, COUNT(*) AS n FROM sec_events
           WHERE form = '8-K' AND items LIKE ? AND filing_date >= ?
           GROUP BY ticker""",
        (f"%{item_code}%", since),
    ).fetchall()
    for row in event_rows:
        if row["ticker"] in counts:
            counts[row["ticker"]] = row["n"]
    return counts


# --- Public API -------------------------------------------------------------

def compute_5_02_base_rate(
    conn: sqlite3.Connection,
    *,
    window_years: int = 2,
    now: Optional[datetime] = None,
    sector: Optional[str] = None,
    label: Optional[str] = None,
) -> EventBaseRate:
    """8-K item 5.02 (officer/director departure) frequency.

    Threshold kalibrasyonu için: `exec_departure_freq_threshold` (DEFAULT_EVIDENCE)
    bu dağılımın p90 veya p95'ine karşılık gelmeli.
    """
    counts = _query_event_counts(
        conn, "5.02", window_years=window_years, now=now, sector=sector,
    )
    return _summarize(counts, event_type="5.02", window_years=window_years,
                      label=label or (f"sector:{sector}" if sector else "all"))


def compute_restatement_base_rate(
    conn: sqlite3.Connection,
    *,
    window_years: int = 2,
    now: Optional[datetime] = None,
    sector: Optional[str] = None,
) -> EventBaseRate:
    """8-K item 4.02 (accounting restatement) frequency.

    Nadir event — çoğu şirkette 0. p95/p99 bile 0 olabilir, bu beklenen.
    """
    counts = _query_event_counts(
        conn, "4.02", window_years=window_years, now=now, sector=sector,
    )
    return _summarize(counts, event_type="4.02", window_years=window_years,
                      label=f"sector:{sector}" if sector else "all")


def compute_auditor_change_base_rate(
    conn: sqlite3.Connection,
    *,
    window_years: int = 2,
    now: Optional[datetime] = None,
    sector: Optional[str] = None,
) -> EventBaseRate:
    """8-K item 4.01 (auditor change) frequency."""
    counts = _query_event_counts(
        conn, "4.01", window_years=window_years, now=now, sector=sector,
    )
    return _summarize(counts, event_type="4.01", window_years=window_years,
                      label=f"sector:{sector}" if sector else "all")


def compute_5_02_base_rate_by_sector(
    conn: sqlite3.Connection,
    *,
    window_years: int = 2,
    now: Optional[datetime] = None,
    min_sector_size: int = 5,
) -> dict[str, EventBaseRate]:
    """Her GICS sektör için ayrı 5.02 base rate.

    min_sector_size altındaki sektörler atlanır (istatistiksel güvenilirlik).
    """
    sectors = [
        row["gics_sector"]
        for row in conn.execute(
            """SELECT DISTINCT gics_sector FROM companies
               WHERE status = 'active' AND gics_sector IS NOT NULL"""
        )
    ]
    out: dict[str, EventBaseRate] = {}
    for sec in sectors:
        rate = compute_5_02_base_rate(
            conn, window_years=window_years, now=now, sector=sec,
        )
        if rate.n_companies >= min_sector_size:
            out[sec] = rate
    return out


def _mcap_quartiles(
    conn: sqlite3.Connection, tickers: list[str], *, now: Optional[datetime] = None,
) -> dict[str, int]:
    """Her ticker için mcap quartile (1=small, 4=mega). Hesaplanamayanlar Q0."""
    now_d = (now or datetime.now(timezone.utc)).date().isoformat()

    # En son diluted_shares × en son close price ile mcap proxy
    mcaps: dict[str, float] = {}
    for t in tickers:
        shares_row = conn.execute(
            """SELECT value FROM fundamentals
               WHERE ticker = ? AND concept = 'diluted_shares'
               ORDER BY fiscal_year DESC LIMIT 1""",
            (t,),
        ).fetchone()
        price_row = conn.execute(
            """SELECT close FROM prices
               WHERE ticker = ? AND trade_date <= ?
               ORDER BY trade_date DESC LIMIT 1""",
            (t, now_d),
        ).fetchone()
        if shares_row and price_row and shares_row["value"] and price_row["close"]:
            mcaps[t] = shares_row["value"] * price_row["close"]

    if not mcaps:
        return {t: 0 for t in tickers}

    sorted_mcaps = sorted(mcaps.values())
    q1 = _percentile(sorted_mcaps, 0.25)
    q2 = _percentile(sorted_mcaps, 0.50)
    q3 = _percentile(sorted_mcaps, 0.75)

    out: dict[str, int] = {}
    for t in tickers:
        m = mcaps.get(t)
        if m is None:
            out[t] = 0
        elif m <= q1:
            out[t] = 1
        elif m <= q2:
            out[t] = 2
        elif m <= q3:
            out[t] = 3
        else:
            out[t] = 4
    return out


def compute_5_02_base_rate_by_size(
    conn: sqlite3.Connection,
    *,
    window_years: int = 2,
    now: Optional[datetime] = None,
) -> dict[str, EventBaseRate]:
    """Mcap quartile başına 5.02 base rate.

    Hipotez: Büyük şirketler (Q4) daha fazla officer → daha fazla 5.02.
    Bu sonuç `exec_departure_freq_threshold`'un size-normalize edilmesi
    gerekip gerekmediğine veri sağlar.
    """
    tickers = [
        row["ticker"] for row in
        conn.execute("SELECT ticker FROM companies WHERE status = 'active'")
    ]
    quartiles = _mcap_quartiles(conn, tickers, now=now)

    # Her quartile için ayrı base rate
    by_q: dict[int, list[str]] = {1: [], 2: [], 3: [], 4: [], 0: []}
    for t, q in quartiles.items():
        by_q.setdefault(q, []).append(t)

    out: dict[str, EventBaseRate] = {}
    labels = {1: "Q1_small", 2: "Q2_mid", 3: "Q3_large", 4: "Q4_mega", 0: "Q0_unknown"}
    for q, ts in by_q.items():
        if not ts:
            continue
        counts = _query_event_counts(
            conn, "5.02", window_years=window_years, now=now,
            extra_tickers=ts,
        )
        out[labels[q]] = _summarize(
            counts, event_type="5.02", window_years=window_years,
            label=labels[q],
        )
    return out
