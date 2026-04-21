"""SEC EDGAR 13F-HR collector.

Institutional investment managers (>$100M AUM) quarterly holdings disclosure.

Pipeline:
  submissions.json → filter form='13F-HR' → list[Filing13F]
  filing_index.json → information table XML → list[Holding13F]
  aggregate by CUSIP (sub-manager rows sum up)

Value unit convention (SEC amendment, 2023-01-03+):
  - filing_date >= 2023-01-03: value in dollars
  - before: value in $1000s (multiply by 1000)
"""
from __future__ import annotations

import logging
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Optional

import requests

from vi.collectors.rate_limit import RateLimiter
from vi.collectors.sec_shared import (
    SEC_RATE_LIMITER, fetch_submissions_cached, make_sec_session,
)

log = logging.getLogger(__name__)

ARCHIVES_BASE = "https://www.sec.gov/Archives/edgar/data"
NS_13F = "{http://www.sec.gov/edgar/document/thirteenf/informationtable}"

# 2023-01-03'ten itibaren value $1 bazında (öncesi $1000s). SEC amendment.
VALUE_UNIT_DOLLARS_FROM = "2023-01-03"


@dataclass(frozen=True)
class Filing13F:
    """Tek bir 13F-HR filing metadata."""
    cik: int
    accession_number: str           # "0001193125-26-054580"
    filing_date: str                # "2026-02-17"
    period_of_report: str           # "2025-12-31"
    primary_document: str           # submissions.json'dan
    quarter_label: str              # "2025Q4"

    @property
    def archive_dir_url(self) -> str:
        accn_nd = self.accession_number.replace("-", "")
        return f"{ARCHIVES_BASE}/{self.cik}/{accn_nd}/"

    @property
    def value_multiplier(self) -> int:
        """Pre-2023 filings $1000s → 1000, post → 1."""
        return 1 if self.filing_date >= VALUE_UNIT_DOLLARS_FROM else 1000


@dataclass
class Holding13F:
    """Aggregate holding — bir filing içinde tek CUSIP için toplanmış."""
    name_of_issuer: str
    cusip: str
    title_of_class: str
    value_usd: int                  # dolar (aggregate, value_multiplier uygulanmış)
    shares: int                     # sshPrnamtType='SH' olanlar toplamı
    put_call: Optional[str] = None  # None / "Put" / "Call"

    def merge(self, other: "Holding13F") -> None:
        self.value_usd += other.value_usd
        self.shares += other.shares


@dataclass
class ParsedFiling:
    filing: Filing13F
    holdings: list[Holding13F] = field(default_factory=list)


def _period_to_quarter(period: str) -> str:
    """'2025-12-31' → '2025Q4'."""
    y, m, _ = period.split("-")
    q = (int(m) - 1) // 3 + 1
    return f"{y}Q{q}"


def list_13f_filings(
    cik: int,
    session: requests.Session,
    *,
    rate_limiter: RateLimiter = SEC_RATE_LIMITER,
    limit: Optional[int] = None,
) -> list[Filing13F]:
    """CIK'in 13F-HR filings listesini döndür (en yenisi ilk).

    submissions.json 'recent' bloğu son ~1000 filing; 13F quarterly olduğu için
    4-8 yıllık history kolayca sığar. Daha eski history için filings.files'a
    bakmak gerek (bu v1'de yok).
    """
    subs = fetch_submissions_cached(cik, session, rate_limiter=rate_limiter)
    recent = subs.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    dates = recent.get("filingDate", [])
    accns = recent.get("accessionNumber", [])
    primary_docs = recent.get("primaryDocument", [])
    report_dates = recent.get("reportDate", [])

    out: list[Filing13F] = []
    for i, form in enumerate(forms):
        if form != "13F-HR":
            continue
        period = report_dates[i] if i < len(report_dates) else ""
        if not period:
            continue
        out.append(Filing13F(
            cik=cik,
            accession_number=accns[i],
            filing_date=dates[i],
            period_of_report=period,
            primary_document=primary_docs[i] if i < len(primary_docs) else "",
            quarter_label=_period_to_quarter(period),
        ))
        if limit and len(out) >= limit:
            break
    return out


def _discover_info_table_filename(
    filing: Filing13F,
    session: requests.Session,
    rate_limiter: RateLimiter,
    timeout: float,
) -> Optional[str]:
    """Filing dizininden information table XML dosya adını bul.

    Heuristic: primary_doc.xml dışındaki ilk .xml dosyası (genelde '50240.xml',
    'informationtable.xml', 'form13fInfoTable.xml' gibi).
    """
    rate_limiter.wait()
    r = session.get(filing.archive_dir_url + "index.json", timeout=timeout)
    if r.status_code != 200:
        return None
    data = r.json()
    items = data.get("directory", {}).get("item", [])
    xmls = [it["name"] for it in items if it.get("name", "").lower().endswith(".xml")]
    if not xmls:
        return None
    candidates = [n for n in xmls if n.lower() != "primary_doc.xml"]
    return candidates[0] if candidates else None


def _parse_information_table(xml_text: str, value_multiplier: int) -> list[Holding13F]:
    """XML'den CUSIP bazında aggregate holdings üret."""
    root = ET.fromstring(xml_text)
    by_cusip: dict[tuple[str, Optional[str]], Holding13F] = {}

    for info in root.findall(f"{NS_13F}infoTable"):
        cusip = (info.findtext(f"{NS_13F}cusip") or "").strip()
        if not cusip:
            continue
        name = (info.findtext(f"{NS_13F}nameOfIssuer") or "").strip()
        title = (info.findtext(f"{NS_13F}titleOfClass") or "").strip()
        value_raw = info.findtext(f"{NS_13F}value") or "0"
        try:
            value_int = int(value_raw.replace(",", "")) * value_multiplier
        except ValueError:
            value_int = 0

        shrs_el = info.find(f"{NS_13F}shrsOrPrnAmt")
        shares = 0
        if shrs_el is not None:
            typ = (shrs_el.findtext(f"{NS_13F}sshPrnamtType") or "").strip().upper()
            amt = (shrs_el.findtext(f"{NS_13F}sshPrnamt") or "0").replace(",", "")
            if typ == "SH":
                try:
                    shares = int(amt)
                except ValueError:
                    shares = 0

        put_call = (info.findtext(f"{NS_13F}putCall") or "").strip() or None

        key = (cusip, put_call)
        if key in by_cusip:
            by_cusip[key].merge(Holding13F(
                name_of_issuer=name, cusip=cusip, title_of_class=title,
                value_usd=value_int, shares=shares, put_call=put_call,
            ))
        else:
            by_cusip[key] = Holding13F(
                name_of_issuer=name, cusip=cusip, title_of_class=title,
                value_usd=value_int, shares=shares, put_call=put_call,
            )

    return sorted(by_cusip.values(), key=lambda h: h.value_usd, reverse=True)


def fetch_information_table(
    filing: Filing13F,
    session: requests.Session,
    *,
    rate_limiter: RateLimiter = SEC_RATE_LIMITER,
    timeout: float = 30.0,
) -> list[Holding13F]:
    """Filing'in information table XML'ini çek + parse et."""
    info_name = _discover_info_table_filename(filing, session, rate_limiter, timeout)
    if not info_name:
        log.warning("Info table bulunamadı: %s", filing.accession_number)
        return []

    rate_limiter.wait()
    r = session.get(filing.archive_dir_url + info_name, timeout=timeout)
    if r.status_code != 200:
        log.warning("Info table fetch başarısız %s: %d", info_name, r.status_code)
        return []

    return _parse_information_table(r.text, filing.value_multiplier)


def fetch_parsed_filings(
    cik: int,
    *,
    quarters: int = 2,
    session: Optional[requests.Session] = None,
    rate_limiter: RateLimiter = SEC_RATE_LIMITER,
) -> list[ParsedFiling]:
    """Son N quarter için filing + holdings dön.

    İlk quarter diff için en az 2 gerekir (current + previous).
    """
    owns = session is None
    if owns:
        session = make_sec_session()
    try:
        filings = list_13f_filings(cik, session, rate_limiter=rate_limiter, limit=quarters)
        out: list[ParsedFiling] = []
        for f in filings:
            holdings = fetch_information_table(f, session, rate_limiter=rate_limiter)
            out.append(ParsedFiling(filing=f, holdings=holdings))
        return out
    finally:
        if owns:
            session.close()
