"""Collector observability — collector_runs tablosuna per-run kayıt.

İki kullanım şekli:
  1. `record_collector_run(conn, collector, status, ticker=..., ...)` — düz INSERT
  2. `with collector_run(conn, "sec_edgar", ticker="AAPL") as h:` — context manager
     otomatik success/failed + süre kayıt; exception'ı yakalar ama yeniden raise eder.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

log = logging.getLogger(__name__)


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_collector_run(
    conn: sqlite3.Connection,
    collector: str,
    status: str,
    *,
    ticker: Optional[str] = None,
    started_at: Optional[str] = None,
    finished_at: Optional[str] = None,
    records_written: Optional[int] = None,
    error_message: Optional[str] = None,
    context: Optional[dict] = None,
) -> int:
    """Tek satır INSERT. Başarılı/başarısız/skipped/partial kayıt için ortak kapı."""
    finished = finished_at or _iso_now()
    started = started_at or finished
    cur = conn.execute(
        """INSERT INTO collector_runs
            (collector, ticker, started_at, finished_at, status,
             records_written, error_message, context)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            collector, ticker, started, finished, status,
            records_written, error_message,
            json.dumps(context or {}, default=str, separators=(",", ":")),
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


@dataclass
class RunHandle:
    """collector_run context içinde çağrılır — run metadata'yı mutate et."""
    records_written: int = 0
    status: Optional[str] = None          # override (default: success/failed)
    context: dict = field(default_factory=dict)

    def set_records(self, n: int) -> None:
        self.records_written = int(n)

    def mark_partial(self, reason: str = "") -> None:
        """Exception yok ama tam başarılı da değil (ör. bazı yıllar eksik)."""
        self.status = "partial"
        if reason:
            self.context["partial_reason"] = reason

    def mark_skipped(self, reason: str = "") -> None:
        """Hiç dokunulmadan atlandı (ör. cache hit, rate limit wait)."""
        self.status = "skipped"
        if reason:
            self.context["skipped_reason"] = reason

    def add_context(self, **kw) -> None:
        self.context.update(kw)


@contextmanager
def collector_run(
    conn: sqlite3.Connection,
    collector: str,
    *,
    ticker: Optional[str] = None,
    **extra_context,
):
    """Collector çağrısını saran context manager.

    Exception olursa status='failed' + error_message yazar ve exception'ı
    yeniden raise eder. Başarılıysa handle.status atanmamışsa 'success'.

    Kullanım:
        with collector_run(conn, "sec_edgar_companyfacts", ticker="AAPL") as h:
            rows = fetch_and_write(...)
            h.set_records(len(rows))
    """
    started = _iso_now()
    handle = RunHandle(context=dict(extra_context))
    err: Optional[str] = None
    try:
        yield handle
    except Exception as exc:
        handle.status = "failed"
        err = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        finished = _iso_now()
        final_status = handle.status or "success"
        record_collector_run(
            conn, collector, final_status,
            ticker=ticker, started_at=started, finished_at=finished,
            records_written=handle.records_written,
            error_message=err,
            context=handle.context,
        )
