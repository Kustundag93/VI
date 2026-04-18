"""Pytest oto-keşif — tests/ sys.path'e eklenir ki `_helpers` import edilebilsin."""
from __future__ import annotations

import sys
from pathlib import Path

_TESTS = Path(__file__).resolve().parent
_SRC = _TESTS.parent / "src"
for p in (_TESTS, _SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
