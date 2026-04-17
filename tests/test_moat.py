"""Moat assessment testleri — schema, derivation, persistence, evidence."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db.schema import SCHEMA_SQL
from vi.moat import (
    HelmerAssessment, MoatAssessment, PorterAssessment, PowerScore,
    derive_moat_tier, get_latest_moat_assessment, get_moat_assessment,
    get_roic_durability, get_gross_margin_stability, get_share_count_change,
    save_moat_assessment,
)


def _all_powers(benefit: int, barrier: int) -> HelmerAssessment:
    return HelmerAssessment(
        scale_economies=PowerScore(benefit, barrier),
        network_economies=PowerScore(benefit, barrier),
        counter_positioning=PowerScore(benefit, barrier),
        switching_costs=PowerScore(benefit, barrier),
        branding=PowerScore(benefit, barrier),
        cornered_resource=PowerScore(benefit, barrier),
        process_power=PowerScore(benefit, barrier),
    )


def _porter(value: int = 3) -> PorterAssessment:
    return PorterAssessment(
        new_entrants=value, supplier_power=value, buyer_power=value,
        substitute_threat=value, rivalry=value,
    )


# ---- Validation ----

def test_power_score_range_validation():
    with pytest.raises(ValueError):
        PowerScore(benefit=0, barrier=3)
    with pytest.raises(ValueError):
        PowerScore(benefit=3, barrier=6)
    PowerScore(benefit=1, barrier=5)   # edges OK


def test_porter_range_validation():
    with pytest.raises(ValueError):
        PorterAssessment(new_entrants=0, supplier_power=3, buyer_power=3,
                         substitute_threat=3, rivalry=3)


def test_porter_difficulty_tiers():
    assert _porter(5).industry_difficulty == "hard"     # 25
    assert _porter(4).industry_difficulty == "hard"     # 20
    assert _porter(3).industry_difficulty == "moderate" # 15
    assert _porter(2).industry_difficulty == "easy"     # 10


# ---- Derivation ----

def test_derive_wide_moat_with_two_strong_powers():
    # Scale + Network strong, rest weak
    helmer = HelmerAssessment(
        scale_economies=PowerScore(5, 5),
        network_economies=PowerScore(4, 4),
        counter_positioning=PowerScore(1, 1),
        switching_costs=PowerScore(1, 1),
        branding=PowerScore(1, 1),
        cornered_resource=PowerScore(1, 1),
        process_power=PowerScore(1, 1),
    )
    tier, cap = derive_moat_tier(helmer)
    assert tier == "wide"
    assert cap == 15


def test_derive_medium_moat_one_strong():
    helmer = HelmerAssessment(
        scale_economies=PowerScore(5, 5),
        network_economies=PowerScore(1, 1),
        counter_positioning=PowerScore(1, 1),
        switching_costs=PowerScore(1, 1),
        branding=PowerScore(1, 1),
        cornered_resource=PowerScore(1, 1),
        process_power=PowerScore(1, 1),
    )
    tier, cap = derive_moat_tier(helmer)
    assert tier == "medium"
    assert cap == 8


def test_derive_medium_moat_three_moderate():
    helmer = HelmerAssessment(
        scale_economies=PowerScore(3, 3),
        network_economies=PowerScore(3, 3),
        counter_positioning=PowerScore(3, 3),
        switching_costs=PowerScore(1, 1),
        branding=PowerScore(1, 1),
        cornered_resource=PowerScore(1, 1),
        process_power=PowerScore(1, 1),
    )
    tier, cap = derive_moat_tier(helmer)
    assert tier == "medium"


def test_derive_narrow_single_moderate():
    helmer = HelmerAssessment(
        scale_economies=PowerScore(3, 3),
        network_economies=PowerScore(1, 1),
        counter_positioning=PowerScore(1, 1),
        switching_costs=PowerScore(1, 1),
        branding=PowerScore(1, 1),
        cornered_resource=PowerScore(1, 1),
        process_power=PowerScore(1, 1),
    )
    tier, cap = derive_moat_tier(helmer)
    assert tier == "narrow"
    assert cap == 4


def test_derive_narrow_weak_signal():
    """Hiçbir güç moderate (>=3 both) değil ama benefit veya barrier 3+ var → narrow."""
    helmer = HelmerAssessment(
        scale_economies=PowerScore(3, 2),   # benefit 3 ama barrier 2 → not moderate
        network_economies=PowerScore(1, 1),
        counter_positioning=PowerScore(1, 1),
        switching_costs=PowerScore(1, 1),
        branding=PowerScore(1, 1),
        cornered_resource=PowerScore(1, 1),
        process_power=PowerScore(1, 1),
    )
    tier, cap = derive_moat_tier(helmer)
    assert tier == "narrow"


def test_derive_none_when_all_weak():
    helmer = _all_powers(benefit=1, barrier=1)
    tier, cap = derive_moat_tier(helmer)
    assert tier == "none"
    assert cap == 0


# ---- Persistence ----

def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _assessment() -> MoatAssessment:
    helmer = _all_powers(benefit=5, barrier=5)
    porter = _porter(4)
    tier, cap = derive_moat_tier(helmer)
    return MoatAssessment(
        ticker="TEST",
        assessment_date="2026-04-17",
        porter=porter, helmer=helmer,
        tier=tier, cap_years=cap,
        evidence="All 7 powers maxed out.",
        assessed_by="claude_code",
        confidence=0.9,
    )


def test_save_and_retrieve_roundtrip():
    conn = _temp_db()
    a = _assessment()
    save_moat_assessment(conn, a)

    loaded = get_moat_assessment(conn, "TEST", "2026-04-17")
    assert loaded is not None
    assert loaded.ticker == "TEST"
    assert loaded.tier == "wide"
    assert loaded.cap_years == 15
    assert loaded.helmer.scale_economies.benefit == 5
    assert loaded.helmer.scale_economies.barrier == 5
    assert loaded.porter.new_entrants == 4
    assert loaded.porter.industry_difficulty == "hard"
    assert loaded.evidence == "All 7 powers maxed out."
    assert loaded.confidence == pytest.approx(0.9)


def test_get_latest_returns_most_recent():
    conn = _temp_db()
    # Aynı ticker için iki farklı tarihte
    a1 = _assessment()
    save_moat_assessment(conn, a1)
    a2 = MoatAssessment(
        ticker="TEST", assessment_date="2026-10-01",
        porter=_porter(3), helmer=_all_powers(3, 3),
        tier="medium", cap_years=8,
        evidence="Later", confidence=0.7,
    )
    save_moat_assessment(conn, a2)
    latest = get_latest_moat_assessment(conn, "TEST")
    assert latest is not None
    assert latest.assessment_date == "2026-10-01"
    assert latest.tier == "medium"


def test_upsert_on_same_date():
    conn = _temp_db()
    a = _assessment()
    save_moat_assessment(conn, a)
    # Aynı ticker+date ile yeniden — overwrite
    a2 = MoatAssessment(
        ticker="TEST", assessment_date="2026-04-17",
        porter=_porter(2), helmer=_all_powers(1, 1),
        tier="none", cap_years=0,
        evidence="Revised",
    )
    save_moat_assessment(conn, a2)
    rows = conn.execute("SELECT COUNT(*) c FROM moat_assessments").fetchone()
    assert rows["c"] == 1
    loaded = get_latest_moat_assessment(conn, "TEST")
    assert loaded.tier == "none"


def test_invalid_tier_raises():
    with pytest.raises(ValueError):
        MoatAssessment(
            ticker="X", assessment_date="2026-04-17",
            porter=_porter(), helmer=_all_powers(1, 1),
            tier="huge",       # geçersiz
            cap_years=100,
        )


def test_invalid_confidence_raises():
    with pytest.raises(ValueError):
        MoatAssessment(
            ticker="X", assessment_date="2026-04-17",
            porter=_porter(), helmer=_all_powers(1, 1),
            tier="narrow", cap_years=4,
            confidence=1.5,
        )


# ---- Evidence helpers ----

def _insert_metric(conn, ticker, year, name, value):
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, ?, ?, '2026-04-17')""",
        (ticker, year, name, value),
    )


def _insert_wacc(conn, industry, value):
    conn.execute(
        """INSERT INTO damodaran_datasets
            (dataset_name, industry_name, metric_name, metric_value, as_of_date, source_file)
           VALUES ('wacc', ?, 'Cost of Capital', ?, '2026-01-09', 'wacc.xls')""",
        (industry, value),
    )


def _insert_mapping(conn, ticker, industry):
    conn.execute(
        """INSERT INTO damodaran_company_mapping
            (ticker, company_name, damodaran_industry, country, as_of_date)
           VALUES (?, 'X', ?, 'US', '2026-01-09')""",
        (ticker, industry),
    )


def test_roic_durability_with_wacc():
    conn = _temp_db()
    _insert_mapping(conn, "AAA", "Tech")
    _insert_wacc(conn, "Tech", 0.09)
    for year, roic in [(2020, 0.20), (2021, 0.22), (2022, 0.25), (2023, 0.08), (2024, 0.18)]:
        _insert_metric(conn, "AAA", year, "roic_classical", roic)
    conn.commit()

    r = get_roic_durability(conn, "AAA", n_years=5)
    assert r["years_analyzed"] == 5
    assert r["years_above_wacc"] == 4     # 2023: 0.08 < 0.09
    assert r["wacc_used"] == pytest.approx(0.09)
    assert r["wacc_source"] == "damodaran"
    assert r["mean_roic"] == pytest.approx((0.20 + 0.22 + 0.25 + 0.08 + 0.18) / 5)


def test_roic_durability_fallback_wacc():
    conn = _temp_db()
    # No Damodaran mapping → fallback 0.10
    for year, roic in [(2022, 0.15), (2023, 0.12)]:
        _insert_metric(conn, "NOM", year, "roic_classical", roic)
    conn.commit()

    r = get_roic_durability(conn, "NOM", n_years=5)
    assert r["wacc_used"] == 0.10
    assert r["wacc_source"] == "fallback"
    assert r["years_above_wacc"] == 2


def test_roic_durability_no_data():
    conn = _temp_db()
    r = get_roic_durability(conn, "EMPTY")
    assert r["years_analyzed"] == 0
    assert r["mean_roic"] is None


def _insert_fund(conn, ticker, year, concept, value):
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
        (ticker, concept, year, f"{year}-12-31", value),
    )


def test_gross_margin_stability():
    conn = _temp_db()
    # Revenue sabit, COGS sabit → CV = 0 (tamamen stabil)
    for y in (2020, 2021, 2022, 2023, 2024):
        _insert_fund(conn, "STABLE", y, "revenue", 1000.0)
        _insert_fund(conn, "STABLE", y, "cogs", 600.0)
    conn.commit()
    r = get_gross_margin_stability(conn, "STABLE", n_years=5)
    assert r["years_analyzed"] == 5
    assert r["mean_margin"] == pytest.approx(0.4)
    assert r["cv"] == pytest.approx(0.0, abs=1e-10)


def test_gross_margin_stability_varying():
    conn = _temp_db()
    margins_data = [(2020, 1000, 600), (2021, 1000, 650), (2022, 1000, 550),
                    (2023, 1000, 620), (2024, 1000, 580)]
    for y, r_, c_ in margins_data:
        _insert_fund(conn, "V", y, "revenue", r_)
        _insert_fund(conn, "V", y, "cogs", c_)
    conn.commit()
    r = get_gross_margin_stability(conn, "V")
    assert r["cv"] is not None
    assert r["cv"] > 0


def test_share_count_change_buyback():
    conn = _temp_db()
    _insert_fund(conn, "BB", 2019, "diluted_shares", 100.0)
    _insert_fund(conn, "BB", 2024, "diluted_shares", 85.0)  # 15% reduction
    conn.commit()
    r = get_share_count_change(conn, "BB", n_years=10)
    assert r["pct_change"] == pytest.approx(-0.15)
    assert r["earliest_year"] == 2019
    assert r["latest_year"] == 2024


def test_share_count_change_dilution():
    conn = _temp_db()
    _insert_fund(conn, "DIL", 2020, "diluted_shares", 50.0)
    _insert_fund(conn, "DIL", 2024, "diluted_shares", 75.0)   # 50% increase
    conn.commit()
    r = get_share_count_change(conn, "DIL")
    assert r["pct_change"] == pytest.approx(0.5)
