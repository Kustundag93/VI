"""DQI audit — 503 ticker için completeness + gap özeti.

Ders 7 Aşama 6: `scripts/data_audit.py` CLI tarafı; bu modül programatik
API (weekly scheduler, e-mail report, dashboard entegrasyonu için).

Amacı: her ticker için
  - Fundamentals coverage
  - Real-gap vs expected-gap sınıflandırma
  - Derived metrics (Piotroski/Beneish/ROIC/beta/signal/auto_moat)
  - Stage A/B pipeline status
  - 0-1 DQI skoru

Tek fonksiyon: `run_audit(conn) -> AuditReport`
"""
from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

from .sector_expectations import classify_gap, get_expected_concepts


CORE_CONCEPTS: tuple[str, ...] = (
    "revenue", "net_income", "cfo", "capex",
    "total_assets", "total_equity", "diluted_shares",
    "long_term_debt", "short_term_debt", "cash_and_equivalents",
    "cogs", "ebit", "tax_expense", "pretax_income",
    "current_assets", "current_liabilities",
    "goodwill", "intangibles_ex_goodwill",
    "accounts_receivable", "ppe_net", "long_term_securities",
    "depreciation_amortization", "sga", "income_from_continuing_operations",
    "inventory", "retained_earnings", "interest_expense",
)

DERIVED_METRICS: tuple[str, ...] = (
    "piotroski_fscore", "beneish_m_score", "roc_greenblatt",
    "roic_classical", "beta_5y", "auto_moat_tier_score",
    "incremental_roic_signal",
)


@dataclass
class TickerAudit:
    ticker: str
    sector: Optional[str]
    fundamentals_present: set[str]
    fundamentals_missing: set[str]
    real_gaps: set[str]
    expected_gaps: set[str]
    derived_present: set[str]
    derived_missing: set[str]
    stage_a_evaluated: bool
    stage_b_scored: bool
    beta_available: bool

    @property
    def dqi(self) -> float:
        """Completeness DQI — 0-1. Expected gap düşürmez, real gap + stage eksikliği düşürür."""
        score = 1.0
        expected = get_expected_concepts(self.sector)
        if expected:
            score -= len(self.real_gaps) / len(expected) * 0.50
        score -= len(self.derived_missing) / len(DERIVED_METRICS) * 0.30
        if not self.stage_a_evaluated:
            score -= 0.10
        return max(0.0, min(1.0, score))


@dataclass
class AuditReport:
    """Tek kayıt — tüm ticker audit toplamı + agregatlar."""
    total_tickers: int
    audits: list[TickerAudit]

    # DQI bucket dağılımı
    dqi_ge_95: int = 0
    dqi_80_95: int = 0
    dqi_50_80: int = 0
    dqi_lt_50: int = 0

    # Real gap leaderboard (concept → sayı)
    real_gap_counts: Counter = field(default_factory=Counter)
    expected_gap_counts: Counter = field(default_factory=Counter)

    # Stage coverage
    stage_a_count: int = 0
    stage_b_count: int = 0

    # Derived metric coverage (metric_name → ticker sayısı)
    derived_coverage: dict[str, int] = field(default_factory=dict)

    @property
    def dqi_ge_95_pct(self) -> float:
        return self.dqi_ge_95 / self.total_tickers * 100 if self.total_tickers else 0.0


def _audit_single(conn: sqlite3.Connection, ticker: str) -> TickerAudit:
    row = conn.execute(
        "SELECT gics_sector FROM companies WHERE ticker=?", (ticker,),
    ).fetchone()
    sector = row[0] if row and row[0] else None

    rows = conn.execute(
        """SELECT DISTINCT concept FROM fundamentals
           WHERE ticker=? AND fiscal_period='FY'""",
        (ticker,),
    ).fetchall()
    present_concepts = {r[0] for r in rows}
    missing_concepts = set(CORE_CONCEPTS) - present_concepts

    real_gaps: set[str] = set()
    expected_gaps: set[str] = set()
    for c in missing_concepts:
        if classify_gap(c, sector) == "real_gap":
            real_gaps.add(c)
        else:
            expected_gaps.add(c)

    rows = conn.execute(
        """SELECT DISTINCT metric_name FROM company_metrics WHERE ticker=?""",
        (ticker,),
    ).fetchall()
    derived_all = {r[0] for r in rows}
    derived_present = derived_all & set(DERIVED_METRICS)
    derived_missing = set(DERIVED_METRICS) - derived_present

    stage_a = conn.execute(
        "SELECT COUNT(*) FROM stage_a_results WHERE ticker=?", (ticker,),
    ).fetchone()[0] > 0
    stage_b = conn.execute(
        "SELECT COUNT(*) FROM stage_b_results WHERE ticker=?", (ticker,),
    ).fetchone()[0] > 0
    beta = "beta_5y" in derived_present

    return TickerAudit(
        ticker=ticker,
        sector=sector,
        fundamentals_present=present_concepts,
        fundamentals_missing=missing_concepts,
        real_gaps=real_gaps,
        expected_gaps=expected_gaps,
        derived_present=derived_present,
        derived_missing=derived_missing,
        stage_a_evaluated=stage_a,
        stage_b_scored=stage_b,
        beta_available=beta,
    )


def run_audit(conn: sqlite3.Connection) -> AuditReport:
    """Tüm aktif ticker'lar için audit raporu üretir."""
    tickers = [r[0] for r in conn.execute(
        "SELECT ticker FROM companies WHERE status='active' ORDER BY ticker"
    ).fetchall()]
    audits = [_audit_single(conn, t) for t in tickers]
    report = AuditReport(total_tickers=len(audits), audits=audits)

    # DQI bucket'lar
    for a in audits:
        d = a.dqi
        if d >= 0.95: report.dqi_ge_95 += 1
        elif d >= 0.80: report.dqi_80_95 += 1
        elif d >= 0.50: report.dqi_50_80 += 1
        else: report.dqi_lt_50 += 1
        if a.stage_a_evaluated: report.stage_a_count += 1
        if a.stage_b_scored: report.stage_b_count += 1
        report.real_gap_counts.update(a.real_gaps)
        report.expected_gap_counts.update(a.expected_gaps)

    for m in DERIVED_METRICS:
        report.derived_coverage[m] = sum(1 for a in audits if m in a.derived_present)

    return report


def format_summary(report: AuditReport) -> str:
    """Weekly log için kısa özet string."""
    total = report.total_tickers
    lines = [
        f"DQI ≥0.95: {report.dqi_ge_95}/{total} ({report.dqi_ge_95_pct:.1f}%) production-ready",
        f"DQI 0.80-0.95: {report.dqi_80_95}",
        f"DQI 0.50-0.80: {report.dqi_50_80}",
        f"DQI <0.50: {report.dqi_lt_50}",
        f"Stage A evaluated: {report.stage_a_count}/{total}",
        f"Stage B scored: {report.stage_b_count}/{total}",
    ]
    # Top real gaps
    top_gaps = report.real_gap_counts.most_common(3)
    if top_gaps:
        gap_str = ", ".join(f"{c}({n})" for c, n in top_gaps)
        lines.append(f"Top real gaps: {gap_str}")
    return " | ".join(lines)
