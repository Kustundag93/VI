"""Scope-based data requirements — her filter katmanı için neyin gerektiği.

Her Requirement bir `check` fonksiyonu sarar: (conn, ticker) → CheckResult.
`hard=True` ise eksiklik scope'u incomplete yapar; `hard=False` (soft) ise
warning olarak eklenir ama scope yine ready sayılabilir.

Yeni scope eklemek için:
  1. Yeni `_check_*` fonksiyonu yaz
  2. `SCOPE_REQUIREMENTS` dict'ine liste olarak ekle
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass(frozen=True)
class CheckResult:
    present: bool
    details: Optional[dict] = None  # Serileştirilebilir ek bağlam


@dataclass(frozen=True)
class Requirement:
    name: str
    check: Callable[[sqlite3.Connection, str], CheckResult]
    hard: bool = True
    description: str = ""


# ---------------------------------------------------------------------------
# Stage A requirements — stage_a.evaluate_ticker'ın sorguladığı her şey
# ---------------------------------------------------------------------------

def _pivot_year(conn: sqlite3.Connection, ticker: str) -> Optional[int]:
    """Stage A'nın kullandığı latest fiscal year (piotroski'nin computed olduğu)."""
    row = conn.execute(
        """SELECT MAX(fiscal_year) FROM company_metrics
           WHERE ticker = ? AND metric_name = 'piotroski_fscore'""",
        (ticker,),
    ).fetchone()
    return int(row[0]) if row and row[0] is not None else None


def _check_company_record(conn: sqlite3.Connection, ticker: str) -> CheckResult:
    row = conn.execute(
        "SELECT status, gics_sector FROM companies WHERE ticker = ?",
        (ticker,),
    ).fetchone()
    if row is None:
        return CheckResult(False, {"reason": "company_not_found"})
    status, sector = row[0], row[1]
    if status != "active":
        return CheckResult(False, {"reason": f"status:{status}"})
    if not sector:
        return CheckResult(False, {"reason": "gics_sector_missing"})
    return CheckResult(True, {"sector": sector})


def _check_piotroski_latest(conn: sqlite3.Connection, ticker: str) -> CheckResult:
    y = _pivot_year(conn, ticker)
    if y is None:
        return CheckResult(False, {"reason": "no_piotroski_computed"})
    return CheckResult(True, {"latest_year": y})


def _check_roic_3y(conn: sqlite3.Connection, ticker: str) -> CheckResult:
    y = _pivot_year(conn, ticker)
    if y is None:
        return CheckResult(False, {"reason": "pivot_year_missing"})
    missing: list[int] = []
    for yr in (y, y - 1, y - 2):
        row = conn.execute(
            """SELECT value FROM company_metrics
               WHERE ticker = ? AND metric_name = 'roic_classical' AND fiscal_year = ?""",
            (ticker, yr),
        ).fetchone()
        if row is None or row[0] is None:
            missing.append(yr)
    if missing:
        return CheckResult(False, {"missing_years": missing})
    return CheckResult(True, {"years": [y, y - 1, y - 2]})


def _make_fundamental_3y_check(concept: str) -> Callable[[sqlite3.Connection, str], CheckResult]:
    def _fn(conn: sqlite3.Connection, ticker: str) -> CheckResult:
        y = _pivot_year(conn, ticker)
        if y is None:
            return CheckResult(False, {"reason": "pivot_year_missing"})
        missing: list[int] = []
        for yr in (y, y - 1, y - 2):
            row = conn.execute(
                """SELECT value FROM fundamentals
                   WHERE ticker = ? AND concept = ? AND fiscal_year = ? AND fiscal_period = 'FY'""",
                (ticker, concept, yr),
            ).fetchone()
            if row is None or row[0] is None:
                missing.append(yr)
        if missing:
            return CheckResult(False, {"concept": concept, "missing_years": missing})
        return CheckResult(True, {"concept": concept})
    _fn.__name__ = f"_check_fundamental_3y_{concept}"
    return _fn


def _check_sector_wacc(conn: sqlite3.Connection, ticker: str) -> CheckResult:
    # Lazy import — vi.api.sector damodaran mapping'e bağlı
    from vi.api import get_sector_wacc
    try:
        w = get_sector_wacc(conn, ticker)
    except Exception as exc:
        return CheckResult(False, {"reason": f"exception:{exc}"})
    if w is None:
        return CheckResult(False, {"reason": "damodaran_wacc_missing"})
    return CheckResult(True, {"wacc": w})


STAGE_A_REQUIREMENTS: tuple[Requirement, ...] = (
    Requirement(
        name="company_record",
        check=_check_company_record,
        hard=True,
        description="Active S&P 500 record with GICS sector",
    ),
    Requirement(
        name="piotroski_latest",
        check=_check_piotroski_latest,
        hard=True,
        description="Latest-FY Piotroski F-score computed",
    ),
    Requirement(
        name="roic_3y",
        check=_check_roic_3y,
        hard=True,
        description="ROIC for t, t-1, t-2 present",
    ),
    Requirement(
        name="cfo_3y",
        check=_make_fundamental_3y_check("cfo"),
        hard=True,
        description="CFO fundamental 3 years",
    ),
    Requirement(
        name="net_income_3y",
        check=_make_fundamental_3y_check("net_income"),
        hard=True,
        description="Net income fundamental 3 years",
    ),
    Requirement(
        name="sector_wacc",
        check=_check_sector_wacc,
        hard=False,  # fallback WACC mevcut — eksik = warning
        description="Damodaran sector WACC (soft: fallback available)",
    ),
)


SCOPE_REQUIREMENTS: dict[str, tuple[Requirement, ...]] = {
    "stage_a": STAGE_A_REQUIREMENTS,
}
