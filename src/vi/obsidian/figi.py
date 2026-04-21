"""OpenFIGI API client — CUSIP → ticker batch lookup.

https://www.openfigi.com/api

Ücretsiz tier: 25 req/min, 10 CUSIP/batch, no API key gerekli. Sonuçlar
birden fazla exchange için döner (US composite, UN/UW/UA variants); US
composite (exchCode='US') tercih edilir.
"""
from __future__ import annotations

import logging
import time
from typing import Optional

import requests

log = logging.getLogger(__name__)

FIGI_URL = "https://api.openfigi.com/v3/mapping"
BATCH_SIZE = 10
MIN_INTERVAL_S = 2.5  # 25 req/min = 2.4s; 2.5s conservative


def _select_ticker(candidates: list[dict]) -> Optional[str]:
    """Multiple exchange listings içinden en uygun US equity ticker'ı seç."""
    if not candidates:
        return None
    # 1) US composite + equity
    for c in candidates:
        if (c.get("exchCode") == "US"
                and c.get("marketSector") == "Equity"
                and c.get("securityType") in {"Common Stock", "ADR", "REIT"}):
            return c.get("ticker")
    # 2) US (composite) any equity-ish
    for c in candidates:
        if c.get("exchCode") == "US" and c.get("ticker"):
            return c.get("ticker")
    # 3) Herhangi bir US listing (NYSE, Nasdaq variants)
    us_codes = {"UN", "UW", "UA", "UC", "UP", "UR", "UF", "UV", "UQ"}
    for c in candidates:
        if c.get("exchCode") in us_codes and c.get("marketSector") == "Equity":
            return c.get("ticker")
    # 4) Fallback: ilk ticker
    return candidates[0].get("ticker")


class OpenFIGIClient:
    """Rate-limited batch CUSIP → ticker lookup."""

    def __init__(self, *, session: Optional[requests.Session] = None):
        self._session = session or requests.Session()
        self._session.headers.update({"Content-Type": "application/json"})
        self._last_request_t: float = 0.0

    def _throttle(self) -> None:
        elapsed = time.time() - self._last_request_t
        if elapsed < MIN_INTERVAL_S:
            time.sleep(MIN_INTERVAL_S - elapsed)
        self._last_request_t = time.time()

    def lookup_batch(self, cusips: list[str]) -> dict[str, Optional[str]]:
        """Batch lookup. Boş/hatalı dönüşler None olarak döner."""
        out: dict[str, Optional[str]] = {}
        for i in range(0, len(cusips), BATCH_SIZE):
            chunk = cusips[i:i + BATCH_SIZE]
            payload = [{"idType": "ID_CUSIP", "idValue": c} for c in chunk]
            self._throttle()
            try:
                r = self._session.post(FIGI_URL, json=payload, timeout=30)
            except requests.RequestException as e:
                log.warning("OpenFIGI request failed: %s", e)
                for c in chunk:
                    out[c] = None
                continue
            if r.status_code == 429:
                log.warning("OpenFIGI rate limit hit — backing off 30s")
                time.sleep(30)
                try:
                    r = self._session.post(FIGI_URL, json=payload, timeout=30)
                except requests.RequestException as e:
                    log.warning("OpenFIGI retry failed: %s", e)
                    for c in chunk:
                        out[c] = None
                    continue
            if r.status_code != 200:
                log.warning("OpenFIGI HTTP %d for chunk: %s", r.status_code, chunk)
                for c in chunk:
                    out[c] = None
                continue
            try:
                results = r.json()
            except ValueError:
                for c in chunk:
                    out[c] = None
                continue
            for cusip, result in zip(chunk, results):
                data = result.get("data") if isinstance(result, dict) else None
                ticker = _select_ticker(data) if data else None
                out[cusip] = ticker
        return out
