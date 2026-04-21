"""SEC EDGAR için paylaşılan rate limiter + submissions disk cache.

`sec_edgar` (companyfacts) ve `sec_events` (submissions) aynı SEC IP'sine vurur.
Tek paylaşılan token-bucket ile toplam akış resmi 10 req/s sınırının altında kalır.

submissions.json her iki collector tarafından da kullanılır (sec_events parse
eder; sec_edgar "yeni 10-K var mı?" skip kararı için okur). Disk cache tek
fetch → iki okur: weekly job'ta sequential akış + cache ile duplicate HTTP
elimine edilir.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Optional

import requests

from vi.collectors.rate_limit import RateLimiter
from vi.config import DATA_DIR, require_sec_user_agent

log = logging.getLogger(__name__)

# SEC resmi sert limiti 10 req/sn (https://www.sec.gov/developer#best-practices).
# 8 muhafazakar üst sınır: burst'lere karşı 2 req/sn headroom + paralel client'lere
# (örn. test + production aynı anda) dayanıklı. Artırılırsa 429 "Too Many Requests"
# riski artar; 10'a kadar teorik olarak mümkün.
SEC_RATE_LIMITER = RateLimiter(calls_per_second=9.0)

SUBMISSIONS_CACHE_DIR: Path = DATA_DIR / "cache" / "sec_submissions"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"


def make_sec_session(user_agent: Optional[str] = None) -> requests.Session:
    """SEC EDGAR için User-Agent + gzip hazır Session."""
    s = requests.Session()
    s.headers.update({
        "User-Agent": user_agent or require_sec_user_agent(),
        "Accept-Encoding": "gzip, deflate",
        "Accept": "application/json",
    })
    return s


def _submissions_cache_path(cik: int) -> Path:
    return SUBMISSIONS_CACHE_DIR / f"CIK{cik:010d}.json"


def fetch_submissions_cached(
    cik: int,
    session: requests.Session,
    *,
    rate_limiter: RateLimiter = SEC_RATE_LIMITER,
    timeout: float = 30.0,
    max_age_hours: float = 24.0,
) -> dict:
    """submissions.json'u disk cache'ten okur; TTL dolmuşsa fetch + yaz.

    404 → FileNotFoundError. Cache kirliyse (JSON parse hatası) fetch'e düşer.
    """
    path = _submissions_cache_path(cik)
    if path.exists():
        age_s = time.time() - path.stat().st_mtime
        if age_s < max_age_hours * 3600:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                log.warning("submissions cache bozuk, yeniden fetch: CIK=%d", cik)

    url = SUBMISSIONS_URL.format(cik=cik)
    rate_limiter.wait()
    resp = session.get(url, timeout=timeout)
    if resp.status_code == 404:
        raise FileNotFoundError(f"SEC submissions not found for CIK={cik}")
    resp.raise_for_status()
    payload = resp.json()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")
    except OSError as e:
        log.warning("submissions cache write başarısız (CIK=%d): %s", cik, e)
    return payload
