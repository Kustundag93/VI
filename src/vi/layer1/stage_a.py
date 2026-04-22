"""Layer 1 Stage A — universe cleansing (Sprint 1.1, 2026-04-21).

Stage A artık evren temizliği katmanıdır; kalite hard-cut'ları buradan
söküldü (Faz 0 counterfactual bulgusu: baseline_pio_roic -1.51% CAPM alpha,
random_10 +8.5 pp SPY üstü → Piotroski/ROIC Stage A hard-cut alpha imha
ediyordu).

Pass kriterleri (binary):
  1. Company active + bilinir
  2. Sector profile match (default 'industrial': Financials/Utilities/
     Real Estate hariç; `financial`/`utility`/`reit` profilleri Sprint 5)
  3. Data completeness gate: 3-yıl fundamentals mevcut (Piotroski
     hesaplanabiliyor — veri yoksa 'awaiting_data')

Piotroski / ROIC / WACC / CFO-NI değerleri **hesaplanmaya ve persist
edilmeye devam eder** ama `reasons_failed`'e girmez — Stage B composite
rank ve Stage C loose gate'leri bu audit değerlerini okur.

Geçmiş eski davranışlara göre değişiklikler:
- Piotroski ≥ 5 hard cut → kaldırıldı (Stage C loose ≥4)
- ROIC > WACC 3-yıl hard cut → kaldırıldı (Stage C 5-yıl medyan)
- CFO/NI 3-yıl (eski Filter 5) → Stage C anti-trap (2026-04-20)
- Restatement + auditor combo → Stage C red_flag (2026-04-21)
"""
from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Optional

from vi.api import get_active_tickers, get_company_info
from vi.api import get_fundamental
from vi.api import (
    get_piotroski_fscore, get_roic_classical,
)
from vi.api import get_sector_wacc
from vi.config.thresholds import DEFAULT_STAGE_A
from vi.data_quality import compute_completeness

log = logging.getLogger(__name__)

# Tüm sabitler `vi.config.thresholds.DEFAULT_STAGE_A`'dan re-export (backward-compat).
EXCLUDED_SECTORS: tuple[str, ...] = DEFAULT_STAGE_A.excluded_sectors
MIN_PIOTROSKI: int = DEFAULT_STAGE_A.min_piotroski
MIN_CFO_NI_RATIO: float = DEFAULT_STAGE_A.min_cfo_ni_ratio
ROIC_LOOKBACK_YEARS: int = DEFAULT_STAGE_A.roic_lookback_years
EVENT_WINDOW_YEARS: int = DEFAULT_STAGE_A.event_window_years
DEFAULT_WACC_FALLBACK: float = DEFAULT_STAGE_A.fallback_wacc
SECTOR_ROIC_SPREAD: dict[str, float] = DEFAULT_STAGE_A.sector_roic_spread


def _get_roic_threshold(sector: Optional[str]) -> float:
    """Sector-based ROIC > (WACC + spread) threshold."""
    if sector is None:
        return 0.00  # Default: ROIC > WACC
    return SECTOR_ROIC_SPREAD.get(sector, 0.00)


@dataclass
class StageAResult:
    ticker: str
    evaluation_date: str            # ISO yyyy-mm-dd
    evaluation_year: Optional[int]  # latest FY kullanıldı
    passed: bool
    status: str = "fail"            # 'pass' | 'fail' | 'awaiting_data'
    reasons_failed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    piotroski_fscore: Optional[int] = None
    roic_by_year: dict[int, Optional[float]] = field(default_factory=dict)
    wacc: Optional[float] = None
    wacc_source: str = "damodaran"  # 'damodaran' | 'fallback' | 'none'
    cfo_ni_ratio_3y: Optional[float] = None
    has_red_flag_combo: bool = False


def _latest_metric_year(conn: sqlite3.Connection, ticker: str) -> Optional[int]:
    row = conn.execute(
        """SELECT MAX(fiscal_year) AS y FROM company_metrics
           WHERE ticker = ? AND metric_name = 'piotroski_fscore'""",
        (ticker,),
    ).fetchone()
    return int(row["y"]) if row and row["y"] is not None else None


def _cfo_ni_ratio_3y(
    conn: sqlite3.Connection, ticker: str, years: list[int],
) -> Optional[float]:
    """Ratio of sums: Σcfo / Σni. Herhangi bir yılda veri eksikse None.

    Σni <= 0 → anlamsız ratio → None (ratio of sums yaklaşımı;
    3-yıl toplamında şirket kârlı değil = fail by default).
    """
    total_cfo = 0.0
    total_ni = 0.0
    for y in years:
        cfo = get_fundamental(conn, ticker, "cfo", y)
        ni = get_fundamental(conn, ticker, "net_income", y)
        if cfo is None or ni is None:
            return None
        total_cfo += cfo
        total_ni += ni
    if total_ni <= 0:
        return None
    return total_cfo / total_ni


def evaluate_ticker(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    fallback_wacc: float = DEFAULT_WACC_FALLBACK,
    now: Optional[datetime] = None,
    enforce_data_gate: bool = True,
) -> StageAResult:
    """Tek bir ticker için Stage A hard filter sonucu.

    enforce_data_gate=True (varsayılan): önce Data Quality Gate kontrol edilir.
    Veri eksikse ticker 'awaiting_data' statüsüyle döner; filter kriterleri
    çalıştırılmaz (eksik datayla eksik işlem yapmıyoruz — mimari prensip).
    """
    ticker = ticker.upper()
    today = (now or datetime.now(timezone.utc)).date()
    result = StageAResult(
        ticker=ticker,
        evaluation_date=today.isoformat(),
        evaluation_year=None,
        passed=False,
        status="fail",
    )

    # Filter 1: Sector check (gate'ten önce; sector_excluded data eksikliği değil)
    info = get_company_info(conn, ticker)
    if info is None:
        result.reasons_failed.append("company_not_found")
        return result
    if info.status != "active":
        result.reasons_failed.append(f"status:{info.status}")
        return result
    if info.gics_sector in EXCLUDED_SECTORS:
        result.reasons_failed.append(f"sector_excluded:{info.gics_sector}")
        return result

    # Data Quality Gate: sektör uygun; veri tam mı?
    if enforce_data_gate:
        completeness = compute_completeness(conn, ticker, "stage_a", now=now)
        if completeness.status != "ready":
            result.status = "awaiting_data"
            result.reasons_failed.append("awaiting_data")
            result.reasons_failed.extend(completeness.missing_fields)
            result.warnings.extend(completeness.warnings)
            return result

    # Sprint 1.1: Filter 2 - metrics yıl var mı (latest FY). Eskiden Piotroski
    # pivot yılıydı; artık herhangi bir metric year (awaiting_data gate çoktan
    # Piotroski/ROIC varlığını doğruladı).
    t = _latest_metric_year(conn, ticker)
    if t is None:
        result.reasons_failed.append("metrics_not_computed")
        return result
    result.evaluation_year = t

    # Sprint 1.1 AUDIT: Piotroski + ROIC + WACC + CFO/NI değerleri
    # DOLDURULUR ama fail sebebi olmaz. Stage B composite rank ve Stage C
    # loose gate'leri bu değerleri DB'den okur.

    result.piotroski_fscore = get_piotroski_fscore(conn, ticker, t)

    wacc = get_sector_wacc(conn, ticker)
    if wacc is None:
        wacc = fallback_wacc
        result.wacc_source = "fallback"
        result.warnings.append(f"wacc_fallback:{fallback_wacc}")
    result.wacc = wacc

    lookback_years = [t, t - 1, t - 2]
    for y in lookback_years:
        result.roic_by_year[y] = get_roic_classical(conn, ticker, y)

    result.cfo_ni_ratio_3y = _cfo_ni_ratio_3y(conn, ticker, lookback_years)

    # Sprint 1.1: Piotroski < MIN_PIOTROSKI ve ROIC <= threshold hard cut'ları
    # kaldırıldı (Faz 0 counterfactual — these filters destroyed alpha).
    # Red flag (restatement/auditor) kontrolü Stage C'ye taşındı (2026-04-21).

    result.passed = len(result.reasons_failed) == 0
    result.status = "pass" if result.passed else "fail"
    return result


def _upsert_result(conn: sqlite3.Connection, r: StageAResult) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO stage_a_results
            (ticker, evaluation_date, evaluation_year, passed, status,
             reasons_failed, warnings,
             piotroski_fscore,
             roic_t, roic_tm1, roic_tm2,
             wacc, wacc_source,
             cfo_ni_ratio_3y, has_red_flag_combo)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            r.ticker, r.evaluation_date, r.evaluation_year,
            1 if r.passed else 0, r.status,
            json.dumps(r.reasons_failed),
            json.dumps(r.warnings),
            r.piotroski_fscore,
            r.roic_by_year.get(r.evaluation_year) if r.evaluation_year else None,
            r.roic_by_year.get((r.evaluation_year or 0) - 1),
            r.roic_by_year.get((r.evaluation_year or 0) - 2),
            r.wacc, r.wacc_source,
            r.cfo_ni_ratio_3y,
            1 if r.has_red_flag_combo else 0,
        ),
    )


def run_stage_a(
    conn: sqlite3.Connection,
    *,
    tickers: Optional[list[str]] = None,
    fallback_wacc: float = DEFAULT_WACC_FALLBACK,
    now: Optional[datetime] = None,
    persist: bool = True,
    enforce_data_gate: bool = True,
) -> list[StageAResult]:
    """Tüm aktif universe (veya verilen ticker listesi) için Stage A çalıştırır.

    tickers None → aktif companies'ten, excluded sector hariç.
    persist=True → sonuçları stage_a_results'a yazar.
    enforce_data_gate=True (varsayılan) → veri eksik ticker'lar 'awaiting_data'
    statüsüne düşer; filter kriterleri çalıştırılmaz.
    """
    if tickers is None:
        tickers = get_active_tickers(conn, exclude_sectors=list(EXCLUDED_SECTORS))

    results: list[StageAResult] = []
    for ticker in tickers:
        r = evaluate_ticker(
            conn, ticker,
            fallback_wacc=fallback_wacc, now=now,
            enforce_data_gate=enforce_data_gate,
        )
        results.append(r)
        if persist:
            _upsert_result(conn, r)
    if persist:
        conn.commit()
    return results
