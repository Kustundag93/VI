"""get_data_freshness: Claude Code refresh_log üzerinden veri tazeliğini sorgular.

Spec Bölüm 11.4: 10+ gün eski veri varsa "bayat veri uyarısı" ile karar alır.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional


@dataclass(frozen=True)
class DatasetFreshness:
    dataset: str
    last_success_at: Optional[str]      # ISO veya None (hiç success yoksa)
    last_status: Optional[str]          # 'success' | 'failed' | 'partial' | 'running' | None
    age_hours: Optional[float]          # last_success'ten kaç saat geçti
    age_days: Optional[float]           # age_hours / 24
    is_stale: bool                      # age_days > stale_threshold_days


def _parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    # refresh_log ISO-8601 "2026-04-17T06:00:00+00:00" veya "..." formatı yazar
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def get_data_freshness(
    conn: sqlite3.Connection,
    *,
    dataset: Optional[str] = None,
    stale_threshold_days: float = 10.0,
    now: Optional[datetime] = None,
) -> dict[str, DatasetFreshness]:
    """refresh_log'dan her dataset için son success + son status döner.

    dataset None ise tüm dataset'ler için. Belirtilirse yalnızca o dataset.
    """
    now_dt = now or datetime.now(timezone.utc)

    params: tuple = ()
    where = ""
    if dataset is not None:
        where = "WHERE dataset = ?"
        params = (dataset,)

    # Her dataset için (a) son başarı zamanı (b) son kayıt status'ü
    rows = conn.execute(
        f"""
        WITH latest AS (
            SELECT dataset, status, finished_at,
                   ROW_NUMBER() OVER (PARTITION BY dataset ORDER BY refresh_id DESC) AS rn
            FROM refresh_log
            {where}
        ),
        successes AS (
            SELECT dataset, MAX(finished_at) AS last_success
            FROM refresh_log
            {'WHERE dataset = ? AND' if dataset is not None else 'WHERE'}
            status = 'success'
            GROUP BY dataset
        )
        SELECT l.dataset,
               l.status AS last_status,
               s.last_success AS last_success_at
        FROM latest l
        LEFT JOIN successes s USING(dataset)
        WHERE l.rn = 1
        """,
        params + params if dataset is not None else params,
    ).fetchall()

    out: dict[str, DatasetFreshness] = {}
    for r in rows:
        last_success = r["last_success_at"]
        age_hours: Optional[float] = None
        age_days: Optional[float] = None
        is_stale = True
        parsed = _parse_iso(last_success)
        if parsed is not None:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            delta = now_dt - parsed
            age_hours = delta.total_seconds() / 3600.0
            age_days = age_hours / 24.0
            is_stale = age_days > stale_threshold_days
        out[r["dataset"]] = DatasetFreshness(
            dataset=r["dataset"],
            last_success_at=last_success,
            last_status=r["last_status"],
            age_hours=age_hours,
            age_days=age_days,
            is_stale=is_stale,
        )
    return out
