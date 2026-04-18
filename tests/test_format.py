"""vi.format helper'ları — signed/unsigned/width/scale semantics."""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.format import fmt_money, fmt_num, fmt_pct


def test_fmt_pct_signed_default():
    assert fmt_pct(0.152) == "+15.2%"
    assert fmt_pct(-0.043) == "-4.3%"
    assert fmt_pct(0.0) == "+0.0%"


def test_fmt_pct_unsigned():
    assert fmt_pct(0.152, signed=False) == "15.2%"


def test_fmt_pct_decimals():
    assert fmt_pct(0.12345, decimals=2) == "+12.35%"
    assert fmt_pct(0.12345, decimals=0) == "+12%"


def test_fmt_pct_na_default():
    assert fmt_pct(None) == "—"


def test_fmt_pct_na_custom():
    assert fmt_pct(None, na="n/a") == "n/a"


def test_fmt_pct_width_padding():
    out = fmt_pct(0.05, width=6)
    assert out.endswith("%")
    assert "+5.0" in out


def test_fmt_money_default():
    assert fmt_money(1234.5) == "$1,234.50"


def test_fmt_money_none():
    assert fmt_money(None) == "—"


def test_fmt_money_scale_large():
    assert fmt_money(5000.0, scale=True) == "$5,000"


def test_fmt_money_scale_small():
    assert fmt_money(42.5, scale=True) == "$42.50"


def test_fmt_money_no_commas():
    assert fmt_money(1234.5, commas=False) == "$1234.50"


def test_fmt_num_int():
    assert fmt_num(7) == "7"


def test_fmt_num_none():
    assert fmt_num(None) == "—"
