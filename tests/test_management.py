"""Management quality testleri."""
from __future__ import annotations

from _helpers import make_temp_db as _temp_db

import sqlite3
from datetime import datetime, timezone

import pytest

from vi.management import (
    CapitalAllocationScore, EarningsQualityScore, ManagementAssessment,
    RedFlagCluster, count_red_flags, derive_management_tier,
    get_cfo_ni_ratio_3y, get_dso_trend, get_incremental_roic,
    get_inventory_days_trend, get_latest_management_assessment,
    get_management_assessment, save_management_assessment,
)


NOW = datetime(2026, 4, 17, tzinfo=timezone.utc)


def _cap(value: int = 4) -> CapitalAllocationScore:
    return CapitalAllocationScore(
        buyback_quality=value, ma_track_record=value,
        incremental_roic_vs_wacc=value, dividend_policy=value,
        share_count_discipline=value,
    )


def _eq(value: int = 4) -> EarningsQualityScore:
    return EarningsQualityScore(
        cfo_ni_ratio=value, dso_trend=value, inventory_days_trend=value,
        capitalization_discipline=value, q4_surprise_pattern=value,
        beneish_m_score_check=value, policy_changes=value, auditor_stability=value,
    )


# ---- Schema validation ----

def test_score_range_validation():
    with pytest.raises(ValueError):
        CapitalAllocationScore(
            buyback_quality=0, ma_track_record=3, incremental_roic_vs_wacc=3,
            dividend_policy=3, share_count_discipline=3,
        )


def test_capital_allocation_total():
    c = _cap(4)
    assert c.total == 20


def test_earnings_quality_total():
    e = _eq(5)
    assert e.total == 40


def test_red_flag_cluster_severity():
    assert RedFlagCluster(flags=[]).severity == "clean"
    assert RedFlagCluster(flags=["a", "b"]).severity == "clean"
    assert RedFlagCluster(flags=["a", "b", "c"]).severity == "concerning"
    assert RedFlagCluster(flags=["a", "b", "c", "d"]).severity == "concerning"
    assert RedFlagCluster(flags=["a", "b", "c", "d", "e"]).severity == "toxic"


# ---- Tier derivation ----

def test_tier_toxic_when_5_plus_red_flags():
    tier = derive_management_tier(_cap(5), _eq(5),
                                   RedFlagCluster(flags=["a", "b", "c", "d", "e"]))
    assert tier == "toxic"


def test_tier_concerning_when_3_red_flags():
    tier = derive_management_tier(_cap(5), _eq(5),
                                   RedFlagCluster(flags=["a", "b", "c"]))
    assert tier == "concerning"


def test_tier_excellent_high_score_low_flags():
    tier = derive_management_tier(_cap(5), _eq(5), RedFlagCluster(flags=[]))
    # total = 25 + 40 = 65, score = 1.0 → excellent
    assert tier == "excellent"


def test_tier_excellent_requires_low_red_flags():
    """2 flag varsa excellent değil (eşik: <= 1)."""
    tier = derive_management_tier(_cap(5), _eq(5),
                                   RedFlagCluster(flags=["a", "b"]))
    # score = 1.0 ama 2 flag → good
    assert tier == "good"


def test_tier_good_mid_score():
    tier = derive_management_tier(_cap(4), _eq(4), RedFlagCluster(flags=[]))
    # total = 20 + 32 = 52, score = 52/65 ≈ 0.80 → sınırda, eşik 0.80 → excellent
    assert tier == "excellent"


def test_tier_adequate():
    tier = derive_management_tier(_cap(3), _eq(3), RedFlagCluster(flags=[]))
    # total = 15 + 24 = 39, score = 39/65 ≈ 0.60 → adequate (0.50-0.65)
    assert tier == "adequate"


def test_tier_concerning_low_score():
    tier = derive_management_tier(_cap(2), _eq(2), RedFlagCluster(flags=[]))
    # total = 10 + 16 = 26, score = 26/65 = 0.40 → concerning
    assert tier == "concerning"


# ---- Persistence ----

def _assessment(ticker="TEST", flags=None) -> ManagementAssessment:
    red = RedFlagCluster(flags=flags or [])
    cap = _cap(4)
    eq = _eq(4)
    return ManagementAssessment(
        ticker=ticker, assessment_date="2026-04-17",
        capital_allocation=cap, earnings_quality=eq,
        red_flags=red,
        tier=derive_management_tier(cap, eq, red),
        evidence="Test assessment",
        confidence=0.8,
    )


def test_save_load_roundtrip():
    conn = _temp_db()
    a = _assessment("AAPL", flags=["x"])
    save_management_assessment(conn, a)
    loaded = get_management_assessment(conn, "AAPL", "2026-04-17")
    assert loaded is not None
    assert loaded.ticker == "AAPL"
    assert loaded.capital_allocation.total == 20
    assert loaded.earnings_quality.total == 32
    assert loaded.red_flags.flags == ["x"]
    assert loaded.red_flags.severity == "clean"
    assert loaded.tier in {"excellent", "good"}


def test_latest_returns_most_recent():
    conn = _temp_db()
    a1 = _assessment("T")
    save_management_assessment(conn, a1)
    a2 = ManagementAssessment(
        ticker="T", assessment_date="2026-10-01",
        capital_allocation=_cap(2), earnings_quality=_eq(2),
        red_flags=RedFlagCluster(flags=[]), tier="concerning",
        evidence="later",
    )
    save_management_assessment(conn, a2)
    latest = get_latest_management_assessment(conn, "T")
    assert latest.assessment_date == "2026-10-01"
    assert latest.tier == "concerning"


def test_invalid_tier_raises():
    with pytest.raises(ValueError):
        ManagementAssessment(
            ticker="X", assessment_date="2026-04-17",
            capital_allocation=_cap(), earnings_quality=_eq(),
            red_flags=RedFlagCluster(flags=[]), tier="huge",
        )


# ---- Evidence helpers ----

def _seed_fund(conn, ticker, year, concept, value):
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
        (ticker, concept, year, f"{year}-12-31", value),
    )


def _seed_metric(conn, ticker, year, name, value):
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, ?, ?, '2026-04-17')""",
        (ticker, year, name, value),
    )


def test_cfo_ni_ratio_healthy():
    conn = _temp_db()
    for y in (2021, 2022, 2023):
        _seed_fund(conn, "T", y, "cfo", 110.0)
        _seed_fund(conn, "T", y, "net_income", 100.0)
    conn.commit()
    r = get_cfo_ni_ratio_3y(conn, "T")
    assert r["ratio"] == pytest.approx(1.10)


def test_cfo_ni_ratio_insufficient_years():
    conn = _temp_db()
    _seed_fund(conn, "T", 2023, "cfo", 100.0)
    _seed_fund(conn, "T", 2023, "net_income", 100.0)
    conn.commit()
    r = get_cfo_ni_ratio_3y(conn, "T")
    assert r["ratio"] is None
    assert r["reason"] == "insufficient_years"


def test_cfo_ni_ratio_negative_ni_sum():
    conn = _temp_db()
    for y in (2021, 2022, 2023):
        _seed_fund(conn, "T", y, "cfo", 10.0)
        _seed_fund(conn, "T", y, "net_income", -50.0)
    conn.commit()
    r = get_cfo_ni_ratio_3y(conn, "T")
    assert r["ratio"] is None
    assert r["reason"] == "cumulative_ni_non_positive"


def test_dso_trend_rising():
    conn = _temp_db()
    # Year 2019: AR 100, Rev 365 → DSO 100
    # Year 2023: AR 150, Rev 365 → DSO 150 → +50%
    _seed_fund(conn, "R", 2019, "accounts_receivable", 100.0)
    _seed_fund(conn, "R", 2019, "revenue", 365.0)
    _seed_fund(conn, "R", 2023, "accounts_receivable", 150.0)
    _seed_fund(conn, "R", 2023, "revenue", 365.0)
    conn.commit()
    r = get_dso_trend(conn, "R", n_years=5)
    assert r["pct_change"] == pytest.approx(0.50)


def test_inventory_days_trend_stable():
    conn = _temp_db()
    for y in (2020, 2021, 2022, 2023):
        _seed_fund(conn, "I", y, "inventory", 100.0)
        _seed_fund(conn, "I", y, "cogs", 365.0)   # inventory days = 100
    conn.commit()
    r = get_inventory_days_trend(conn, "I", n_years=4)
    assert r["pct_change"] == pytest.approx(0.0)
    assert r["years"] == 4


def test_incremental_roic():
    conn = _temp_db()
    # 2020: NOPAT=100, IC=1000
    # 2023: NOPAT=150, IC=1200 → ΔNOPAT=50, ΔIC=200, IROIC=25%
    _seed_metric(conn, "I", 2020, "roic_nopat", 100.0)
    _seed_metric(conn, "I", 2020, "roic_avg_ic", 1000.0)
    _seed_metric(conn, "I", 2023, "roic_nopat", 150.0)
    _seed_metric(conn, "I", 2023, "roic_avg_ic", 1200.0)
    conn.commit()
    r = get_incremental_roic(conn, "I", n_years=5)
    assert r["incremental_roic"] == pytest.approx(0.25)


def test_incremental_roic_capital_returning_compounder():
    """IC azalıyor AMA NOPAT artıyor → AAPL-tipi buyback-heavy compounder.

    Eski davranış bunu 'delta_ic_non_positive' (nötr eksik veri) diye etiketlerdi.
    Yeni davranış: pozitif sinyal 'capital_returning_compounder' (Buffett sınıfı).
    """
    conn = _temp_db()
    _seed_metric(conn, "D", 2020, "roic_nopat", 100.0)
    _seed_metric(conn, "D", 2020, "roic_avg_ic", 1000.0)
    _seed_metric(conn, "D", 2023, "roic_nopat", 110.0)
    _seed_metric(conn, "D", 2023, "roic_avg_ic", 900.0)   # ΔIC = -100, ΔNOPAT = +10
    conn.commit()
    r = get_incremental_roic(conn, "D")
    assert r["incremental_roic"] is None
    assert r["reason"] == "capital_returning_compounder"
    assert r["signal"] == "capital_returning_compounder"
    assert r["delta_ic"] == pytest.approx(-100.0)
    assert r["delta_nopat"] == pytest.approx(10.0)


def test_incremental_roic_shrinking_unprofitable():
    """IC ve NOPAT ikisi de azalıyor → gerçek negatif sinyal."""
    conn = _temp_db()
    _seed_metric(conn, "S", 2020, "roic_nopat", 100.0)
    _seed_metric(conn, "S", 2020, "roic_avg_ic", 1000.0)
    _seed_metric(conn, "S", 2023, "roic_nopat", 80.0)    # ΔNOPAT = -20
    _seed_metric(conn, "S", 2023, "roic_avg_ic", 900.0)  # ΔIC = -100
    conn.commit()
    r = get_incremental_roic(conn, "S")
    assert r["incremental_roic"] is None
    assert r["signal"] == "shrinking_unprofitable"


def test_incremental_roic_capital_light_compounder():
    """ΔIC pozitif ama latest_IC'nin %10'undan az → V/MA-tipi capital-light.

    Formül paydeşi çok küçük olduğu için normal IROIC yanıltıcı yüksek
    değer verir (+%200, +%500 gibi). Yeni davranış: bu durumu 'capital_light_compounder'
    sinyali olarak işaretle.
    """
    conn = _temp_db()
    # ΔIC = 50, latest_IC = 1050 → 50/1050 ≈ 4.8% < 10% threshold
    _seed_metric(conn, "L", 2020, "roic_nopat", 100.0)
    _seed_metric(conn, "L", 2020, "roic_avg_ic", 1000.0)
    _seed_metric(conn, "L", 2023, "roic_nopat", 200.0)   # ΔNOPAT = +100
    _seed_metric(conn, "L", 2023, "roic_avg_ic", 1050.0) # ΔIC = +50 (çok az)
    conn.commit()
    r = get_incremental_roic(conn, "L")
    assert r["incremental_roic"] is None
    assert r["signal"] == "capital_light_compounder"
    assert r["delta_ic_pct_of_total"] == pytest.approx(50 / 1050)


def test_incremental_roic_normal_when_delta_ic_large_enough_and_roic_modest():
    """ΔIC büyük + incremental ROIC ≤ %15 → klasik normal (Ders 7/7.3 sınırı)."""
    conn = _temp_db()
    # ΔIC = 500, incremental ROIC = 70/500 = 14% < %15 → normal
    _seed_metric(conn, "N", 2020, "roic_nopat", 100.0)
    _seed_metric(conn, "N", 2020, "roic_avg_ic", 1000.0)
    _seed_metric(conn, "N", 2023, "roic_nopat", 170.0)   # ΔNOPAT 70
    _seed_metric(conn, "N", 2023, "roic_avg_ic", 1500.0)  # ΔIC 500
    conn.commit()
    r = get_incremental_roic(conn, "N")
    assert r["signal"] == "normal"
    assert r["incremental_roic"] == pytest.approx(70 / 500, abs=1e-4)  # 0.14


def test_incremental_roic_reinvestment_compounder():
    """Ders 7/7.3: ΔIC büyük + incremental ROIC > %15 → reinvestment_compounder.

    MSFT/AMZN tipi: büyük capex ama her ek dolar yüksek getiri. Buffett sınıfı.
    """
    conn = _temp_db()
    # ΔIC = 500, incremental ROIC = 150/500 = 30% → clearly reinvestment
    _seed_metric(conn, "R", 2020, "roic_nopat", 100.0)
    _seed_metric(conn, "R", 2020, "roic_avg_ic", 1000.0)
    _seed_metric(conn, "R", 2023, "roic_nopat", 250.0)   # ΔNOPAT 150
    _seed_metric(conn, "R", 2023, "roic_avg_ic", 1500.0)  # ΔIC 500
    conn.commit()
    r = get_incremental_roic(conn, "R")
    assert r["signal"] == "reinvestment_compounder"
    assert r["incremental_roic"] == pytest.approx(0.30, abs=1e-4)


# ---- Red flag clustering ----

def test_count_red_flags_clean():
    conn = _temp_db()
    # No events, no adverse metrics
    for y in (2021, 2022, 2023):
        _seed_fund(conn, "C", y, "cfo", 120.0)
        _seed_fund(conn, "C", y, "net_income", 100.0)
    conn.commit()
    r = count_red_flags(conn, "C", now=NOW)
    assert r["severity"] == "clean"
    assert r["count"] == 0


def test_count_red_flags_restatement_and_cfo_low():
    conn = _temp_db()
    # CFO/NI < 0.85 flag
    for y in (2021, 2022, 2023):
        _seed_fund(conn, "X", y, "cfo", 60.0)
        _seed_fund(conn, "X", y, "net_income", 100.0)
    # 8-K 4.02 flag (son 2 yıl içinde)
    conn.execute(
        """INSERT INTO sec_events (cik, ticker, filing_date, form, items, accession_number)
           VALUES ('1', 'X', '2025-06-01', '8-K', '4.02', 'a1')"""
    )
    # Beneish M-Score > -1.49 flag
    _seed_metric(conn, "X", 2023, "beneish_m_score", -1.0)
    conn.commit()

    r = count_red_flags(conn, "X", now=NOW)
    assert r["count"] >= 3
    assert r["severity"] in {"concerning", "toxic"}
    assert any("restatement" in f for f in r["flags"])
    assert any("cfo_ni_below" in f for f in r["flags"])
    assert any("beneish_m_flagged" in f for f in r["flags"])


def test_count_red_flags_toxic_5plus():
    conn = _temp_db()
    # 4.02 + 4.01 + 5.02 + cfo_ni + beneish + dso rising = 6 flags
    conn.executemany(
        """INSERT INTO sec_events (cik, ticker, filing_date, form, items, accession_number)
           VALUES (?, ?, ?, ?, ?, ?)""",
        [
            ("1", "Z", "2025-06-01", "8-K", "4.02", "a1"),
            ("1", "Z", "2025-07-01", "8-K", "4.01", "a2"),
            ("1", "Z", "2025-08-01", "8-K", "5.02", "a3"),
        ],
    )
    for y in (2021, 2022, 2023):
        _seed_fund(conn, "Z", y, "cfo", 60.0)
        _seed_fund(conn, "Z", y, "net_income", 100.0)
    _seed_metric(conn, "Z", 2023, "beneish_m_score", 0.5)
    # DSO rising
    _seed_fund(conn, "Z", 2020, "accounts_receivable", 50.0)
    _seed_fund(conn, "Z", 2020, "revenue", 365.0)
    _seed_fund(conn, "Z", 2023, "accounts_receivable", 100.0)
    _seed_fund(conn, "Z", 2023, "revenue", 365.0)
    conn.commit()

    r = count_red_flags(conn, "Z", now=NOW)
    assert r["count"] >= 5
    assert r["severity"] == "toxic"
