"""vi.config.thresholds — default değerler, JSON override, re-export bütünlüğü."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from vi.config.thresholds import (
    DEFAULT_DECISION, DEFAULT_EVIDENCE, DEFAULT_STAGE_A, DEFAULT_STAGE_B,
    DEFAULT_STAGE_C, Thresholds, load_thresholds,
)


# --- Default değer sabitleri (spec pin) --------------------------------------

def test_stage_a_defaults():
    a = DEFAULT_STAGE_A
    assert a.min_piotroski == 5
    assert a.min_cfo_ni_ratio == 0.85
    assert a.roic_lookback_years == 3
    assert a.event_window_years == 2
    assert a.fallback_wacc == 0.10
    assert a.excluded_sectors == ("Financials", "Utilities", "Real Estate")
    # Sector spread'ler (F4 kalibrasyonuna kadar hardcoded)
    assert a.sector_roic_spread["Information Technology"] == 0.02
    assert a.sector_roic_spread["Consumer Staples"] == 0.00
    assert a.sector_roic_spread["Industrials"] == 0.005


def test_stage_b_defaults():
    b = DEFAULT_STAGE_B
    assert b.dimension_weights == {
        "ucuzluk": 0.25, "kalite": 0.25, "finansal_saglik": 0.20,
        "momentum": 0.15, "anti_trap": 0.15,
    }
    assert sum(b.dimension_weights.values()) == pytest.approx(1.0)
    assert b.invert_metrics == frozenset({"net_debt_to_ebitda"})
    assert b.min_sector_size == 5


def test_stage_c_defaults():
    c = DEFAULT_STAGE_C
    assert c.beneish_pass == -1.49
    assert c.red_flag_max_allowed == 2
    assert c.mgmt_quick_pass_ratio == 0.60
    assert c.cfo_ni_min == 0.85
    assert c.margin_cv_max == 0.15
    assert c.annualized_dilution_max == 0.03


def test_evidence_defaults():
    e = DEFAULT_EVIDENCE
    # F3 kalibrasyon: 3 → 10 (base rate study 2026-04-17, overall p95 ≈ 10)
    assert e.exec_departure_freq_threshold == 10
    assert e.cfo_ni_min == 0.85
    assert e.dso_rising_threshold == 0.20
    assert e.inventory_rising_threshold == 0.20
    assert e.beneish_flag_threshold == -1.49
    assert e.severity_concerning_min == 3
    assert e.severity_toxic_min == 5


def test_evidence_sector_exec_freq_defaults():
    """Sektör-aware eşikler — round(p95) base_rate_study 2026-04-17."""
    e = DEFAULT_EVIDENCE
    d = e.sector_exec_departure_freq_threshold
    assert d["Energy"] == 7           # en düşük (energy concentrated ops)
    assert d["Information Technology"] == 9
    assert d["Health Care"] == 10
    assert d["Communication Services"] == 11


def test_evidence_exec_freq_for_helper():
    """exec_freq_for: bilinen sektör dict'ten, bilinmeyen global'e düşer."""
    e = DEFAULT_EVIDENCE
    assert e.exec_freq_for("Energy") == 7
    assert e.exec_freq_for("Information Technology") == 9
    assert e.exec_freq_for("Uyduruk Sektör") == e.exec_departure_freq_threshold
    assert e.exec_freq_for(None) == e.exec_departure_freq_threshold


def test_decision_defaults():
    d = DEFAULT_DECISION
    assert d.proposal_min_piotroski == 7
    # Proposal quality gate
    assert d.min_mos == 0.15
    assert d.max_mos == 0.60
    assert d.min_conviction == 4
    # Weekly report sweet spot
    assert d.weekly_report_min_mos == 0.10
    assert d.weekly_report_max_mos == 0.45


# --- Re-export bütünlüğü (backward-compat garantisi) -------------------------

def test_stage_a_reexport_identical():
    """stage_a.py içindeki sabitler DEFAULT_STAGE_A ile bire bir eşleşmeli."""
    from vi.layer1 import stage_a
    assert stage_a.MIN_PIOTROSKI == DEFAULT_STAGE_A.min_piotroski
    assert stage_a.MIN_CFO_NI_RATIO == DEFAULT_STAGE_A.min_cfo_ni_ratio
    assert stage_a.ROIC_LOOKBACK_YEARS == DEFAULT_STAGE_A.roic_lookback_years
    assert stage_a.EVENT_WINDOW_YEARS == DEFAULT_STAGE_A.event_window_years
    assert stage_a.DEFAULT_WACC_FALLBACK == DEFAULT_STAGE_A.fallback_wacc
    assert stage_a.EXCLUDED_SECTORS == DEFAULT_STAGE_A.excluded_sectors
    assert stage_a.SECTOR_ROIC_SPREAD == DEFAULT_STAGE_A.sector_roic_spread


def test_stage_b_reexport_identical():
    from vi.layer1 import stage_b
    assert stage_b.DIMENSION_WEIGHTS == DEFAULT_STAGE_B.dimension_weights
    assert stage_b._INVERT_METRICS == DEFAULT_STAGE_B.invert_metrics
    assert stage_b.DEFAULT_MIN_SECTOR_SIZE == DEFAULT_STAGE_B.min_sector_size


def test_stage_c_reexport_identical():
    from vi.layer1 import stage_c
    assert stage_c.BENEISH_PASS_THRESHOLD == DEFAULT_STAGE_C.beneish_pass
    assert stage_c.RED_FLAG_MAX_ALLOWED == DEFAULT_STAGE_C.red_flag_max_allowed
    assert stage_c.MGMT_QUICK_PASS_RATIO == DEFAULT_STAGE_C.mgmt_quick_pass_ratio
    assert stage_c.CFO_NI_MIN == DEFAULT_STAGE_C.cfo_ni_min
    assert stage_c.MARGIN_CV_MAX == DEFAULT_STAGE_C.margin_cv_max
    assert stage_c.ANNUALIZED_DILUTION_MAX == DEFAULT_STAGE_C.annualized_dilution_max


# --- JSON override yükleme ---------------------------------------------------

def test_load_thresholds_no_file_returns_defaults(tmp_path):
    missing = tmp_path / "thresholds.json"
    result = load_thresholds(override_path=missing)
    assert isinstance(result, Thresholds)
    assert result.stage_a.min_piotroski == 5
    assert result.decision.proposal_min_piotroski == 7


def test_load_thresholds_partial_override(tmp_path):
    override = tmp_path / "thresholds.json"
    override.write_text(json.dumps({
        "stage_a": {"min_piotroski": 6, "fallback_wacc": 0.12},
        "decision": {"proposal_min_piotroski": 8},
    }), encoding="utf-8")

    result = load_thresholds(override_path=override)
    # Override'lananlar
    assert result.stage_a.min_piotroski == 6
    assert result.stage_a.fallback_wacc == 0.12
    assert result.decision.proposal_min_piotroski == 8
    # Dokunulmamışlar default
    assert result.stage_a.min_cfo_ni_ratio == 0.85
    assert result.stage_b.min_sector_size == 5
    assert result.stage_c.beneish_pass == -1.49


def test_load_thresholds_bad_json_returns_defaults(tmp_path):
    override = tmp_path / "thresholds.json"
    override.write_text("{not valid json", encoding="utf-8")
    result = load_thresholds(override_path=override)
    assert result.stage_a.min_piotroski == 5


def test_load_thresholds_non_dict_root_returns_defaults(tmp_path):
    override = tmp_path / "thresholds.json"
    override.write_text(json.dumps(["array", "not", "dict"]), encoding="utf-8")
    result = load_thresholds(override_path=override)
    assert result.stage_a.min_piotroski == 5


def test_load_thresholds_unknown_field_ignored(tmp_path):
    """Bilinmeyen key'ler silent ignore — forward-compat."""
    override = tmp_path / "thresholds.json"
    override.write_text(json.dumps({
        "stage_a": {"min_piotroski": 6, "nonexistent_field": "garbage"},
    }), encoding="utf-8")
    result = load_thresholds(override_path=override)
    assert result.stage_a.min_piotroski == 6


# --- Dataclass frozen garanti (immutability) --------------------------------

def test_thresholds_are_frozen():
    """Frozen dataclass — yanlışlıkla mutation yapamayız."""
    with pytest.raises(Exception):  # dataclasses.FrozenInstanceError
        DEFAULT_STAGE_A.min_piotroski = 99  # type: ignore[misc]


# --- Script consistency (config senkronizasyonu) ------

def test_propose_positions_uses_config():
    """scripts/propose_positions.py config'den threshold'ları çekmeli."""
    propose_path = Path(__file__).resolve().parents[1] / "scripts" / "propose_positions.py"
    assert propose_path.exists(), f"propose_positions.py bulunamadı: {propose_path}"

    src = propose_path.read_text("utf-8")
    # Config'den çeken import'lar olmalı
    assert "DEFAULT_DECISION.min_mos" in src, "propose_positions: min_mos config'den"
    assert "DEFAULT_DECISION.max_mos" in src, "propose_positions: max_mos config'den"
    assert "DEFAULT_DECISION.min_conviction" in src, "propose_positions: min_conviction config'den"


def test_weekly_report_uses_config():
    """scripts/weekly_report.py config'den MoS threshold'larını çekmeli."""
    report_path = Path(__file__).resolve().parents[1] / "scripts" / "weekly_report.py"
    assert report_path.exists(), f"weekly_report.py bulunamadı: {report_path}"

    src = report_path.read_text("utf-8")
    # Config'den çeken import'lar olmalı
    assert "DEFAULT_DECISION.weekly_report_min_mos" in src, "weekly_report: min_mos config'den"
    assert "DEFAULT_DECISION.weekly_report_max_mos" in src, "weekly_report: max_mos config'den"
