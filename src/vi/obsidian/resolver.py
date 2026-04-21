"""CUSIP → ticker resolver.

SEC 13F CUSIP'lerini companies tablosundaki name ile fuzzy match eder.
Cache: data/cache/cusip_ticker.json. İlk miss'te match edilir, tekrar.

Name normalization:
  "APPLE INC"            → "apple"
  "BANK AMER CORP"       → "bank america"  (suffix drop)
  "COCA COLA CO"         → "coca cola"
  "CHEVRON CORP NEW"     → "chevron"
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

from vi.config import DATA_DIR

log = logging.getLogger(__name__)

CUSIP_CACHE_PATH: Path = DATA_DIR / "cache" / "cusip_ticker.json"

# Suffix tokens dropped during normalization (any position, repeatedly).
_SUFFIX_TOKENS = frozenset({
    "INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY", "COMPANIES",
    "LTD", "LIMITED", "LLC", "PLC", "HLDGS", "HOLDINGS", "HOLDING",
    "GROUP", "GRP", "NEW", "OLD", "SA", "NV", "AG", "LP", "TR", "TRUST",
    "CLASS", "CL", "COM", "COMMON", "SHARES", "SHS",
    "THE", "OF", "AND", "&",
})
# Word-level normalization (vendor variants — 13F vs company filings).
_NAME_ALIASES = {
    "AMER": "AMERICA", "AMERN": "AMERICA",
    "INTL": "INTERNATIONAL", "INTERNATL": "INTERNATIONAL",
    "SVCS": "SERVICES", "SVC": "SERVICE",
    "TECH": "TECHNOLOGIES", "TECHS": "TECHNOLOGIES", "TECHNOLOGY": "TECHNOLOGIES",
    "SYS": "SYSTEMS", "MTRS": "MOTORS",
    "FINL": "FINANCIAL", "FIN": "FINANCIAL",
    "COMMS": "COMMUNICATIONS", "COMMUN": "COMMUNICATIONS",
    "INDS": "INDUSTRIES", "IND": "INDUSTRIES",
    "RESTS": "RESTAURANTS",
    "MNGMT": "MANAGEMENT", "MGMT": "MANAGEMENT",
    "PETE": "PETROLEUM", "PETRO": "PETROLEUM",
    "ELECTRIC": "ELECTRIC", "ELEC": "ELECTRIC",
    "PHARMACEUTICAL": "PHARMACEUTICALS", "PHARMA": "PHARMACEUTICALS",
    "LABS": "LABORATORIES", "LAB": "LABORATORIES",
    "BROADCASTING": "BROADCASTING", "BCST": "BROADCASTING",
    "RES": "RESOURCES", "RESOURCE": "RESOURCES",
    "DEL": "", "DE": "",  # "LIBERTY MEDIA CORP DEL" (state of incorporation)
}


def _normalize_name(raw: str) -> str:
    """Vendor variations filter + suffix drop → karşılaştırılabilir string.

    Apostrophe bitişik tutulur ("Moody's" → "moodys"), diğer punctuation space.
    Stopwords (OF, THE, AND) ve tüm suffix'ler atılır.
    """
    if not raw:
        return ""
    s = raw.upper().replace("'", "").replace("’", "")
    s = re.sub(r"\([^)]*\)", " ", s)  # parens içini sil (Class A, The, vb.)
    s = re.sub(r"[^\w\s&]", " ", s)
    tokens = [t for t in s.split() if t]
    normalized = []
    for t in tokens:
        repl = _NAME_ALIASES.get(t, t)
        if not repl:
            continue
        if repl in _SUFFIX_TOKENS:
            continue
        if len(repl) == 1:  # tek harf class letters (A, B, C, X) anlamsız
            continue
        normalized.append(repl)
    return " ".join(normalized).lower()


def _load_cache() -> dict[str, str]:
    if not CUSIP_CACHE_PATH.exists():
        return {}
    try:
        return json.loads(CUSIP_CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        log.warning("CUSIP cache bozuk, sıfırdan başlanacak.")
        return {}


def _save_cache(cache: dict[str, str]) -> None:
    CUSIP_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CUSIP_CACHE_PATH.write_text(json.dumps(cache, indent=2, sort_keys=True), encoding="utf-8")


def _fuzzy_match_name(
    name_of_issuer: str,
    companies: list[tuple[str, str]],  # [(ticker, name), ...]
    *,
    min_ratio: float = 0.6,
) -> Optional[str]:
    """İlk significant token exact + geri kalan fuzzy score.

    Composite: token overlap (Jaccard) + sequence ratio. İlk kelime match
    zorunlu ("BANK" start → "BANK" ile eşleş), çünkü farklı sektörlerde
    aynı soyadlı şirketler olabilir (Moody's vs Morgan).
    """
    target = _normalize_name(name_of_issuer)
    if not target:
        return None
    target_tokens = target.split()
    target_first = target_tokens[0]
    target_set = set(target_tokens)

    best_ticker: Optional[str] = None
    best_score = 0.0
    for ticker, name in companies:
        norm = _normalize_name(name)
        if not norm:
            continue
        if norm == target:
            return ticker
        norm_tokens = norm.split()
        if not norm_tokens:
            continue
        # First-token equality (güçlü disambiguation)
        if norm_tokens[0] != target_first:
            continue
        norm_set = set(norm_tokens)
        jaccard = len(target_set & norm_set) / len(target_set | norm_set)
        seq = SequenceMatcher(None, norm, target).ratio()
        score = 0.5 * jaccard + 0.5 * seq
        # Subset boost: bir isim diğerinin tam alt kümesiyse match güçlüdür
        # ("Capital One" ⊂ "capital one financial")
        if target_set.issubset(norm_set) or norm_set.issubset(target_set):
            score = max(score, 0.75)
        if score > best_score:
            best_score = score
            best_ticker = ticker

    return best_ticker if best_score >= min_ratio else None


class CusipResolver:
    """CUSIP → ticker resolver.

    Lookup order:
      1. Disk cache (data/cache/cusip_ticker.json)
      2. companies tablosu name fuzzy match (S&P 500 için hızlı)
      3. OpenFIGI API batch lookup (S&P 500 dışı için)

    OpenFIGI çağrıları batch halinde `prefetch()` ile yapılır — per-holding
    senkron çağrı yerine tüm CUSIP'ler toplanır, sonra tek batch'te sorulur.
    """

    def __init__(self, conn: sqlite3.Connection):
        self._cache: dict[str, str] = _load_cache()
        self._dirty = False
        rows = conn.execute(
            "SELECT ticker, name FROM companies WHERE name IS NOT NULL"
        ).fetchall()
        self._companies: list[tuple[str, str]] = [
            (r["ticker"], r["name"]) for r in rows
        ]
        self._figi_client = None

    def prefetch(self, cusips: list[str]) -> None:
        """Cache miss olan CUSIP'leri OpenFIGI batch API ile doldur.

        Önce fuzzy match denenir (hızlı, local). Match olmayanlar OpenFIGI'e
        batch gönderilir. Sonuç cache'e yazılır.
        """
        missing: list[str] = []
        for cusip in cusips:
            if not cusip or cusip in self._cache:
                continue
            # cache'te yok ama companies fuzzy match? (name lazım, burada yok)
            # → direkt OpenFIGI listesine ekle; resolve() ayrıca fuzzy dener
            missing.append(cusip)
        if not missing:
            return

        from vi.obsidian.figi import OpenFIGIClient
        if self._figi_client is None:
            self._figi_client = OpenFIGIClient()
        log.info("OpenFIGI batch lookup: %d CUSIPs…", len(missing))
        results = self._figi_client.lookup_batch(missing)
        for cusip, ticker in results.items():
            # Yalnızca OpenFIGI sonucu varsa cache'e yaz; None ise fuzzy'ye şans ver
            if ticker:
                self._cache[cusip] = ticker
                self._dirty = True

    def resolve(self, cusip: str, name_of_issuer: str) -> Optional[str]:
        if not cusip:
            return None
        cached = self._cache.get(cusip)
        if cached:
            return cached if cached != "__NONE__" else None
        # 1) Local fuzzy match
        ticker = _fuzzy_match_name(name_of_issuer, self._companies)
        if ticker:
            self._cache[cusip] = ticker
            self._dirty = True
            return ticker
        # 2) En son çare: burada değil prefetch'te çözülmüş olmalı
        self._cache[cusip] = "__NONE__"
        self._dirty = True
        return None

    def flush(self) -> None:
        if self._dirty:
            _save_cache(self._cache)
            self._dirty = False
