"""Layer 1 Stage B — Greenblatt Magic Formula composite (Sprint 2, 2026-04-22).

Sprint 2 rewrite: eski 5-boyutlu weighted composite kaldırıldı — counterfactual
backtest (2016-2026) aşağıdakini gösterdi:

  Strateji                Excess vs SPY   Alpha
  ----------------------  -------------   --------
  Eski 5-dim composite    -3.74 pp        -1.51%
  Greenblatt Magic Formula +5.86 pp       +1.84%

`composite_score` artık Magic Formula tabanlı rank — 2 mod seçilebilir:
  - ranking_mode='sector_internal' (default): EY + ROC rank **sektör içinde**
    hesaplanır. Banka'yı bankayla, tech'i tech'le yarıştırır; cross-sector
    capital structure bias'ını ortadan kaldırır. Küçük sektörler
    (< min_sector_size peer) universe_fallback'e düşer.
  - ranking_mode='universe': tüm evren tek havuzda rank'lenir (Sprint 2
    baseline davranışı).

Her mod için kombine edilen ek overlay'ler:
  - combined_rank = ey_rank + roc_rank (düşük = iyi)
  - base = 1 - combined_rank / (2*(N_group-1))  → 0-1 (yüksek = iyi)
  - + moat overlay (auto_moat_tier_score 0-7, nötr 3, bonus ±0.08)
  - + compounder overlay (incremental_roic_signal -1..+2, bonus ±0.04)

5-boyutlu `DimensionScore` audit trail KALIR (diagnostic amaçlı) ama
composite_score'u etkilemez. Pipeline sort key composite_score'dur.

Stage B'yi Stage A'dan geçenlerin üzerinde çalıştırın; top-N cut pipeline
(`stage_b_top_n`) tarafından Stage C giriş kümesini belirler.
"""
from __future__ import annotations

import sqlite3
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal, Optional

from vi.api import get_concept_series, get_fundamental
from vi.api import get_metric, get_metric_series
from vi.api import get_latest_price
from vi.config.thresholds import DEFAULT_STAGE_B
from vi.moat import (
    get_gross_margin_stability, get_share_count_change,
)


# Tüm sabitler `vi.config.thresholds.DEFAULT_STAGE_B`'den re-export (backward-compat).
DIMENSION_WEIGHTS: dict[str, float] = DEFAULT_STAGE_B.dimension_weights
_INVERT_METRICS: frozenset[str] = DEFAULT_STAGE_B.invert_metrics
DEFAULT_MIN_SECTOR_SIZE: int = DEFAULT_STAGE_B.min_sector_size

# Compounder signal additive bonus (kalite boyutu üstüne eklenir).
# vi.metrics.runner'da encoded value:
#   2.0 = capital_returning (AAPL tipi — IC↓ & NOPAT↑)
#   1.0 = capital_light    (V, MA tipi — IC çok az artıyor)
#   0.0 = normal          (çoğu şirket)
#  -1.0 = shrinking_unprofitable
# Bonus yalnızca kalite skorunu etkiler; ucuzluk/sağlık/momentum/anti-trap dokunulmaz.
_COMPOUNDER_BONUS: dict[float, float] = {
    2.0: +0.10,   # capital_returning: "Buffett sınıfı" — belirgin bonus
    1.5: +0.08,   # reinvestment_compounder: MSFT/AMZN tipi (Ders 7/7.3)
    1.0: +0.05,   # capital_light:    "See's Candies tipi" — hafif bonus
    0.0:  0.00,   # normal:           nötr
   -1.0: -0.05,   # shrinking:        hafif penalty
}


@dataclass(frozen=True)
class DimensionScore:
    name: str
    weight: float
    score: Optional[float]               # 0-1 normalized (None if no metrics resolved)
    metric_values: dict[str, Optional[float]] = field(default_factory=dict)
    metric_percentiles: dict[str, Optional[float]] = field(default_factory=dict)


@dataclass
class StageBResult:
    ticker: str
    composite_score: Optional[float]     # 0-1 weighted, None if no dimensions resolved
    sector: Optional[str] = None         # GICS sector (normalization context)
    normalization: str = "universe"      # 'sector' | 'sector_internal' | 'universe_fallback' | 'universe'
    rank: Optional[int] = None           # composite_score'a göre (universe-wide, 1 = en iyi)
    sector_rank: Optional[int] = None          # composite_score'a göre sektör-içi rank (sector_internal modda)
    sector_peer_count: Optional[int] = None    # sektördeki geçerli peer sayısı (EY+ROC olan)
    ucuzluk: Optional[DimensionScore] = None
    kalite: Optional[DimensionScore] = None
    finansal_saglik: Optional[DimensionScore] = None
    momentum: Optional[DimensionScore] = None
    anti_trap: Optional[DimensionScore] = None


# --- Raw metric helpers ---------------------------------------------------

def _earnings_yield(conn, ticker) -> Optional[float]:
    """NI / Market Cap — inverse of P/E."""
    ni_series = get_concept_series(conn, ticker, "net_income")
    if not ni_series:
        return None
    latest_y = max(ni_series.keys())
    ni = ni_series[latest_y]
    shares = get_fundamental(conn, ticker, "diluted_shares", latest_y)
    price = get_latest_price(conn, ticker)
    if shares is None or shares <= 0 or price is None:
        return None
    mcap = price[1] * shares
    if mcap <= 0:
        return None
    return ni / mcap


def _fcf_yield(conn, ticker) -> Optional[float]:
    """(CFO - CapEx) / Market Cap."""
    cfo_s = get_concept_series(conn, ticker, "cfo")
    capex_s = get_concept_series(conn, ticker, "capex")
    if not cfo_s:
        return None
    latest_y = max(cfo_s.keys())
    cfo = cfo_s[latest_y]
    capex = capex_s.get(latest_y, 0.0)
    fcf = cfo - capex
    shares = get_fundamental(conn, ticker, "diluted_shares", latest_y)
    price = get_latest_price(conn, ticker)
    if shares is None or shares <= 0 or price is None:
        return None
    mcap = price[1] * shares
    if mcap <= 0:
        return None
    return fcf / mcap


def _latest_metric(conn, ticker, name) -> Optional[float]:
    series = get_metric_series(conn, ticker, name)
    if not series:
        return None
    return series[max(series.keys())]


def _mean_metric(conn, ticker, name, n_years) -> Optional[float]:
    series = get_metric_series(conn, ticker, name)
    if not series:
        return None
    years = sorted(series.keys(), reverse=True)[:n_years]
    if not years:
        return None
    return statistics.mean(series[y] for y in years)


def _piotroski_normalized(conn, ticker) -> Optional[float]:
    v = _latest_metric(conn, ticker, "piotroski_fscore")
    return v / 9.0 if v is not None else None


def _net_debt_to_ebitda(conn, ticker) -> Optional[float]:
    """Latest (LTD + STD - Cash) / (EBIT + D&A)."""
    shares_s = get_concept_series(conn, ticker, "ebit")
    if not shares_s:
        return None
    latest_y = max(shares_s.keys())
    ltd = get_fundamental(conn, ticker, "long_term_debt", latest_y)
    std = get_fundamental(conn, ticker, "short_term_debt", latest_y)
    cash = get_fundamental(conn, ticker, "cash_and_equivalents", latest_y)
    ebit = get_fundamental(conn, ticker, "ebit", latest_y)
    da = get_fundamental(conn, ticker, "depreciation_amortization", latest_y)
    if any(v is None for v in (ltd, std, cash, ebit, da)):
        return None
    ebitda = ebit + da
    if ebitda <= 0:
        return None
    return (ltd + std - cash) / ebitda


def _revenue_cagr(conn, ticker, n_years) -> Optional[float]:
    rev = get_concept_series(conn, ticker, "revenue")
    if len(rev) < 2:
        return None
    years = sorted(rev.keys())
    window = years[-n_years:]
    if len(window) < 2:
        return None
    start_rev = rev[window[0]]
    end_rev = rev[window[-1]]
    if start_rev <= 0 or end_rev <= 0:
        return None
    span = window[-1] - window[0]
    if span <= 0:
        return None
    return (end_rev / start_rev) ** (1 / span) - 1


def _roic_slope(conn, ticker, n_years) -> Optional[float]:
    """Linear slope over last n_years (higher = improving)."""
    series = get_metric_series(conn, ticker, "roic_classical")
    if len(series) < 2:
        return None
    years = sorted(series.keys())[-n_years:]
    if len(years) < 2:
        return None
    xs = list(range(len(years)))
    ys = [series[y] for y in years]
    n = len(xs)
    sum_x = sum(xs)
    sum_y = sum(ys)
    sum_xy = sum(x * y for x, y in zip(xs, ys))
    sum_xx = sum(x * x for x in xs)
    denom = n * sum_xx - sum_x * sum_x
    if denom == 0:
        return None
    return (n * sum_xy - sum_x * sum_y) / denom


def _roic_above_wacc_ratio(conn, ticker) -> Optional[float]:
    """stage_a_results'dan: son değerlendirmeye göre ROIC>WACC 3 yıl / 3."""
    row = conn.execute(
        """SELECT roic_t, roic_tm1, roic_tm2, wacc FROM stage_a_results
           WHERE ticker = ? ORDER BY evaluation_date DESC LIMIT 1""",
        (ticker,),
    ).fetchone()
    if row is None or row["wacc"] is None:
        return None
    wacc = row["wacc"]
    count = 0
    for k in ("roic_t", "roic_tm1", "roic_tm2"):
        v = row[k]
        if v is not None and v > wacc:
            count += 1
    return count / 3.0


def _altman_z_score(conn, ticker) -> Optional[float]:
    """Altman Z raw score — higher = safer."""
    from vi.metrics.financial_health import compute_altman_z
    r = compute_altman_z(conn, ticker)
    return r.z_score if r is not None else None


def _interest_coverage_score(conn, ticker) -> Optional[float]:
    """Interest coverage raw ratio — higher = healthier.

    Infinity (no interest expense) → sentinel 100 to rank at top without
    disrupting percentile distribution arithmetic.
    """
    from vi.metrics.financial_health import compute_interest_coverage
    r = compute_interest_coverage(conn, ticker)
    if r is None:
        return None
    if r.ratio == float("inf"):
        return 100.0
    return r.ratio


def _margin_stability_score(conn, ticker) -> Optional[float]:
    """CV (lower = stable) → 1/(1+CV) normalize (1 = perfect stable)."""
    r = get_gross_margin_stability(conn, ticker)
    cv = r.get("cv")
    if cv is None:
        return None
    return 1.0 / (1.0 + abs(cv))


def _share_discipline_score(conn, ticker) -> Optional[float]:
    """Share count azalma → yüksek skor. Annualized pct < 0 iyi."""
    r = get_share_count_change(conn, ticker)
    ann = r.get("annualized_pct")
    if ann is None:
        return None
    # -%5 buyback → 1.0, 0 → 0.5, +%5 dilution → 0
    # Clamp to [-0.05, +0.05] and map linearly to [1, 0]
    clamped = max(-0.05, min(0.05, ann))
    return 1.0 - (clamped + 0.05) / 0.10


def _compounder_signal(conn: sqlite3.Connection, ticker: str) -> Optional[float]:
    """company_metrics'teki en son incremental_roic_signal değerini oku.

    Döner:
      2.0 = capital_returning
      1.0 = capital_light
      0.0 = normal
     -1.0 = shrinking_unprofitable
     None = henüz hesaplanmamış (metrics runner çalışmamış)
    """
    row = conn.execute(
        """SELECT value FROM company_metrics
           WHERE ticker = ? AND metric_name = 'incremental_roic_signal'
           ORDER BY fiscal_year DESC LIMIT 1""",
        (ticker,),
    ).fetchone()
    if row is None or row[0] is None:
        return None
    return float(row[0])


# --- Dimension compiler --------------------------------------------------

def _compute_raw_metrics(conn, ticker) -> dict[str, dict[str, Optional[float]]]:
    return {
        "ucuzluk": {
            "earnings_yield": _earnings_yield(conn, ticker),
            "fcf_yield": _fcf_yield(conn, ticker),
        },
        "kalite": {
            "roc_greenblatt": _latest_metric(conn, ticker, "roc_greenblatt"),
            "roic_5y_mean": _mean_metric(conn, ticker, "roic_classical", 5),
        },
        "finansal_saglik": {
            "piotroski_normalized": _piotroski_normalized(conn, ticker),
            "net_debt_to_ebitda": _net_debt_to_ebitda(conn, ticker),
            "altman_z": _altman_z_score(conn, ticker),
            "interest_coverage": _interest_coverage_score(conn, ticker),
        },
        "momentum": {
            "revenue_cagr_3y": _revenue_cagr(conn, ticker, 3),
            "roic_slope": _roic_slope(conn, ticker, 5),
        },
        "anti_trap": {
            "roic_above_wacc_ratio": _roic_above_wacc_ratio(conn, ticker),
            "margin_stability": _margin_stability_score(conn, ticker),
            "share_discipline": _share_discipline_score(conn, ticker),
        },
    }


def _percentile_rank(
    value: Optional[float],
    distribution: list[float],
    *,
    invert: bool = False,
) -> Optional[float]:
    """Tekil değer için distribution içinde percentile rank (0-1)."""
    if value is None:
        return None
    valid = [v for v in distribution if v is not None]
    if len(valid) < 2:
        return None
    sorted_vals = sorted(valid)
    # Rank: number of values <= value / total
    count_le = sum(1 for v in sorted_vals if v <= value)
    rank = count_le / len(sorted_vals)
    if invert:
        rank = 1.0 - rank
    return rank


def _sector_for(conn: sqlite3.Connection, ticker: str) -> Optional[str]:
    row = conn.execute(
        "SELECT gics_sector FROM companies WHERE ticker = ?", (ticker,),
    ).fetchone()
    if row is None or not row["gics_sector"]:
        return None
    return row["gics_sector"]


def _rank_group(
    tickers_in_group: list[str],
    mf_data: dict[str, dict[str, Optional[float]]],
) -> dict[str, tuple[float, int]]:
    """Bir grup için Magic Formula + moat/compounder overlay → (composite, rank).

    Rank grup içinde composite DESC sırası (1 = en iyi). Tek ticker için
    composite 0.5 (neutral) + overlay, rank=1.
    """
    if not tickers_in_group:
        return {}

    def _overlay(t: str, base: float) -> float:
        moat = mf_data[t].get("moat")
        comp = mf_data[t].get("comp")
        moat_bonus = (moat - 3.0) * 0.02 if moat is not None else 0.0
        comp_bonus = comp * 0.02 if comp is not None else 0.0
        return max(0.0, min(1.0, base + moat_bonus + comp_bonus))

    if len(tickers_in_group) == 1:
        t = tickers_in_group[0]
        return {t: (_overlay(t, 0.5), 1)}

    by_ey = sorted(tickers_in_group, key=lambda t: mf_data[t]["ey"], reverse=True)
    by_roc = sorted(tickers_in_group, key=lambda t: mf_data[t]["roc"], reverse=True)
    ey_rank = {t: i for i, t in enumerate(by_ey)}
    roc_rank = {t: i for i, t in enumerate(by_roc)}
    N = len(tickers_in_group)
    max_combined = 2 * (N - 1)

    composites: dict[str, float] = {}
    for t in tickers_in_group:
        combined = ey_rank[t] + roc_rank[t]
        base = 1.0 - combined / max_combined
        composites[t] = _overlay(t, base)

    # Sektör-içi rank composite DESC'e göre (1 = en iyi). Moat/compounder
    # overlay'i rank'i etkilediği için base ranking ile aynı olmayabilir.
    ranked = sorted(composites.keys(), key=lambda t: composites[t], reverse=True)
    return {t: (composites[t], i + 1) for i, t in enumerate(ranked)}


def _compute_magic_formula_composite(
    conn: sqlite3.Connection,
    tickers: list[str],
    *,
    ranking_mode: Literal["universe", "sector_internal"] = "sector_internal",
    sectors: Optional[dict[str, Optional[str]]] = None,
    min_sector_size: int = 5,
) -> dict[str, dict[str, object]]:
    """Sprint 2 + Sprint 3 (sektör-içi rank): Magic Formula → per-ticker payload.

    Payload: {composite, sector_rank, sector_peer_count, normalization}.

    Modlar:
      - 'sector_internal' (default, 2026-04-22 pivot): ticker'lar GICS sektöre
        göre bucket'lanır, her bucket içinde Magic Formula rank hesaplanır.
        Bucket < min_sector_size (veya sektör bilgisi yok) → universe_fallback
        havuzunda rank'lenir.
      - 'universe': tüm evren tek havuz (Sprint 2 baseline).

    EY veya ROC eksik ticker'lar return dict'ine girmez.
    """
    mf_data: dict[str, dict[str, Optional[float]]] = {}
    for t in tickers:
        ey = _earnings_yield(conn, t)
        roc = _latest_metric(conn, t, "roc_greenblatt")
        if ey is None or roc is None:
            continue
        mf_data[t] = {
            "ey": ey,
            "roc": roc,
            "moat": _latest_metric(conn, t, "auto_moat_tier_score"),
            "comp": _compounder_signal(conn, t),
        }

    if not mf_data:
        return {}

    result: dict[str, dict[str, object]] = {}

    if ranking_mode == "universe" or sectors is None:
        scores = _rank_group(list(mf_data.keys()), mf_data)
        for t, (comp, _rnk) in scores.items():
            result[t] = {
                "composite": comp,
                "sector_rank": None,
                "sector_peer_count": None,
                "normalization": "universe",
            }
        return result

    # sector_internal: bucket by sector (only tickers with valid EY+ROC)
    by_sector: dict[Optional[str], list[str]] = {}
    for t in mf_data:
        sec = sectors.get(t)
        by_sector.setdefault(sec, []).append(t)

    large_sectors: dict[str, list[str]] = {}
    fallback_tickers: list[str] = []
    for sec, sec_tickers in by_sector.items():
        if sec is not None and len(sec_tickers) >= min_sector_size:
            large_sectors[sec] = sec_tickers
        else:
            fallback_tickers.extend(sec_tickers)

    for sec, sec_tickers in large_sectors.items():
        scores = _rank_group(sec_tickers, mf_data)
        peer_count = len(sec_tickers)
        for t, (comp, rnk) in scores.items():
            result[t] = {
                "composite": comp,
                "sector_rank": rnk,
                "sector_peer_count": peer_count,
                "normalization": "sector_internal",
            }

    if fallback_tickers:
        scores = _rank_group(fallback_tickers, mf_data)
        for t, (comp, _rnk) in scores.items():
            sec = sectors.get(t)
            # Küçük sektörün kendi peer count'u bilgi olarak kalsın
            peer_count = len(by_sector.get(sec, [])) if sec else None
            result[t] = {
                "composite": comp,
                "sector_rank": None,
                "sector_peer_count": peer_count,
                "normalization": "universe_fallback",
            }

    return result


def compute_stage_b_scores(
    conn: sqlite3.Connection,
    tickers: list[str],
    *,
    sector_stratified: bool = True,
    min_sector_size: int = DEFAULT_MIN_SECTOR_SIZE,
    ranking_mode: Literal["universe", "sector_internal"] = "sector_internal",
) -> list[StageBResult]:
    """Verilen ticker listesi için Stage B skor hesabı.

    Sprint 2 (2026-04-22): composite_score = Greenblatt Magic Formula
    (EY + ROC rank + moat/compounder overlay). Eski 5-boyutlu weighted
    composite alpha imha ediyordu (counterfactual 2016-2026: -3.74 pp
    vs SPY); rewrite edildi. DimensionScore audit trail kalır.

    Sprint 3 (2026-04-22): default ranking_mode='sector_internal' →
    Magic Formula rank ticker'ın kendi GICS sektörü içinde hesaplanır.
    Cross-sector capital structure bias'ı kaldırılır (tech EY ~%3 vs
    banka EY ~%9 sorunu). Küçük sektörler (< min_sector_size) universe
    havuzuna düşer.

    Parametreler:
      sector_stratified: DimensionScore audit trail'inde sektör bazlı
        percentile kullanılsın mı (composite'i değiştirmez).
      ranking_mode: 'sector_internal' (default) | 'universe'.
      min_sector_size: sector_internal için minimum peer sayısı (default 5).
    """
    if not tickers:
        return []

    # Sektör bilgisi (hem composite hem dim audit için tek sorgu).
    sectors: dict[str, Optional[str]] = {t: _sector_for(conn, t) for t in tickers}

    # Magic Formula composite (primary ranking signal)
    mf_payload = _compute_magic_formula_composite(
        conn, tickers,
        ranking_mode=ranking_mode,
        sectors=sectors,
        min_sector_size=min_sector_size,
    )

    # Her ticker için raw metrikler (audit trail)
    raw_per_ticker: dict[str, dict[str, dict[str, Optional[float]]]] = {}
    dim_sectors: dict[str, Optional[str]] = {}
    for t in tickers:
        raw_per_ticker[t] = _compute_raw_metrics(conn, t)
        dim_sectors[t] = sectors[t] if sector_stratified else None

    # Universe + per-sector distribution'ları paralel topla (dim audit trail).
    universe_dist: dict[tuple[str, str], list[float]] = {}
    sector_dist: dict[str, dict[tuple[str, str], list[float]]] = {}

    for ticker, dims in raw_per_ticker.items():
        sector = dim_sectors.get(ticker)
        for dim_name, metrics in dims.items():
            for mname, mval in metrics.items():
                if mval is None:
                    continue
                key = (dim_name, mname)
                universe_dist.setdefault(key, []).append(mval)
                if sector:
                    sector_dist.setdefault(sector, {}).setdefault(key, []).append(mval)

    # Her ticker için dimension skorları
    results: list[StageBResult] = []
    for ticker in tickers:
        dims = raw_per_ticker[ticker]
        sector = sectors.get(ticker)
        dim_sector = dim_sectors.get(ticker)
        dim_scores: dict[str, DimensionScore] = {}

        for dim_name, metrics in dims.items():
            percentiles: dict[str, Optional[float]] = {}
            for mname, mval in metrics.items():
                key = (dim_name, mname)
                # Hangi distribution'ı kullan: önce sector (yeterli peer varsa), yoksa universe
                dist: list[float] = []
                if (
                    sector_stratified and dim_sector
                    and len(sector_dist.get(dim_sector, {}).get(key, [])) >= min_sector_size
                ):
                    dist = sector_dist[dim_sector][key]
                else:
                    dist = universe_dist.get(key, [])
                invert = mname in _INVERT_METRICS
                percentiles[mname] = _percentile_rank(mval, dist, invert=invert)

            valid_pcts = [p for p in percentiles.values() if p is not None]
            dim_score = statistics.mean(valid_pcts) if valid_pcts else None

            # Kalite boyutuna compounder signal additive bonus.
            # Bu average'a dahil DEĞİL — separate additive (capital-light şirket
            # zaten yüksek ROIC'li olabilir, average'la karıştırmak yerine bonus
            # olarak eklenir ve 0-1 aralığında clamp'lenir).
            if dim_name == "kalite" and dim_score is not None:
                signal = _compounder_signal(conn, ticker)
                if signal is not None:
                    bonus = _COMPOUNDER_BONUS.get(signal, 0.0)
                    dim_score = max(0.0, min(1.0, dim_score + bonus))
                    # Metrik listesinde görünürlük için audit trail'e ekle
                    metrics = {**metrics, "compounder_signal": signal}
                    percentiles = {**percentiles, "compounder_signal": None}

            dim_scores[dim_name] = DimensionScore(
                name=dim_name,
                weight=DIMENSION_WEIGHTS[dim_name],
                score=dim_score,
                metric_values=metrics,
                metric_percentiles=percentiles,
            )

        # Sprint 3: composite_score = Magic Formula (sektör-içi veya universe).
        # 5-dim DimensionScore'lar yukarıda audit amaçlı dolduruldu ama
        # composite'i etkilemez. EY+ROC yoksa payload None.
        payload = mf_payload.get(ticker)
        if payload is None:
            composite = None
            sector_rank = None
            sector_peer_count = None
            normalization = "universe" if ranking_mode == "universe" else "universe_fallback"
        else:
            composite = payload["composite"]  # type: ignore[assignment]
            sector_rank = payload["sector_rank"]  # type: ignore[assignment]
            sector_peer_count = payload["sector_peer_count"]  # type: ignore[assignment]
            normalization = payload["normalization"]  # type: ignore[assignment]

        results.append(StageBResult(
            ticker=ticker,
            composite_score=composite,
            sector=sector,
            normalization=normalization,
            sector_rank=sector_rank,
            sector_peer_count=sector_peer_count,
            ucuzluk=dim_scores["ucuzluk"],
            kalite=dim_scores["kalite"],
            finansal_saglik=dim_scores["finansal_saglik"],
            momentum=dim_scores["momentum"],
            anti_trap=dim_scores["anti_trap"],
        ))

    # Rank (composite DESC, None'lar sona) — universe-wide rank
    results.sort(key=lambda r: r.composite_score or -1, reverse=True)
    for i, r in enumerate(results, 1):
        results[i-1] = StageBResult(
            ticker=r.ticker, composite_score=r.composite_score,
            sector=r.sector, normalization=r.normalization,
            rank=i if r.composite_score is not None else None,
            sector_rank=r.sector_rank, sector_peer_count=r.sector_peer_count,
            ucuzluk=r.ucuzluk, kalite=r.kalite,
            finansal_saglik=r.finansal_saglik, momentum=r.momentum,
            anti_trap=r.anti_trap,
        )

    return results


def _upsert_result(
    conn: sqlite3.Connection, r: StageBResult, evaluation_date: str,
) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO stage_b_results
            (ticker, evaluation_date, rank, composite_score,
             sector, normalization, sector_rank, sector_peer_count,
             ucuzluk_score, kalite_score, finansal_saglik_score,
             momentum_score, anti_trap_score)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            r.ticker, evaluation_date, r.rank, r.composite_score,
            r.sector, r.normalization, r.sector_rank, r.sector_peer_count,
            r.ucuzluk.score if r.ucuzluk else None,
            r.kalite.score if r.kalite else None,
            r.finansal_saglik.score if r.finansal_saglik else None,
            r.momentum.score if r.momentum else None,
            r.anti_trap.score if r.anti_trap else None,
        ),
    )


def run_stage_b(
    conn: sqlite3.Connection,
    tickers: list[str],
    *,
    sector_stratified: bool = True,
    min_sector_size: int = DEFAULT_MIN_SECTOR_SIZE,
    ranking_mode: Literal["universe", "sector_internal"] = "sector_internal",
    now: Optional[datetime] = None,
    persist: bool = True,
) -> list[StageBResult]:
    """Stage B compute + optional persistence.

    `compute_stage_b_scores`'un wrapper'ı. persist=True → stage_b_results
    tablosuna upsert (ticker + evaluation_date PK). evaluation_date, `now`
    verilmezse bugünün tarihidir.
    """
    results = compute_stage_b_scores(
        conn, tickers,
        sector_stratified=sector_stratified,
        min_sector_size=min_sector_size,
        ranking_mode=ranking_mode,
    )
    if persist and results:
        eval_date = (now or datetime.now(timezone.utc)).date().isoformat()
        for r in results:
            _upsert_result(conn, r, eval_date)
        conn.commit()
    return results
