"""Runtime config: env yükleme, path'ler.

Not: Threshold sabitleri `vi.config.thresholds` modülündedir.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT: Path = Path(__file__).resolve().parents[3]
DATA_DIR: Path = PROJECT_ROOT / "data"

load_dotenv(PROJECT_ROOT / ".env")

_DB_PATH_OVERRIDE = os.environ.get("VI_DB_PATH", "").strip()
DB_PATH: Path = Path(_DB_PATH_OVERRIDE) if _DB_PATH_OVERRIDE else DATA_DIR / "vi.db"

SEC_USER_AGENT: str = os.environ.get("SEC_USER_AGENT", "").strip()
FRED_API_KEY: str = os.environ.get("FRED_API_KEY", "").strip()


def require_sec_user_agent() -> str:
    if not SEC_USER_AGENT:
        raise RuntimeError(
            "SEC_USER_AGENT tanımlı değil. .env dosyasında ayarla "
            "(format: 'Company/App Name email')."
        )
    return SEC_USER_AGENT


def require_fred_api_key() -> str:
    if not FRED_API_KEY:
        raise RuntimeError("FRED_API_KEY tanımlı değil. .env dosyasında ayarla.")
    return FRED_API_KEY
