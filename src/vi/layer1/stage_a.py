"""Layer 1 Stage A — hard binary filters.

Spec Part III Stage A — binary ok/not-ok kontroller. Aşağıdaki şartlardan
birini karşılamayan şirket otomatik elenir, skorlama yapılmaz:

  1. Sektör izinli listede (Financials/Utilities/Real Estate hariç)
  2. Son 3 yılda tam finansal raporlama (Piotroski hesaplanabiliyor)
  3. Piotroski F-Score ≥ 5
  4. ROIC > WACC son 3 yıl
  5. CFO/Net Income 3-yıl ortalama (ratio of sums) ≥ 0.85
  6. Son 2 yılda (restatement OR auditor change) AND CFO departure kombinasyonu yok

Damodaran mevcut değilse WACC için fallback kullanılır ve warning eklenir.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Optional

from vi.api.companies import get_active_tickers, get_company_info
from vi.api.events import (
    has_auditor_change_since, has_cfo_departure_since, has_restatement_since,
)
from vi.api.fundamentals import get_fundamental
from vi.api.metrics import (
    get_piotroski_fscore, get_roic_classical,
)
from vi.api.sector import get_sector_wacc

log = logging.getLogger(__name__)

# Spec Part III
EXCLUDED_SECTORS: tuple[str, ...] = ("Financials", "Utilities", "Real Estate")
MIN_PIOTROSKI: int = 5
MIN_CFO_NI_RATIO: float = 0.85
ROIC_LOOKBACK_YEARS: int = 3
EVENT_WINDOW_YEARS: int = 2

# Damodaran eksikse: agent'a açık şekilde işaret eden fallback.
# (Sağlıklı sektör WACC'larının büyük kısmı 7-11% arasında; 10% konservatif.)
DEFAULT_WACC_FALLBACK: float = 0.10


@dataclass
class StageAResult:
    ticker: str
    evaluation_date: str            # ISO yyyy-mm-dd
    evaluation_year: Optional[int]  # latest FY kullanıldı
    passed: bool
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
) -> StageAResult:
    """Tek bir ticker için Stage A hard filter sonucu."""
    ticker = ticker.upper()
    today = (now or datetime.now(timezone.utc)).date()
    result = StageAResult(
        ticker=ticker,
        evaluation_date=today.isoformat(),
        evaluation_year=None,
        passed=False,
    )

    # Filter 1: Sector check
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

    # Filter 2 (implicit via Piotroski): latest FY with metrics
    t = _latest_metric_year(conn, ticker)
    if t is None:
        result.reasons_failed.append("metrics_not_computed")
        return result
    result.evaluation_year = t

    # Filter 3: Piotroski F-Score >= 5
    fscore = get_piotroski_fscore(conn, ticker, t)
    result.piotroski_fscore = fscore
    if fscore is None:
        result.reasons_failed.append(f"piotroski_missing:{t}")
    elif fscore < MIN_PIOTROSKI:
        result.reasons_failed.append(f"piotroski_below_min:{fscore}<{MIN_PIOTROSKI}")

    # Filter 4: ROIC > WACC for last 3 years
    wacc = get_sector_wacc(conn, ticker)
    if wacc is None:
        wacc = fallback_wacc
        result.wacc_source = "fallback"
        result.warnings.append(f"wacc_fallback:{fallback_wacc}")
    result.wacc = wacc

    lookback_years = [t, t - 1, t - 2]
    for y in lookback_years:
        roic = get_roic_classical(conn, ticker, y)
        result.roic_by_year[y] = roic
        if roic is None:
            result.reasons_failed.append(f"roic_missing:{y}")
        elif roic <= wacc:
            result.reasons_failed.append(f"roic_below_wacc:{y}:{roic:.3f}<={wacc:.3f}")

    # Filter 5: CFO/NI 3-yr ratio of sums >= 0.85
    ratio = _cfo_ni_ratio_3y(conn, ticker, lookback_years)
    result.cfo_ni_ratio_3y = ratio
    if ratio is None:
        result.reasons_failed.append("cfo_ni_unevaluable")
    elif ratio < MIN_CFO_NI_RATIO:
        result.reasons_failed.append(f"cfo_ni_below:{ratio:.2f}<{MIN_CFO_NI_RATIO}")

    # Filter 6: red flag combo
    restate = has_restatement_since(conn, ticker, years=EVENT_WINDOW_YEARS, now=now)
    auditor = has_auditor_change_since(conn, ticker, years=EVENT_WINDOW_YEARS, now=now)
    cfo_dep = has_cfo_departure_since(conn, ticker, years=EVENT_WINDOW_YEARS, now=now)
    red_combo = (restate or auditor) and cfo_dep
    result.has_red_flag_combo = red_combo
    if red_combo:
        reason_parts = []
        if restate:
            reason_parts.append("restatement")
        if auditor:
            reason_parts.append("auditor_change")
        if cfo_dep:
            reason_parts.append("cfo_departure")
        result.reasons_failed.append("red_flag_combo:" + "+".join(reason_parts))

    result.passed = len(result.reasons_failed) == 0
    return result


def _upsert_result(conn: sqlite3.Connection, r: StageAResult) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO stage_a_results
            (ticker, evaluation_date, evaluation_year, passed,
             reasons_failed, warnings,
             piotroski_fscore,
             roic_t, roic_tm1, roic_tm2,
             wacc, wacc_source,
             cfo_ni_ratio_3y, has_red_flag_combo)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            r.ticker, r.evaluation_date, r.evaluation_year,
            1 if r.passed else 0,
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
) -> list[StageAResult]:
    """Tüm aktif universe (veya verilen ticker listesi) için Stage A çalıştırır.

    tickers None → aktif companies'ten, excluded sector hariç.
    persist=True → sonuçları stage_a_results'a yazar.
    """
    if tickers is None:
        tickers = get_active_tickers(conn, exclude_sectors=list(EXCLUDED_SECTORS))

    results: list[StageAResult] = []
    for ticker in tickers:
        r = evaluate_ticker(conn, ticker, fallback_wacc=fallback_wacc, now=now)
        results.append(r)
        if persist:
            _upsert_result(conn, r)
    if persist:
        conn.commit()
    return results
