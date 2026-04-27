"""Scope-based data requirements — her filter katmanı için neyin gerektiği.

Her Requirement bir `check` fonksiyonu sarar: (conn, ticker) → CheckResult.
`hard=True` ise eksiklik scope'u incomplete yapar; `hard=False` (soft) ise
warning olarak eklenir ama scope yine ready sayılabilir.

Felsefe v2 rebuild notu (2026-04-27): Eski Stage A/B/C framework'üne
bağlı requirement check'leri (Piotroski, ROIC, sector WACC) silindi.
v2 hesap katmanı inşası sırasında yeni requirement'lar eklenecek.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass(frozen=True)
class CheckResult:
    present: bool
    details: Optional[dict] = None


@dataclass(frozen=True)
class Requirement:
    name: str
    check: Callable[[sqlite3.Connection, str], CheckResult]
    hard: bool = True
    description: str = ""


# ---------------------------------------------------------------------------
# Generic requirements (felsefeden bağımsız altyapı)
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Scope tanımları — v2 inşası sırasında doldurulacak
# ---------------------------------------------------------------------------

BASIC_REQUIREMENTS: tuple[Requirement, ...] = (
    Requirement(
        name="company_record",
        check=_check_company_record,
        hard=True,
        description="Active S&P 500 record with GICS sector",
    ),
)


SCOPE_REQUIREMENTS: dict[str, tuple[Requirement, ...]] = {
    "basic": BASIC_REQUIREMENTS,
}
