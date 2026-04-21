"""Management Quality — Thorndike capital allocation + Earnings forensics (spec Layer 2c).

Python: schema + validation + persistence + deterministik evidence helper'ları.
Agent (Claude): qualitative skor + tier tayini + narrative.

Tier (red flag öncelikli, sonra normalize skor = (cap_alloc + earn_qual) / 65):
  toxic:      red_flags >= 5                  (universe dışı)
  concerning: red_flags 3-4 veya score <50%   (pozisyon açılmaz)
  adequate:   50-65%
  good:       65-80%
  excellent:  >=80% ve red_flags <= 1
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


CAP_ALLOC_FIELDS: tuple[str, ...] = (
    "buyback_quality", "ma_track_record", "incremental_roic_vs_wacc",
    "dividend_policy", "share_count_discipline",
)

EARN_QUAL_FIELDS: tuple[str, ...] = (
    "cfo_ni_ratio", "dso_trend", "inventory_days_trend",
    "capitalization_discipline", "q4_surprise_pattern",
    "beneish_m_score_check", "policy_changes", "auditor_stability",
)

TIERS: tuple[str, ...] = ("excellent", "good", "adequate", "concerning", "toxic")

EXCELLENT_MIN: float = 0.80
GOOD_MIN: float = 0.65
ADEQUATE_MIN: float = 0.50


# ─────────────────────────── schema ────────────────────────────

def _validate_1_to_5(name: str, value: int) -> None:
    if not isinstance(value, int) or not (1 <= value <= 5):
        raise ValueError(f"{name} must be int 1-5, got {value!r}")


@dataclass
class CapitalAllocationScore:
    buyback_quality: int
    ma_track_record: int
    incremental_roic_vs_wacc: int
    dividend_policy: int
    share_count_discipline: int
    notes: str = ""

    def __post_init__(self) -> None:
        for f in CAP_ALLOC_FIELDS:
            _validate_1_to_5(f, getattr(self, f))

    @property
    def total(self) -> int:
        return sum(getattr(self, f) for f in CAP_ALLOC_FIELDS)

    def to_dict(self) -> dict:
        d: dict = {f: getattr(self, f) for f in CAP_ALLOC_FIELDS}
        if self.notes:
            d["notes"] = self.notes
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "CapitalAllocationScore":
        return cls(
            **{f: int(d[f]) for f in CAP_ALLOC_FIELDS},
            notes=str(d.get("notes", "")),
        )


@dataclass
class EarningsQualityScore:
    cfo_ni_ratio: int
    dso_trend: int
    inventory_days_trend: int
    capitalization_discipline: int
    q4_surprise_pattern: int
    beneish_m_score_check: int
    policy_changes: int
    auditor_stability: int
    notes: str = ""

    def __post_init__(self) -> None:
        for f in EARN_QUAL_FIELDS:
            _validate_1_to_5(f, getattr(self, f))

    @property
    def total(self) -> int:
        return sum(getattr(self, f) for f in EARN_QUAL_FIELDS)

    def to_dict(self) -> dict:
        d: dict = {f: getattr(self, f) for f in EARN_QUAL_FIELDS}
        if self.notes:
            d["notes"] = self.notes
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "EarningsQualityScore":
        return cls(
            **{f: int(d[f]) for f in EARN_QUAL_FIELDS},
            notes=str(d.get("notes", "")),
        )


@dataclass
class RedFlagCluster:
    flags: list[str]

    @property
    def count(self) -> int:
        return len(self.flags)

    @property
    def severity(self) -> str:
        if self.count >= 5:
            return "toxic"
        if self.count >= 3:
            return "concerning"
        return "clean"


@dataclass
class ManagementAssessment:
    ticker: str
    assessment_date: str
    capital_allocation: CapitalAllocationScore
    earnings_quality: EarningsQualityScore
    red_flags: RedFlagCluster
    tier: str
    evidence: str = ""
    assessed_by: str = "claude_code"
    confidence: float = 0.5

    def __post_init__(self) -> None:
        if self.tier not in TIERS:
            raise ValueError(f"tier must be one of {TIERS}, got {self.tier!r}")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"confidence must be 0-1, got {self.confidence}")


# ─────────────────────────── tier derivation ────────────────────────────

def derive_management_tier(
    cap_alloc: CapitalAllocationScore,
    earn_qual: EarningsQualityScore,
    red_flags: RedFlagCluster,
) -> str:
    """Red flag öncelikli, sonra normalize edilmiş quantitative skor."""
    if red_flags.severity == "toxic":
        return "toxic"
    if red_flags.severity == "concerning":
        return "concerning"

    score = (cap_alloc.total + earn_qual.total) / 65.0
    if score >= EXCELLENT_MIN and red_flags.count <= 1:
        return "excellent"
    if score >= GOOD_MIN:
        return "good"
    if score >= ADEQUATE_MIN:
        return "adequate"
    return "concerning"


# ─────────────────────────── persistence ────────────────────────────

def save_management_assessment(
    conn: sqlite3.Connection, a: ManagementAssessment, *, commit: bool = True,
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
            a.ticker.upper(), a.assessment_date,
            json.dumps(a.capital_allocation.to_dict()), a.capital_allocation.total,
            json.dumps(a.earnings_quality.to_dict()), a.earnings_quality.total,
            json.dumps(a.red_flags.flags), a.red_flags.count, a.red_flags.severity,
            a.tier, a.evidence, a.assessed_by, a.confidence,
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
    conn: sqlite3.Connection, ticker: str, assessment_date: str,
) -> Optional[ManagementAssessment]:
    row = conn.execute(
        """SELECT * FROM management_assessments
           WHERE ticker = ? AND assessment_date = ?""",
        (ticker.upper(), assessment_date),
    ).fetchone()
    return _row_to_assessment(row) if row else None


def get_latest_management_assessment(
    conn: sqlite3.Connection, ticker: str,
) -> Optional[ManagementAssessment]:
    row = conn.execute(
        """SELECT * FROM management_assessments
           WHERE ticker = ?
           ORDER BY assessment_date DESC LIMIT 1""",
        (ticker.upper(),),
    ).fetchone()
    return _row_to_assessment(row) if row else None


# ─────────────────────────── evidence helpers ────────────────────────────

def get_cfo_ni_ratio_3y(conn: sqlite3.Connection, ticker: str) -> dict:
    """CFO/NI ratio of sums son 3 FY. Spec eşiği: >= 0.85 sağlıklı."""
    from vi.api import get_concept_series

    ticker = ticker.upper()
    cfo_series = get_concept_series(conn, ticker, "cfo")
    ni_series = get_concept_series(conn, ticker, "net_income")
    common = sorted(set(cfo_series) & set(ni_series), reverse=True)[:3]
    if len(common) < 3:
        return {"ticker": ticker, "years": len(common), "ratio": None,
                "reason": "insufficient_years"}
    sum_cfo = sum(cfo_series[y] for y in common)
    sum_ni = sum(ni_series[y] for y in common)
    if sum_ni <= 0:
        return {"ticker": ticker, "years": 3, "ratio": None,
                "reason": "cumulative_ni_non_positive",
                "sum_cfo": sum_cfo, "sum_ni": sum_ni}
    return {
        "ticker": ticker, "years": 3, "ratio": sum_cfo / sum_ni,
        "sum_cfo": sum_cfo, "sum_ni": sum_ni, "years_used": common,
    }


def _days_trend(
    conn: sqlite3.Connection, ticker: str, numerator: str, denominator: str,
    n_years: int, value_key: str,
) -> dict:
    """Generic 'days' ratio trend: numerator / (denominator/365)."""
    from vi.api import get_concept_series

    ticker = ticker.upper()
    num = get_concept_series(conn, ticker, numerator)
    den = get_concept_series(conn, ticker, denominator)
    common = sorted(set(num) & set(den), reverse=True)[:n_years]
    if len(common) < 2:
        return {"ticker": ticker, "years": len(common),
                value_key: {}, "pct_change": None}

    vals: dict[int, float] = {
        y: num[y] / (den[y] / 365.0) for y in common if den[y] > 0
    }
    if len(vals) < 2:
        return {"ticker": ticker, "years": len(vals),
                value_key: vals, "pct_change": None}

    years_sorted = sorted(vals.keys())
    earliest = vals[years_sorted[0]]
    latest = vals[years_sorted[-1]]
    pct = (latest - earliest) / earliest if earliest > 0 else None
    return {
        "ticker": ticker,
        "years": len(vals),
        value_key: vals,
        "earliest_year": years_sorted[0],
        "latest_year": years_sorted[-1],
        "earliest_days": earliest,
        "latest_days": latest,
        "pct_change": pct,
    }


def get_dso_trend(
    conn: sqlite3.Connection, ticker: str, *, n_years: int = 5,
) -> dict:
    """DSO = AR / (Revenue/365). >20% artış → revenue kalitesi bozuluyor sinyali."""
    result = _days_trend(conn, ticker, "accounts_receivable", "revenue",
                         n_years, "dso_values")
    # Legacy compat: earliest_dso/latest_dso field adları
    if "earliest_days" in result:
        result["earliest_dso"] = result.pop("earliest_days")
        result["latest_dso"] = result.pop("latest_days")
    return result


def get_inventory_days_trend(
    conn: sqlite3.Connection, ticker: str, *, n_years: int = 5,
) -> dict:
    """Inventory days = Inventory / (COGS/365). Artış → stok satışı yakalayamıyor."""
    return _days_trend(conn, ticker, "inventory", "cogs", n_years, "values")


def get_incremental_roic(
    conn: sqlite3.Connection, ticker: str, *, n_years: int = 3,
    capital_light_threshold: float = 0.10,
) -> dict:
    """Incremental ROIC = ΔNOPAT / ΔInvested Capital over n years.

    Beş sınır durumunu ayrıştırır — her biri Buffett/Sleep literatüründe farklı sinyal:

    1. **Normal** (ΔIC > threshold × IC, incremental_ROIC ≤ %15):
       klasik "ek sermaye makul getiri üretiyor".
    2. **Reinvestment compounder** (Ders 7/7.3) (ΔIC > threshold × IC,
       incremental_ROIC > %15): şirket ağır reinvestment yapıyor AMA
       her ek dolar %15+ geri dönüyor (örn. MSFT cloud capex, AMZN AWS
       yatırımı). Buffett'ın en sevdiği yapı: "a business that can
       employ large amounts of incremental capital at very high rates".
    3. **Capital-light compounder** (0 < ΔIC ≤ threshold × IC): şirket
       neredeyse hiç yeni sermaye gerektirmiyor (örn. V, MA). Paydeş çok
       küçük olduğu için oran uçar, "capital_light_compounder" sinyali ver.
    4. **Capital-returning compounder** (ΔIC ≤ 0 + ΔNOPAT > 0): şirket
       sermayeyi aktif olarak iade ediyor (buyback + asset-light) ve kâr
       yine de artıyor (örn. AAPL). Buffett'ın aradığı en üst kalite.
    5. **Shrinking unprofitable** (ΔIC ≤ 0 + ΔNOPAT ≤ 0): gerçekten kötü —
       şirket küçülüyor ve kâr da düşüyor.

    capital_light_threshold: ΔIC / latest_IC oranı bu değerin altındaysa
    capital-light kabul edilir (default %10).

    Returns dict with "signal" field: 'normal' | 'reinvestment_compounder'
    | 'capital_light_compounder' | 'capital_returning_compounder'
    | 'shrinking_unprofitable'.
    """
    from vi.api import get_metric_series

    ticker = ticker.upper()
    nopat = get_metric_series(conn, ticker, "roic_nopat")
    ic = get_metric_series(conn, ticker, "roic_avg_ic")
    common = sorted(set(nopat) & set(ic), reverse=True)[:n_years]
    if len(common) < 2:
        return {"ticker": ticker, "years": len(common), "incremental_roic": None,
                "reason": "insufficient_years", "signal": "unknown"}

    years_sorted = sorted(common)
    earliest, latest = years_sorted[0], years_sorted[-1]
    d_nopat = nopat[latest] - nopat[earliest]
    d_ic = ic[latest] - ic[earliest]
    latest_ic = ic[latest]

    # Durum 3/4: ΔIC ≤ 0 — sermaye azalıyor
    if d_ic <= 0:
        if d_nopat > 0:
            # Capital-returning compounder: IC↓ & NOPAT↑ (AAPL tipi)
            return {
                "ticker": ticker, "years": len(common),
                "incremental_roic": None, "reason": "capital_returning_compounder",
                "signal": "capital_returning_compounder",
                "delta_nopat": d_nopat, "delta_ic": d_ic, "latest_ic": latest_ic,
                "period": f"{earliest}-{latest}",
            }
        # Durum 4: IC↓ & NOPAT↓ — gerçek negatif
        return {
            "ticker": ticker, "years": len(common),
            "incremental_roic": None, "reason": "shrinking_unprofitable",
            "signal": "shrinking_unprofitable",
            "delta_nopat": d_nopat, "delta_ic": d_ic, "latest_ic": latest_ic,
            "period": f"{earliest}-{latest}",
        }

    # Durum 2: Capital-light compounder — ΔIC pozitif ama çok küçük
    if latest_ic > 0 and (d_ic / latest_ic) < capital_light_threshold:
        return {
            "ticker": ticker, "years": len(common),
            "incremental_roic": None, "reason": "capital_light_compounder",
            "signal": "capital_light_compounder",
            "delta_nopat": d_nopat, "delta_ic": d_ic, "latest_ic": latest_ic,
            "delta_ic_pct_of_total": d_ic / latest_ic,
            "period": f"{earliest}-{latest}",
        }

    # Durum 1/2: Incremental ROIC hesapla, eşiğe göre ayrıştır
    incremental_roic = d_nopat / d_ic

    # 7.3 Reinvestment compounder: yüksek ROIC ile büyüme (%15 eşik)
    # Buffett: "a business that can employ large amounts of incremental
    # capital at very high rates of return" (MSFT/AMZN cloud capex tipi).
    REINVESTMENT_ROIC_THRESHOLD = 0.15

    if incremental_roic > REINVESTMENT_ROIC_THRESHOLD:
        return {
            "ticker": ticker, "years": len(common),
            "incremental_roic": incremental_roic,
            "signal": "reinvestment_compounder",
            "delta_nopat": d_nopat, "delta_ic": d_ic, "latest_ic": latest_ic,
            "period": f"{earliest}-{latest}",
        }

    # Durum 1: Normal — klasik hesap
    return {
        "ticker": ticker, "years": len(common),
        "incremental_roic": incremental_roic,
        "signal": "normal",
        "delta_nopat": d_nopat, "delta_ic": d_ic, "latest_ic": latest_ic,
        "period": f"{earliest}-{latest}",
    }


def _lookup_sector(conn: sqlite3.Connection, ticker: str) -> Optional[str]:
    row = conn.execute(
        "SELECT gics_sector FROM companies WHERE ticker = ?", (ticker,),
    ).fetchone()
    if not row:
        return None
    try:
        return row["gics_sector"]
    except (IndexError, KeyError, TypeError):
        return row[0] if row else None


def count_red_flags(
    conn: sqlite3.Connection, ticker: str, *,
    event_window_years: int = 2, trend_years: int = 3,
    now: Optional[datetime] = None, sector: Optional[str] = None,
) -> dict:
    """Spec red flag clustering → dict{flags, count, severity}.

    Severity: clean (<=2), concerning (3-4), toxic (>=5).
    `sector` geçilmezse companies tablosundan okunur (exec_departure eşiği).
    """
    from vi.api import (
        count_exec_departures_since, get_metric_series,
        has_auditor_change_since, has_restatement_since,
    )
    from vi.config.thresholds import DEFAULT_EVIDENCE

    ticker = ticker.upper()
    flags: list[str] = []

    if has_restatement_since(conn, ticker, years=event_window_years, now=now):
        flags.append("restatement_8k_4.02")
    if has_auditor_change_since(conn, ticker, years=event_window_years, now=now):
        flags.append("auditor_change_8k_4.01")

    exec_dep_count = count_exec_departures_since(
        conn, ticker, years=event_window_years, now=now,
    )
    effective_sector = sector if sector is not None else _lookup_sector(conn, ticker)
    exec_threshold = DEFAULT_EVIDENCE.exec_freq_for(effective_sector)
    if exec_dep_count >= exec_threshold:
        flags.append(
            f"exec_instability_frequency:{exec_dep_count}_in_{event_window_years}y"
        )

    cfo_ni = get_cfo_ni_ratio_3y(conn, ticker)
    if cfo_ni["ratio"] is not None and cfo_ni["ratio"] < DEFAULT_EVIDENCE.cfo_ni_min:
        flags.append(f"cfo_ni_below:{cfo_ni['ratio']:.2f}")

    m_series = get_metric_series(conn, ticker, "beneish_m_score")
    if m_series:
        m_val = m_series[max(m_series.keys())]
        if m_val > DEFAULT_EVIDENCE.beneish_flag_threshold:
            flags.append(f"beneish_m_flagged:{m_val:.2f}")

    dso = get_dso_trend(conn, ticker, n_years=trend_years)
    if dso["pct_change"] is not None and dso["pct_change"] > DEFAULT_EVIDENCE.dso_rising_threshold:
        flags.append(f"dso_rising:{dso['pct_change']:.0%}")

    inv = get_inventory_days_trend(conn, ticker, n_years=trend_years)
    if inv["pct_change"] is not None and inv["pct_change"] > DEFAULT_EVIDENCE.inventory_rising_threshold:
        flags.append(f"inventory_rising:{inv['pct_change']:.0%}")

    count = len(flags)
    if count >= DEFAULT_EVIDENCE.severity_toxic_min:
        severity = "toxic"
    elif count >= DEFAULT_EVIDENCE.severity_concerning_min:
        severity = "concerning"
    else:
        severity = "clean"

    return {"ticker": ticker, "flags": flags, "count": count, "severity": severity}
