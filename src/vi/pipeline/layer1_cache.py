"""Layer 1 pipeline output cache — haftalık döngüde tekrar çalışmayı önler.

weekly_report.py → dump_cache()     (Layer 1 sonuçlarını JSON'a yaz)
deep_dive_email.py → load_cache()   (Layer 1 tekrar çalıştırmak yerine oku)
portfolio_manager.py → load_cache() (build_snapshot candidates_override pass)

Stale detection: cache >24 saat eski ise None döner (fallback'e izin verir).
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from vi.pipeline.layer1 import CandidateSnapshot

log = logging.getLogger(__name__)

_DEFAULT_CACHE_FILE = "layer1_latest.json"
_STALE_THRESHOLD_HOURS = 24


def _cache_path(data_dir: Path) -> Path:
    return data_dir / "cache" / _DEFAULT_CACHE_FILE


def dump_cache(
    candidates: list[CandidateSnapshot],
    data_dir: Path,
    *,
    as_of: Optional[datetime] = None,
) -> Path:
    """Layer 1 candidates'ı JSON cache'e yaz.

    Tüm CandidateSnapshot field'ları (dataclasses.asdict) serialize edilir.
    """
    as_of = as_of or datetime.now(timezone.utc)
    path = _cache_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "timestamp": as_of.isoformat(),
        "candidates": [asdict(c) for c in candidates],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    log.info("Layer 1 cache yazıldı: %s (%d candidate)", path, len(candidates))
    return path


def load_cache(
    data_dir: Path,
    *,
    max_age_hours: float = _STALE_THRESHOLD_HOURS,
) -> Optional[list[CandidateSnapshot]]:
    """Cache'ten CandidateSnapshot listesi oku.

    Dönüşler:
      - list[CandidateSnapshot] → cache fresh, tüm candidates
      - None → cache yok, bozuk, veya stale (>max_age_hours)

    Caller None durumunda Layer 1 pipeline'i tekrar çalıştırmalı.
    """
    path = _cache_path(data_dir)
    if not path.exists():
        log.debug("Layer 1 cache yok: %s", path)
        return None

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        log.warning("Layer 1 cache okunamadı (%s): %s", path, e)
        return None

    if not isinstance(data, dict) or "candidates" not in data:
        log.warning("Layer 1 cache format bozuk: %s", path)
        return None

    # Tazelik kontrolü
    ts_str = data.get("timestamp")
    if ts_str:
        try:
            ts = datetime.fromisoformat(ts_str)
            age_hours = (datetime.now(timezone.utc) - ts).total_seconds() / 3600
            if age_hours > max_age_hours:
                log.info(
                    "Layer 1 cache stale (%.1f saat > %s saat): %s",
                    age_hours, max_age_hours, path,
                )
                return None
        except ValueError:
            log.warning("Layer 1 cache timestamp parse hatası: %s", ts_str)
            return None

    # Reconstruct CandidateSnapshot
    valid_fields = {f.name for f in fields(CandidateSnapshot)}
    candidates: list[CandidateSnapshot] = []
    for item in data["candidates"]:
        if not isinstance(item, dict):
            continue
        clean = {k: v for k, v in item.items() if k in valid_fields}
        try:
            candidates.append(CandidateSnapshot(**clean))
        except TypeError as e:
            log.warning("Cache candidate reconstruct hatası (%s): %s", clean.get("ticker"), e)
            continue

    log.info("Layer 1 cache yüklendi: %d candidate (%s)", len(candidates), path)
    return candidates
