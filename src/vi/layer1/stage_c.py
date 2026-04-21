"""Layer 1 Stage C — deep anti-trap check (spec Part III).

Stage B top 30-50 aday → final 10-15 kaliteli aday.

3 kontrol:
  1. Beneish M-Score:  M > -1.49 ise elenir (manipülasyon sinyali).
  2. Red flag cluster: count >= 3 ise elenir (spec Layer 2c clustering).
  3. Management quick: 4-item deterministic quality score, >= %60 geçer.

Mgmt quick composite (her check 0/1, N/A skipped):
  - CFO/NI 3y ratio >= 0.85
  - Gross margin stability CV < 0.15
  - Share discipline: annualized dilution <= %3
  - Incremental ROIC > 0 (veya N/A ise skip)

Pass threshold: geçerli check sayısının >= %60'ı.

Bu skor Stage C quick değerlendirme; agent Layer 2c'de detaylı
ManagementAssessment ile full 5+8 boyutlu analizi yapar.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from vi.api import get_metric_series
from vi.config.thresholds import DEFAULT_STAGE_C
from vi.management import (
    count_red_flags, get_cfo_ni_ratio_3y, get_incremental_roic,
)
from vi.moat import get_gross_margin_stability, get_share_count_change


# Tüm sabitler `vi.config.thresholds.DEFAULT_STAGE_C`'den re-export (backward-compat).
BENEISH_PASS_THRESHOLD: float = DEFAULT_STAGE_C.beneish_pass
RED_FLAG_MAX_ALLOWED: int = DEFAULT_STAGE_C.red_flag_max_allowed
MGMT_QUICK_PASS_RATIO: float = DEFAULT_STAGE_C.mgmt_quick_pass_ratio
CFO_NI_MIN: float = DEFAULT_STAGE_C.cfo_ni_min
MARGIN_CV_MAX: float = DEFAULT_STAGE_C.margin_cv_max
ANNUALIZED_DILUTION_MAX: float = DEFAULT_STAGE_C.annualized_dilution_max


@dataclass
class StageCResult:
    ticker: str
    evaluation_date: str
    passed: bool
    status: str = "fail"                     # 'pass' | 'fail' | 'awaiting_data'
    reasons_failed: list[str] = field(default_factory=list)
    # Individual check outcomes
    beneish_m_score: Optional[float] = None
    beneish_passed: Optional[bool] = None
    red_flag_count: Optional[int] = None
    red_flag_severity: Optional[str] = None
    red_flag_passed: Optional[bool] = None
    mgmt_quick_score: Optional[float] = None   # 0-1
    mgmt_passed: Optional[bool] = None


def _check_beneish(conn: sqlite3.Connection, ticker: str) -> tuple[Optional[float], Optional[bool]]:
    """Latest Beneish M-Score. > -1.49 → fail."""
    series = get_metric_series(conn, ticker, "beneish_m_score")
    if not series:
        return None, None
    latest = series[max(series.keys())]
    return latest, latest <= BENEISH_PASS_THRESHOLD


def _check_red_flags(
    conn: sqlite3.Connection, ticker: str, *, now: Optional[datetime] = None,
) -> tuple[int, str, bool]:
    r = count_red_flags(conn, ticker, now=now)
    return r["count"], r["severity"], r["count"] <= RED_FLAG_MAX_ALLOWED


def _mgmt_quick_score(
    conn: sqlite3.Connection, ticker: str,
) -> tuple[Optional[float], Optional[bool]]:
    """4-item deterministic mgmt quick score. N/A skipped; >= %60 pass."""
    checks: list[bool] = []

    # 1. CFO/NI 3y >= 0.85
    cfo_ni = get_cfo_ni_ratio_3y(conn, ticker)
    ratio = cfo_ni.get("ratio")
    if ratio is not None:
        checks.append(ratio >= CFO_NI_MIN)

    # 2. Gross margin CV < 0.15
    margin = get_gross_margin_stability(conn, ticker)
    cv = margin.get("cv")
    if cv is not None:
        checks.append(cv < MARGIN_CV_MAX)

    # 3. Share discipline: annualized dilution <= %3
    share = get_share_count_change(conn, ticker)
    ann = share.get("annualized_pct")
    if ann is not None:
        checks.append(ann <= ANNUALIZED_DILUTION_MAX)

    # 4. Incremental ROIC > 0 (yoksa skip)
    iroic = get_incremental_roic(conn, ticker)
    ir = iroic.get("incremental_roic")
    if ir is not None:
        checks.append(ir > 0)

    if not checks:
        return None, None

    score = sum(1 for c in checks if c) / len(checks)
    return score, score >= MGMT_QUICK_PASS_RATIO


def evaluate_stage_c(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    now: Optional[datetime] = None,
) -> StageCResult:
    ticker = ticker.upper()
    today = (now or datetime.now(timezone.utc)).date().isoformat()
    result = StageCResult(ticker=ticker, evaluation_date=today, passed=False)

    data_missing: list[str] = []
    filter_failures: list[str] = []

    # 1. Beneish
    m_score, b_pass = _check_beneish(conn, ticker)
    result.beneish_m_score = m_score
    result.beneish_passed = b_pass
    if b_pass is None:
        data_missing.append("beneish_missing")
    elif not b_pass:
        filter_failures.append(f"beneish_m_flagged:{m_score:.2f}")

    # 2. Red flags
    rf_count, rf_sev, rf_pass = _check_red_flags(conn, ticker, now=now)
    result.red_flag_count = rf_count
    result.red_flag_severity = rf_sev
    result.red_flag_passed = rf_pass
    if not rf_pass:
        filter_failures.append(f"red_flag_cluster:{rf_count}({rf_sev})")

    # 3. Mgmt quick
    mq_score, mq_pass = _mgmt_quick_score(conn, ticker)
    result.mgmt_quick_score = mq_score
    result.mgmt_passed = mq_pass
    if mq_pass is None:
        data_missing.append("mgmt_quick_unevaluable")
    elif not mq_pass:
        filter_failures.append(
            f"mgmt_quick_below:{mq_score:.2f}<{MGMT_QUICK_PASS_RATIO}"
        )

    # Status kararı: data eksikse awaiting_data (architectural prensip:
    # eksik datayla eksik işlem yapmıyoruz). Filter failure varsa fail.
    if data_missing and not filter_failures:
        result.status = "awaiting_data"
        result.reasons_failed = ["awaiting_data", *data_missing]
        result.passed = False
    else:
        result.reasons_failed = [*data_missing, *filter_failures]
        result.passed = len(result.reasons_failed) == 0
        result.status = "pass" if result.passed else "fail"
    return result


def _upsert_result(conn: sqlite3.Connection, r: StageCResult) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO stage_c_results
            (ticker, evaluation_date, passed, status, reasons_failed,
             beneish_m_score, beneish_passed,
             red_flag_count, red_flag_severity, red_flag_passed,
             mgmt_quick_score, mgmt_passed)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            r.ticker, r.evaluation_date,
            1 if r.passed else 0,
            r.status,
            json.dumps(r.reasons_failed),
            r.beneish_m_score,
            None if r.beneish_passed is None else (1 if r.beneish_passed else 0),
            r.red_flag_count, r.red_flag_severity,
            None if r.red_flag_passed is None else (1 if r.red_flag_passed else 0),
            r.mgmt_quick_score,
            None if r.mgmt_passed is None else (1 if r.mgmt_passed else 0),
        ),
    )


def run_stage_c(
    conn: sqlite3.Connection,
    tickers: list[str],
    *,
    persist: bool = True,
    now: Optional[datetime] = None,
) -> list[StageCResult]:
    """Verilen ticker listesi için Stage C. persist=True → stage_c_results tablosu."""
    results = [evaluate_stage_c(conn, t, now=now) for t in tickers]
    if persist:
        for r in results:
            _upsert_result(conn, r)
        conn.commit()
    return results
