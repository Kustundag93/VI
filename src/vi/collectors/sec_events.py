"""SEC EDGAR 8-K / NT 10-K event collector.

Spec Bölüm 8.3 — Stage A hard filter için kritik event feed.

Endpoint: https://data.sec.gov/submissions/CIK{cik:010d}.json
  filings.recent → parallel arrays (form, filingDate, items, accessionNumber, ...)

Kritik item kodları (8-K):
  - 4.01 → auditor change
  - 4.02 → accounting restatement (non-reliance)
  - 5.02 → CEO/CFO/director departure

Kritik form'lar:
  - NT 10-K / NT 10-Q → late filing notification

Yalnızca kritik olaylar sec_events tablosuna yazılır (gürültü azalsın).
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Iterable, Optional

import requests

from vi.collectors.rate_limit import RateLimiter
from vi.collectors.sec_shared import (
    SEC_RATE_LIMITER, fetch_submissions_cached, make_sec_session,
)
from vi.data_quality import collector_run

log = logging.getLogger(__name__)

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
# sec_edgar ile aynı paylaşılan limiter — paralel akış güvenli.
_DEFAULT_RATE_LIMITER = SEC_RATE_LIMITER

CRITICAL_8K_ITEMS: frozenset[str] = frozenset({"4.01", "4.02", "5.02"})
CRITICAL_FORMS: frozenset[str] = frozenset({"NT 10-K", "NT 10-Q"})


@dataclass(frozen=True)
class SecEvent:
    cik: str
    ticker: str
    filing_date: str
    form: str
    items: str
    accession_number: str


def fetch_submissions(
    cik: int,
    session: requests.Session,
    *,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
    timeout: float = 30.0,
) -> dict:
    url = SUBMISSIONS_URL.format(cik=cik)
    rate_limiter.wait()
    r = session.get(url, timeout=timeout)
    if r.status_code == 404:
        raise FileNotFoundError(f"SEC submissions not found for CIK={cik}")
    r.raise_for_status()
    return r.json()


def _parse_items_field(raw: Optional[str]) -> set[str]:
    if not raw:
        return set()
    return {part.strip() for part in str(raw).split(",") if part.strip()}


def extract_events(
    submissions: dict,
    ticker: str,
    *,
    since_date: Optional[str] = None,
) -> list[SecEvent]:
    """Kritik item/form taşıyan filings'leri çıkarır.

    since_date: 'yyyy-mm-dd'. None → tüm 'recent' bloğu.
    """
    cik = str(submissions.get("cik", "")).lstrip("0") or "0"
    recent = submissions.get("filings", {}).get("recent", {})

    forms = recent.get("form", [])
    dates = recent.get("filingDate", [])
    items_arr = recent.get("items", [""] * len(forms))
    accns = recent.get("accessionNumber", [])

    out: list[SecEvent] = []
    for i, form in enumerate(forms):
        filing_date = dates[i] if i < len(dates) else ""
        if since_date and filing_date and filing_date < since_date:
            continue

        items_raw = items_arr[i] if i < len(items_arr) else ""
        item_set = _parse_items_field(items_raw)

        is_critical_form = form in CRITICAL_FORMS
        is_critical_8k = form == "8-K" and bool(item_set & CRITICAL_8K_ITEMS)

        if not (is_critical_form or is_critical_8k):
            continue

        out.append(SecEvent(
            cik=cik,
            ticker=ticker,
            filing_date=filing_date,
            form=form,
            items=items_raw or "",
            accession_number=accns[i] if i < len(accns) else "",
        ))
    return out


def upsert_events(conn: sqlite3.Connection, events: Iterable[SecEvent]) -> int:
    payload = [
        (e.cik, e.ticker, e.filing_date, e.form, e.items, e.accession_number)
        for e in events
    ]
    if not payload:
        return 0
    conn.executemany(
        """
        INSERT OR REPLACE INTO sec_events
            (cik, ticker, filing_date, form, items, accession_number)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        payload,
    )
    return len(payload)


def latest_event_date(conn: sqlite3.Connection, ticker: str) -> Optional[str]:
    row = conn.execute(
        "SELECT MAX(filing_date) AS d FROM sec_events WHERE ticker = ?",
        (ticker,),
    ).fetchone()
    return row["d"] if row and row["d"] else None


def collect_events(
    ticker: str,
    cik: int,
    conn: sqlite3.Connection,
    *,
    session: Optional[requests.Session] = None,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
    incremental: bool = True,
    write_submissions_cache: bool = False,
) -> int:
    """8-K / NT event refresh.

    write_submissions_cache=True: fetch edilen submissions.json disk cache'e
    de yazılır (sec_shared.SUBMISSIONS_CACHE_DIR). Weekly job companyfacts
    tarafında smart-skip bu cache'i okur — paylaşım tek submissions fetch
    ile iki collector'ü besler. Default False: testler etkilenmez.
    """
    owns = session is None
    if owns:
        session = make_sec_session()

    with collector_run(
        conn, "sec_events", ticker=ticker, cik=cik, incremental=incremental,
    ) as h:
        try:
            subs = fetch_submissions(cik, session, rate_limiter=rate_limiter)
        except FileNotFoundError:
            h.mark_skipped("submissions_404")
            return 0
        finally:
            if owns:
                session.close()

        if write_submissions_cache:
            _write_submissions_cache(cik, subs)

        since = latest_event_date(conn, ticker) if incremental else None
        events = extract_events(subs, ticker, since_date=since)
        written = upsert_events(conn, events)
        h.set_records(written)
        return written


def _write_submissions_cache(cik: int, subs: dict) -> None:
    """Best-effort: disk cache'e yaz; hata olursa loglayıp devam et."""
    import json
    from vi.collectors.sec_shared import SUBMISSIONS_CACHE_DIR
    path = SUBMISSIONS_CACHE_DIR / f"CIK{cik:010d}.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(subs), encoding="utf-8")
    except OSError as e:
        log.warning("submissions cache write başarısız (CIK=%d): %s", cik, e)
