"""SEC EDGAR için paylaşılan rate limiter.

`sec_edgar` (companyfacts) ve `sec_events` (submissions) aynı SEC IP'sine vurur.
Paralel kullanıldıklarında (Hamle 4 — weekly job'ta concurrent companyfacts/events),
toplam akışın resmi 10 req/s sınırını aşmaması için tek paylaşılan token-bucket
gerekir.

5 req/s güvenli yarı-tavan: 2 paralel worker × ortalama 0 bekleme = max 5 req/s.
RateLimiter zaten thread-safe (vi.collectors.rate_limit).
"""
from __future__ import annotations

from typing import Optional

import requests

from vi.collectors.rate_limit import RateLimiter
from vi.config import require_sec_user_agent

SEC_RATE_LIMITER = RateLimiter(calls_per_second=5.0)


def make_sec_session(user_agent: Optional[str] = None) -> requests.Session:
    """SEC EDGAR için User-Agent + gzip hazır Session."""
    s = requests.Session()
    s.headers.update({
        "User-Agent": user_agent or require_sec_user_agent(),
        "Accept-Encoding": "gzip, deflate",
        "Accept": "application/json",
    })
    return s
