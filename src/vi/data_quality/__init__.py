"""Data Quality Gate — mimari prensip: "analiz yapılan her şirketin datası tam olmalı".

Stage A/B/C gibi filter katmanlarına giriş ön-koşulu. İki sorumluluk:
  1. Completeness check: ticker X bu scope için hazır mı? → data_completeness
  2. Collector observability: her collector run'ını collector_runs'a yazar

Public API:
  - compute_completeness(conn, ticker, scope) → Completeness
  - is_ready(conn, ticker, scope) → bool (cached fast-path)
  - compute_for_universe(conn, tickers, scope) → list[Completeness]
  - record_collector_run(conn, ...) → run_id
  - collector_run(conn, collector, ticker, ...) → context manager

Mevcut scope'lar `requirements.SCOPE_REQUIREMENTS` içindedir.
"""
from __future__ import annotations

from .audit import AuditReport, TickerAudit, format_summary, run_audit
from .checker import (
    Completeness, compute_completeness, compute_for_universe,
    get_completeness, is_ready,
)
from .observability import collector_run, record_collector_run
from .requirements import CheckResult, Requirement, SCOPE_REQUIREMENTS

__all__ = [
    "AuditReport", "TickerAudit", "format_summary", "run_audit",
    "CheckResult", "Requirement", "SCOPE_REQUIREMENTS",
    "Completeness", "compute_completeness", "compute_for_universe",
    "get_completeness", "is_ready",
    "collector_run", "record_collector_run",
]
