"""Genel util helper'ları — None/NaN safe coercion, vb."""
from __future__ import annotations

from typing import Optional


def coerce_float(v) -> Optional[float]:
    """None / NaN / non-numeric için None döndürür, diğer durumlarda float()."""
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN
        return None
    return f
