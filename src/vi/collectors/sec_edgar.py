"""SEC EDGAR companyfacts collector.

API: https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json
  - Auth: User-Agent header zorunlu (format: "Name email")
  - Rate limit: 10 req/sn sert; biz 2 req/sn uyguluyoruz (Bölüm 2.6)
  - Response: tüm us-gaap concept'lerin tarihsel tüm entry'leri tek çağrıda gelir

Tek bir companyfacts call'ı Piotroski + Beneish + Greenblatt'ın tamamını besler
(Bölüm 3.6, 4.6, 5.9 — ek network trafiği yok).
"""
from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Optional

import requests

from vi.collectors.rate_limit import RateLimiter
from vi.collectors.sec_shared import (
    SEC_RATE_LIMITER, fetch_submissions_cached, make_sec_session,
)
from vi.data_quality import collector_run
from vi.resolver import CONCEPTS, resolve_with_source

log = logging.getLogger(__name__)

COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
# SEC resmi limit: 10 req/s. sec_events ile aynı paylaşılan limiter (5 req/s) →
# paralel iki collector toplamda yine 10'un altında.
_DEFAULT_RATE_LIMITER = SEC_RATE_LIMITER


@dataclass(frozen=True)
class CompanyRef:
    ticker: str
    cik: int


def fetch_companyfacts(
    cik: int,
    session: requests.Session,
    *,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
    timeout: float = 30.0,
) -> dict:
    """SEC EDGAR companyfacts JSON'ını çeker. Rate limit'e uyar.

    404 → FileNotFoundError (CIK yok / şirket delisted).
    Diğer HTTPError'lar yukarı taşınır.
    """
    url = COMPANYFACTS_URL.format(cik=cik)
    rate_limiter.wait()
    resp = session.get(url, timeout=timeout)
    if resp.status_code == 404:
        raise FileNotFoundError(f"SEC companyfacts not found for CIK={cik}")
    resp.raise_for_status()
    return resp.json()


def extract_fundamentals(
    company_facts: dict,
    *,
    years: Iterable[int],
    period: str = "FY",
    concepts: Iterable[str] = CONCEPTS,
) -> list[dict]:
    """company_facts'ten (ticker-bağımsız) concept×year satırları döner.

    Her satır: {concept, fiscal_year, fiscal_period, period_end_date,
                filed_date, value, source_tag, filing_accession}.
    Resolve başarısız olan (concept, year) çiftleri atlanır.
    """
    rows: list[dict] = []
    for year in years:
        year_rows: list[dict] = []
        has_real_data = False
        for concept in concepts:
            rv = resolve_with_source(concept, company_facts, year, period)
            if rv is None:
                continue
            if rv.source_tag != "<default>":
                has_real_data = True
            year_rows.append({
                "concept": concept,
                "fiscal_year": year,
                "fiscal_period": period,
                "period_end_date": rv.period_end or None,
                "filed_date": rv.filed or None,
                "value": rv.value,
                "source_tag": rv.source_tag,
                "filing_accession": rv.accession,
            })
        # Yılda hiçbir "gerçek" concept resolve etmediyse default-dolgu satırlarını
        # atla — şirket o yıl raporlamıyor demektir.
        if has_real_data:
            rows.extend(year_rows)
    return rows


def upsert_fundamentals(conn: sqlite3.Connection, ticker: str, rows: list[dict]) -> int:
    """Satırları fundamentals tablosuna yazar (REPLACE). Kaç satır yazıldı döner."""
    if not rows:
        return 0
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = [
        (
            ticker,
            r["concept"],
            r["fiscal_year"],
            r["fiscal_period"],
            r["period_end_date"],
            r.get("filed_date"),
            r["value"],
            r["source_tag"],
            r["filing_accession"],
            now,
        )
        for r in rows
    ]
    conn.executemany(
        """
        INSERT OR REPLACE INTO fundamentals
            (ticker, concept, fiscal_year, fiscal_period, period_end_date,
             filed_date, value, source_tag, filing_accession, last_refreshed)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        payload,
    )
    return len(payload)


_VALID_PERIODS_COLLECT: tuple[str, ...] = ("FY", "Q1", "Q2", "Q3")
_FILING_FORMS_FY = ("10-K", "10-K/A")
_FILING_FORMS_Q = ("10-Q", "10-Q/A")


def _latest_db_filed_date(
    conn: sqlite3.Connection, ticker: str, period: str,
) -> Optional[str]:
    row = conn.execute(
        "SELECT MAX(filed_date) AS d FROM fundamentals "
        "WHERE ticker = ? AND fiscal_period = ? AND filed_date IS NOT NULL",
        (ticker, period),
    ).fetchone()
    return row["d"] if row and row["d"] else None


def _latest_submission_filing(
    submissions: dict, forms: Iterable[str],
) -> Optional[str]:
    """submissions.json'dan verilen form'lar için en güncel filingDate."""
    recent = submissions.get("filings", {}).get("recent", {})
    form_arr = recent.get("form", [])
    date_arr = recent.get("filingDate", [])
    form_set = set(forms)
    best: Optional[str] = None
    for f, d in zip(form_arr, date_arr):
        if f in form_set and d and (best is None or d > best):
            best = d
    return best


def collect_company(
    company: CompanyRef,
    conn: sqlite3.Connection,
    *,
    session: Optional[requests.Session] = None,
    years: Optional[Iterable[int]] = None,
    rate_limiter: RateLimiter = _DEFAULT_RATE_LIMITER,
    periods: Iterable[str] = ("FY",),
    incremental: bool = False,
) -> int:
    """Uçtan uca: fetch → resolve → upsert. Yazılan satır sayısını döner.

    periods: Hangi fiscal period'lar çekilsin. Default ('FY',) — yıllık 10-K.
    Çeyreklik (Q1/Q2/Q3) için: periods=('FY', 'Q1', 'Q2', 'Q3').
    Not: Q4 ayrı bir period değil; US GAAP'te Q4 verisi FY ve ilk 3 çeyreğin
    farkıyla türetilir (bu spec kapsamı dışı; mevcut resolver Q4'ü desteklemez).

    incremental=True: ucuz bir submissions.json lookup ile yeni 10-K (ve varsa
    10-Q) filing olup olmadığına bakar. Yoksa companyfacts fetch'ini atlar
    (2-5 MB transfer → 0). Weekly job'ta %95+ ticker skip edilir.
    """
    periods = tuple(periods)
    invalid = [p for p in periods if p not in _VALID_PERIODS_COLLECT]
    if invalid:
        raise ValueError(
            f"Geçersiz period(lar): {invalid}. Desteklenen: {_VALID_PERIODS_COLLECT}"
        )

    owns_session = session is None
    if owns_session:
        session = make_sec_session()

    with collector_run(
        conn, "sec_edgar_companyfacts",
        ticker=company.ticker, cik=company.cik, periods=list(periods),
        incremental=incremental,
    ) as h:
        try:
            if incremental and _should_skip_fetch(
                conn, company, periods, session, rate_limiter,
            ):
                h.mark_skipped("no_new_filing")
                return 0

            try:
                facts = fetch_companyfacts(
                    company.cik, session, rate_limiter=rate_limiter,
                )
            except FileNotFoundError:
                h.mark_skipped("companyfacts_404")
                return 0

            if years is None:
                current_year = datetime.now(timezone.utc).year
                years = range(current_year - 10, current_year + 1)

            years_tuple = tuple(years)
            total = 0
            for p in periods:
                rows = extract_fundamentals(facts, years=years_tuple, period=p)
                total += upsert_fundamentals(conn, company.ticker, rows)
            h.set_records(total)
            return total
        finally:
            if owns_session:
                session.close()


def _should_skip_fetch(
    conn: sqlite3.Connection,
    company: CompanyRef,
    periods: tuple[str, ...],
    session: requests.Session,
    rate_limiter: RateLimiter,
) -> bool:
    """Yeni 10-K (ve gerekirse 10-Q) yoksa True döner → companyfacts atlanır.

    Skip kriteri: her talep edilen period için DB'deki max(filed_date) >=
    submissions'daki ilgili formun en yeni filingDate'i. Eğer DB'de hiç row
    yoksa skip edilmez (ilk backfill).
    """
    needs_check_quarterly = any(p in ("Q1", "Q2", "Q3") for p in periods)

    try:
        subs = fetch_submissions_cached(
            company.cik, session, rate_limiter=rate_limiter,
        )
    except FileNotFoundError:
        return False

    fy_db = _latest_db_filed_date(conn, company.ticker, "FY")
    if fy_db is None:
        return False
    fy_latest = _latest_submission_filing(subs, _FILING_FORMS_FY)
    if fy_latest is None or fy_latest > fy_db:
        return False

    if needs_check_quarterly:
        q_latest = _latest_submission_filing(subs, _FILING_FORMS_Q)
        if q_latest is None:
            return True
        for p in periods:
            if p == "FY":
                continue
            q_db = _latest_db_filed_date(conn, company.ticker, p)
            if q_db is None or q_latest > q_db:
                return False

    return True


def save_raw_facts(dest_path, company_facts: dict) -> None:
    """Ham JSON'ı diske yaz (debug/backfill için opsiyonel)."""
    with open(dest_path, "w", encoding="utf-8") as f:
        json.dump(company_facts, f, indent=2)
