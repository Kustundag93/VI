"""Formatter helper'ları — scripts + src arasında tek kaynak."""
from __future__ import annotations


def fmt_pct(
    v: float | None,
    *,
    decimals: int = 1,
    signed: bool = True,
    na: str = "—",
    width: int = 0,
) -> str:
    """Float'ı yüzde string'ine çevir. None → na."""
    if v is None:
        return na
    sign = "+" if signed else ""
    spec = f"{sign}{width}.{decimals}f" if width else f"{sign}.{decimals}f"
    return f"{v * 100:{spec}}%"


def fmt_money(
    v: float | None,
    *,
    decimals: int = 2,
    na: str = "—",
    scale: bool = False,
    commas: bool = True,
) -> str:
    """Float'ı $X formatına çevir. scale=True → >=1000 için 0 decimal."""
    if v is None:
        return na
    if scale and abs(v) >= 1_000:
        decimals = 0
    sep = "," if commas else ""
    return f"${v:{sep}.{decimals}f}"


def fmt_num(
    v: int | float | None,
    *,
    na: str = "—",
    decimals: int | None = None,
) -> str:
    """Numeric/None için string wrapper. decimals verilirse float formatlanır."""
    if v is None:
        return na
    if decimals is None:
        return str(v)
    return f"{v:.{decimals}f}"
