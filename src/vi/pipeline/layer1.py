"""Layer 1 end-to-end pipeline.

Full funnel (spec Part III):
  1. Stage A hard filter (~500 → ~250 passers)
  2. (opt) Stage B composite score (~250 → top 30-50 by composite)
  3. (opt) Stage C deep anti-trap (~50 → 10-15 final)
  4. Build Layer 2 snapshot (valuation triangle + quality signals)
  5. Rank + top-N output

Ranking methods:
  - 'dcf'              → MoS = 1 - spot/dcf
  - 'relative_preferred' → MoS = 1 - spot/relative_preferred
  - 'triangle_median'  → MoS vs (DCF + relative_preferred) / 2 (default)
  - 'stage_b_composite' → Stage B composite (0-1, higher=better)
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from statistics import median
from typing import Optional

from vi.api import get_metric, get_metric_series
from vi.api import get_latest_price
from vi.api import get_sector_wacc
from vi.layer1.stage_a import StageAResult, run_stage_a
from vi.layer1.stage_b import StageBResult, compute_stage_b_scores, run_stage_b
from vi.layer1.stage_c import StageCResult, run_stage_c
from vi.management import count_red_flags
from vi.valuation import (
    DCFAssumptions, MOAT_CAP_YEARS,
    build_valuation_triangle, compute_dcf, compute_liquidation_floor,
    compute_relative_valuation, get_risk_free_rate,
    infer_base_fcf, infer_initial_growth, infer_net_debt,
    latest_diluted_shares,
)

log = logging.getLogger(__name__)

DEFAULT_TOP_N: int = 30
DEFAULT_STAGE_B_TOP_N: int = 50
RANKING_METHODS: tuple[str, ...] = (
    "dcf", "relative_preferred", "triangle_median", "stage_b_composite",
)
_DEFAULT_MOAT_TIER: str = "medium"
_DEFAULT_GROWTH: float = 0.05


@dataclass(frozen=True)
class CandidateSnapshot:
    ticker: str
    sector: Optional[str]
    stage_a_passed: bool
    # Valuations
    dcf_per_share: Optional[float]
    relative_preferred: Optional[float]
    relative_median: Optional[float]
    triangle_floor: Optional[float]
    triangle_median: Optional[float]          # median of (DCF, relative_preferred)
    spot_price: Optional[float]
    # MoS (negative = premium, positive = discount)
    mos_vs_dcf: Optional[float]
    mos_vs_relative_preferred: Optional[float]
    mos_vs_triangle_median: Optional[float]
    # Quality signals
    piotroski_fscore: Optional[int]
    red_flag_count: Optional[int]
    roic_latest: Optional[float]
    # Stage B / C (optional — only filled when respective stages were run)
    stage_b_composite: Optional[float] = None
    stage_c_passed: Optional[bool] = None
    stage_c_reasons_failed: list[str] = field(default_factory=list)
    # Pipeline meta
    rank_score: Optional[float] = None        # sort key (yüksek=iyi deal)
    errors: list[str] = field(default_factory=list)


@dataclass
class Layer1PipelineReport:
    as_of_date: str
    universe_size: int
    stage_a_passed: int
    stage_b_scored: int                        # Stage B çalıştırılan ticker sayısı
    stage_c_passed: int                        # Stage C'den geçen (0 if not run)
    ranking_method: str
    candidates: list[CandidateSnapshot] = field(default_factory=list)

    def top(self, n: int) -> list[CandidateSnapshot]:
        return self.candidates[:n]


# --- Build snapshot per ticker --------------------------------------------

def _compute_default_dcf(conn, ticker, *, fallback_wacc: float = 0.10):
    """Layer 1 pipeline için otomatik DCF.

    Moat tier hiyerarşisi (Ders 2/3):
      - get_moat_tier(conn, ticker): manual > auto_moat_tier_score > medium
    Bu tier hem CAP hem de WACC discount'una feed edilir.
    """
    from vi.moat import get_moat_tier

    base_fcf = infer_base_fcf(conn, ticker, method="avg_3y")
    net_debt = infer_net_debt(conn, ticker)
    shares = latest_diluted_shares(conn, ticker)
    if base_fcf is None or net_debt is None or shares is None:
        return None

    inferred_growth = infer_initial_growth(conn, ticker)
    growth = inferred_growth if inferred_growth is not None else _DEFAULT_GROWTH

    rf = get_risk_free_rate(conn)
    terminal = min(rf, 0.025) if rf is not None else 0.025

    # Ders 4: company-specific WACC (CAPM, fallback sektör, fallback %10)
    from vi.valuation.wacc import get_company_wacc
    wacc_info = get_company_wacc(conn, ticker, fallback=fallback_wacc)
    wacc = wacc_info.wacc
    # Terminal must be < WACC for Gordon; sanity fallback
    if terminal >= wacc:
        terminal = max(0.01, wacc - 0.02)

    # Auto moat tier — her ticker için DB'den (Ders 2.3'te kurduk)
    moat_tier = get_moat_tier(conn, ticker, default=_DEFAULT_MOAT_TIER)

    try:
        return compute_dcf(DCFAssumptions(
            base_fcf=base_fcf, initial_growth_rate=growth,
            cap_years=MOAT_CAP_YEARS[moat_tier],
            terminal_growth=terminal, wacc=wacc,
            net_debt=net_debt, diluted_shares=shares,
            moat_tier=moat_tier,   # Ders 3: WACC discount tetikler
        ))
    except (ValueError, ZeroDivisionError):
        return None


def _get_latest_roic(conn, ticker) -> Optional[float]:
    series = get_metric_series(conn, ticker, "roic_classical")
    if not series:
        return None
    return series[max(series.keys())]


def _get_latest_piotroski(conn, ticker) -> Optional[int]:
    series = get_metric_series(conn, ticker, "piotroski_fscore")
    if not series:
        return None
    return int(series[max(series.keys())])


def _sector_for(conn, ticker) -> Optional[str]:
    row = conn.execute(
        "SELECT gics_sector FROM companies WHERE ticker = ?", (ticker,),
    ).fetchone()
    return row["gics_sector"] if row else None


def _mos(spot: Optional[float], fair: Optional[float]) -> Optional[float]:
    if spot is None or fair is None or fair <= 0:
        return None
    return 1 - (spot / fair)


def build_candidate_snapshot(
    conn: sqlite3.Connection,
    ticker: str,
    stage_a_passed: bool,
) -> CandidateSnapshot:
    errors: list[str] = []

    sector = _sector_for(conn, ticker)
    spot = None
    latest = get_latest_price(conn, ticker)
    if latest is not None:
        spot = latest[1]

    # Triangle components
    try:
        dcf = _compute_default_dcf(conn, ticker)
    except Exception as exc:   # noqa: BLE001
        dcf = None
        errors.append(f"dcf_error:{exc}")

    try:
        rel = compute_relative_valuation(conn, ticker)
        if not rel.methods:
            rel = None
    except Exception as exc:   # noqa: BLE001
        rel = None
        errors.append(f"relative_error:{exc}")

    try:
        liq = compute_liquidation_floor(conn, ticker)
    except Exception as exc:   # noqa: BLE001
        liq = None
        errors.append(f"liquidation_error:{exc}")

    triangle = build_valuation_triangle(
        ticker, spot_price=spot, dcf=dcf, relative=rel, liquidation=liq,
    )

    # Triangle median = DCF + relative_preferred average
    t_med = None
    candidates = [v for v in (triangle.dcf_per_share, triangle.relative_preferred_per_share) if v is not None]
    if candidates:
        t_med = median(candidates)

    # Quality signals
    piotroski = _get_latest_piotroski(conn, ticker)
    roic = _get_latest_roic(conn, ticker)
    try:
        rf = count_red_flags(conn, ticker)
        red_count = rf["count"]
    except Exception:
        red_count = None

    return CandidateSnapshot(
        ticker=ticker,
        sector=sector,
        stage_a_passed=stage_a_passed,
        dcf_per_share=triangle.dcf_per_share,
        relative_preferred=triangle.relative_preferred_per_share,
        relative_median=triangle.relative_median_per_share,
        triangle_floor=triangle.pessimistic_floor,
        triangle_median=t_med,
        spot_price=spot,
        mos_vs_dcf=_mos(spot, triangle.dcf_per_share),
        mos_vs_relative_preferred=_mos(spot, triangle.relative_preferred_per_share),
        mos_vs_triangle_median=_mos(spot, t_med),
        piotroski_fscore=piotroski,
        red_flag_count=red_count,
        roic_latest=roic,
        rank_score=None,
        errors=errors,
    )


# --- Pipeline -------------------------------------------------------------

def _rank_key(snap: CandidateSnapshot, method: str) -> float:
    """None değerleri en arkaya at (küçük sentinel)."""
    if method == "dcf":
        val = snap.mos_vs_dcf
    elif method == "relative_preferred":
        val = snap.mos_vs_relative_preferred
    elif method == "stage_b_composite":
        val = snap.stage_b_composite
    else:   # triangle_median
        val = snap.mos_vs_triangle_median
    return val if val is not None else -1e9


def _rebuild_with_extras(
    snap: CandidateSnapshot, *,
    stage_b_composite: Optional[float] = None,
    stage_c_passed: Optional[bool] = None,
    stage_c_reasons: Optional[list[str]] = None,
    rank_score: Optional[float] = None,
) -> CandidateSnapshot:
    """Frozen dataclass rebuild helper."""
    return CandidateSnapshot(
        ticker=snap.ticker, sector=snap.sector,
        stage_a_passed=snap.stage_a_passed,
        dcf_per_share=snap.dcf_per_share,
        relative_preferred=snap.relative_preferred,
        relative_median=snap.relative_median,
        triangle_floor=snap.triangle_floor,
        triangle_median=snap.triangle_median,
        spot_price=snap.spot_price,
        mos_vs_dcf=snap.mos_vs_dcf,
        mos_vs_relative_preferred=snap.mos_vs_relative_preferred,
        mos_vs_triangle_median=snap.mos_vs_triangle_median,
        piotroski_fscore=snap.piotroski_fscore,
        red_flag_count=snap.red_flag_count,
        roic_latest=snap.roic_latest,
        stage_b_composite=stage_b_composite if stage_b_composite is not None else snap.stage_b_composite,
        stage_c_passed=stage_c_passed if stage_c_passed is not None else snap.stage_c_passed,
        stage_c_reasons_failed=stage_c_reasons if stage_c_reasons is not None else snap.stage_c_reasons_failed,
        rank_score=rank_score if rank_score is not None else snap.rank_score,
        errors=snap.errors,
    )


def run_layer1_pipeline(
    conn: sqlite3.Connection,
    *,
    top_n: int = DEFAULT_TOP_N,
    ranking_method: str = "triangle_median",
    include_stage_b: bool = False,
    include_stage_c: bool = False,
    stage_b_top_n: int = DEFAULT_STAGE_B_TOP_N,
    include_failures: bool = False,
    persist_stage_a: bool = True,
    persist_stage_b: bool = True,
    persist_stage_c: bool = True,
    now: Optional[datetime] = None,
) -> Layer1PipelineReport:
    """Layer 1 end-to-end: A [→ B] [→ C] + Layer 2 snapshot + ranking.

    include_stage_b=True → composite skor compute, ranking_method='stage_b_composite' kullanılabilir
    include_stage_c=True → Stage C filter (implies Stage B if stage_b_top_n limit uygulanacak)
    stage_b_top_n → Stage C'ye girecek max ticker (Stage B skorlarına göre top-N)
    include_failures=True → Stage A'dan geçmeyenler de snapshot
    """
    if ranking_method not in RANKING_METHODS:
        raise ValueError(
            f"ranking_method must be one of {RANKING_METHODS}, got {ranking_method!r}"
        )
    if ranking_method == "stage_b_composite" and not include_stage_b:
        raise ValueError(
            "ranking_method='stage_b_composite' require include_stage_b=True"
        )

    as_of = (now or datetime.now(timezone.utc)).date().isoformat()

    # 1. Stage A
    stage_a_results = run_stage_a(conn, persist=persist_stage_a, now=now)
    universe_size = len(stage_a_results)
    passers = {r.ticker for r in stage_a_results if r.passed}

    # Snapshot evreni
    if include_failures:
        snapshot_tickers = [r.ticker for r in stage_a_results]
    else:
        snapshot_tickers = [r.ticker for r in stage_a_results if r.passed]

    # 2. Stage B (opsiyonel) — composite score, passers üzerinde
    stage_b_by_ticker: dict[str, StageBResult] = {}
    if include_stage_b and snapshot_tickers:
        stage_b_results = run_stage_b(
            conn, snapshot_tickers, persist=persist_stage_b, now=now,
        )
        stage_b_by_ticker = {r.ticker: r for r in stage_b_results}

    # 3. Stage C (opsiyonel) — deep anti-trap
    stage_c_by_ticker: dict[str, StageCResult] = {}
    stage_c_pass_count = 0
    if include_stage_c:
        # Stage C input: Stage B varsa top-N by composite, yoksa tüm snapshot_tickers
        # stage_b_top_n=0 → limitsiz (tüm Stage B passer'ları Stage C'ye gider)
        if include_stage_b and stage_b_by_ticker:
            sorted_by_composite = sorted(
                stage_b_by_ticker.values(),
                key=lambda r: r.composite_score if r.composite_score is not None else -1,
                reverse=True,
            )
            if stage_b_top_n:
                stage_c_input = [r.ticker for r in sorted_by_composite[:stage_b_top_n]]
            else:
                stage_c_input = [r.ticker for r in sorted_by_composite]
        else:
            stage_c_input = list(snapshot_tickers)

        stage_c_results = run_stage_c(
            conn, stage_c_input, persist=persist_stage_c, now=now,
        )
        stage_c_by_ticker = {r.ticker: r for r in stage_c_results}
        stage_c_pass_count = sum(1 for r in stage_c_results if r.passed)

        # Filter final output to Stage C passers only
        snapshot_tickers = [
            t for t in snapshot_tickers
            if t in stage_c_by_ticker and stage_c_by_ticker[t].passed
        ]

    # 4. Layer 2 snapshot + attach Stage B/C info
    ranked: list[CandidateSnapshot] = []
    for ticker in snapshot_tickers:
        stage_a_passed = ticker in passers
        snap = build_candidate_snapshot(conn, ticker, stage_a_passed)

        b_score = None
        if ticker in stage_b_by_ticker:
            b_score = stage_b_by_ticker[ticker].composite_score

        c_pass = None
        c_reasons: list[str] = []
        if ticker in stage_c_by_ticker:
            c_pass = stage_c_by_ticker[ticker].passed
            c_reasons = list(stage_c_by_ticker[ticker].reasons_failed)

        rebuilt = _rebuild_with_extras(
            snap,
            stage_b_composite=b_score,
            stage_c_passed=c_pass,
            stage_c_reasons=c_reasons,
            rank_score=None,  # set next
        )
        ranked.append(_rebuild_with_extras(
            rebuilt, rank_score=_rank_key(rebuilt, ranking_method),
        ))

    ranked.sort(key=lambda s: s.rank_score or -1e9, reverse=True)

    return Layer1PipelineReport(
        as_of_date=as_of,
        universe_size=universe_size,
        stage_a_passed=len(passers),
        stage_b_scored=len(stage_b_by_ticker),
        stage_c_passed=stage_c_pass_count,
        ranking_method=ranking_method,
        candidates=ranked[:top_n] if top_n else ranked,
    )
