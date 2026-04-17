"""Thesis persistence (theses tablosu)."""
from __future__ import annotations

import json
import sqlite3
from typing import Optional

from vi.thesis.schema import STATUSES, PremortemScenario, Thesis


def save_thesis(
    conn: sqlite3.Connection,
    t: Thesis,
    *,
    commit: bool = True,
) -> int:
    """Yeni thesis kaydeder veya thesis_id varsa günceller. thesis_id döner."""
    premortem_json = json.dumps([s.to_dict() for s in t.premortem_scenarios])
    invalidation_json = json.dumps(t.invalidation_criteria)
    catalyst_ids_json = json.dumps(t.catalyst_ids)

    if t.thesis_id is None:
        cur = conn.execute(
            """INSERT INTO theses
                (ticker, created_date,
                 market_view, own_view, divergence_reason,
                 premortem_scenarios, invalidation_criteria,
                 conviction_score, risk_score,
                 moat_tier, management_tier,
                 dcf_per_share, relative_per_share, pessimistic_floor,
                 spot_at_creation, catalyst_ids,
                 status, assessed_by, notes,
                 closed_date, closed_reason)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                t.ticker, t.created_date,
                t.market_view, t.own_view, t.divergence_reason,
                premortem_json, invalidation_json,
                t.conviction_score, t.risk_score,
                t.moat_tier, t.management_tier,
                t.dcf_per_share, t.relative_per_share, t.pessimistic_floor,
                t.spot_at_creation, catalyst_ids_json,
                t.status, t.assessed_by, t.notes,
                t.closed_date, t.closed_reason,
            ),
        )
        t.thesis_id = cur.lastrowid
    else:
        conn.execute(
            """UPDATE theses SET
                ticker=?, created_date=?,
                market_view=?, own_view=?, divergence_reason=?,
                premortem_scenarios=?, invalidation_criteria=?,
                conviction_score=?, risk_score=?,
                moat_tier=?, management_tier=?,
                dcf_per_share=?, relative_per_share=?, pessimistic_floor=?,
                spot_at_creation=?, catalyst_ids=?,
                status=?, assessed_by=?, notes=?,
                closed_date=?, closed_reason=?
               WHERE thesis_id=?""",
            (
                t.ticker, t.created_date,
                t.market_view, t.own_view, t.divergence_reason,
                premortem_json, invalidation_json,
                t.conviction_score, t.risk_score,
                t.moat_tier, t.management_tier,
                t.dcf_per_share, t.relative_per_share, t.pessimistic_floor,
                t.spot_at_creation, catalyst_ids_json,
                t.status, t.assessed_by, t.notes,
                t.closed_date, t.closed_reason,
                t.thesis_id,
            ),
        )
    if commit:
        conn.commit()
    return t.thesis_id   # type: ignore[return-value]


def _row_to_thesis(row) -> Thesis:
    premortem = [
        PremortemScenario.from_dict(d) for d in json.loads(row["premortem_scenarios"] or "[]")
    ]
    invalidation = json.loads(row["invalidation_criteria"] or "[]")
    catalyst_ids = json.loads(row["catalyst_ids"] or "[]")

    return Thesis(
        thesis_id=row["thesis_id"],
        ticker=row["ticker"],
        created_date=row["created_date"],
        market_view=row["market_view"] or "",
        own_view=row["own_view"] or "",
        divergence_reason=row["divergence_reason"] or "",
        invalidation_criteria=invalidation,
        conviction_score=int(row["conviction_score"]),
        risk_score=int(row["risk_score"]),
        premortem_scenarios=premortem,
        catalyst_ids=catalyst_ids,
        moat_tier=row["moat_tier"],
        management_tier=row["management_tier"],
        dcf_per_share=row["dcf_per_share"],
        relative_per_share=row["relative_per_share"],
        pessimistic_floor=row["pessimistic_floor"],
        spot_at_creation=row["spot_at_creation"],
        status=row["status"] or "draft",
        assessed_by=row["assessed_by"] or "",
        notes=row["notes"] or "",
        closed_date=row["closed_date"],
        closed_reason=row["closed_reason"],
    )


def get_thesis(
    conn: sqlite3.Connection, thesis_id: int,
) -> Optional[Thesis]:
    row = conn.execute(
        "SELECT * FROM theses WHERE thesis_id = ?", (thesis_id,),
    ).fetchone()
    return _row_to_thesis(row) if row else None


def get_theses_for_ticker(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    status: Optional[str] = None,
) -> list[Thesis]:
    sql = "SELECT * FROM theses WHERE ticker = ?"
    params: list = [ticker.upper()]
    if status is not None:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY created_date DESC, thesis_id DESC"
    return [_row_to_thesis(r) for r in conn.execute(sql, params).fetchall()]


def get_active_theses(
    conn: sqlite3.Connection,
    ticker: Optional[str] = None,
) -> list[Thesis]:
    """Pozisyon açılmış (acted_on) veya tamamlanmış-hazır (complete) thesis'ler."""
    sql = "SELECT * FROM theses WHERE status IN ('complete', 'acted_on')"
    params: list = []
    if ticker is not None:
        sql += " AND ticker = ?"
        params.append(ticker.upper())
    sql += " ORDER BY ticker, created_date DESC"
    return [_row_to_thesis(r) for r in conn.execute(sql, params).fetchall()]


def update_thesis_status(
    conn: sqlite3.Connection,
    thesis_id: int,
    new_status: str,
    *,
    closed_date: Optional[str] = None,
    closed_reason: Optional[str] = None,
    commit: bool = True,
) -> None:
    if new_status not in STATUSES:
        raise ValueError(f"new_status must be one of {STATUSES}")
    if new_status == "closed" and not closed_date:
        raise ValueError("status='closed' için closed_date gerekli")

    conn.execute(
        """UPDATE theses
           SET status = ?,
               closed_date = COALESCE(?, closed_date),
               closed_reason = COALESCE(?, closed_reason)
           WHERE thesis_id = ?""",
        (new_status, closed_date, closed_reason, thesis_id),
    )
    if commit:
        conn.commit()
