"""Damodaran sektör dataset scraper + parser.

Spec Bölüm 6:
  - 15 dosya pages.stern.nyu.edu/~adamodar/pc/datasets/ altında
  - XLS (eski) ve XLSX (yeni, indname) karışık — parser format-agnostik olmalı
  - Header satırı sabit değil; "Industry Name" / "Industry" aranarak bulunur
  - Yıllık refresh (15 Ocak hedefi), rate limit yok (academic site)
  - SHA256 ile değişim tespiti
"""
from __future__ import annotations

import hashlib
import logging
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

import pandas as pd
import requests

log = logging.getLogger(__name__)

BASE_URL = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/"

# Spec Bölüm 6.1 — 15 dosya
DATASET_FILES: dict[str, str] = {
    "wacc": "wacc.xls",
    "betas": "betas.xls",
    "wcdata": "wcdata.xls",
    "margin": "margin.xls",
    "vebitda": "vebitda.xls",
    "pedata": "pedata.xls",
    "pbvdata": "pbvdata.xls",
    "psdata": "psdata.xls",
    "roe": "roe.xls",
    "histgr": "histgr.xls",
    "fundgrEB": "fundgrEB.xls",
    "capex": "capex.xls",
    "taxrate": "taxrate.xls",
    "indname": "indname.xlsx",   # not: xlsx
    "histretSP": "histretSP.xls",
}

# Header satırındaki industry kolonunu tanımak için denenen metinler
_INDUSTRY_HEADER_CANDIDATES = ("Industry Name", "Industry", "Industry Group")

# Damodaran dosyaları genelde 2 sheet'li: "Variables & FAQ" + data sheet.
# Data sheet için tercih edilen adlar — ilk match kullanılır.
_DATA_SHEET_CANDIDATES = ("Industry Averages", "Industry Average", "By Industry")


@dataclass(frozen=True)
class DamodaranFile:
    dataset_name: str    # "wacc"
    filename: str        # "wacc.xls"
    local_path: Path
    sha256: str
    bytes_length: int


def dataset_url(filename: str) -> str:
    return f"{BASE_URL}{filename}"


def download_dataset(
    dataset_name: str,
    dest_dir: Path,
    *,
    session: Optional[requests.Session] = None,
    timeout: float = 60.0,
) -> DamodaranFile:
    """Tek bir Damodaran dosyasını indirir ve diske yazar."""
    if dataset_name not in DATASET_FILES:
        raise KeyError(f"Bilinmeyen Damodaran dataset: {dataset_name}")
    filename = DATASET_FILES[dataset_name]
    url = dataset_url(filename)

    owns_session = session is None
    if owns_session:
        session = requests.Session()

    try:
        resp = session.get(url, timeout=timeout)
        resp.raise_for_status()
        content = resp.content
    finally:
        if owns_session:
            session.close()

    dest_dir.mkdir(parents=True, exist_ok=True)
    local_path = dest_dir / filename
    local_path.write_bytes(content)

    return DamodaranFile(
        dataset_name=dataset_name,
        filename=filename,
        local_path=local_path,
        sha256=hashlib.sha256(content).hexdigest(),
        bytes_length=len(content),
    )


def _find_header_row(df_raw: pd.DataFrame, max_scan: int = 40) -> int:
    """İlk max_scan satıra bak; Industry-benzeri metin içeren satırı döner."""
    for i in range(min(max_scan, len(df_raw))):
        row_values = [str(v).strip() for v in df_raw.iloc[i].tolist()]
        for candidate in _INDUSTRY_HEADER_CANDIDATES:
            if any(candidate.casefold() == v.casefold() for v in row_values):
                return i
    raise ValueError(
        "Header satırı bulunamadı; 'Industry Name' / 'Industry' metni yok. "
        "Damodaran format'ı değişmiş olabilir."
    )


def _select_data_sheet(path: Path) -> Optional[str]:
    """Data sheet adını tespit et. Yoksa None (default=first sheet kullan)."""
    engine = "xlrd" if path.suffix.lower() == ".xls" else "openpyxl"
    try:
        xl = pd.ExcelFile(path, engine=engine)
    except Exception:   # noqa: BLE001
        return None
    sheets_lower = {s.casefold(): s for s in xl.sheet_names}
    for candidate in _DATA_SHEET_CANDIDATES:
        if candidate.casefold() in sheets_lower:
            return sheets_lower[candidate.casefold()]
    return None


def parse_dataset(path: Path, dataset_name: str) -> pd.DataFrame:
    """Damodaran XLS/XLSX'ini long-format DataFrame'e çevirir.

    Dönen DataFrame kolonları: industry_name, metric_name, metric_value.
    Sayısal olmayan kolonlar (sektör sayısı vs.) otomatik atlanır.
    """
    # Damodaran'ın 2-sheet formatı: "Variables & FAQ" + "Industry Averages".
    # İkincisini bul; yoksa ilk sheet.
    sheet = _select_data_sheet(path)

    # Header'sız oku (header satırını heuristic ile bulacağız)
    raw = _read_excel(path, header=None, sheet_name=sheet)
    header_row = _find_header_row(raw)

    # Tekrar, doğru header ile oku
    df = _read_excel(path, header=header_row, sheet_name=sheet)
    df = df.dropna(how="all").reset_index(drop=True)

    # Industry kolonunu tespit et
    industry_col = _find_industry_column(df)
    df = df.rename(columns={industry_col: "industry_name"})
    df = df[df["industry_name"].notna()]
    df["industry_name"] = df["industry_name"].astype(str).str.strip()
    df = df[df["industry_name"] != ""]

    # Sayısal metrik kolonlarını uzun formata çevir
    metric_cols = [
        c for c in df.columns
        if c != "industry_name" and pd.api.types.is_numeric_dtype(df[c])
    ]
    if not metric_cols:
        # Bazı dosyalar yüzde string olarak geliyor — convert dene
        for c in df.columns:
            if c == "industry_name":
                continue
            coerced = pd.to_numeric(
                df[c].astype(str).str.replace("%", "", regex=False).str.replace(",", "", regex=False),
                errors="coerce",
            )
            if coerced.notna().sum() > 0:
                df[c] = coerced
                metric_cols.append(c)

    long_df = df.melt(
        id_vars=["industry_name"],
        value_vars=metric_cols,
        var_name="metric_name",
        value_name="metric_value",
    ).dropna(subset=["metric_value"])

    long_df["metric_name"] = long_df["metric_name"].astype(str).str.strip()
    return long_df.reset_index(drop=True)


def _read_excel(path: Path, header, sheet_name=None):
    # .xls → xlrd; .xlsx → openpyxl
    engine = "xlrd" if path.suffix.lower() == ".xls" else "openpyxl"
    kwargs = {"header": header, "engine": engine}
    if sheet_name is not None:
        kwargs["sheet_name"] = sheet_name
    return pd.read_excel(path, **kwargs)


def _find_industry_column(df: pd.DataFrame) -> str:
    cols = [str(c).strip() for c in df.columns]
    for candidate in _INDUSTRY_HEADER_CANDIDATES:
        for c in cols:
            if c.casefold() == candidate.casefold():
                return df.columns[cols.index(c)]
    # Fallback: ilk string kolon
    for c in df.columns:
        if df[c].dtype == object:
            return c
    raise ValueError("Industry kolonu tespit edilemedi")


def upsert_dataset(
    conn: sqlite3.Connection,
    dataset_name: str,
    df: pd.DataFrame,
    *,
    as_of: date,
    source_file: str,
) -> int:
    """damodaran_datasets tablosuna long-format yazar (REPLACE)."""
    if df.empty:
        return 0
    payload = [
        (
            dataset_name,
            row.industry_name,
            row.metric_name,
            float(row.metric_value),
            as_of.isoformat(),
            source_file,
        )
        for row in df.itertuples(index=False)
    ]
    conn.executemany(
        """
        INSERT OR REPLACE INTO damodaran_datasets
            (dataset_name, industry_name, metric_name, metric_value, as_of_date, source_file)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        payload,
    )
    return len(payload)


def upsert_company_mapping(
    conn: sqlite3.Connection,
    df: pd.DataFrame,
    *,
    ticker_col: str,
    industry_col: str,
    country_col: Optional[str],
    company_name_col: Optional[str],
    as_of: date,
) -> int:
    """indname.xlsx → damodaran_company_mapping tablosuna yazar."""
    # itertuples pandas'ta "Exchange:Ticker" gibi geçersiz identifier'ları
    # _N'ye yeniden adlandırır — to_dict ile orijinal kolon adlarını koru.
    rows = []
    for record in df.to_dict(orient="records"):
        ticker_raw = record.get(ticker_col)
        industry_raw = record.get(industry_col)
        if ticker_raw is None or industry_raw is None:
            continue
        ticker = str(ticker_raw).strip()
        industry = str(industry_raw).strip()
        if not ticker or not industry or ticker.lower() == "nan":
            continue
        rows.append((
            ticker,
            str(record.get(company_name_col, "") or "").strip() if company_name_col else "",
            industry,
            str(record.get(country_col, "") or "").strip() if country_col else "",
            as_of.isoformat(),
        ))
    if not rows:
        return 0
    conn.executemany(
        """
        INSERT OR REPLACE INTO damodaran_company_mapping
            (ticker, company_name, damodaran_industry, country, as_of_date)
        VALUES (?, ?, ?, ?, ?)
        """,
        rows,
    )
    return len(rows)


# histretSP için series id'leri — macro_series tablosunda farklı 'kaynak' olarak
# saklamak için prefix (FRED DGS10 ile çakışmaması için).
HISTRETSP_SERIES: dict[str, str] = {
    "sp500_annual_total_return": "DAMO_SP500_TR",
    "tbond_10y_annual_return":   "DAMO_TBOND10Y_TR",
    "erp_sp500_over_tbond":      "DAMO_ERP_SP500_TBOND",
}

# Damodaran histretSP header satırı "Year" kolonunu içerir (row 19 @ 2025 snapshot);
# format yıldan yıla değişebileceğinden ilk 30 satırı tarayıp Year kolonu arıyoruz.
def parse_histretsp(path: Path) -> pd.DataFrame:
    """histretSP.xls'i long-format DataFrame'e çevirir.

    Dönen kolonlar: year (int), series_id (str), value (float).
    Üç seri: SP500 total return, 10Y T.Bond return, ERP (SP500 - TBond).

    Format değişimlerine karşı 'Returns by year' sheet'inde 'Year' metni
    içeren header satırı otomatik bulunur.
    """
    engine = "xlrd" if path.suffix.lower() == ".xls" else "openpyxl"
    # Header bul
    raw = pd.read_excel(
        path, sheet_name="Returns by year", engine=engine,
        header=None, nrows=40,
    )
    header_row = None
    for i in range(len(raw)):
        cells = [str(v).strip() for v in raw.iloc[i].tolist()]
        if "Year" in cells:
            header_row = i
            break
    if header_row is None:
        raise ValueError("histretSP 'Year' header satırı bulunamadı.")

    df = pd.read_excel(
        path, sheet_name="Returns by year", engine=engine, header=header_row,
    )
    df = df.rename(columns={df.columns[0]: "Year"})
    df = df[pd.to_numeric(df["Year"], errors="coerce").notna()].copy()
    df["Year"] = df["Year"].astype(int)

    # Kolon adları tutarsız olabilir (whitespace, özel karakterler); tolerant match
    def _find_col(df_cols, substrs: tuple[str, ...]) -> str:
        for c in df_cols:
            low = str(c).strip().casefold()
            if all(s.casefold() in low for s in substrs):
                return c
        raise ValueError(f"Kolon bulunamadı: {substrs}")

    sp_col = _find_col(df.columns, ("S&P 500", "dividend"))
    tbond_col = _find_col(df.columns, ("T. Bond",))

    long_rows: list[dict] = []
    for _, row in df.iterrows():
        year = int(row["Year"])
        sp = row[sp_col]
        tb = row[tbond_col]
        if pd.notna(sp):
            long_rows.append({"year": year, "series_id": HISTRETSP_SERIES["sp500_annual_total_return"],
                              "value": float(sp)})
        if pd.notna(tb):
            long_rows.append({"year": year, "series_id": HISTRETSP_SERIES["tbond_10y_annual_return"],
                              "value": float(tb)})
        if pd.notna(sp) and pd.notna(tb):
            long_rows.append({"year": year, "series_id": HISTRETSP_SERIES["erp_sp500_over_tbond"],
                              "value": float(sp) - float(tb)})
    return pd.DataFrame(long_rows)


def upsert_historical_returns(
    conn: sqlite3.Connection, df: pd.DataFrame,
) -> int:
    """parse_histretsp çıktısını macro_series'e yazar.

    observation_date = f'{year}-12-31'; INSERT OR REPLACE (idempotent).
    """
    if df.empty:
        return 0
    payload = [
        (r["series_id"], f"{int(r['year'])}-12-31", float(r["value"]))
        for _, r in df.iterrows()
    ]
    conn.executemany(
        """INSERT OR REPLACE INTO macro_series
           (series_id, observation_date, value) VALUES (?, ?, ?)""",
        payload,
    )
    return len(payload)


def parse_indname(path: Path, *, us_only: bool = True) -> pd.DataFrame:
    """indname.xlsx → simplified DataFrame.

    Columns: ticker, company_name, damodaran_industry, country.
    us_only=True → yalnızca Country == 'United States'; ticker "Exchange:TICK"
    formatından son kısım alınır (örn. 'NasdaqGS:AAPL' → 'AAPL').
    """
    df = pd.read_excel(path, sheet_name="By company name", engine="openpyxl")
    df = df.dropna(subset=["Exchange:Ticker"]).copy()
    if us_only:
        df = df[df["Country"].astype(str).str.strip() == "United States"]
    ex_ticker = df["Exchange:Ticker"].astype(str)
    df["ticker"] = ex_ticker.str.split(":").str[-1].str.strip()
    # Boş veya NaN ticker'ları filtrele
    df = df[df["ticker"].str.len() > 0]
    return df[["ticker", "Company Name", "Industry Group", "Country"]].rename(
        columns={
            "Company Name": "company_name",
            "Industry Group": "damodaran_industry",
            "Country": "country",
        }
    ).reset_index(drop=True)


def upsert_company_mapping_df(
    conn: sqlite3.Connection,
    df: pd.DataFrame,
    *,
    as_of: date,
) -> int:
    """parse_indname çıktısını damodaran_company_mapping'e yazar."""
    rows: list[tuple] = []
    seen: set[str] = set()
    for rec in df.to_dict(orient="records"):
        ticker = str(rec.get("ticker", "")).strip().upper()
        industry = str(rec.get("damodaran_industry", "")).strip()
        if not ticker or not industry or ticker.lower() == "nan":
            continue
        if ticker in seen:
            continue   # Bir şirket birden fazla exchange'de listelenebilir; ilkini al
        seen.add(ticker)
        rows.append((
            ticker,
            str(rec.get("company_name", "") or "").strip(),
            industry,
            str(rec.get("country", "") or "").strip(),
            as_of.isoformat(),
        ))
    if not rows:
        return 0
    conn.executemany(
        """INSERT OR REPLACE INTO damodaran_company_mapping
            (ticker, company_name, damodaran_industry, country, as_of_date)
           VALUES (?, ?, ?, ?, ?)""",
        rows,
    )
    return len(rows)


def refresh_all(
    dest_dir: Path,
    conn: sqlite3.Connection,
    *,
    datasets: Iterable[str] = DATASET_FILES.keys(),
    as_of: Optional[date] = None,
    session: Optional[requests.Session] = None,
) -> dict[str, int]:
    """Tüm datasetleri indirir, parse eder, SQLite'a yazar. {dataset: row_count}."""
    effective_as_of = as_of or datetime.now(timezone.utc).date()
    results: dict[str, int] = {}
    owns_session = session is None
    if owns_session:
        session = requests.Session()

    try:
        for name in datasets:
            try:
                f = download_dataset(name, dest_dir, session=session)
                if name == "indname":
                    df_map = parse_indname(f.local_path)
                    results[name] = upsert_company_mapping_df(
                        conn, df_map, as_of=effective_as_of,
                    )
                    continue
                df = parse_dataset(f.local_path, name)
                results[name] = upsert_dataset(
                    conn, name, df,
                    as_of=effective_as_of, source_file=f.filename,
                )
            except Exception as exc:   # noqa: BLE001 — loglayıp devam et
                log.exception("Damodaran %s başarısız: %s", name, exc)
                results[name] = -1
    finally:
        if owns_session:
            session.close()

    return results
