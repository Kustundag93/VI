"""Management assessment persistence (management_assessments tablosu)."""
from __future__ import annotations

import json
import sqlite3
from typing import Optional

from vi.management.schema import (
    CapitalAllocationScore, EarningsQualityScore,
    ManagementAssessment, RedFlagCluster,
)


def save_management_assessment(
    conn: sqlite3.Connection,
    a: ManagementAssessment,
    *,
    commit: bool = True,
) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO management_assessments
            (ticker, assessment_date,
             capital_allocation, capital_allocation_total,
             earnings_quality, earnings_quality_total,
             red_flags, red_flag_count, red_flag_severity,
             tier, evidence, assessed_by, confidence)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            a.ticker.upper(),
            a.assessment_date,
            json.dumps(a.capital_allocation.to_dict()),
            a.capital_allocation.total,
            json.dumps(a.earnings_quality.to_dict()),
            a.earnings_quality.total,
            json.dumps(a.red_flags.flags),
            a.red_flags.count,
            a.red_flags.severity,
            a.tier,
            a.evidence,
            a.assessed_by,
            a.confidence,
        ),
    )
    if commit:
        conn.commit()


def _row_to_assessment(row) -> ManagementAssessment:
    return ManagementAssessment(
        ticker=row["ticker"],
        assessment_date=row["assessment_date"],
        capital_allocation=CapitalAllocationScore.from_dict(
            json.loads(row["capital_allocation"])),
        earnings_quality=EarningsQualityScore.from_dict(
            json.loads(row["earnings_quality"])),
        red_flags=RedFlagCluster(flags=json.loads(row["red_flags"])),
        tier=row["tier"],
        evidence=row["evidence"] or "",
        assessed_by=row["assessed_by"] or "",
        confidence=float(row["confidence"]) if row["confidence"] is not None else 0.0,
    )


def get_management_assessment(
    conn: sqlite3.Connection,
    ticker: str,
    assessment_date: str,
) -> Optional[ManagementAssessment]:
    row = conn.execute(
        """SELECT * FROM management_assessments
           WHERE ticker = ? AND assessment_date = ?""",
        (ticker.upper(), assessment_date),
    ).fetchone()
    return _row_to_assessment(row) if row else None


def get_latest_management_assessment(
    conn: sqlite3.Connection,
    ticker: str,
) -> Optional[ManagementAssessment]:
    row = conn.execute(
        """SELECT * FROM management_assessments
           WHERE ticker = ?
           ORDER BY assessment_date DESC LIMIT 1""",
        (ticker.upper(),),
    ).fetchone()
    return _row_to_assessment(row) if row else None
