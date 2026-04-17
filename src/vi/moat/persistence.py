"""Moat assessment persistence (moat_assessments tablosu)."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Optional

from vi.moat.schema import (
    HelmerAssessment, MoatAssessment, PorterAssessment,
)


def save_moat_assessment(
    conn: sqlite3.Connection,
    assessment: MoatAssessment,
    *,
    commit: bool = True,
) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO moat_assessments
            (ticker, assessment_date,
             porter_scores, porter_total, porter_difficulty,
             helmer_scores, strong_powers_count, moderate_powers_count,
             moat_tier, cap_years, evidence, assessed_by, confidence)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            assessment.ticker.upper(),
            assessment.assessment_date,
            json.dumps(assessment.porter.to_dict()),
            assessment.porter.total,
            assessment.porter.industry_difficulty,
            json.dumps(assessment.helmer.to_dict()),
            len(assessment.helmer.strong_powers()),
            len(assessment.helmer.moderate_powers()),
            assessment.tier,
            assessment.cap_years,
            assessment.evidence,
            assessment.assessed_by,
            assessment.confidence,
        ),
    )
    if commit:
        conn.commit()


def _row_to_assessment(row) -> MoatAssessment:
    return MoatAssessment(
        ticker=row["ticker"],
        assessment_date=row["assessment_date"],
        porter=PorterAssessment.from_dict(json.loads(row["porter_scores"])),
        helmer=HelmerAssessment.from_dict(json.loads(row["helmer_scores"])),
        tier=row["moat_tier"],
        cap_years=int(row["cap_years"]),
        evidence=row["evidence"] or "",
        assessed_by=row["assessed_by"] or "",
        confidence=float(row["confidence"]) if row["confidence"] is not None else 0.0,
    )


def get_moat_assessment(
    conn: sqlite3.Connection,
    ticker: str,
    assessment_date: str,
) -> Optional[MoatAssessment]:
    row = conn.execute(
        """SELECT * FROM moat_assessments
           WHERE ticker = ? AND assessment_date = ?""",
        (ticker.upper(), assessment_date),
    ).fetchone()
    return _row_to_assessment(row) if row else None


def get_latest_moat_assessment(
    conn: sqlite3.Connection,
    ticker: str,
) -> Optional[MoatAssessment]:
    row = conn.execute(
        """SELECT * FROM moat_assessments
           WHERE ticker = ?
           ORDER BY assessment_date DESC LIMIT 1""",
        (ticker.upper(),),
    ).fetchone()
    return _row_to_assessment(row) if row else None
