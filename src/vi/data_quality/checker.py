"""Completeness check engine — scope bazlı hazırlık sorgulayan/yazan tek yer.

`compute_completeness` her Requirement'ı çalıştırır, sonucu `data_completeness`
tablosuna upsert eder. `is_ready` cached fast-path sağlar.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from .requirements import CheckResult, SCOPE_REQUIREMENTS

log = logging.getLogger(__name__)


@dataclass
class Completeness:
    ticker: str
    scope: str
    status: str                           # 'ready' | 'incomplete'
    checked_at: str
    required_count: int = 0
    present_count: int = 0
    missing_fields: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    details: dict = field(default_factory=dict)


def _format_missing(name: str, details: Optional[dict]) -> str:
    if not details:
        return name
    return f"{name}:{json.dumps(details, default=str, separators=(',', ':'))}"


def compute_completeness(
    conn: sqlite3.Connection,
    ticker: str,
    scope: str,
    *,
    persist: bool = True,
    now: Optional[datetime] = None,
) -> Completeness:
    """Tek ticker × scope için completeness hesabı. persist=True → tablo upsert."""
    ticker = ticker.upper()
    reqs = SCOPE_REQUIREMENTS.get(scope)
    if reqs is None:
        raise ValueError(f"Unknown scope: {scope!r}. Known: {list(SCOPE_REQUIREMENTS)}")

    ts = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    result = Completeness(
        ticker=ticker, scope=scope, status="incomplete",
        checked_at=ts, required_count=len(reqs),
    )

    hard_missing = 0
    for req in reqs:
        try:
            r = req.check(conn, ticker)
        except Exception as exc:
            log.exception("Completeness check '%s' crashed for %s", req.name, ticker)
            r = CheckResult(False, {"exception": str(exc)})

        if r.present:
            result.present_count += 1
            if r.details:
                result.details[req.name] = r.details
        else:
            label = _format_missing(req.name, r.details)
            if req.hard:
                result.missing_fields.append(label)
                hard_missing += 1
            else:
                result.warnings.append(label)

    result.status = "ready" if hard_missing == 0 else "incomplete"

    if persist:
        _upsert(conn, result)

    return result


def _upsert(conn: sqlite3.Connection, r: Completeness) -> None:
    details_blob = json.dumps(
        {"warnings": r.warnings, "details": r.details},
        default=str, separators=(",", ":"),
    )
    conn.execute(
        """INSERT OR REPLACE INTO data_completeness
            (ticker, scope, checked_at, status, missing_fields,
             required_count, present_count, details)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            r.ticker, r.scope, r.checked_at, r.status,
            json.dumps(r.missing_fields, separators=(",", ":")),
            r.required_count, r.present_count, details_blob,
        ),
    )
    conn.commit()


def is_ready(conn: sqlite3.Connection, ticker: str, scope: str) -> bool:
    """Cached fast-path: kayıtlı completeness varsa ondan oku, yoksa hesapla."""
    row = conn.execute(
        "SELECT status FROM data_completeness WHERE ticker = ? AND scope = ?",
        (ticker.upper(), scope),
    ).fetchone()
    if row is None:
        return compute_completeness(conn, ticker, scope).status == "ready"
    return row[0] == "ready"


def get_completeness(
    conn: sqlite3.Connection, ticker: str, scope: str,
) -> Optional[Completeness]:
    """Kayıtlı completeness'i dataclass olarak döner (yoksa None)."""
    row = conn.execute(
        """SELECT ticker, scope, checked_at, status, missing_fields,
                  required_count, present_count, details
           FROM data_completeness WHERE ticker = ? AND scope = ?""",
        (ticker.upper(), scope),
    ).fetchone()
    if row is None:
        return None
    details_blob = json.loads(row[7]) if row[7] else {}
    return Completeness(
        ticker=row[0], scope=row[1], checked_at=row[2], status=row[3],
        missing_fields=json.loads(row[4]) if row[4] else [],
        required_count=row[5] or 0, present_count=row[6] or 0,
        warnings=details_blob.get("warnings", []),
        details=details_blob.get("details", {}),
    )


def compute_for_universe(
    conn: sqlite3.Connection,
    tickers: list[str],
    scope: str,
    *,
    persist: bool = True,
) -> list[Completeness]:
    """Toplu hesapla. Log'da progress yok — çağıran raporlar."""
    return [compute_completeness(conn, t, scope, persist=persist) for t in tickers]
