"""Monitoring event persistence — weekly/monthly/annual reports.

Her run bir veya daha fazla event üretir; her event `monitoring_events`
tablosuna yazılır. Sonra periyodik review'de geçmiş tarama, trend analiz.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional


@dataclass(frozen=True)
class MonitoringEvent:
    event_id: Optional[int]
    event_date: str
    run_type: str                   # 'weekly' | 'monthly' | 'annual'
    ticker: Optional[str]
    position_id: Optional[int]
    event_category: str             # 'flag' | 'action' | 'review_item'
    event_code: str
    severity: Optional[str]
    details: dict


def _insert(
    conn: sqlite3.Connection,
    *,
    event_date: str, run_type: str, ticker: Optional[str],
    position_id: Optional[int], event_category: str, event_code: str,
    severity: Optional[str], details: Optional[dict],
) -> int:
    cur = conn.execute(
        """INSERT INTO monitoring_events
            (event_date, run_type, ticker, position_id,
             event_category, event_code, severity, details)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            event_date, run_type,
            ticker.upper() if ticker else None,
            position_id,
            event_category, event_code, severity,
            json.dumps(details or {}),
        ),
    )
    return cur.lastrowid   # type: ignore[return-value]


def persist_weekly_report(
    conn: sqlite3.Connection, report, *, commit: bool = True,
) -> int:
    """Weekly MonitoringReport → monitoring_events. Yazılan event sayısı döner."""
    count = 0
    for f in report.flags:
        _insert(
            conn,
            event_date=report.as_of_date, run_type="weekly",
            ticker=f.ticker, position_id=f.position_id,
            event_category="flag", event_code=f.flag_type,
            severity=f.severity, details=f.details,
        )
        count += 1
    if commit:
        conn.commit()
    return count


def persist_monthly_report(
    conn: sqlite3.Connection, report, *, commit: bool = True,
) -> int:
    """Monthly RebalanceReport → monitoring_events."""
    count = 0
    for a in report.actions:
        _insert(
            conn,
            event_date=report.as_of_date, run_type="monthly",
            ticker=a.ticker, position_id=a.position_id,
            event_category="action", event_code=a.action,
            severity=a.severity,
            details={
                "current_pct": a.current_pct,
                "ideal_pct": a.ideal_pct,
                "drift_pct": a.drift_pct,
                "delta_dollars": a.delta_dollars,
                "rationale": a.rationale,
            },
        )
        count += 1
    # Skipped items de review_item olarak kayıt düşsün
    for s in report.skipped:
        _insert(
            conn,
            event_date=report.as_of_date, run_type="monthly",
            ticker=s.get("ticker"),
            position_id=s.get("position_id"),
            event_category="review_item", event_code="skipped",
            severity="info", details=s,
        )
        count += 1
    if commit:
        conn.commit()
    return count


def persist_annual_report(
    conn: sqlite3.Connection, report, *, commit: bool = True,
) -> int:
    """Annual ReviewReport → monitoring_events."""
    count = 0
    for item in report.items:
        _insert(
            conn,
            event_date=report.as_of_date, run_type="annual",
            ticker=item.ticker, position_id=item.position_id,
            event_category="review_item",
            event_code="annual_review",
            severity="info",
            details={
                "thesis_age_days": item.thesis_age_days,
                "is_stale": item.is_stale,
                "spot": item.spot,
                "spot_vs_dcf_ratio": item.spot_vs_dcf_ratio,
                "conviction_score": item.conviction_score,
                "flag_summary": item.monitoring_flag_summary,
                "prompts": item.agent_prompts,
            },
        )
        count += 1
    if commit:
        conn.commit()
    return count


def _row_to_event(row) -> MonitoringEvent:
    return MonitoringEvent(
        event_id=row["event_id"],
        event_date=row["event_date"],
        run_type=row["run_type"],
        ticker=row["ticker"],
        position_id=row["position_id"],
        event_category=row["event_category"],
        event_code=row["event_code"],
        severity=row["severity"],
        details=json.loads(row["details"] or "{}"),
    )


def get_monitoring_events(
    conn: sqlite3.Connection,
    *,
    run_type: Optional[str] = None,
    ticker: Optional[str] = None,
    event_code: Optional[str] = None,
    since_date: Optional[str] = None,
    limit: Optional[int] = None,
) -> list[MonitoringEvent]:
    sql = "SELECT * FROM monitoring_events WHERE 1=1"
    params: list = []
    if run_type is not None:
        sql += " AND run_type = ?"
        params.append(run_type)
    if ticker is not None:
        sql += " AND ticker = ?"
        params.append(ticker.upper())
    if event_code is not None:
        sql += " AND event_code = ?"
        params.append(event_code)
    if since_date is not None:
        sql += " AND event_date >= ?"
        params.append(since_date)
    sql += " ORDER BY event_date DESC, event_id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    return [_row_to_event(r) for r in conn.execute(sql, params).fetchall()]
