"""Damodaran histretSP parser + ERP macro_series persistence testleri."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from vi.collectors.damodaran import (
    HISTRETSP_SERIES, parse_histretsp, upsert_historical_returns,
)
from vi.db.schema import SCHEMA_SQL


# Bu dosya canlı Damodaran cache'ini gerektirir. Cache yoksa test skip.
_HISTRETSP_PATH = Path(__file__).resolve().parents[1] / "data" / "cache" / "damodaran" / "histretSP.xls"


pytestmark = pytest.mark.skipif(
    not _HISTRETSP_PATH.exists(),
    reason="data/cache/damodaran/histretSP.xls yok — damodaran refresh önce çalıştırılmalı",
)


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


# ---- Parser --------------------------------------------------------------

def test_parse_histretsp_returns_long_format():
    df = parse_histretsp(_HISTRETSP_PATH)
    assert not df.empty
    assert set(df.columns) == {"year", "series_id", "value"}
    # 3 series
    assert set(df["series_id"].unique()) == set(HISTRETSP_SERIES.values())


def test_parse_histretsp_historical_depth():
    df = parse_histretsp(_HISTRETSP_PATH)
    years = sorted(df["year"].unique())
    # En az 1928'e kadar gitmeli (Damodaran default start)
    assert years[0] <= 1928
    # Son yıl en az 2020 (canlı data güncelse daha yeni)
    assert years[-1] >= 2020


def test_parse_histretsp_erp_consistency():
    """ERP = SP500 return - TBond return; parser bu kimliği koruyor mu."""
    df = parse_histretsp(_HISTRETSP_PATH)
    # Tek yıl için üç seriyi al (1970 orta yaş)
    sample = df[df["year"] == 1970]
    if sample.empty:
        pytest.skip("1970 data yok")
    by_sid = {r["series_id"]: r["value"] for _, r in sample.iterrows()}
    sp = by_sid[HISTRETSP_SERIES["sp500_annual_total_return"]]
    tb = by_sid[HISTRETSP_SERIES["tbond_10y_annual_return"]]
    erp = by_sid[HISTRETSP_SERIES["erp_sp500_over_tbond"]]
    assert abs(erp - (sp - tb)) < 1e-9


def test_parse_histretsp_known_value_1928():
    """1928 S&P500 return Damodaran'da yaklaşık %43.81."""
    df = parse_histretsp(_HISTRETSP_PATH)
    sp_1928 = df[
        (df["year"] == 1928) &
        (df["series_id"] == HISTRETSP_SERIES["sp500_annual_total_return"])
    ]["value"].iloc[0]
    assert 0.40 < sp_1928 < 0.46


# ---- Persistence ---------------------------------------------------------

def test_upsert_historical_returns_writes_macro_series():
    conn = _temp_db()
    df = pd.DataFrame([
        {"year": 2023, "series_id": HISTRETSP_SERIES["sp500_annual_total_return"], "value": 0.2606},
        {"year": 2023, "series_id": HISTRETSP_SERIES["erp_sp500_over_tbond"], "value": 0.21},
    ])
    n = upsert_historical_returns(conn, df)
    assert n == 2

    rows = conn.execute(
        "SELECT series_id, observation_date, value FROM macro_series "
        "ORDER BY series_id"
    ).fetchall()
    assert len(rows) == 2
    sids = {r["series_id"] for r in rows}
    assert sids == {
        HISTRETSP_SERIES["sp500_annual_total_return"],
        HISTRETSP_SERIES["erp_sp500_over_tbond"],
    }
    assert all(r["observation_date"] == "2023-12-31" for r in rows)


def test_upsert_historical_returns_idempotent():
    conn = _temp_db()
    df = pd.DataFrame([
        {"year": 2023, "series_id": HISTRETSP_SERIES["sp500_annual_total_return"], "value": 0.26},
    ])
    upsert_historical_returns(conn, df)
    upsert_historical_returns(conn, df)   # aynı tekrar
    n = conn.execute("SELECT COUNT(*) FROM macro_series").fetchone()[0]
    assert n == 1


def test_upsert_historical_returns_empty_is_zero():
    conn = _temp_db()
    n = upsert_historical_returns(conn, pd.DataFrame())
    assert n == 0


def test_parser_end_to_end_to_sqlite():
    conn = _temp_db()
    df = parse_histretsp(_HISTRETSP_PATH)
    n = upsert_historical_returns(conn, df)
    assert n > 0
    # Son 10 yıl için ERP çek
    rows = conn.execute(
        """SELECT observation_date, value FROM macro_series
           WHERE series_id = ?
             AND observation_date >= '2014-12-31'
           ORDER BY observation_date""",
        (HISTRETSP_SERIES["erp_sp500_over_tbond"],),
    ).fetchall()
    assert len(rows) >= 5
