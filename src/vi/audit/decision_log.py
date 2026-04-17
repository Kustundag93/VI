"""Decision log — spec Part VI.

Her önemli karar (pozisyon açma, pas, reject, erteleme) DB'ye kayıt düşer:
  - ticker, karar tarihi, hangi Layer'a kadar gidildi, rationale
  - Opsiyonel: thesis_id + JSON summary (blocks, warnings, skor özeti)

Agent ve review ritüelleri için history tarayıcı: `get_decision_logs()`.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional


DECISIONS: tuple[str, ...] = (
    "opened",        # Pozisyon açıldı
    "passed",        # Bilinçli olarak pas (şartlar gelince tekrar)
    "rejected",      # Thesis/filter hatayla çıktı — bu ticker düşürüldü
    "deferred",      # Agent input bekliyor, henüz karar verilmedi
    "closed",        # Pozisyon kapatıldı
    "trimmed",       # Partial exit
    "added",         # Average-up veya rebalance add
)

LAYERS: tuple[str, ...] = (
    "stage_a", "stage_b", "layer2", "layer3", "checklist", "monitoring",
)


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
    summary_json = json.dumps(summary or {})

    cur = conn.execute(
        """INSERT INTO decision_logs
            (log_date, ticker, thesis_id, decision, layer_reached,
             summary, rationale, logged_by)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            effective_date, ticker.upper(), thesis_id, decision,
            layer_reached, summary_json, rationale, logged_by,
        ),
    )
    if commit:
        conn.commit()
    return cur.lastrowid   # type: ignore[return-value]


def _row_to_log(row) -> DecisionLog:
    return DecisionLog(
        log_id=row["log_id"],
        log_date=row["log_date"],
        ticker=row["ticker"],
        decision=row["decision"],
        layer_reached=row["layer_reached"],
        thesis_id=row["thesis_id"],
        summary=json.loads(row["summary"] or "{}"),
        rationale=row["rationale"] or "",
        logged_by=row["logged_by"] or "",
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
