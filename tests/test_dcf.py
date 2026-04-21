"""DCF testleri — hand-calculated fixtures."""
from __future__ import annotations

import sqlite3
from math import isclose

import pytest

from vi.db import SCHEMA_SQL
from vi.valuation.dcf import (
    DCFAssumptions, MOAT_CAP_YEARS,
    compute_dcf, get_risk_free_rate,
    infer_base_fcf, infer_initial_growth, infer_net_debt,
    latest_diluted_shares, project_fcf, sensitivity_grid,
)


# ---- project_fcf ----

def test_project_fcf_cap_zero_immediate_terminal():
    fcfs, growths = project_fcf(
        base_fcf=100.0, initial_growth=0.10,
        cap_years=0, terminal_growth=0.02, projection_years=3,
    )
    # Tüm yıllar terminal büyüme
    assert growths == [0.02, 0.02, 0.02]
    assert fcfs == pytest.approx([102.0, 104.04, 106.1208])


def test_project_fcf_linear_fade():
    """CAP=4: year 1=0.10, year 4=0.02, orta yıllar lineer. Explicit linear."""
    fcfs, growths = project_fcf(
        base_fcf=100.0, initial_growth=0.10,
        cap_years=4, terminal_growth=0.02, projection_years=6,
        fade_shape="linear",
    )
    # Year 1: 0.10
    # Year 2: 0.10 + (0.02-0.10)*1/3 = 0.10 - 0.02667 ≈ 0.07333
    # Year 3: 0.10 + (0.02-0.10)*2/3 = 0.10 - 0.05333 ≈ 0.04667
    # Year 4: 0.02 (tam terminal)
    # Year 5-6: 0.02
    assert growths[0] == pytest.approx(0.10)
    assert growths[1] == pytest.approx(0.0733333, abs=1e-6)
    assert growths[2] == pytest.approx(0.0466667, abs=1e-6)
    assert growths[3] == pytest.approx(0.02)
    assert growths[4] == pytest.approx(0.02)
    assert growths[5] == pytest.approx(0.02)


def test_project_fcf_cap_one_is_terminal():
    fcfs, growths = project_fcf(
        base_fcf=100.0, initial_growth=0.10,
        cap_years=1, terminal_growth=0.03, projection_years=3,
    )
    # cap_years=1 → year 1 zaten terminal
    assert growths == [0.03, 0.03, 0.03]


# ---- compute_dcf ----

def test_compute_dcf_hand_calc_no_moat():
    """No moat: growth = terminal from year 1. Gordon formülü basit."""
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.02,
        cap_years=0, terminal_growth=0.02,
        wacc=0.10, net_debt=0.0, diluted_shares=10.0,
        projection_years=3,
    )
    r = compute_dcf(a)
    # FCF year 1=102, year 2=104.04, year 3=106.1208
    # PV: 102/1.1 + 104.04/1.21 + 106.1208/1.331
    #   = 92.7273 + 85.9835 + 79.7303 ≈ 258.441
    # TV at year 3: 106.1208 * 1.02 / (0.10-0.02) = 108.2432 / 0.08 = 1353.040
    # PV of TV: 1353.040 / 1.331 = 1016.558
    # EV = 258.441 + 1016.558 = 1274.999
    assert r.pv_explicit == pytest.approx(258.441, abs=0.1)
    assert r.pv_terminal == pytest.approx(1016.558, abs=0.5)
    assert r.enterprise_value == pytest.approx(1275.0, abs=1.0)
    assert r.per_share_value == pytest.approx(127.50, abs=0.1)


def test_compute_dcf_net_debt_reduces_equity():
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.02,
        cap_years=0, terminal_growth=0.02,
        wacc=0.10, net_debt=200.0, diluted_shares=10.0,
        projection_years=3,
    )
    r = compute_dcf(a)
    assert r.equity_value == pytest.approx(r.enterprise_value - 200.0)


def test_compute_dcf_wide_moat_longer_projection():
    """projection_years default None → max(10, cap_years)."""
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.08,
        cap_years=15, terminal_growth=0.02,
        wacc=0.10, net_debt=0.0, diluted_shares=10.0,
    )
    r = compute_dcf(a)
    assert len(r.projected_fcf) == 15
    # Year 1 growth = 0.08, year 15 growth = 0.02
    assert r.growth_rates[0] == pytest.approx(0.08)
    assert r.growth_rates[-1] == pytest.approx(0.02, abs=1e-6)


def test_compute_dcf_wacc_le_terminal_raises_only_without_guardrails():
    """Ham modda (apply_guardrails=False) WACC ≤ g ValueError atmalı."""
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.02, cap_years=0,
        terminal_growth=0.10, wacc=0.10, net_debt=0.0, diluted_shares=10.0,
    )
    with pytest.raises(ValueError):
        compute_dcf(a, apply_guardrails=False)


def test_compute_dcf_wacc_le_terminal_auto_corrected_with_guardrails():
    """Default modda WACC ≤ g case'i terminal_growth aşağı çekilerek düzeltilir."""
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.02, cap_years=0,
        terminal_growth=0.10, wacc=0.10, net_debt=0.0, diluted_shares=10.0,
    )
    r = compute_dcf(a)  # default apply_guardrails=True
    # terminal_growth: 0.10 → 0.10 - 0.025 = 0.075
    assert r.assumptions.terminal_growth == pytest.approx(0.075, abs=1e-6)
    assert any("terminal_growth_adjusted" in w for w in r.warnings)
    assert r.per_share_value > 0  # math sağlam oldu


def test_compute_dcf_zero_shares_raises():
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.02, cap_years=0,
        terminal_growth=0.02, wacc=0.10, net_debt=0.0, diluted_shares=0.0,
    )
    with pytest.raises(ValueError):
        compute_dcf(a)


def test_higher_moat_produces_higher_value():
    """Wide moat per-share value > narrow moat (aynı diğer koşullar)."""
    base = dict(
        base_fcf=100.0, initial_growth_rate=0.10,
        terminal_growth=0.02, wacc=0.10,
        net_debt=0.0, diluted_shares=10.0,
    )
    narrow = compute_dcf(DCFAssumptions(cap_years=MOAT_CAP_YEARS["narrow"], **base))
    wide = compute_dcf(DCFAssumptions(cap_years=MOAT_CAP_YEARS["wide"], **base))
    assert wide.per_share_value > narrow.per_share_value


# ---- sensitivity ----

def test_sensitivity_grid_covers_all_combinations():
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.05, cap_years=0,
        terminal_growth=0.02, wacc=0.10, net_debt=0.0, diluted_shares=10.0,
    )
    grid = sensitivity_grid(
        a, wacc_range=[0.08, 0.10, 0.12], terminal_range=[0.01, 0.02, 0.03],
    )
    assert len(grid) == 9
    # Daha düşük WACC → daha yüksek value
    v_low = grid[(0.08, 0.02)]
    v_high = grid[(0.12, 0.02)]
    assert v_low > v_high


def test_sensitivity_grid_returns_none_when_wacc_le_terminal():
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.05, cap_years=0,
        terminal_growth=0.02, wacc=0.10, net_debt=0.0, diluted_shares=10.0,
    )
    grid = sensitivity_grid(a, wacc_range=[0.03], terminal_range=[0.05])
    assert grid[(0.03, 0.05)] is None


# ---- Math sanity guardrails (Ders 2 — Konu 2.1) ---------------------------

def test_guardrail_A_tight_spread_adjusts_terminal():
    """WACC-g spread < %2.5 olduğunda terminal_growth aşağı çekilir."""
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.03, cap_years=8,
        terminal_growth=0.025, wacc=0.04,  # spread 0.015 < 0.025 guardrail
        net_debt=0.0, diluted_shares=10.0,
    )
    r = compute_dcf(a)
    # Spread 0.04 - 0.025 = 0.015 → guardrail tetikler, terminal 0.04 - 0.025 = 0.015'e iner
    assert r.assumptions.terminal_growth == pytest.approx(0.015, abs=1e-6)
    assert any("terminal_growth_adjusted" in w for w in r.warnings)
    # Math sağlam
    assert r.per_share_value > 0


def test_guardrail_B_initial_growth_above_wacc_warns_no_correction():
    """initial_growth > WACC → sadece warning; değer değişmez (agent override korunur)."""
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.08,  # WACC 0.05'ten yüksek
        cap_years=8, terminal_growth=0.02, wacc=0.05,
        net_debt=0.0, diluted_shares=10.0,
    )
    r = compute_dcf(a)
    # initial_growth DEĞİŞMEZ — agent bilinçli karar verebilir
    # Guardrail A (terminal) tetiklenecek: WACC - terminal = 0.03 > 0.025, tetiklemez
    assert r.assumptions.initial_growth_rate == pytest.approx(0.08, abs=1e-6)
    # Ama warning var
    assert any("initial_growth_above_wacc" in w for w in r.warnings)


def test_guardrail_B_healthy_tech_initial_below_wacc_no_warning():
    """Normal tech şirket (initial < WACC): hiç uyarı."""
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.08, cap_years=15,
        terminal_growth=0.025, wacc=0.10, net_debt=0.0, diluted_shares=10.0,
    )
    r = compute_dcf(a)
    assert not any("initial_growth" in w for w in r.warnings)


def test_guardrail_C_negative_fcf_flagged_unreliable():
    """base_fcf ≤ 0 → hesap yapılır ama reliable=False flag'li döner."""
    a = DCFAssumptions(
        base_fcf=-50.0, initial_growth_rate=0.03, cap_years=8,
        terminal_growth=0.02, wacc=0.10, net_debt=0.0, diluted_shares=10.0,
    )
    r = compute_dcf(a)
    assert r.reliable is False
    assert any("base_fcf_non_positive" in w for w in r.warnings)
    # Per-share negatif çıkacak ama exception atmayacak
    assert r.per_share_value < 0


def test_guardrail_healthy_inputs_no_warnings():
    """Sağlıklı girdiler (initial < WACC, spread geniş): hiç warning, reliable=True."""
    a = DCFAssumptions(
        base_fcf=1_000_000_000.0, initial_growth_rate=0.08, cap_years=15,
        terminal_growth=0.025, wacc=0.10,  # spread 0.075 >> 0.025, initial < WACC
        net_debt=0.0, diluted_shares=1_000_000.0,
    )
    r = compute_dcf(a)
    assert r.warnings == []
    assert r.reliable is True
    assert r.assumptions.terminal_growth == 0.025
    assert r.assumptions.initial_growth_rate == 0.08


def test_guardrail_aee_utility_scenario():
    """AEE-tipi utility: düşük WACC, uzun CAP — eski kod $-323 üretirdi.

    Guardrail A (spread) tetiklenir: WACC-g=%1.86 < %2.5 → terminal aşağı.
    Guardrail B (warning) tetiklenir: initial (%5) > WACC (%4.36).
    Math sağlam sonuç üretir (negatif ya da aşırı saçma değil).
    """
    a = DCFAssumptions(
        base_fcf=1_000_000_000.0,  # utility positive FCF
        initial_growth_rate=0.05,  # WACC'tan yüksek — B tetikler (uyarı)
        cap_years=8,
        terminal_growth=0.025,     # WACC-g = 1.86% — A tetikler (auto-correct)
        wacc=0.0436,
        net_debt=10_000_000_000.0,
        diluted_shares=250_000_000.0,
    )
    r = compute_dcf(a)
    # A: terminal auto-corrected
    assert r.assumptions.terminal_growth < 0.025
    # B: initial uyarı ama değişmez
    assert r.assumptions.initial_growth_rate == pytest.approx(0.05, abs=1e-6)
    # En az 2 warning (A auto-correct + B warning)
    assert len(r.warnings) >= 2
    # Math sağlam — per-share makul aralıkta (±$1000)
    assert -1000 < r.per_share_value < 1000


def test_sensitivity_grid_bypasses_guardrails():
    """sensitivity_grid apply_guardrails=False kullanır — eski 'w ≤ g = None' davranışı."""
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.05, cap_years=0,
        terminal_growth=0.02, wacc=0.10, net_debt=0.0, diluted_shares=10.0,
    )
    # Grid'de spread < %2.5 kombinasyonlar hesaplanabilmeli (guardrail bypass)
    grid = sensitivity_grid(
        a, wacc_range=[0.04], terminal_range=[0.03],  # spread 0.01, guardrail olsa 0.015'e çekerdi
    )
    v = grid[(0.04, 0.03)]
    assert v is not None  # guardrail bypass — ham hesap yapıldı
    assert v > 0


# ---- Data helpers ----

def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _insert_fund(conn, ticker, year, concept, value):
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
        (ticker, concept, year, f"{year}-12-31", value),
    )


def test_infer_base_fcf_avg_3y():
    conn = _temp_db()
    # Son 3 yıl FCF: (100-10), (110-15), (120-20) = 90, 95, 100 → avg = 95
    for y, cfo, capex in [(2021, 100, 10), (2022, 110, 15), (2023, 120, 20)]:
        _insert_fund(conn, "T", y, "cfo", cfo)
        _insert_fund(conn, "T", y, "capex", capex)
    conn.commit()
    assert infer_base_fcf(conn, "T", method="avg_3y") == pytest.approx(95.0)


def test_infer_base_fcf_latest():
    conn = _temp_db()
    _insert_fund(conn, "T", 2023, "cfo", 120)
    _insert_fund(conn, "T", 2023, "capex", 20)
    conn.commit()
    assert infer_base_fcf(conn, "T", method="latest") == pytest.approx(100.0)


def test_infer_base_fcf_capex_missing_treated_as_zero():
    """Bazı servis şirketlerinde capex yoksa 0 varsayalım."""
    conn = _temp_db()
    _insert_fund(conn, "T", 2023, "cfo", 50)
    # capex yok
    conn.commit()
    assert infer_base_fcf(conn, "T", method="latest") == pytest.approx(50.0)


def test_infer_base_fcf_no_data_returns_none():
    conn = _temp_db()
    assert infer_base_fcf(conn, "T") is None


def test_infer_initial_growth_cagr():
    conn = _temp_db()
    # 2019 FCF 100, 2023 FCF 161.05 → 4 yıllık CAGR ≈ 0.125 (12.5%)
    for y, fcf in [(2019, 100), (2020, 112.5), (2021, 126.6), (2022, 142.4), (2023, 161.05)]:
        _insert_fund(conn, "T", y, "cfo", fcf)
        _insert_fund(conn, "T", y, "capex", 0.0)
    conn.commit()
    g = infer_initial_growth(conn, "T", n_years=5)
    assert g == pytest.approx(0.125, abs=0.01)


def test_infer_initial_growth_clamp():
    conn = _temp_db()
    # 1 → 100 over 4 years = ~216% CAGR — clamp to 30%
    for y, fcf in [(2019, 1), (2023, 100)]:
        _insert_fund(conn, "T", y, "cfo", fcf)
        _insert_fund(conn, "T", y, "capex", 0.0)
    conn.commit()
    assert infer_initial_growth(conn, "T") == pytest.approx(0.30)


def test_infer_net_debt():
    conn = _temp_db()
    _insert_fund(conn, "T", 2023, "long_term_debt", 500.0)
    _insert_fund(conn, "T", 2023, "short_term_debt", 50.0)
    _insert_fund(conn, "T", 2023, "cash_and_equivalents", 200.0)
    _insert_fund(conn, "T", 2023, "total_equity", 1000.0)
    conn.commit()
    assert infer_net_debt(conn, "T") == pytest.approx(350.0)


def test_latest_diluted_shares():
    conn = _temp_db()
    _insert_fund(conn, "T", 2022, "diluted_shares", 100.0)
    _insert_fund(conn, "T", 2023, "diluted_shares", 95.0)
    conn.commit()
    assert latest_diluted_shares(conn, "T") == 95.0


def test_get_risk_free_rate_converts_percent_to_decimal():
    conn = _temp_db()
    conn.execute(
        "INSERT INTO macro_series (series_id, observation_date, value) VALUES ('DGS10', '2026-04-15', 4.29)"
    )
    conn.commit()
    # FRED 4.29 → 0.0429
    assert get_risk_free_rate(conn) == pytest.approx(0.0429)


# ---- 2.2.a Robust growth inference ----------------------------------------

def _seed_company(conn, ticker, sector="Information Technology"):
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector,
                                   gics_sub_industry, country, status)
           VALUES (?, ?, NULL, ?, NULL, 'US', 'active')""",
        (ticker, f"{ticker} Corp", sector),
    )


def _seed_fcf_history(conn, ticker, cfo_by_year: dict, capex_by_year: dict = None):
    """CFO ve capex'ten FCF series seed — infer_initial_growth bunu okur."""
    capex_by_year = capex_by_year or {}
    for y, cfo in cfo_by_year.items():
        _insert_fund(conn, ticker, y, "cfo", cfo)
        cx = capex_by_year.get(y, 0.0)
        _insert_fund(conn, ticker, y, "capex", cx)


def test_growth_inference_uses_median_of_3_methods():
    """AAPL-tipi anomaly: ortadaki yıllar yüksek, ilk/son düşük.
    Eski CAGR yöntemi +%1.5 derdi; yeni median yöntem gerçeği daha iyi yansıtır.
    """
    from vi.valuation.dcf import infer_initial_growth
    conn = _temp_db()
    _seed_company(conn, "AAPL", sector="Information Technology")
    # 5-yıl FCF ($bn): 93 → 111 → 100 → 109 → 99
    _seed_fcf_history(conn, "AAPL", {
        2021: 93e9, 2022: 111e9, 2023: 100e9, 2024: 109e9, 2025: 99e9,
    })
    conn.commit()
    g = infer_initial_growth(conn, "AAPL")
    # CAGR (93→99, 4 yr span) ≈ +1.6%
    # YoY median ≈ median(+19%, -10%, +9%, -9%) ≈ 0.0%
    # Linreg slope ≈ mafiş (küçük yukarı eğim)
    # Median of the three → bu case'de negatif olmamalı ama küçük olmalı
    assert g is not None
    assert -0.05 < g < 0.10


def test_growth_inference_yoy_median_resists_single_year_spike():
    """Tek yıl spike: 4 sabit yıl + 1 büyük yıl → CAGR büyük, median sıfır."""
    from vi.valuation.dcf import infer_initial_growth
    conn = _temp_db()
    _seed_company(conn, "T", sector="Information Technology")
    # 100, 100, 100, 100, 300 — son yıl spike
    _seed_fcf_history(conn, "T", {
        2021: 100e9, 2022: 100e9, 2023: 100e9, 2024: 100e9, 2025: 300e9,
    })
    conn.commit()
    g = infer_initial_growth(conn, "T")
    # CAGR 100→300 over 4 yr ≈ +31.6%
    # YoY median: [0, 0, 0, 200%] → median = 0%
    # Linreg: pozitif ama tek nokta etkisi
    # Median of (31.6%, 0%, linreg) — büyük ihtimal linreg değerinde
    # Beklenti: CAGR'dan az, 0'dan çok → median bastırıyor spike'i
    assert g is not None
    assert g < 0.316   # yani saf CAGR'dan daha düşük (bastırıldı)


# ---- 2.2.b Sector-sensitive clamps ----------------------------------------

def test_sector_clamps_tech_allows_higher_ceiling():
    """Tech sektöründe +%40 ceiling — NVDA-tipi hızlı büyüyenler için."""
    from vi.valuation.dcf import infer_initial_growth
    conn = _temp_db()
    _seed_company(conn, "NVDA", sector="Information Technology")
    # Agresif büyüme: 9 → 5 → 27 → 61 → 97 ($bn)
    _seed_fcf_history(conn, "NVDA", {
        2021: 9e9, 2022: 5e9, 2023: 27e9, 2024: 61e9, 2025: 97e9,
    })
    conn.commit()
    g = infer_initial_growth(conn, "NVDA")
    assert g is not None
    # Raw CAGR ≈ 80%, sektör ceiling %40
    assert g == pytest.approx(0.40, abs=1e-6)


def test_sector_clamps_consumer_staple_lower_ceiling():
    """Consumer Staples sektör ceiling %15 (realistic upper bound)."""
    from vi.valuation.dcf import infer_initial_growth
    conn = _temp_db()
    _seed_company(conn, "XYZ", sector="Consumer Staples")
    # Aşırı hızlı büyüme (absurd senaryo) — sector clamp devreye girmeli
    _seed_fcf_history(conn, "XYZ", {
        2021: 10e9, 2022: 15e9, 2023: 22e9, 2024: 33e9, 2025: 50e9,
    })
    conn.commit()
    g = infer_initial_growth(conn, "XYZ")
    assert g == pytest.approx(0.15, abs=1e-6)   # staple ceiling


def test_sector_clamps_energy_wider_floor():
    """Energy sektörü için -%20 floor — emtia döngüsünde OK."""
    from vi.valuation.dcf import infer_initial_growth
    conn = _temp_db()
    _seed_company(conn, "E", sector="Energy")
    # Büyük düşüş: 100 → 50 → 30 → 20 → 15
    _seed_fcf_history(conn, "E", {
        2021: 100e9, 2022: 50e9, 2023: 30e9, 2024: 20e9, 2025: 15e9,
    })
    conn.commit()
    g = infer_initial_growth(conn, "E")
    assert g is not None
    # Raw CAGR ≈ -38%, Energy floor -%20
    assert g == pytest.approx(-0.20, abs=1e-6)


def test_sector_clamps_default_when_sector_unknown():
    """Sektör haritada yoksa default clamp (-%10, +%30) uygulanır."""
    from vi.valuation.dcf import infer_initial_growth
    conn = _temp_db()
    _seed_company(conn, "U", sector="Unknown Sector XYZ")
    _seed_fcf_history(conn, "U", {
        2021: 100e9, 2022: 150e9, 2023: 200e9, 2024: 260e9, 2025: 340e9,
    })
    conn.commit()
    g = infer_initial_growth(conn, "U")
    assert g == pytest.approx(0.30, abs=1e-6)   # default ceiling


def test_sector_clamps_explicit_override_bypasses_sector():
    """Explicit clamp_min/max sektörü bypass eder — test/override için."""
    from vi.valuation.dcf import infer_initial_growth
    conn = _temp_db()
    _seed_company(conn, "X", sector="Consumer Staples")
    _seed_fcf_history(conn, "X", {
        2021: 10e9, 2022: 15e9, 2023: 22e9, 2024: 33e9, 2025: 50e9,
    })
    conn.commit()
    # Explicit override: +%50 izin ver
    g = infer_initial_growth(conn, "X", clamp_max=0.50)
    # Staple ceiling %15'i aşmış olmalı
    assert g > 0.15


# ---- 2.2.c S-curve fade ---------------------------------------------------

def test_s_curve_fade_first_year_slower_than_linear():
    """S-curve ilk yıllarda initial_growth'a yakın tutar (momentum etkisi).
    Lineer ise ilk yıl zaten azalmaya başlar.
    """
    from vi.valuation.dcf import project_fcf
    _, growths_linear = project_fcf(
        base_fcf=100.0, initial_growth=0.20, cap_years=10,
        terminal_growth=0.02, projection_years=10, fade_shape="linear",
    )
    _, growths_s = project_fcf(
        base_fcf=100.0, initial_growth=0.20, cap_years=10,
        terminal_growth=0.02, projection_years=10, fade_shape="s_curve",
    )
    # Year 2 (idx 1): lineer fade zaten %2.x düşmüş, s_curve daha az düşmüş
    assert growths_s[1] > growths_linear[1]
    # Year 9 (idx 8, sondan bir önceki): s_curve terminal'e yakınlaşmış
    assert abs(growths_s[-2] - 0.02) < abs(growths_linear[-2] - 0.02)


def test_fade_endpoints_same_for_linear_and_s_curve():
    """İlk yıl initial, son yıl terminal — iki eğride de aynı."""
    from vi.valuation.dcf import project_fcf
    _, glin = project_fcf(
        base_fcf=100.0, initial_growth=0.15, cap_years=10,
        terminal_growth=0.03, projection_years=10, fade_shape="linear",
    )
    _, gs = project_fcf(
        base_fcf=100.0, initial_growth=0.15, cap_years=10,
        terminal_growth=0.03, projection_years=10, fade_shape="s_curve",
    )
    assert glin[0] == pytest.approx(0.15, abs=1e-9)
    assert gs[0] == pytest.approx(0.15, abs=1e-9)
    assert glin[-1] == pytest.approx(0.03, abs=1e-9)
    assert gs[-1] == pytest.approx(0.03, abs=1e-9)


def test_s_curve_dcf_higher_than_linear_for_growth_stocks():
    """Growth stock senaryosunda S-curve daha yüksek değer üretir (momentum yakalanır)."""
    from vi.valuation.dcf import compute_dcf
    base = dict(
        base_fcf=100.0, initial_growth_rate=0.20, cap_years=10,
        terminal_growth=0.03, wacc=0.10,
        net_debt=0.0, diluted_shares=10.0,
    )
    r_linear = compute_dcf(DCFAssumptions(fade_shape="linear", **base))
    r_s = compute_dcf(DCFAssumptions(fade_shape="s_curve", **base))
    assert r_s.per_share_value > r_linear.per_share_value


# ---- Ders 3: Moat-aware WACC discount ------------------------------------

def test_moat_wacc_discount_wide_reduces_wacc_by_100bps():
    """Wide moat → WACC -100 bps uygulanır, DCF artar."""
    from vi.valuation.dcf import compute_dcf
    base = dict(
        base_fcf=100.0, initial_growth_rate=0.05, cap_years=8,
        terminal_growth=0.025, wacc=0.08,
        net_debt=0.0, diluted_shares=10.0,
    )
    r_none = compute_dcf(DCFAssumptions(moat_tier=None, **base))
    r_wide = compute_dcf(DCFAssumptions(moat_tier="wide", **base))
    # wide → WACC 0.08 - 0.01 = 0.07
    assert r_wide.assumptions.wacc == pytest.approx(0.07, abs=1e-6)
    # DCF her zaman daha yüksek (düşük iskonto)
    assert r_wide.per_share_value > r_none.per_share_value
    # Warning transparency
    assert any("wacc_moat_adjusted" in w for w in r_wide.warnings)


def test_moat_wacc_discount_medium_50bps():
    from vi.valuation.dcf import compute_dcf
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.05, cap_years=8,
        terminal_growth=0.025, wacc=0.08,
        net_debt=0.0, diluted_shares=10.0,
        moat_tier="medium",
    )
    r = compute_dcf(a)
    assert r.assumptions.wacc == pytest.approx(0.075, abs=1e-6)


def test_moat_wacc_discount_narrow_is_neutral():
    from vi.valuation.dcf import compute_dcf
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.05, cap_years=8,
        terminal_growth=0.025, wacc=0.08,
        net_debt=0.0, diluted_shares=10.0,
        moat_tier="narrow",
    )
    r = compute_dcf(a)
    assert r.assumptions.wacc == pytest.approx(0.08, abs=1e-6)
    # Narrow değişiklik sıfır — warning'e eklenme
    assert not any("wacc_moat_adjusted" in w for w in r.warnings)


def test_moat_wacc_premium_none_adds_50bps():
    from vi.valuation.dcf import compute_dcf
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.05, cap_years=8,
        terminal_growth=0.025, wacc=0.08,
        net_debt=0.0, diluted_shares=10.0,
        moat_tier="none",
    )
    r = compute_dcf(a)
    # none → WACC 0.08 + 0.005 = 0.085
    assert r.assumptions.wacc == pytest.approx(0.085, abs=1e-6)


def test_moat_wacc_adjustment_affects_guardrails():
    """Moat WACC adjust edildikten sonra GUARDRAIL A (min spread) adjusted üzerinden çalışır."""
    from vi.valuation.dcf import compute_dcf
    # WACC 0.045, wide → 0.035. Terminal 0.025 → spread 0.01 → guardrail tetiklenir
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.02, cap_years=8,
        terminal_growth=0.025, wacc=0.045,
        net_debt=0.0, diluted_shares=10.0,
        moat_tier="wide",
    )
    r = compute_dcf(a)
    assert r.assumptions.wacc == pytest.approx(0.035, abs=1e-6)
    # Adjusted WACC - terminal < 0.025 → terminal aşağı çekilmeli
    assert r.assumptions.terminal_growth < 0.025
    assert any("wacc_moat_adjusted" in w for w in r.warnings)
    assert any("terminal_growth_adjusted" in w for w in r.warnings)


def test_moat_wacc_no_effect_when_moat_tier_none_field():
    """moat_tier=None (default) → hiçbir değişiklik (backward compat)."""
    from vi.valuation.dcf import compute_dcf
    a = DCFAssumptions(
        base_fcf=100.0, initial_growth_rate=0.05, cap_years=8,
        terminal_growth=0.025, wacc=0.08,
        net_debt=0.0, diluted_shares=10.0,
        # moat_tier default None
    )
    r = compute_dcf(a)
    assert r.assumptions.wacc == 0.08
    assert not any("wacc_moat_adjusted" in w for w in r.warnings)
