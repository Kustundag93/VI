"""Audit — decision logs + monitoring event persistence (spec Part VI).

Her karar ve monitoring event DB'ye yazılır.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional


DECISIONS: tuple[str, ...] = (
    "opened", "passed", "rejected", "deferred",
    "closed", "trimmed", "added",
)

LAYERS: tuple[str, ...] = (
    "stage_a", "stage_b", "layer2", "layer3", "checklist", "monitoring",
)


# ─────────────────────────── decision logs ────────────────────────────

@dataclass(frozen=True)
class DecisionLog:
    log_id: Optional[int]
    log_date: str
    ticker: str
    decision: str
    layer_reached: Optional[str]
    thesis_id: Optional[int]
    summary: dict
    rationale: str
    logged_by: str


def log_decision(
    conn: sqlite3.Connection,
    *,
    ticker: str,
    decision: str,
    layer_reached: Optional[str] = None,
    thesis_id: Optional[int] = None,
    summary: Optional[dict] = None,
    rationale: str = "",
    logged_by: str = "claude_code",
    log_date: Optional[str] = None,
    commit: bool = True,
) -> int:
    """Tek bir karar kaydeder. log_id döner."""
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {DECISIONS}, got {decision!r}")
    if layer_reached is not None and layer_reached not in LAYERS:
        raise ValueError(f"layer_reached must be one of {LAYERS}, got {layer_reached!r}")
    if not ticker:
        raise ValueError("ticker zorunlu")

    effective_date = log_date or datetime.now(timezone.utc).date().isoformat()
    cur = conn.execute(
        """INSERT INTO decision_logs
            (log_date, ticker, thesis_id, decision, layer_reached,
             summary, rationale, logged_by)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            effective_date, ticker.upper(), thesis_id, decision, layer_reached,
            json.dumps(summary or {}), rationale, logged_by,
        ),
    )
    if commit:
        conn.commit()
    return cur.lastrowid  # type: ignore[return-value]


def _row_to_log(row) -> DecisionLog:
    return DecisionLog(
        log_id=row["log_id"], log_date=row["log_date"],
        ticker=row["ticker"], decision=row["decision"],
        layer_reached=row["layer_reached"], thesis_id=row["thesis_id"],
        summary=json.loads(row["summary"] or "{}"),
        rationale=row["rationale"] or "", logged_by=row["logged_by"] or "",
    )


def get_decision_logs(
    conn: sqlite3.Connection,
    *,
    ticker: Optional[str] = None,
    decision: Optional[str] = None,
    since_date: Optional[str] = None,
    limit: Optional[int] = None,
) -> list[DecisionLog]:
    """Karar log'larını filtrele. ORDER BY log_date DESC."""
    sql = "SELECT * FROM decision_logs WHERE 1=1"
    params: list = []
    if ticker is not None:
        sql += " AND ticker = ?"
        params.append(ticker.upper())
    if decision is not None:
        if decision not in DECISIONS:
            raise ValueError(f"decision must be one of {DECISIONS}")
        sql += " AND decision = ?"
        params.append(decision)
    if since_date is not None:
        sql += " AND log_date >= ?"
        params.append(since_date)
    sql += " ORDER BY log_date DESC, log_id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    return [_row_to_log(r) for r in conn.execute(sql, params).fetchall()]


# ─────────────────────────── monitoring events ────────────────────────────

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


def _insert_event(
    conn: sqlite3.Connection, *,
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
            position_id, event_category, event_code, severity,
            json.dumps(details or {}),
        ),
    )
    return cur.lastrowid  # type: ignore[return-value]


def persist_weekly_report(
    conn: sqlite3.Connection, report, *, commit: bool = True,
) -> int:
    """Weekly MonitoringReport → monitoring_events."""
    count = 0
    for f in report.flags:
        _insert_event(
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
        _insert_event(
            conn,
            event_date=report.as_of_date, run_type="monthly",
            ticker=a.ticker, position_id=a.position_id,
            event_category="action", event_code=a.action,
            severity=a.severity,
            details={
                "current_pct": a.current_pct, "ideal_pct": a.ideal_pct,
                "drift_pct": a.drift_pct, "delta_dollars": a.delta_dollars,
                "rationale": a.rationale,
            },
        )
        count += 1
    for s in report.skipped:
        _insert_event(
            conn,
            event_date=report.as_of_date, run_type="monthly",
            ticker=s.get("ticker"), position_id=s.get("position_id"),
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
        _insert_event(
            conn,
            event_date=report.as_of_date, run_type="annual",
            ticker=item.ticker, position_id=item.position_id,
            event_category="review_item", event_code="annual_review",
            severity="info",
            details={
                "thesis_age_days": item.thesis_age_days,
                "is_stale": item.is_stale, "spot": item.spot,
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
        event_id=row["event_id"], event_date=row["event_date"],
        run_type=row["run_type"], ticker=row["ticker"],
        position_id=row["position_id"],
        event_category=row["event_category"], event_code=row["event_code"],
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
