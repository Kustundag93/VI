"""Test fixtures — `_temp_db` ve ortak seed helper'ları."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.db.schema import SCHEMA_SQL


def make_temp_db() -> sqlite3.Connection:
    """In-memory SQLite + tam schema — testlerde ortak kullanım."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn
