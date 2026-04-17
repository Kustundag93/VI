"""Logical concept → us-gaap tag çözümleyici.

SEC EDGAR `companyfacts` JSON'ından bir logical concept için (revenue, ebit, vb.)
fallback zincirini sırayla dener ve ilk başarılı değeri döner.

Edge case disiplini (Bölüm 3.4):
  - Fiscal year mismatch: CY değil; `fy` + `fp` field'ları üzerinden eşleşme.
  - 10-K/A amendments: aynı (fy, fp) için birden fazla entry varsa en son
    `filed` tarihi kazanır (latest wins).
  - Eksik tag: fallback zincirinde ilerle; hepsi başarısızsa DEFAULT veya None.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from vi.resolver.tag_chains import DEFAULT_IF_MISSING, TAG_CHAINS

_VALID_PERIODS = {"FY", "Q1", "Q2", "Q3"}


@dataclass(frozen=True)
class ResolvedValue:
    value: float
    source_tag: str           # hangi tag ile çözüldü ("Revenues", "Assets", vs.)
    filed: str                # en son filedAt (ISO date)
    accession: Optional[str]  # filing accession number (izlenebilirlik için)
    period_end: str = ""      # entry.end — fiscal period bitiş tarihi (ISO)


def resolve(
    concept: str,
    company_facts: dict,
    fiscal_year: int,
    period: str = "FY",
) -> Optional[float]:
    """Logical concept için tek float değer. Bulunamazsa None."""
    result = resolve_with_source(concept, company_facts, fiscal_year, period)
    return result.value if result is not None else None


def resolve_with_source(
    concept: str,
    company_facts: dict,
    fiscal_year: int,
    period: str = "FY",
) -> Optional[ResolvedValue]:
    """Tag zinciriyle dener; değer + hangi tag ile bulunduğu + filed/accession döner.

    Çoklu-tag composite step (add/sum_if_any) için source_tag virgülle ayrılmış
    tag listesi olarak kodlanır (ör. 'GeneralAndAdministrativeExpense+SellingAndMarketingExpense').
    filed/accession, step içinde en son filen entry'ye göre seçilir.
    """
    if period not in _VALID_PERIODS:
        raise ValueError(f"period must be one of {_VALID_PERIODS}, got {period!r}")

    chain = TAG_CHAINS.get(concept)
    if chain is None:
        raise KeyError(f"Bilinmeyen concept: {concept!r}")

    us_gaap = _extract_us_gaap(company_facts)

    for step in chain:
        resolved = _resolve_step(step, us_gaap, fiscal_year, period)
        if resolved is not None:
            return resolved

    default = DEFAULT_IF_MISSING.get(concept)
    if default is not None:
        return ResolvedValue(
            value=default, source_tag="<default>", filed="", accession=None, period_end=""
        )
    return None


def _extract_us_gaap(company_facts: dict) -> dict:
    if not isinstance(company_facts, dict):
        raise TypeError("company_facts sözlük olmalı")
    facts = company_facts.get("facts") or {}
    return facts.get("us-gaap") or {}


def _resolve_step(
    step: Any,
    us_gaap: dict,
    fiscal_year: int,
    period: str,
) -> Optional[ResolvedValue]:
    if isinstance(step, str):
        return _resolve_tag(step, us_gaap, fiscal_year, period)

    if isinstance(step, dict):
        if "add" in step:
            return _resolve_add(
                required=step["add"],
                optional=step.get("add_or_zero", ()),
                us_gaap=us_gaap,
                fiscal_year=fiscal_year,
                period=period,
            )
        if "sum_if_any" in step:
            return _resolve_sum_if_any(
                tags=step["sum_if_any"],
                us_gaap=us_gaap,
                fiscal_year=fiscal_year,
                period=period,
            )

    raise ValueError(f"Geçersiz chain step: {step!r}")


def _resolve_tag(
    tag: str,
    us_gaap: dict,
    fiscal_year: int,
    period: str,
) -> Optional[ResolvedValue]:
    tag_data = us_gaap.get(tag)
    if not tag_data:
        return None

    units = tag_data.get("units") or {}
    # USD'yi tercih et, sonra diğerleri (shares vs.)
    preferred_order = sorted(units.keys(), key=lambda u: (u != "USD", u))

    for unit_name in preferred_order:
        entries = units.get(unit_name) or []
        matches = [
            e for e in entries
            if e.get("fy") == fiscal_year and e.get("fp") == period
        ]
        if not matches:
            continue
        latest = max(matches, key=lambda e: e.get("filed", ""))
        val = latest.get("val")
        if val is None:
            continue
        return ResolvedValue(
            value=float(val),
            source_tag=tag,
            filed=str(latest.get("filed", "")),
            accession=latest.get("accn"),
            period_end=str(latest.get("end", "")),
        )
    return None


def _resolve_add(
    required: list[str],
    optional: list[str],
    us_gaap: dict,
    fiscal_year: int,
    period: str,
) -> Optional[ResolvedValue]:
    total = 0.0
    used_tags: list[str] = []
    latest_filed = ""
    latest_accn: Optional[str] = None
    latest_end = ""

    for tag in required:
        r = _resolve_tag(tag, us_gaap, fiscal_year, period)
        if r is None:
            return None   # zorunlu kalem eksik → step başarısız
        total += r.value
        used_tags.append(tag)
        if r.filed > latest_filed:
            latest_filed, latest_accn = r.filed, r.accession
        if r.period_end > latest_end:
            latest_end = r.period_end

    for tag in optional:
        r = _resolve_tag(tag, us_gaap, fiscal_year, period)
        if r is None:
            continue
        total += r.value
        used_tags.append(tag)
        if r.filed > latest_filed:
            latest_filed, latest_accn = r.filed, r.accession
        if r.period_end > latest_end:
            latest_end = r.period_end

    return ResolvedValue(
        value=total,
        source_tag="+".join(used_tags),
        filed=latest_filed,
        accession=latest_accn,
        period_end=latest_end,
    )


def _resolve_sum_if_any(
    tags: list[str],
    us_gaap: dict,
    fiscal_year: int,
    period: str,
) -> Optional[ResolvedValue]:
    total = 0.0
    used_tags: list[str] = []
    latest_filed = ""
    latest_accn: Optional[str] = None
    latest_end = ""

    for tag in tags:
        r = _resolve_tag(tag, us_gaap, fiscal_year, period)
        if r is None:
            continue
        total += r.value
        used_tags.append(tag)
        if r.filed > latest_filed:
            latest_filed, latest_accn = r.filed, r.accession
        if r.period_end > latest_end:
            latest_end = r.period_end

    if not used_tags:
        return None
    return ResolvedValue(
        value=total,
        source_tag="+".join(used_tags),
        filed=latest_filed,
        accession=latest_accn,
        period_end=latest_end,
    )
