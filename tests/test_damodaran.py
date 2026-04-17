"""Damodaran scraper/parser testleri.

Gerçek ağ çağrısı yok; parse_dataset geçici bir XLSX dosyası ile test edilir.
SQLite write path in-memory DB ile doğrulanır.
"""
from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from vi.collectors.damodaran import (
    DATASET_FILES, _find_header_row, _find_industry_column,
    dataset_url, parse_dataset, upsert_company_mapping, upsert_dataset,
)
from vi.db.schema import SCHEMA_SQL


def test_dataset_file_count_matches_spec():
    # Bölüm 6.1 — 15 dosya
    assert len(DATASET_FILES) == 15


def test_dataset_url_composition():
    url = dataset_url("wacc.xls")
    assert url.endswith("/datasets/wacc.xls")
    assert url.startswith("https://pages.stern.nyu.edu/")


def test_find_header_row_detects_industry_name():
    raw = pd.DataFrame([
        ["Data as of January 2026", None, None],
        [None, None, None],
        ["Industry Name", "Number of firms", "WACC"],
        ["Software", 150, 0.082],
    ])
    assert _find_header_row(raw) == 2


def test_find_header_row_fails_when_missing():
    raw = pd.DataFrame([["foo", "bar"], ["baz", "qux"]])
    with pytest.raises(ValueError):
        _find_header_row(raw)


def _write_xlsx(path: Path, df: pd.DataFrame) -> None:
    # Format: Damodaran gibi — ilk satır metadata, sonra header, sonra data
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, header=False, startrow=0)


def test_parse_dataset_extracts_long_format(tmp_path: Path):
    df = pd.DataFrame([
        ["Damodaran data — 2026", None, None, None],
        [None, None, None, None],
        ["Industry Name", "Number of firms", "WACC", "Cost of Equity"],
        ["Software", 150, 0.082, 0.095],
        ["Retail", 90, 0.074, 0.083],
    ])
    path = tmp_path / "wacc.xlsx"
    _write_xlsx(path, df)
    # parse_dataset .xls için xlrd kullanır; test için .xlsx kullanıyoruz
    out = parse_dataset(path, "wacc")
    assert set(out["industry_name"]) == {"Software", "Retail"}
    assert set(out["metric_name"]) == {"Number of firms", "WACC", "Cost of Equity"}
    software_wacc = out[
        (out["industry_name"] == "Software") & (out["metric_name"] == "WACC")
    ]["metric_value"].iloc[0]
    assert software_wacc == pytest.approx(0.082)


def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def test_upsert_dataset_writes_rows():
    conn = _temp_db()
    df = pd.DataFrame({
        "industry_name": ["Software", "Retail"],
        "metric_name": ["WACC", "WACC"],
        "metric_value": [0.082, 0.074],
    })
    n = upsert_dataset(conn, "wacc", df, as_of=date(2026, 1, 9), source_file="wacc.xls")
    assert n == 2
    rows = conn.execute(
        "SELECT industry_name, metric_value FROM damodaran_datasets "
        "WHERE dataset_name='wacc' ORDER BY industry_name"
    ).fetchall()
    assert [r["industry_name"] for r in rows] == ["Retail", "Software"]


def test_upsert_dataset_replaces_on_conflict():
    conn = _temp_db()
    first = pd.DataFrame({
        "industry_name": ["Software"], "metric_name": ["WACC"], "metric_value": [0.080],
    })
    second = pd.DataFrame({
        "industry_name": ["Software"], "metric_name": ["WACC"], "metric_value": [0.082],
    })
    upsert_dataset(conn, "wacc", first, as_of=date(2026, 1, 9), source_file="wacc.xls")
    upsert_dataset(conn, "wacc", second, as_of=date(2026, 1, 9), source_file="wacc.xls")
    row = conn.execute(
        "SELECT metric_value FROM damodaran_datasets "
        "WHERE dataset_name='wacc' AND industry_name='Software' AND metric_name='WACC'"
    ).fetchone()
    assert row["metric_value"] == pytest.approx(0.082)


def test_upsert_company_mapping_inserts_tickers():
    conn = _temp_db()
    df = pd.DataFrame({
        "Exchange:Ticker": ["NASDAQ:AAPL", "NASDAQ:MSFT"],
        "Company Name": ["Apple Inc.", "Microsoft Corp."],
        "Industry Group": ["Computers/Peripherals", "Software (System & Application)"],
        "Country": ["United States", "United States"],
    })
    n = upsert_company_mapping(
        conn, df,
        ticker_col="Exchange:Ticker",
        industry_col="Industry Group",
        country_col="Country",
        company_name_col="Company Name",
        as_of=date(2026, 1, 9),
    )
    assert n == 2
    rows = conn.execute(
        "SELECT ticker, damodaran_industry FROM damodaran_company_mapping "
        "ORDER BY ticker"
    ).fetchall()
    assert rows[0]["ticker"].endswith("AAPL")
    assert rows[1]["damodaran_industry"].startswith("Software")


def test_find_industry_column_prefers_industry_name():
    df = pd.DataFrame({
        "Industry Name": ["Software"],
        "Other": [1],
    })
    assert _find_industry_column(df) == "Industry Name"
