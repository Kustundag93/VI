"""Sektör bazlı ROIC - WACC spread dağılımları — sector_roic_spread kalibrasyonu.

Bu modül `company_metrics.roic_classical` ve Damodaran sektör WACC'ini
birleştirerek her GICS sektör için (ROIC - WACC) spread dağılımı üretir.

Amaç: `StageAThresholds.sector_roic_spread` dict'inin değerleri (şu an
hardcoded: Tech 200bps / Defensive 0bps / Cyclical 50bps) ampirik olarak
doğrulansın/kalibre edilsin.

Kullanım:
    dist = compute_sector_roic_distribution(conn, "Information Technology")
    print(f"p50 = {dist.median_spread:.2%}, p25 = {dist.p25:.2%}")
    # Threshold önerisi: p25 → top %75 şirketi pass ettirir

Ham spread değerleri `raw_spreads` alanında — JSON export veya analiz için.
"""
from __future__ import annotations

import sqlite3
import statistics
from dataclasses import dataclass, field
from typing import Optional

from vi.api import get_metric_series
from vi.api import get_sector_wacc
from vi.stats.base_rates import _percentile


@dataclass(frozen=True)
class SectorRoicDistribution:
    """Tek sektör için ROIC-WACC spread dağılımı.

    Attributes
    ----------
    sector : GICS sector adı
    n_companies : spread hesaplanabilen şirket sayısı
    raw_spreads : (ticker, spread) listesi, spread = ROIC - WACC
    median_spread : p50 spread
    mean_spread : aritmetik ortalama
    p10, p25, p50, p75, p90 : percentile değerleri (decimal, örn 0.02 = 200bps)
    n_positive : ROIC > WACC olan şirket sayısı
    """
    sector: str
    n_companies: int
    raw_spreads: list[tuple[str, float]]
    median_spread: float
    mean_spread: float
    std_spread: float
    p10: float
    p25: float
    p50: float
    p75: float
    p90: float
    n_positive: int

    @property
    def pct_positive(self) -> float:
        """ROIC > WACC yüzdesi (0-1)."""
        if self.n_companies == 0:
            return 0.0
        return self.n_positive / self.n_companies


def _latest_roic(
    conn: sqlite3.Connection, ticker: str,
) -> Optional[float]:
    """En son fiscal year için roic_classical."""
    series = get_metric_series(conn, ticker, "roic_classical")
    if not series:
        return None
    latest_y = max(series.keys())
    val = series[latest_y]
    if val is None:
        return None
    return float(val)


def _compute_spreads_for_tickers(
    conn: sqlite3.Connection, tickers: list[str],
) -> list[tuple[str, float]]:
    """Ticker listesinden (ticker, ROIC-WACC) çıkar. Eksikler düşer."""
    out: list[tuple[str, float]] = []
    for t in tickers:
        roic = _latest_roic(conn, t)
        wacc = get_sector_wacc(conn, t)
        if roic is None or wacc is None:
            continue
        out.append((t, roic - wacc))
    return out


def _summarize(
    sector: str, spreads: list[tuple[str, float]],
) -> SectorRoicDistribution:
    if not spreads:
        return SectorRoicDistribution(
            sector=sector, n_companies=0, raw_spreads=[],
            median_spread=0.0, mean_spread=0.0, std_spread=0.0,
            p10=0.0, p25=0.0, p50=0.0, p75=0.0, p90=0.0,
            n_positive=0,
        )

    values = sorted(s for _, s in spreads)
    n = len(values)
    p10 = _percentile(values, 0.10)
    p25 = _percentile(values, 0.25)
    p50 = _percentile(values, 0.50)
    p75 = _percentile(values, 0.75)
    p90 = _percentile(values, 0.90)
    mean = statistics.mean(values)
    std = statistics.pstdev(values) if n > 1 else 0.0
    n_pos = sum(1 for v in values if v > 0)

    return SectorRoicDistribution(
        sector=sector,
        n_companies=n,
        raw_spreads=spreads,
        median_spread=p50,
        mean_spread=mean,
        std_spread=std,
        p10=p10, p25=p25, p50=p50, p75=p75, p90=p90,
        n_positive=n_pos,
    )


def compute_sector_roic_distribution(
    conn: sqlite3.Connection, sector: str,
) -> SectorRoicDistribution:
    """Tek GICS sektör için ROIC-WACC spread dağılımı."""
    tickers = [
        row["ticker"]
        for row in conn.execute(
            """SELECT ticker FROM companies
               WHERE status = 'active' AND gics_sector = ?""",
            (sector,),
        )
    ]
    spreads = _compute_spreads_for_tickers(conn, tickers)
    return _summarize(sector, spreads)


def compute_all_sector_roic_distributions(
    conn: sqlite3.Connection, *, min_sector_size: int = 5,
) -> dict[str, SectorRoicDistribution]:
    """Her GICS sektör için distribution. N < min_sector_size atlanır."""
    sectors = [
        row["gics_sector"]
        for row in conn.execute(
            """SELECT DISTINCT gics_sector FROM companies
               WHERE status = 'active' AND gics_sector IS NOT NULL"""
        )
    ]
    out: dict[str, SectorRoicDistribution] = {}
    for sec in sectors:
        dist = compute_sector_roic_distribution(conn, sec)
        if dist.n_companies >= min_sector_size:
            out[sec] = dist
    return out


def suggest_spread_thresholds(
    distributions: dict[str, SectorRoicDistribution],
    *,
    percentile: float = 0.25,
) -> dict[str, float]:
    """Her sektör için spread threshold önerisi.

    `percentile` değeri: hangi percentile'ı threshold alacağımız.
      - p25 → universe'ün top %75'ini kabul eder (lenient, diagnostic)
      - p50 → top %50'yi kabul eder (median'ı ayırır)
      - p10 → hemen herkesi kabul eder (sadece çok kötüleri eler)

    Döndürülen değer pozitif veya negatif olabilir:
      Tech median spread = 5% → p25 = 2% → threshold 0.02 (mevcutla uyumlu)
      Energy median = 1% → p25 = -1% → threshold 0 (pozitife yuvarlanır)

    Politika: negatif threshold'u 0'a yuvarla (ROIC >= WACC minimum kural).
    """
    out: dict[str, float] = {}
    for sec, dist in distributions.items():
        if dist.n_companies < 5:
            continue
        raw = _percentile(sorted(s for _, s in dist.raw_spreads), percentile)
        # Negatif spread'leri 0'a yuvarla — "en azından WACC karşılansın"
        out[sec] = max(0.0, raw)
    return out
