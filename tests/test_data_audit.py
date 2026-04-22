"""DQI audit (Ders 7 Aşama 6) testleri."""
from __future__ import annotations

from _helpers import make_temp_db as _temp_db

import pytest

from vi.data_quality import AuditReport, format_summary, run_audit
from vi.data_quality.audit import CORE_CONCEPTS, DERIVED_METRICS, _audit_single


def _seed_ticker(conn, ticker: str, sector: str, *,
                  concepts: list[str] | None = None,
                  metrics: list[str] | None = None,
                  stage_a: bool = False, stage_b: bool = False):
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, country, status)
           VALUES (?, ?, NULL, ?, 'US', 'active')""",
        (ticker, f"{ticker} Corp", sector),
    )
    if concepts:
        for c in concepts:
            conn.execute(
                """INSERT INTO fundamentals
                   (ticker, concept, fiscal_year, fiscal_period, period_end_date, value, source_tag)
                   VALUES (?, ?, 2025, 'FY', '2025-12-31', 1000.0, 'test')""",
                (ticker, c),
            )
    if metrics:
        for m in metrics:
            conn.execute(
                """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
                   VALUES (?, 2025, ?, 1.0, '2026-04-17')""",
                (ticker, m),
            )
    if stage_a:
        conn.execute(
            """INSERT INTO stage_a_results (ticker, evaluation_date, evaluation_year, passed,
                status, reasons_failed, warnings, piotroski_fscore,
                roic_t, roic_tm1, roic_tm2, wacc, wacc_source,
                cfo_ni_ratio_3y, has_red_flag_combo)
               VALUES (?, '2026-04-17', 2025, 1, 'pass', '[]', '[]',
                       8, 0.2, 0.2, 0.2, 0.08, 'damodaran', 1.1, 0)""",
            (ticker,),
        )
    if stage_b:
        conn.execute(
            """INSERT INTO stage_b_results (ticker, evaluation_date, rank, composite_score,
                sector, normalization, ucuzluk_score, kalite_score,
                finansal_saglik_score, momentum_score, anti_trap_score)
               VALUES (?, '2026-04-17', 1, 0.8, ?, 'universe',
                       0.8, 0.8, 0.8, 0.8, 0.8)""",
            (ticker, sector),
        )


def test_audit_perfect_ticker_has_dqi_one():
    """Tüm core + derived + stage A/B varsa DQI = 1.0."""
    conn = _temp_db()
    _seed_ticker(conn, "PERFECT", "Industrials",
                 concepts=list(CORE_CONCEPTS),
                 metrics=list(DERIVED_METRICS),
                 stage_a=True, stage_b=True)
    conn.commit()
    audit = _audit_single(conn, "PERFECT")
    assert audit.dqi == pytest.approx(1.0, abs=1e-6)
    assert len(audit.real_gaps) == 0
    assert len(audit.derived_missing) == 0


def test_audit_financial_no_cogs_is_expected_gap():
    """Financials sektörü cogs raporlamaz → expected gap, DQI'yi bozmamalı."""
    conn = _temp_db()
    universal = ["revenue", "net_income", "cfo", "total_assets", "total_equity",
                 "diluted_shares", "long_term_debt", "retained_earnings",
                 "pretax_income", "tax_expense", "interest_expense"]
    _seed_ticker(conn, "BANK", "Financials",
                 concepts=universal + ["goodwill", "intangibles_ex_goodwill", "sga"],
                 metrics=list(DERIVED_METRICS),
                 stage_a=True)
    conn.commit()
    audit = _audit_single(conn, "BANK")
    # cogs, inventory, capex → expected gap (bank)
    assert "cogs" in audit.expected_gaps
    assert "inventory" in audit.expected_gaps
    assert "cogs" not in audit.real_gaps
    # Real gap yok
    assert len(audit.real_gaps) == 0
    # DQI yüksek (sadece derived eksik varsa düşer)
    assert audit.dqi > 0.90


def test_audit_industrial_missing_cogs_is_real_gap():
    """Industrial sektöründe cogs eksik → real gap."""
    conn = _temp_db()
    # Tüm core'u ver ama cogs verme
    concepts = [c for c in CORE_CONCEPTS if c != "cogs"]
    _seed_ticker(conn, "IND", "Industrials",
                 concepts=concepts,
                 metrics=list(DERIVED_METRICS),
                 stage_a=True)
    conn.commit()
    audit = _audit_single(conn, "IND")
    assert "cogs" in audit.real_gaps
    assert "cogs" not in audit.expected_gaps


def test_audit_no_stage_a_lowers_dqi():
    """Stage A değerlendirilmemişse DQI 0.10 düşer."""
    conn = _temp_db()
    _seed_ticker(conn, "NOSA", "Industrials",
                 concepts=list(CORE_CONCEPTS),
                 metrics=list(DERIVED_METRICS),
                 stage_a=False)
    conn.commit()
    audit = _audit_single(conn, "NOSA")
    assert audit.stage_a_evaluated is False
    assert audit.dqi == pytest.approx(0.90, abs=1e-6)


def test_run_audit_produces_report():
    """run_audit() full universe scan + bucket'lar doğru."""
    conn = _temp_db()
    _seed_ticker(conn, "AAA", "Industrials",
                 concepts=list(CORE_CONCEPTS), metrics=list(DERIVED_METRICS),
                 stage_a=True, stage_b=True)
    _seed_ticker(conn, "BBB", "Financials",
                 concepts=["revenue", "net_income", "cfo", "total_assets",
                           "total_equity", "diluted_shares", "long_term_debt",
                           "retained_earnings", "pretax_income", "tax_expense",
                           "interest_expense", "goodwill", "intangibles_ex_goodwill"],
                 metrics=list(DERIVED_METRICS),
                 stage_a=True)
    _seed_ticker(conn, "GAP", "Industrials",
                 concepts=["revenue", "net_income"],  # çok eksik
                 metrics=[],
                 stage_a=False)
    conn.commit()
    report = run_audit(conn)
    assert report.total_tickers == 3
    assert report.dqi_ge_95 >= 2   # AAA + BBB
    # GAP DQI düşük
    gap_audit = next(a for a in report.audits if a.ticker == "GAP")
    assert gap_audit.dqi < 0.80


def test_format_summary_produces_readable_string():
    conn = _temp_db()
    _seed_ticker(conn, "X", "Industrials",
                 concepts=list(CORE_CONCEPTS), metrics=list(DERIVED_METRICS),
                 stage_a=True, stage_b=True)
    conn.commit()
    report = run_audit(conn)
    s = format_summary(report)
    assert "DQI" in s
    assert "1/1" in s
    assert "Stage A" in s
