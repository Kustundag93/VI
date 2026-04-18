"""Tek kaynak threshold tanımları — Stage A/B/C + Decision + Evidence.

Bu modül tüm sabitlerin **tek authoritative kaynağıdır**. Mevcut modüller
(stage_a, stage_b, stage_c, evidence) bu dataclass'lardan re-export eder;
backward-compatible — eski `from vi.layer1.stage_a import MIN_PIOTROSKI`
import'ları çalışmaya devam eder.

JSON override (opsiyonel):
    data/calibration/thresholds.json dosyası varsa `load_overrides()` ile
    okunup default'ların üzerine yazılır. Şema dataclass isimleriyle aynı:
        {"stage_a": {"min_piotroski": 6}, "decision": {"proposal_min_piotroski": 8}}

Faz F0 notu: Bu dosya SADECE sabitleri taşır. Kalibrasyon mantığı yok;
F4'te sector_roic_spread JSON'dan okunacak yapı hazır.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)


# --- Stage A (hard binary filters) ------------------------------------------

# GICS sektörleri: hariç tutulanlar
_DEFAULT_EXCLUDED_SECTORS: tuple[str, ...] = (
    "Financials", "Utilities", "Real Estate",
)

# Sector-stratified ROIC > (WACC + spread) threshold.
# Defaults konservatif tutulmuştur — ampirik veri `data/reports/sector_roic_*.md`.
# Data-driven öneri: `scripts/sector_roic_study.py --export-suggested-json`
# sonrası `data/calibration/thresholds_suggested.json` → `thresholds.json` rename.
#
# F4 base rate çalışması (2026-04-17, N=358 spread-olan şirket):
#   - Consumer Staples median=5.83% (current 0% çok gevşek)
#   - Consumer Discretionary median=18.99% (capital-light outlier'lar)
#   - IT/HC median 4-8% (current 2% makul)
#   - Energy median 10.5% (current 0.5% çok gevşek)
#   - Detay: data/reports/sector_roic_2026-04-17.md
_DEFAULT_SECTOR_ROIC_SPREAD: dict[str, float] = {
    # Tech/Growth: ROIC > WACC + 200 bps
    "Information Technology": 0.02,
    "Health Care": 0.02,
    "Communication Services": 0.02,
    "Consumer Discretionary": 0.02,
    # Defensive: ROIC >= WACC (steady quality)
    "Consumer Staples": 0.00,
    # Cyclical: ROIC > WACC + 50 bps (volatility buffer)
    "Energy": 0.005,
    "Materials": 0.005,
    "Industrials": 0.005,
}


@dataclass(frozen=True)
class StageAThresholds:
    """Stage A hard filter parametreleri."""
    min_piotroski: int = 5
    min_cfo_ni_ratio: float = 0.85
    roic_lookback_years: int = 3
    event_window_years: int = 2
    fallback_wacc: float = 0.10
    excluded_sectors: tuple[str, ...] = _DEFAULT_EXCLUDED_SECTORS
    sector_roic_spread: dict[str, float] = field(
        default_factory=lambda: dict(_DEFAULT_SECTOR_ROIC_SPREAD)
    )


# --- Stage B (5-dim composite) ----------------------------------------------

_DEFAULT_DIMENSION_WEIGHTS: dict[str, float] = {
    "ucuzluk": 0.25,
    "kalite": 0.25,
    "finansal_saglik": 0.20,
    "momentum": 0.15,
    "anti_trap": 0.15,
}

_DEFAULT_INVERT_METRICS: frozenset[str] = frozenset({"net_debt_to_ebitda"})


@dataclass(frozen=True)
class StageBThresholds:
    """Stage B composite scoring parametreleri."""
    dimension_weights: dict[str, float] = field(
        default_factory=lambda: dict(_DEFAULT_DIMENSION_WEIGHTS)
    )
    invert_metrics: frozenset[str] = _DEFAULT_INVERT_METRICS
    min_sector_size: int = 5


# --- Stage C (anti-trap) ----------------------------------------------------

@dataclass(frozen=True)
class StageCThresholds:
    """Stage C anti-trap check parametreleri."""
    beneish_pass: float = -1.49          # M <= -1.49 geçer
    red_flag_max_allowed: int = 2        # count <= 2 geçer
    mgmt_quick_pass_ratio: float = 0.60  # >= %60 check geçmeli
    cfo_ni_min: float = 0.85
    margin_cv_max: float = 0.15
    annualized_dilution_max: float = 0.03


# --- Evidence (red flag kontrolü) ------------------------------------------

# Sektör bazlı 5.02 exec-departure frequency eşiği.
# Kaynak: scripts/base_rate_study.py (2026-04-17, window=2y, N=503).
# Değer = round(p95) → ~%5 false positive rate per sector.
# Finansallar/Utilities/Real Estate universe dışı ama referans amaçlı eklendi.
_DEFAULT_SECTOR_EXEC_FREQ: dict[str, int] = {
    "Communication Services": 11,
    "Consumer Discretionary": 9,
    "Consumer Staples": 10,
    "Energy": 7,
    "Financials": 11,
    "Health Care": 10,
    "Industrials": 9,
    "Information Technology": 9,
    "Materials": 9,
    "Real Estate": 11,
    "Utilities": 8,
}


@dataclass(frozen=True)
class EvidenceThresholds:
    """Red flag / trend-based kontrol parametreleri.

    `exec_departure_freq_threshold` F1 base rate study (2026-04-17)
    sonucuna göre kalibre edildi: overall p95 = 10. Daha önce 3'tü
    (p20-p25 civarı — %75 false positive).
    """
    exec_departure_freq_threshold: int = 10  # global p95 — ~%5 FP
    sector_exec_departure_freq_threshold: dict[str, int] = field(
        default_factory=lambda: dict(_DEFAULT_SECTOR_EXEC_FREQ)
    )
    cfo_ni_min: float = 0.85
    dso_rising_threshold: float = 0.20      # >%20 artış → flag
    inventory_rising_threshold: float = 0.20
    beneish_flag_threshold: float = -1.49   # M > -1.49 → flag
    # Severity cutoffs
    severity_concerning_min: int = 3        # 3-4 flag = concerning
    severity_toxic_min: int = 5             # >=5 flag = toxic

    def exec_freq_for(self, sector: Optional[str]) -> int:
        """Sektör-aware exec departure eşiği. Yoksa global değere düşer."""
        if sector and sector in self.sector_exec_departure_freq_threshold:
            return self.sector_exec_departure_freq_threshold[sector]
        return self.exec_departure_freq_threshold


# --- Decision (pozisyon önerisi / quality gate) -----------------------------

@dataclass(frozen=True)
class DecisionThresholds:
    """Scripts katmanı override'ları — proposal quality gate."""
    proposal_min_piotroski: int = 7    # scripts/propose_positions.py threshold
    min_mos: float = 0.15              # proposal MoS lower bound
    max_mos: float = 0.60              # proposal MoS upper bound
    min_conviction: int = 4            # min conviction (1-10 scale)
    # Weekly report categorization (sweet spot)
    weekly_report_min_mos: float = 0.10
    weekly_report_max_mos: float = 0.45


# --- Composite + loader -----------------------------------------------------

@dataclass(frozen=True)
class Thresholds:
    """Tüm threshold grupları — tek kök dataclass."""
    stage_a: StageAThresholds = field(default_factory=StageAThresholds)
    stage_b: StageBThresholds = field(default_factory=StageBThresholds)
    stage_c: StageCThresholds = field(default_factory=StageCThresholds)
    evidence: EvidenceThresholds = field(default_factory=EvidenceThresholds)
    decision: DecisionThresholds = field(default_factory=DecisionThresholds)


def _apply_overrides(base, overrides: dict):
    """Dataclass üzerine dict override uygular. Bilinmeyen key'leri görmezden gelir."""
    valid_fields = {f.name for f in fields(base)}
    clean = {k: v for k, v in overrides.items() if k in valid_fields}
    if not clean:
        return base
    return replace(base, **clean)


def load_thresholds(override_path: Optional[Path] = None) -> Thresholds:
    """Thresholds'u default + opsiyonel JSON override ile yükle.

    override_path=None → `data/calibration/thresholds.json` (varsa) denenir.
    Dosya yoksa default'lar dönülür (silent).
    """
    base = Thresholds()

    if override_path is None:
        from vi.config import DATA_DIR
        override_path = DATA_DIR / "calibration" / "thresholds.json"

    if not override_path.exists():
        return base

    try:
        data = json.loads(override_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("Thresholds override okunamadı (%s): %s", override_path, exc)
        return base

    if not isinstance(data, dict):
        log.warning("Thresholds override JSON root dict değil: %s", override_path)
        return base

    return Thresholds(
        stage_a=_apply_overrides(base.stage_a, data.get("stage_a", {})),
        stage_b=_apply_overrides(base.stage_b, data.get("stage_b", {})),
        stage_c=_apply_overrides(base.stage_c, data.get("stage_c", {})),
        evidence=_apply_overrides(base.evidence, data.get("evidence", {})),
        decision=_apply_overrides(base.decision, data.get("decision", {})),
    )


# Module-level singleton — import-time yükleme (override varsa otomatik uygular)
DEFAULT: Thresholds = load_thresholds()
DEFAULT_STAGE_A: StageAThresholds = DEFAULT.stage_a
DEFAULT_STAGE_B: StageBThresholds = DEFAULT.stage_b
DEFAULT_STAGE_C: StageCThresholds = DEFAULT.stage_c
DEFAULT_EVIDENCE: EvidenceThresholds = DEFAULT.evidence
DEFAULT_DECISION: DecisionThresholds = DEFAULT.decision
