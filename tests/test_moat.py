"""Moat assessment testleri — schema, derivation, persistence, evidence."""
from __future__ import annotations

import sqlite3

import pytest

from vi.db import SCHEMA_SQL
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
    assert cap == 20   # Ders 4 / 4.2: wide CAP 15→20 güncellendi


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
    assert cap == 10   # Ders 4 / 4.2: medium CAP 8→10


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
    assert cap == 5   # Ders 4 / 4.2: narrow CAP 4→5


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
    assert loaded.cap_years == 20   # Ders 4 / 4.2: wide CAP 15→20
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


# ---- Auto moat tier (Ders 2 / 2.3) ----

def _seed_strong_wide_moat(conn, ticker: str):
    """Wide moat skoru için sentetik strong sinyaller — 7/7 beklenir."""
    from datetime import date
    # 1) ROIC > WACC 5/5 yıl (wacc ~8%, roic %25)
    for y in range(2019, 2024):
        _insert_fund(conn, ticker, y, "revenue", 1000 * (1.05 ** (y - 2019)))
        _insert_fund(conn, ticker, y, "cogs", 400 * (1.05 ** (y - 2019)))   # margin stable %60
        conn.execute(
            """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
               VALUES (?, ?, 'roic_classical', 0.25, '2026-04-17')""",
            (ticker, y),
        )
    # 2) Margin CV düşük — revenue/cogs seed yukarıda stable
    # 3) Buyback (5 yıl hisse azalması %5)
    _insert_fund(conn, ticker, 2019, "diluted_shares", 100.0)
    _insert_fund(conn, ticker, 2023, "diluted_shares", 85.0)  # -15% / 5yr = -3.2% CAGR
    # 4) Capital-returning compounder signal (skor 2)
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, 2023, 'incremental_roic_signal', 2.0, '2026-04-17')""",
        (ticker,),
    )
    # 5) Sektör WACC (Damodaran) — get_roic_durability bunu aradığı için
    conn.execute(
        """INSERT INTO damodaran_company_mapping (ticker, company_name, damodaran_industry, country, as_of_date)
           VALUES (?, 'Test', 'Software', 'US', '2026-04-16')""",
        (ticker,),
    )
    conn.execute(
        """INSERT INTO damodaran_datasets (dataset_name, industry_name, metric_name, metric_value, as_of_date, source_file)
           VALUES ('wacc', 'Software', 'WACC', 0.08, '2026-04-16', 'test.csv')""",
    )


def test_auto_moat_tier_wide_strong_signals():
    """4 sinyalin hepsi güçlü → score ≥5 → wide."""
    from vi.moat import derive_auto_moat_tier
    conn = _temp_db()
    _seed_strong_wide_moat(conn, "STRONG")
    conn.commit()
    result = derive_auto_moat_tier(conn, "STRONG")
    assert result is not None
    tier, score = result
    assert tier == "wide"
    assert score >= 5


def test_auto_moat_tier_none_no_signals():
    """Hiçbir sinyal güçlü değil → narrow veya none."""
    from vi.moat import derive_auto_moat_tier
    conn = _temp_db()
    # Sadece 2 sinyal seed (min için) ama hepsi zayıf
    # ROIC data var ama < WACC
    for y in range(2019, 2024):
        _insert_fund(conn, "WEAK", y, "revenue", 1000)
        _insert_fund(conn, "WEAK", y, "cogs", 900 + y % 2 * 50)   # oynak margin
        conn.execute(
            """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
               VALUES ('WEAK', ?, 'roic_classical', 0.02, '2026-04-17')""",   # ROIC %2 << WACC
            (y,),
        )
    conn.execute(
        """INSERT INTO damodaran_company_mapping (ticker, company_name, damodaran_industry, country, as_of_date)
           VALUES ('WEAK', 'Test', 'Software', 'US', '2026-04-16')""",
    )
    conn.execute(
        """INSERT INTO damodaran_datasets (dataset_name, industry_name, metric_name, metric_value, as_of_date, source_file)
           VALUES ('wacc', 'Software', 'WACC', 0.08, '2026-04-16', 'test.csv')""",
    )
    # Share count stabil
    _insert_fund(conn, "WEAK", 2019, "diluted_shares", 100.0)
    _insert_fund(conn, "WEAK", 2023, "diluted_shares", 102.0)  # hafif dilüsyon
    conn.commit()
    result = derive_auto_moat_tier(conn, "WEAK")
    assert result is not None
    tier, score = result
    assert score <= 2   # düşük skor
    assert tier in ("narrow", "none")


def test_auto_moat_tier_insufficient_signals_returns_none():
    """< 2 sinyal okunabiliyorsa None (veri yetersiz)."""
    from vi.moat import derive_auto_moat_tier
    conn = _temp_db()
    # Hiç veri yok
    conn.commit()
    assert derive_auto_moat_tier(conn, "EMPTY") is None


def test_get_moat_tier_manual_wins_over_auto():
    """Manual assessment varsa auto'yu geçer."""
    from vi.moat import get_moat_tier
    conn = _temp_db()
    # Auto skor 0 → none
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES ('X', 2023, 'auto_moat_tier_score', 0.0, '2026-04-17')""",
    )
    # Manual wide
    from datetime import date
    save_moat_assessment(conn, MoatAssessment(
        ticker="X", assessment_date=date(2026, 4, 15).isoformat(),
        porter=_porter(), helmer=_all_powers(5, 5),
        tier="wide", cap_years=15, evidence="test", assessed_by="test", confidence=1.0,
    ))
    conn.commit()
    assert get_moat_tier(conn, "X") == "wide"   # manual wins


def test_get_moat_tier_auto_used_when_no_manual():
    """Manual yoksa auto skor kullanılır."""
    from vi.moat import get_moat_tier
    conn = _temp_db()
    # Sadece auto score — wide (6)
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES ('Y', 2023, 'auto_moat_tier_score', 6.0, '2026-04-17')""",
    )
    conn.commit()
    assert get_moat_tier(conn, "Y") == "wide"


def test_get_moat_tier_default_when_nothing():
    """Hiç veri yoksa default."""
    from vi.moat import get_moat_tier
    conn = _temp_db()
    conn.commit()
    assert get_moat_tier(conn, "Z") == "medium"
    assert get_moat_tier(conn, "Z", default="narrow") == "narrow"


# ---- Ders 7: Sinyal kalibrasyonu ------------------------------------------

def test_margin_stability_net_margin_fallback_for_finance():
    """V/MA tipi finansal firma: cogs yok → net_income/revenue fallback."""
    from vi.moat import get_gross_margin_stability
    conn = _temp_db()
    # Cogs YOK, revenue ve net_income var
    for y in range(2021, 2026):
        _insert_fund(conn, "FIN", y, "revenue", 10_000 + y * 500)  # büyüyor
        _insert_fund(conn, "FIN", y, "net_income", (10_000 + y * 500) * 0.30)  # stabil %30 net margin
    conn.commit()
    r = get_gross_margin_stability(conn, "FIN", n_years=5)
    assert r["cv"] is not None
    assert r["source"] == "net_fallback"
    # %30 stabil net margin → CV düşük
    assert r["cv"] < 0.01


def test_margin_stability_gross_preferred_over_net():
    """cogs varsa gross kullanılır (net fallback'e düşmez)."""
    from vi.moat import get_gross_margin_stability
    conn = _temp_db()
    for y in range(2021, 2026):
        _insert_fund(conn, "IND", y, "revenue", 10_000)
        _insert_fund(conn, "IND", y, "cogs", 4_000)    # stabil %60 gross
        _insert_fund(conn, "IND", y, "net_income", 1_500)
    conn.commit()
    r = get_gross_margin_stability(conn, "IND", n_years=5)
    assert r["source"] == "gross"
    assert r["mean_margin"] == pytest.approx(0.60)


def test_auto_moat_tier_msft_style_reinvestment_wide():
    """MSFT-tipi: 5/5 ROIC, stabil margin, hafif buyback (-%0.47), reinvestment signal.

    Ders 7/7.1 + 7.3: buyback kademeli +0.5, reinvestment signal +1.5 →
    Önceki 'medium' (score 4) yerine 'wide' (score ≥5).
    """
    from vi.moat import derive_auto_moat_tier
    conn = _temp_db()
    # ROIC 5/5 üst üste WACC üstü
    for y in range(2019, 2024):
        conn.execute(
            """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
               VALUES ('MSFT', ?, 'roic_classical', 0.30, '2026-04-17')""",
            (y,),
        )
        _insert_fund(conn, "MSFT", y, "revenue", 100_000 * (1.15 ** (y - 2019)))
        _insert_fund(conn, "MSFT", y, "cogs", 30_000 * (1.15 ** (y - 2019)))  # %70 gross stable
    # Damodaran mapping
    conn.execute(
        """INSERT INTO damodaran_company_mapping (ticker, company_name, damodaran_industry, country, as_of_date)
           VALUES ('MSFT', 'M', 'Software', 'US', '2026-04-16')""",
    )
    conn.execute(
        """INSERT INTO damodaran_datasets (dataset_name, industry_name, metric_name, metric_value, as_of_date, source_file)
           VALUES ('wacc', 'Software', 'WACC', 0.09, '2026-04-16', 'test.csv')""",
    )
    # Hafif buyback %0.47 ann (MSFT gerçek değer)
    _insert_fund(conn, "MSFT", 2019, "diluted_shares", 100.0)
    _insert_fund(conn, "MSFT", 2023, "diluted_shares", 98.0)  # %2 düşüş / 4 yr ≈ %0.5 ann
    # Reinvestment compounder signal
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES ('MSFT', 2023, 'incremental_roic_signal', 1.5, '2026-04-17')""",
    )
    conn.commit()

    result = derive_auto_moat_tier(conn, "MSFT")
    assert result is not None
    tier, score = result
    assert tier == "wide"   # 7.1 + 7.3 kombine etkisi
    assert score >= 5.0
