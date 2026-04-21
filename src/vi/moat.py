"""Moat assessment — Porter 5 + Helmer 7 Powers (spec Philosophy Layer 2b).

Python yalnızca: schema + validasyon + persistence + deterministik evidence helper'ları.
Agent (Claude): qualitative değerlendirme + tier tayini + evidence narrative.

Tier rules (Helmer-driven):
  wide:   2+ strong powers (benefit>=4 AND barrier>=4) → CAP 15 yıl
  medium: 1 strong veya 3+ moderate (>=3/>=3)          → CAP 8  yıl
  narrow: 1-2 moderate veya herhangi bir signal >= 3   → CAP 4  yıl
  none:   hiçbir güç >= 3                              → CAP 0  yıl
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from statistics import mean, stdev
from typing import Optional


PORTER_FORCES: tuple[str, ...] = (
    "new_entrants", "supplier_power", "buyer_power", "substitute_threat", "rivalry",
)

HELMER_POWERS: tuple[str, ...] = (
    "scale_economies", "network_economies", "counter_positioning",
    "switching_costs", "branding", "cornered_resource", "process_power",
)

TIERS: tuple[str, ...] = ("wide", "medium", "narrow", "none")


# ─────────────────────────── schema ────────────────────────────

def _validate_1_to_5(name: str, value: int) -> None:
    if not isinstance(value, int) or not (1 <= value <= 5):
        raise ValueError(f"{name} must be int 1-5, got {value!r}")


@dataclass
class PowerScore:
    """Helmer power için benefit + barrier çifti."""
    benefit: int
    barrier: int
    notes: str = ""

    def __post_init__(self) -> None:
        _validate_1_to_5("benefit", self.benefit)
        _validate_1_to_5("barrier", self.barrier)

    @property
    def is_strong(self) -> bool:
        return self.benefit >= 4 and self.barrier >= 4

    @property
    def is_moderate(self) -> bool:
        return self.benefit >= 3 and self.barrier >= 3


@dataclass
class PorterAssessment:
    new_entrants: int
    supplier_power: int
    buyer_power: int
    substitute_threat: int
    rivalry: int
    notes: str = ""

    def __post_init__(self) -> None:
        for name in PORTER_FORCES:
            _validate_1_to_5(name, getattr(self, name))

    @property
    def total(self) -> int:
        return sum(getattr(self, f) for f in PORTER_FORCES)

    @property
    def industry_difficulty(self) -> str:
        t = self.total
        if t >= 18:
            return "hard"
        if t >= 12:
            return "moderate"
        return "easy"

    def to_dict(self) -> dict[str, int | str]:
        d: dict[str, int | str] = {name: getattr(self, name) for name in PORTER_FORCES}
        if self.notes:
            d["notes"] = self.notes
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "PorterAssessment":
        return cls(
            new_entrants=int(d["new_entrants"]),
            supplier_power=int(d["supplier_power"]),
            buyer_power=int(d["buyer_power"]),
            substitute_threat=int(d["substitute_threat"]),
            rivalry=int(d["rivalry"]),
            notes=str(d.get("notes", "")),
        )


@dataclass
class HelmerAssessment:
    scale_economies: PowerScore
    network_economies: PowerScore
    counter_positioning: PowerScore
    switching_costs: PowerScore
    branding: PowerScore
    cornered_resource: PowerScore
    process_power: PowerScore

    def powers(self) -> dict[str, PowerScore]:
        return {name: getattr(self, name) for name in HELMER_POWERS}

    def strong_powers(self) -> list[str]:
        return [name for name, p in self.powers().items() if p.is_strong]

    def moderate_powers(self) -> list[str]:
        return [name for name, p in self.powers().items() if p.is_moderate]

    def to_dict(self) -> dict[str, dict]:
        return {
            name: {"benefit": p.benefit, "barrier": p.barrier, "notes": p.notes}
            for name, p in self.powers().items()
        }

    @classmethod
    def from_dict(cls, d: dict) -> "HelmerAssessment":
        kwargs = {}
        for name in HELMER_POWERS:
            raw = d.get(name, {})
            kwargs[name] = PowerScore(
                benefit=int(raw.get("benefit", 1)),
                barrier=int(raw.get("barrier", 1)),
                notes=str(raw.get("notes", "")),
            )
        return cls(**kwargs)


@dataclass
class MoatAssessment:
    ticker: str
    assessment_date: str         # ISO yyyy-mm-dd
    porter: PorterAssessment
    helmer: HelmerAssessment
    tier: str                    # wide | medium | narrow | none
    cap_years: int               # DCF fade için
    evidence: str = ""
    assessed_by: str = "claude_code"
    confidence: float = 0.5      # 0-1 subjective

    def __post_init__(self) -> None:
        if self.tier not in TIERS:
            raise ValueError(f"tier must be one of {TIERS}, got {self.tier!r}")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"confidence must be 0-1, got {self.confidence}")


# ─────────────────────────── tier derivation ────────────────────────────

def derive_moat_tier(helmer: HelmerAssessment) -> tuple[str, int]:
    """Helmer 7 Powers → (tier_label, cap_years).

    Porter bilgisel kalır — tier'ı doğrudan etkilemez.
    """
    from vi.valuation.dcf import MOAT_CAP_YEARS

    strong = len(helmer.strong_powers())
    moderate = len(helmer.moderate_powers())

    if strong >= 2:
        tier = "wide"
    elif strong == 1 or moderate >= 3:
        tier = "medium"
    elif moderate >= 1:
        tier = "narrow"
    else:
        has_any_signal = any(
            max(p.benefit, p.barrier) >= 3 for p in helmer.powers().values()
        )
        tier = "narrow" if has_any_signal else "none"

    return tier, MOAT_CAP_YEARS[tier]


# ─────────────────────────── persistence ────────────────────────────

def save_moat_assessment(
    conn: sqlite3.Connection, assessment: MoatAssessment, *, commit: bool = True,
) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO moat_assessments
            (ticker, assessment_date,
             porter_scores, porter_total, porter_difficulty,
             helmer_scores, strong_powers_count, moderate_powers_count,
             moat_tier, cap_years, evidence, assessed_by, confidence)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            assessment.ticker.upper(), assessment.assessment_date,
            json.dumps(assessment.porter.to_dict()),
            assessment.porter.total, assessment.porter.industry_difficulty,
            json.dumps(assessment.helmer.to_dict()),
            len(assessment.helmer.strong_powers()),
            len(assessment.helmer.moderate_powers()),
            assessment.tier, assessment.cap_years,
            assessment.evidence, assessment.assessed_by, assessment.confidence,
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
    conn: sqlite3.Connection, ticker: str, assessment_date: str,
) -> Optional[MoatAssessment]:
    row = conn.execute(
        """SELECT * FROM moat_assessments
           WHERE ticker = ? AND assessment_date = ?""",
        (ticker.upper(), assessment_date),
    ).fetchone()
    return _row_to_assessment(row) if row else None


def get_latest_moat_assessment(
    conn: sqlite3.Connection, ticker: str,
) -> Optional[MoatAssessment]:
    row = conn.execute(
        """SELECT * FROM moat_assessments
           WHERE ticker = ?
           ORDER BY assessment_date DESC LIMIT 1""",
        (ticker.upper(),),
    ).fetchone()
    return _row_to_assessment(row) if row else None


# ─────────── Auto moat tier — kantitatif heuristic (Ders 2 / 2.3) ──────────
# Buffett'ın kantitatif moat göstergeleri:
#   1) ROIC > WACC durability (5 yıl üst üste)
#   2) Gross margin stability (CV düşük → pricing power)
#   3) Share count disiplin (buyback = capital allocation kalitesi)
#   4) Compounder signal (capital-returning / capital-light)
# Bu 4 sinyalden 0-7 arası skor üretilir; skor → tier eşlemesi:
#
#   score ≥ 5  → wide     (güçlü sinyal kümesi)
#   score 3-4  → medium
#   score 1-2  → narrow
#   score 0    → none

_AUTO_MOAT_WIDE_THRESHOLD: int = 5
_AUTO_MOAT_MEDIUM_THRESHOLD: int = 3
_AUTO_MOAT_NARROW_THRESHOLD: int = 1


def _auto_moat_score_to_tier(score: float) -> str:
    """0-7 arası skor → tier label."""
    if score >= _AUTO_MOAT_WIDE_THRESHOLD:
        return "wide"
    if score >= _AUTO_MOAT_MEDIUM_THRESHOLD:
        return "medium"
    if score >= _AUTO_MOAT_NARROW_THRESHOLD:
        return "narrow"
    return "none"


def derive_auto_moat_tier(
    conn: sqlite3.Connection, ticker: str,
) -> Optional[tuple[str, int]]:
    """Kantitatif sinyallerden otomatik moat tier tahmini.

    Returns: (tier_label, score) — veri yetersizse None.

    Deterministik. company_metrics ve fundamentals tabanlı; agent tarafı
    çalışmasına gerek yok. Manuel moat_assessments varsa o öncelikli
    (get_moat_tier bu hiyerarşiyi uygular).
    """
    score = 0
    signals_count = 0  # kaç sinyalden veri okuyabildik

    # 1) ROIC > WACC durability
    roic_dur = get_roic_durability(conn, ticker, n_years=5)
    if roic_dur.get("years_analyzed", 0) >= 3:
        signals_count += 1
        above = roic_dur.get("years_above_wacc", 0)
        analyzed = roic_dur["years_analyzed"]
        if analyzed >= 5 and above >= 5:
            score += 2
        elif above >= 4:
            score += 1

    # 2) Gross margin stability (CV düşük = pricing power)
    margin = get_gross_margin_stability(conn, ticker, n_years=5)
    cv = margin.get("cv")
    if cv is not None:
        signals_count += 1
        if cv < 0.03:
            score += 2
        elif cv < 0.05:
            score += 1

    # 3) Share count disiplin — kademeli skor (Ders 7/7.1)
    # Eski eşik `-%0.5` çok sıkıydı: MSFT gibi -%0.47 ile ucundan kaçan
    # wide moat compounder'lar haksız cezalandırıldı. Kademeli skor her
    # buyback seviyesi için adil puan verir.
    share = get_share_count_change(conn, ticker, n_years=5)
    ann = share.get("annualized_pct")
    if ann is not None:
        signals_count += 1
        if ann <= -0.02:      # güçlü buyback (AAPL tipi ≥%2/yıl)
            score += 1.5
        elif ann <= -0.005:   # disiplinli buyback (%0.5-2 / yıl)
            score += 1
        elif ann < 0.0:       # hafif buyback (0 - %0.5 / yıl)
            score += 0.5

    # 4) Compounder signal (capital-returning / reinvestment / capital-light)
    row = conn.execute(
        """SELECT value FROM company_metrics
           WHERE ticker = ? AND metric_name = 'incremental_roic_signal'
           ORDER BY fiscal_year DESC LIMIT 1""",
        (ticker.upper(),),
    ).fetchone()
    if row is not None and row[0] is not None:
        signals_count += 1
        code = float(row[0])
        if code == 2.0:      # capital_returning (Buffett sınıfı)
            score += 2
        elif code == 1.5:    # reinvestment_compounder (Ders 7/7.3: MSFT/AMZN)
            score += 1.5
        elif code == 1.0:    # capital_light (See's Candies)
            score += 1

    # En az 2 sinyal okuyabildiysek karar ver; yoksa None (veri eksik)
    if signals_count < 2:
        return None

    return _auto_moat_score_to_tier(score), score


def get_moat_tier(
    conn: sqlite3.Connection, ticker: str, *, default: str = "medium",
) -> str:
    """Birleştirilmiş moat tier lookup.

    Hiyerarşi:
      1. moat_assessments tablosu (manual — agent Layer 2b'de değerlendirmiş)
      2. company_metrics.auto_moat_tier_score (otomatik — metrics runner yazar)
      3. default ('medium' — zarar vermeyen safe)

    `default='medium'` seçildi çünkü 'none' saldırgan (her şeyi penalize eder),
    'wide' hediye niteliğinde (her şeyi ödüllendirir). Medium nötr.
    """
    # 1. Manuel
    manual = get_latest_moat_assessment(conn, ticker)
    if manual is not None and manual.tier in TIERS:
        return manual.tier

    # 2. Otomatik (metrics runner'ın yazdığı)
    row = conn.execute(
        """SELECT value FROM company_metrics
           WHERE ticker = ? AND metric_name = 'auto_moat_tier_score'
           ORDER BY fiscal_year DESC LIMIT 1""",
        (ticker.upper(),),
    ).fetchone()
    if row is not None and row[0] is not None:
        return _auto_moat_score_to_tier(float(row[0]))

    # 3. Default
    return default


# ─────────────────────────── evidence helpers ────────────────────────────

def get_roic_durability(
    conn: sqlite3.Connection, ticker: str, *, n_years: int = 5,
) -> dict:
    """Son n_years'da ROIC > sektör WACC olan yıl sayısı + ortalama ROIC.

    Yüksek durability → sürdürülebilir rekabet avantajı → wide/medium moat.
    WACC Damodaran'dan, yoksa %10 fallback.
    """
    from vi.api import get_metric_series, get_sector_wacc

    ticker = ticker.upper()
    series = get_metric_series(conn, ticker, "roic_classical")
    if not series:
        return {
            "ticker": ticker, "years_analyzed": 0, "years_above_wacc": 0,
            "wacc_used": None, "mean_roic": None, "roic_values": {},
        }

    wacc = get_sector_wacc(conn, ticker)
    wacc_used = wacc if wacc is not None else 0.10
    wacc_source = "damodaran" if wacc is not None else "fallback"

    recent_years = sorted(series.keys(), reverse=True)[:n_years]
    above = sum(1 for y in recent_years if series[y] > wacc_used)
    roics = [series[y] for y in recent_years]

    return {
        "ticker": ticker,
        "years_analyzed": len(recent_years),
        "years_above_wacc": above,
        "wacc_used": wacc_used,
        "wacc_source": wacc_source,
        "mean_roic": mean(roics) if roics else None,
        "roic_values": {y: series[y] for y in recent_years},
    }


def get_gross_margin_stability(
    conn: sqlite3.Connection, ticker: str, *, n_years: int = 5,
) -> dict:
    """Margin CV (stdev/mean) — pricing power proxy.

    Primary: Gross margin = (revenue - cogs) / revenue
    Fallback (Ders 7/7.2): Payment networks (V, MA), bankalar, reit'ler
    standart cogs raporlamaz — gross margin null çıkar. Bu durumda
    **net margin (net_income/revenue)** fallback'ine düşer.

    `source` alanı 'gross' veya 'net_fallback' olarak hangi metrik
    kullanıldığını gösterir.
    """
    from vi.api import get_concept_series

    ticker = ticker.upper()
    revenue = get_concept_series(conn, ticker, "revenue")
    cogs = get_concept_series(conn, ticker, "cogs")
    common = sorted(set(revenue) & set(cogs), reverse=True)[:n_years]

    margins: dict[int, float] = {}
    source = "gross"
    for y in common:
        if revenue[y] > 0:
            margins[y] = (revenue[y] - cogs[y]) / revenue[y]

    # 7.2 Fallback: cogs yoksa veya gross margin yetersiz → net margin
    if len(margins) < 2:
        net_income = get_concept_series(conn, ticker, "net_income")
        common_ni = sorted(set(revenue) & set(net_income), reverse=True)[:n_years]
        fallback_margins: dict[int, float] = {}
        for y in common_ni:
            if revenue[y] > 0:
                fallback_margins[y] = net_income[y] / revenue[y]
        if len(fallback_margins) >= 2:
            margins = fallback_margins
            source = "net_fallback"

    if len(margins) < 2:
        return {
            "ticker": ticker, "years_analyzed": len(margins),
            "mean_margin": None, "stdev": None, "cv": None, "margins": margins,
            "source": None,
        }

    m = mean(margins.values())
    sd = stdev(margins.values())
    cv = sd / abs(m) if m != 0 else None
    return {
        "ticker": ticker,
        "years_analyzed": len(margins),
        "mean_margin": m, "stdev": sd, "cv": cv, "margins": margins,
        "source": source,
    }


def get_share_count_change(
    conn: sqlite3.Connection, ticker: str, *, n_years: int = 5,
) -> dict:
    """Diluted share count'un n_years'lık değişimi (negatif = buybacks).

    Not: Raw SEC share counts split-adjusted DEĞİL. Örn. NVDA 2024 10:1 split
    ham seride "+%900 dilution" gibi görünür. Bu fonksiyon vi.splits üzerinden
    split-adjusted serileri kullanır; splits tablosu boşsa (eski davranış)
    factor=1.0 olur ve sonuç raw ile aynıdır.
    """
    from vi.splits import get_adjusted_shares_series

    ticker = ticker.upper()
    shares = get_adjusted_shares_series(conn, ticker)
    years = sorted(shares.keys(), reverse=True)[:n_years]

    if len(years) < 2:
        return {
            "ticker": ticker, "years_analyzed": len(years), "pct_change": None,
        }

    latest = shares[years[0]]
    earliest = shares[years[-1]]
    pct = (latest - earliest) / earliest if earliest > 0 else None

    return {
        "ticker": ticker,
        "years_analyzed": len(years),
        "pct_change": pct,
        "annualized_pct": ((latest / earliest) ** (1 / (years[0] - years[-1])) - 1)
        if earliest > 0 and years[0] != years[-1] else None,
        "earliest_year": years[-1],
        "latest_year": years[0],
        "earliest_shares": earliest,
        "latest_shares": latest,
    }
