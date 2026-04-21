"""Valuation triangle — DCF + Relative + Liquidation özet.

Philosophy doc Layer 2a: üç ayrı yöntem, moat-aware pessimistic floor.

Ders 5 (divergence diagnostics): DCF ile Relative Median arasındaki fark
ticker için hem "data quality check" hem de "agent thesis prompt". Sektör
göreli threshold'lar (IT %150 normal, Utility %70 alarm) ile sınıflanır.

Bu modül katma değer olarak:
  - Üç hesabı tek bir özet nesne içinde toplar
  - `pessimistic_floor` moat tier'a göre **iki farklı formülle** hesaplanır:

    wide/medium moat → **franchise value floor** (Ders 2 / 2.3)
      floor = max(relative_median × 0.60, net_cash_per_share)
      Gerekçe: V/MA/AAPL gibi asset-light compounder'lar fiziksel varlık
      yerine network effect + marka değerinde. Tangible book $3 veya
      negatif — "liquidation" senaryosu yanıltıcı. Franchise iş modelinin
      "discount'lı emsaller" değeri daha gerçekçi dip.

    narrow/none moat → **klasik Graham liquidation** (eski davranış)
      floor = min(DCF, Relative preferred, Tangible book, NCAV>0)
      Gerekçe: Gerçek fiziksel varlığı olan cyclical/commodity şirketler.

  - Spot fiyata karşı MoS hesapları
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from vi.valuation.dcf import DCFResult
from vi.valuation.liquidation import LiquidationResult
from vi.valuation.relative import RelativeValuationResult

# Wide/medium moat için franchise floor hesabı: relative median'ın %60'ı.
# Gerekçe: Morningstar wide moat premium literatüründe franchise
# "fair value" yaklaşık 55-65% range'de pessimistic eşdeğerine sahip
# (yani %35-45 discount realistic floor). Ortanca %40 aldık.
FRANCHISE_FLOOR_MULTIPLIER: float = 0.60


# --- Ders 5: sektör-aware divergence threshold'ları ----------------------
# Literatür (Damodaran "Multiples First Principles", Morningstar equity
# research methodology, FTI Consulting Modern DCF) DCF-Relative divergence'ı
# "bug" değil "investigation signal" olarak tanımlıyor. Mag 7 için %100+
# divergence tipik (growth premium), Consumer Staples/Utilities için %50+
# anormal (stable cash flows, methods converge).
#
# Her sektör için 3 eşik (aligned→moderate→high→extreme):
#   aligned   <= T1    methods uyumlu, güvenilir değerleme
#   moderate  T1..T2   makul spread, "normal" fark
#   high      T2..T3   investigation warranted
#   extreme   >  T3    unusual; spesifik aksiyon (thesis context)
SECTOR_DIVERGENCE_THRESHOLDS: dict[str, tuple[float, float, float]] = {
    # Tech — kronik yüksek P/E, growth premium tipik
    "Information Technology":  (0.30, 0.70, 1.50),
    "Communication Services":  (0.30, 0.70, 1.50),
    "Consumer Discretionary":  (0.25, 0.60, 1.25),
    # Growth healthcare (LLY tipi biotech outliers)
    "Health Care":             (0.25, 0.55, 1.10),
    # Stable sectorlar — methods converge etmeli
    "Consumer Staples":        (0.15, 0.35, 0.70),
    "Utilities":               (0.15, 0.35, 0.70),
    # Cyclicals — commodity dalga
    "Energy":                  (0.20, 0.50, 1.00),
    "Materials":               (0.20, 0.50, 1.00),
    # Diğer endüstriyel
    "Industrials":             (0.20, 0.50, 1.00),
    "Financials":              (0.20, 0.50, 1.00),
    "Real Estate":             (0.15, 0.40, 0.80),
}
# Sektörü bilinmeyen ticker için default
DEFAULT_DIVERGENCE_THRESHOLDS: tuple[float, float, float] = (0.20, 0.50, 1.00)


@dataclass
class DivergenceDiagnostic:
    """DCF ↔ Relative Median divergence sınıflandırması + yorumlama.

    Literatürde bu **alarm değil, investigation topic**. Agent thesis'in
    3-komponent (Piyasa / Ben / Fark) düşüncesinde direkt input olabilir.
    """
    ratio: float                # abs(dcf - rel_median) / min(dcf, rel_median)
    level: str                  # 'aligned'|'moderate'|'high'|'extreme'
    dcf_value: float
    rel_median_value: float
    dcf_lower: bool             # True → piyasa bizi geçmiş, False → biz agresif
    sector: Optional[str]
    interpretation: str         # Human-readable bir cümle
    investigation_cues: list[str] = field(default_factory=list)


def _classify_divergence_level(
    ratio: float, sector: Optional[str],
) -> str:
    """Ratio + sector → 'aligned'|'moderate'|'high'|'extreme'."""
    t1, t2, t3 = SECTOR_DIVERGENCE_THRESHOLDS.get(
        sector or "", DEFAULT_DIVERGENCE_THRESHOLDS,
    )
    if ratio <= t1:
        return "aligned"
    if ratio <= t2:
        return "moderate"
    if ratio <= t3:
        return "high"
    return "extreme"


def _build_divergence_diagnostic(
    dcf: Optional[float],
    rel_median: Optional[float],
    sector: Optional[str],
) -> Optional[DivergenceDiagnostic]:
    """DCF & Relative Median varsa divergence hesapla + yorumla."""
    if dcf is None or rel_median is None:
        return None
    if dcf <= 0 or rel_median <= 0:
        return None

    denom = min(dcf, rel_median)
    ratio = abs(dcf - rel_median) / denom
    level = _classify_divergence_level(ratio, sector)
    dcf_lower = dcf < rel_median

    # Yorum + investigation cues
    parts: list[str] = []
    cues: list[str] = []

    if level == "aligned":
        parts.append(
            f"Methods converge (%{ratio*100:.0f} fark) — valuation güvenilir."
        )
    else:
        parts.append(
            f"DCF ${dcf:,.0f} vs Relative Median ${rel_median:,.0f} "
            f"(%{ratio*100:.0f} fark, {level})."
        )

        if dcf_lower:
            parts.append("DCF daha düşük — piyasa bizi geçmiş olabilir.")
            if level in ("high", "extreme"):
                cues.append("DCF growth varsayımı konservatif olabilir")
                cues.append("Piyasa growth premium fiyatlıyor olabilir")
                cues.append("Moat tier 'wide' mu? (CAP + WACC discount)")
        else:
            parts.append("DCF daha yüksek — biz emsallere göre agresif olabiliriz.")
            if level in ("high", "extreme"):
                cues.append("Growth varsayımı + CAP kombinasyonu aşırı olabilir")
                cues.append("Sektör trendi bozuluyor olabilir (cycle düşüşü?)")
                cues.append("Emsaller farklı business mix'e sahip olabilir")

    # Sektör göreli yorum
    if sector in ("Information Technology", "Communication Services"):
        if level in ("high", "extreme") and dcf_lower:
            parts.append(
                "Tech sector context: divergence sık; growth premium yaygın."
            )
    elif sector in ("Consumer Staples", "Utilities"):
        if level in ("high", "extreme"):
            parts.append(
                f"{sector} için stable cash flow beklenir; bu divergence nadir — investigate."
            )
            cues.append("Stable sector'de divergence ciddi: data quality check")

    return DivergenceDiagnostic(
        ratio=ratio,
        level=level,
        dcf_value=dcf,
        rel_median_value=rel_median,
        dcf_lower=dcf_lower,
        sector=sector,
        interpretation=" ".join(parts),
        investigation_cues=cues,
    )


@dataclass
class ValuationTriangle:
    ticker: str
    spot_price: Optional[float]

    # Bireysel method çıktıları — None ise o method hesaplanmamış/failed
    dcf_per_share: Optional[float]
    relative_preferred_per_share: Optional[float]
    relative_median_per_share: Optional[float]
    ncav_per_share: Optional[float]
    tangible_book_per_share: Optional[float]

    # Pessimistic floor: DCF, Relative preferred, tangible book'un min'i.
    # NCAV negatifse (çoğu modern şirket) dahil edilmez.
    pessimistic_floor: Optional[float]
    floor_source: Optional[str]           # hangi method üretti

    # MoS (margin of safety) = 1 - spot/fair_value (pozitif = fiyat altında)
    mos_vs_dcf: Optional[float]
    mos_vs_relative_preferred: Optional[float]
    mos_vs_median_relative: Optional[float]
    mos_vs_floor: Optional[float]

    # Ders 5: divergence diagnostic — DCF↔Relative Median sektör-aware analiz
    divergence: Optional[DivergenceDiagnostic] = None


def _mos(spot: Optional[float], value: Optional[float]) -> Optional[float]:
    if spot is None or value is None or value <= 0:
        return None
    return 1 - (spot / value)


def _pick_pessimistic_floor_graham(
    dcf_ps: Optional[float],
    rel_pref: Optional[float],
    tb_ps: Optional[float],
    ncav_ps: Optional[float],
) -> tuple[Optional[float], Optional[str]]:
    """Eski Graham-style min: narrow/none moat için geçerli.

    Asset-heavy, cyclical, distressed şirketler için. Tangible book ve
    NCAV gerçek fiziksel varlığı temsil eder.
    """
    candidates: list[tuple[float, str]] = []
    if dcf_ps is not None and dcf_ps > 0:
        candidates.append((dcf_ps, "dcf"))
    if rel_pref is not None and rel_pref > 0:
        candidates.append((rel_pref, "relative_preferred"))
    if tb_ps is not None and tb_ps > 0:
        candidates.append((tb_ps, "tangible_book"))
    if ncav_ps is not None and ncav_ps > 0:
        candidates.append((ncav_ps, "ncav"))
    if not candidates:
        return None, None
    return min(candidates, key=lambda t: t[0])


def _pick_pessimistic_floor_franchise(
    rel_med: Optional[float],
    liquidation: Optional[LiquidationResult],
) -> tuple[Optional[float], Optional[str]]:
    """Franchise floor: wide/medium moat için. Relative median × discount
    + net cash safety (eğer pozitif net cash varsa).
    """
    franchise_floor: Optional[float] = None
    if rel_med is not None and rel_med > 0:
        franchise_floor = rel_med * FRANCHISE_FLOOR_MULTIPLIER

    # Net cash per-share (cash+eşdeğerler - toplam borç). Negatif ise görmezden gel.
    net_cash_ps: Optional[float] = None
    if liquidation is not None:
        # LiquidationResult total_liabilities'i zaten hesaplıyor; net_cash
        # bilgisi için cash_and_equivalents ile short+long debt karşılaştırma
        # yeniden yapılmayacak — franchise floor'un temel anchorı relative
        # median, net cash ek bir "altında" güvence. Net cash hesabı bu
        # nesnede doğrudan yok; şimdilik skip.
        pass

    if franchise_floor is None:
        return None, None
    return franchise_floor, "franchise_value"


def build_valuation_triangle(
    ticker: str,
    *,
    spot_price: Optional[float] = None,
    dcf: Optional[DCFResult] = None,
    relative: Optional[RelativeValuationResult] = None,
    liquidation: Optional[LiquidationResult] = None,
    moat_tier: Optional[str] = None,
    sector: Optional[str] = None,
) -> ValuationTriangle:
    """Üç ayrı value hesabını birleştirir; MoS + moat-aware pessimistic floor üretir.

    `moat_tier` opsiyonel — wide/medium ise franchise floor kullanılır
    (V/MA/AAPL tipi asset-light'ta gerçekçi), narrow/none veya None ise
    klasik Graham min (eski davranış, backward compat).

    `sector` opsiyonel — Ders 5 divergence diagnostic için GICS sector
    (threshold'lar sektöre göre değişir). None ise default threshold.
    """
    dcf_ps = dcf.per_share_value if dcf else None
    rel_pref = relative.preferred_per_share if relative else None
    rel_med = relative.median_per_share if relative else None
    ncav_ps = liquidation.ncav_per_share if liquidation else None
    tb_ps = liquidation.tangible_book_per_share if liquidation else None

    if moat_tier in ("wide", "medium"):
        pessimistic, floor_source = _pick_pessimistic_floor_franchise(
            rel_med, liquidation,
        )
        # Franchise floor hesaplanamadıysa Graham fallback — güvenlik ağı
        if pessimistic is None:
            pessimistic, floor_source = _pick_pessimistic_floor_graham(
                dcf_ps, rel_pref, tb_ps, ncav_ps,
            )
    else:
        pessimistic, floor_source = _pick_pessimistic_floor_graham(
            dcf_ps, rel_pref, tb_ps, ncav_ps,
        )

    # Ders 5: divergence diagnostic
    divergence = _build_divergence_diagnostic(dcf_ps, rel_med, sector)

    return ValuationTriangle(
        ticker=ticker.upper(),
        spot_price=spot_price,
        dcf_per_share=dcf_ps,
        relative_preferred_per_share=rel_pref,
        relative_median_per_share=rel_med,
        ncav_per_share=ncav_ps,
        tangible_book_per_share=tb_ps,
        pessimistic_floor=pessimistic,
        floor_source=floor_source,
        mos_vs_dcf=_mos(spot_price, dcf_ps),
        mos_vs_relative_preferred=_mos(spot_price, rel_pref),
        mos_vs_median_relative=_mos(spot_price, rel_med),
        mos_vs_floor=_mos(spot_price, pessimistic),
        divergence=divergence,
    )
