"""Full S&P 500 backfill orchestrator.

Tek komutla tüm pipeline:
  1. Universe refresh (datahub.io → companies tablosu)
  2. SEC EDGAR companyfacts (400+ ticker × 27 concept × 10 yıl)
  3. yfinance prices (400+ ticker × 10 yıl daily)
  4. Metric hesapları (Piotroski + Beneish + Greenblatt + ROIC)
  5. Stage A hard filter
  6. Stage B composite (optional)
  7. Stage C deep anti-trap (optional)

Spec Bölüm 9.2: ~4000 API call first-time, 3-5 saat. Rate limit'ler
(SEC 2/sn, yfinance yayılmış) içinde ilerler.

Freshness guards: varsayılan 6 gün içinde son başarılı refresh varsa atlar.
Per-ticker failure'lar loglanır, akış devam eder.
"""
from __future__ import annotations

import logging
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from vi.config import DATA_DIR
from vi.scheduler.freshness import get_data_freshness
from vi.scheduler.refresh_log import refresh_session

log = logging.getLogger(__name__)


DEFAULT_FRESH_THRESHOLD_DAYS: float = 6.0


@dataclass
class BackfillConfig:
    # Step skip flags — testing / partial reruns için
    skip_universe: bool = False
    skip_companyfacts: bool = False
    skip_prices: bool = False
    skip_splits: bool = False
    skip_betas: bool = False
    skip_metrics: bool = False
    skip_stage_a: bool = False
    skip_stage_b: bool = False
    skip_stage_c: bool = False

    # Ticker subset — belirli ticker'larda test için
    tickers: Optional[list[str]] = None

    # Freshness guard: son başarılı refresh N günden yeniyse skip
    fresh_threshold_days: float = DEFAULT_FRESH_THRESHOLD_DAYS
    force_refresh: bool = False   # True ise freshness guard bypass

    # Damodaran refresh dizini
    damodaran_cache_dir: Optional[Path] = None


@dataclass
class StepResult:
    name: str
    status: str                          # 'success' | 'failed' | 'skipped'
    duration_sec: float
    records: int = 0
    error: Optional[str] = None
    extra: dict = field(default_factory=dict)


@dataclass
class BackfillReport:
    started_at: str
    finished_at: str
    total_duration_sec: float
    steps: list[StepResult] = field(default_factory=list)

    @property
    def failed_steps(self) -> list[StepResult]:
        return [s for s in self.steps if s.status == "failed"]

    @property
    def all_successful(self) -> bool:
        return all(s.status in ("success", "skipped") for s in self.steps)

    def get(self, name: str) -> Optional[StepResult]:
        for s in self.steps:
            if s.name == name:
                return s
        return None


# --- Freshness check -----------------------------------------------------

def _is_fresh(
    conn: sqlite3.Connection,
    dataset: str,
    threshold_days: float,
) -> bool:
    freshness = get_data_freshness(conn, dataset=dataset)
    info = freshness.get(dataset)
    if info is None or info.age_days is None:
        return False
    return info.age_days <= threshold_days and info.last_status == "success"


# --- Individual step runners ---------------------------------------------

def _step_universe(conn, config: BackfillConfig) -> StepResult:
    name = "universe"
    start = time.monotonic()

    if config.skip_universe:
        return StepResult(name=name, status="skipped", duration_sec=0)
    if not config.force_refresh and _is_fresh(conn, name, config.fresh_threshold_days):
        return StepResult(name=name, status="skipped", duration_sec=0,
                           extra={"reason": "fresh"})

    from vi.collectors.universe import refresh_universe

    try:
        with refresh_session(conn, name) as state:
            diff = refresh_universe(conn)
            state.records_updated = len(diff.added) + len(diff.removed)
        total = conn.execute(
            "SELECT COUNT(*) c FROM companies WHERE status = 'active'"
        ).fetchone()["c"]
        return StepResult(
            name=name, status="success", duration_sec=time.monotonic() - start,
            records=total,
            extra={"added": len(diff.added), "removed": len(diff.removed)},
        )
    except Exception as exc:   # noqa: BLE001
        log.exception("universe refresh failed")
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error=str(exc)[:200],
        )


def _target_tickers(conn, config: BackfillConfig) -> list[tuple[str, int]]:
    """(ticker, cik) listesi — config.tickers varsa o, yoksa tüm aktif."""
    if config.tickers:
        placeholders = ",".join(["?"] * len(config.tickers))
        rows = conn.execute(
            f"""SELECT ticker, cik FROM companies
                WHERE ticker IN ({placeholders}) AND cik IS NOT NULL""",
            [t.upper() for t in config.tickers],
        ).fetchall()
    else:
        rows = conn.execute(
            """SELECT ticker, cik FROM companies
               WHERE status = 'active' AND cik IS NOT NULL
               ORDER BY ticker"""
        ).fetchall()
    return [(r["ticker"], int(r["cik"])) for r in rows]


def _step_companyfacts(conn, config: BackfillConfig) -> StepResult:
    name = "companyfacts"
    start = time.monotonic()

    if config.skip_companyfacts:
        return StepResult(name=name, status="skipped", duration_sec=0)
    if not config.force_refresh and _is_fresh(conn, name, config.fresh_threshold_days):
        return StepResult(name=name, status="skipped", duration_sec=0,
                           extra={"reason": "fresh"})

    from vi.collectors.sec_edgar import CompanyRef, collect_company, make_sec_session

    targets = _target_tickers(conn, config)
    if not targets:
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error="No target tickers with CIK",
        )

    total_rows = 0
    failed: list[str] = []
    try:
        with refresh_session(conn, name) as state:
            session = make_sec_session()
            try:
                for ticker, cik in targets:
                    try:
                        n = collect_company(CompanyRef(ticker, cik), conn, session=session)
                        conn.commit()
                        total_rows += n
                    except Exception as exc:   # noqa: BLE001
                        log.warning("%s companyfacts failed: %s", ticker, exc)
                        failed.append(ticker)
            finally:
                session.close()
            state.records_updated = total_rows

        return StepResult(
            name=name, status="success", duration_sec=time.monotonic() - start,
            records=total_rows,
            extra={"tickers_processed": len(targets), "failed": failed[:20]},
        )
    except Exception as exc:
        log.exception("companyfacts step failed")
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error=str(exc)[:200],
        )


def _step_prices(conn, config: BackfillConfig) -> StepResult:
    name = "prices"
    start = time.monotonic()

    if config.skip_prices:
        return StepResult(name=name, status="skipped", duration_sec=0)
    if not config.force_refresh and _is_fresh(conn, name, config.fresh_threshold_days):
        return StepResult(name=name, status="skipped", duration_sec=0,
                           extra={"reason": "fresh"})

    from vi.collectors.yfinance_prices import collect_all

    targets = _target_tickers(conn, config)
    tickers = [t for t, _ in targets]
    if not tickers:
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error="No target tickers",
        )

    try:
        with refresh_session(conn, name) as state:
            results = collect_all(conn, tickers, incremental=True)
            total = sum(n for n in results.values() if n > 0)
            state.records_updated = total
            failed = [t for t, n in results.items() if n < 0]

        return StepResult(
            name=name, status="success", duration_sec=time.monotonic() - start,
            records=total,
            extra={"tickers_processed": len(tickers), "failed": failed[:20]},
        )
    except Exception as exc:
        log.exception("prices step failed")
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error=str(exc)[:200],
        )


def _step_splits(conn, config: BackfillConfig) -> StepResult:
    """Stock splits — yfinance'ten historical bölünmeler çek.

    Metrics step'inden ÖNCE çalışmalı: Piotroski eq_offer ve Stage B buyback
    skoru split-adjusted share count bekler. Nadir eventler — yılda 1-2
    ticker için yenilenir, çoğu ticker no-op.
    """
    name = "splits"
    start = time.monotonic()

    if config.skip_splits:
        return StepResult(name=name, status="skipped", duration_sec=0)
    if not config.force_refresh and _is_fresh(conn, name, config.fresh_threshold_days):
        return StepResult(name=name, status="skipped", duration_sec=0,
                           extra={"reason": "fresh"})

    from vi.collectors.yfinance_splits import collect_all

    targets = _target_tickers(conn, config)
    tickers = [t for t, _ in targets]
    if not tickers:
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error="No target tickers",
        )

    try:
        with refresh_session(conn, name) as state:
            results = collect_all(conn, tickers)
            total = sum(n for n in results.values() if n > 0)
            state.records_updated = total
            failed = [t for t, n in results.items() if n < 0]
            with_splits = sum(1 for n in results.values() if n > 0)

        return StepResult(
            name=name, status="success", duration_sec=time.monotonic() - start,
            records=total,
            extra={
                "tickers_processed": len(tickers),
                "tickers_with_splits": with_splits,
                "failed": failed[:20],
            },
        )
    except Exception as exc:
        log.exception("splits step failed")
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error=str(exc)[:200],
        )


def _step_betas(conn, config: BackfillConfig) -> StepResult:
    """yfinance beta (5-yıl) — CAPM WACC için latest-only kayıt.

    Metrics step'inden ÖNCE çalışır: WACC hesabı güncel beta ister.
    "Latest" semantiği: tek satır tutar, yıl geçtikçe duplicate oluşmaz.
    """
    name = "betas"
    start = time.monotonic()

    if config.skip_betas:
        return StepResult(name=name, status="skipped", duration_sec=0)
    if not config.force_refresh and _is_fresh(conn, name, config.fresh_threshold_days):
        return StepResult(name=name, status="skipped", duration_sec=0,
                           extra={"reason": "fresh"})

    from vi.collectors.yfinance_betas import collect_all

    targets = _target_tickers(conn, config)
    tickers = [t for t, _ in targets]
    if not tickers:
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error="No target tickers",
        )

    try:
        with refresh_session(conn, name) as state:
            results = collect_all(conn, tickers)
            total = sum(n for n in results.values() if n > 0)
            state.records_updated = total
            no_beta = sum(1 for n in results.values() if n == 0)
            failed = [t for t, n in results.items() if n < 0]

        return StepResult(
            name=name, status="success", duration_sec=time.monotonic() - start,
            records=total,
            extra={
                "tickers_processed": len(tickers),
                "tickers_with_beta": total,
                "tickers_without_beta": no_beta,
                "failed": failed[:20],
            },
        )
    except Exception as exc:
        log.exception("betas step failed")
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error=str(exc)[:200],
        )


def _step_metrics(conn, config: BackfillConfig) -> StepResult:
    name = "metrics"
    start = time.monotonic()

    if config.skip_metrics:
        return StepResult(name=name, status="skipped", duration_sec=0)

    from vi.metrics.runner import process_all, process_ticker

    try:
        with refresh_session(conn, name) as state:
            if config.tickers:
                total = 0
                for t in config.tickers:
                    try:
                        total += process_ticker(conn, t.upper())
                    except Exception:
                        log.exception("%s metrics failed", t)
            else:
                results = process_all(conn)
                total = sum(n for n in results.values() if n > 0)
            state.records_updated = total

        return StepResult(
            name=name, status="success", duration_sec=time.monotonic() - start,
            records=total,
        )
    except Exception as exc:
        log.exception("metrics step failed")
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error=str(exc)[:200],
        )


def _step_stage_a(conn, config: BackfillConfig) -> StepResult:
    name = "stage_a"
    start = time.monotonic()
    if config.skip_stage_a:
        return StepResult(name=name, status="skipped", duration_sec=0)

    from vi.layer1.stage_a import run_stage_a

    try:
        with refresh_session(conn, name) as state:
            tickers = config.tickers if config.tickers else None
            if tickers is not None:
                tickers = [t.upper() for t in tickers]
            results = run_stage_a(conn, tickers=tickers, persist=True)
            passers = sum(1 for r in results if r.passed)
            state.records_updated = passers

        return StepResult(
            name=name, status="success", duration_sec=time.monotonic() - start,
            records=passers,
            extra={"total_evaluated": len(results), "passers": passers},
        )
    except Exception as exc:
        log.exception("stage_a step failed")
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error=str(exc)[:200],
        )


def _stage_a_passers(conn, config: BackfillConfig) -> list[str]:
    sql = """SELECT ticker FROM stage_a_results
             WHERE passed = 1 AND evaluation_date = (
                 SELECT MAX(evaluation_date) FROM stage_a_results
             )"""
    params: list = []
    if config.tickers:
        placeholders = ",".join(["?"] * len(config.tickers))
        sql += f" AND ticker IN ({placeholders})"
        params = [t.upper() for t in config.tickers]
    rows = conn.execute(sql, params).fetchall()
    return [r["ticker"] for r in rows]


def _step_stage_b(conn, config: BackfillConfig) -> StepResult:
    name = "stage_b"
    start = time.monotonic()
    if config.skip_stage_b:
        return StepResult(name=name, status="skipped", duration_sec=0)

    from vi.layer1.stage_b import run_stage_b

    passers = _stage_a_passers(conn, config)
    if not passers:
        return StepResult(
            name=name, status="success", duration_sec=time.monotonic() - start,
            records=0, extra={"reason": "no_stage_a_passers"},
        )

    try:
        with refresh_session(conn, name) as state:
            results = run_stage_b(conn, passers, persist=True)
            scored = sum(1 for r in results if r.composite_score is not None)
            state.records_updated = scored

        return StepResult(
            name=name, status="success", duration_sec=time.monotonic() - start,
            records=scored,
            extra={"input_tickers": len(passers)},
        )
    except Exception as exc:
        log.exception("stage_b step failed")
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error=str(exc)[:200],
        )


def _step_stage_c(conn, config: BackfillConfig) -> StepResult:
    name = "stage_c"
    start = time.monotonic()
    if config.skip_stage_c:
        return StepResult(name=name, status="skipped", duration_sec=0)

    from vi.layer1.stage_c import run_stage_c

    passers = _stage_a_passers(conn, config)
    if not passers:
        return StepResult(
            name=name, status="success", duration_sec=time.monotonic() - start,
            records=0, extra={"reason": "no_stage_a_passers"},
        )

    try:
        with refresh_session(conn, name) as state:
            results = run_stage_c(conn, passers, persist=True)
            passed = sum(1 for r in results if r.passed)
            state.records_updated = passed

        return StepResult(
            name=name, status="success", duration_sec=time.monotonic() - start,
            records=passed,
            extra={"input_tickers": len(passers), "passers": passed},
        )
    except Exception as exc:
        log.exception("stage_c step failed")
        return StepResult(
            name=name, status="failed", duration_sec=time.monotonic() - start,
            error=str(exc)[:200],
        )


# --- Main runner ---------------------------------------------------------

def run_full_backfill(
    conn: sqlite3.Connection,
    config: Optional[BackfillConfig] = None,
    *,
    progress: Optional[Callable[[StepResult], None]] = None,
) -> BackfillReport:
    """Full backfill pipeline.

    progress: her step sonunda çağrılan callback (ilerleme için CLI'da kullanılır).
    """
    cfg = config or BackfillConfig()
    started = datetime.now(timezone.utc)
    overall_start = time.monotonic()

    steps_sequence = [
        _step_universe,
        _step_companyfacts,
        _step_prices,
        _step_splits,          # metrics'ten önce: Piotroski eq_offer split-adjusted bekler
        _step_betas,           # metrics'ten önce: CAPM WACC güncel beta ister
        _step_metrics,
        _step_stage_a,
        _step_stage_b,
        _step_stage_c,
    ]
    step_results: list[StepResult] = []
    for fn in steps_sequence:
        result = fn(conn, cfg)
        step_results.append(result)
        if progress is not None:
            try:
                progress(result)
            except Exception:   # noqa: BLE001
                log.exception("progress callback error")

    finished = datetime.now(timezone.utc)
    return BackfillReport(
        started_at=started.isoformat(timespec="seconds"),
        finished_at=finished.isoformat(timespec="seconds"),
        total_duration_sec=time.monotonic() - overall_start,
        steps=step_results,
    )
