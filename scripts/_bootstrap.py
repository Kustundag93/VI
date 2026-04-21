"""Scripts için sys.path boilerplate: `src/` dizinini sys.path'e ekler.

Scripts import eder: `import _bootstrap  # noqa: F401`
Python scriptin dizinini (scripts/) otomatik sys.path'e koyar, bu dosya
oradan bulunur.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

# Windows cp1254 konsolu Unicode (≥, ±, …) basamaz. Tüm scriptler için UTF-8 zorla.
for _stream in (sys.stdout, sys.stderr):
    reconfigure = getattr(_stream, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8", errors="replace")
