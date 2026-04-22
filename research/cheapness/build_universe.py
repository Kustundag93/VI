"""Universe snapshot — her (ticker, fiscal_year) için temel veri kapsamını çıkarır.

Output: data/research/cheapness/universe_2016_2026.csv

Sütunlar:
  ticker, fiscal_year, period_end_date, sector,
  revenue, cogs, gross_profit, total_assets, total_equity,
  long_term_debt, short_term_debt, total_debt,
  net_income, cfo, capex, ebit,
  diluted_shares, has_gross_profit, has_total_debt, has_ebit

Kullanım:
    python research/cheapness/build_universe.py
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT))  # research/ paket olarak import edilebilsin

from vi.api import vi_db  # noqa: E402

from research.cheapness.metrics import (  # noqa: E402
    gross_profit_fy,
    total_debt_fy,
)


OUTPUT_PATH = Path(__file__).resolve().parents[2] / "data" / "research" / "cheapness" / "universe_2016_2026.csv"

CORE_CONCEPTS = [
    "revenue", "cogs", "total_assets", "total_equity",
    "long_term_debt", "short_term_debt",
    "net_income", "cfo", "capex", "ebit",
    "diluted_shares",
]


def build() -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with vi_db() as conn:
        companies = {
            r[0]: r[1]
            for r in conn.execute(
                "SELECT ticker, gics_sector FROM companies WHERE status='active'"
            ).fetchall()
        }

        ticker_years = conn.execute(
            """
            SELECT DISTINCT ticker, fiscal_year, period_end_date
            FROM fundamentals
            WHERE fiscal_period='FY' AND fiscal_year BETWEEN 2016 AND 2026
            ORDER BY ticker, fiscal_year
            """
        ).fetchall()

        rows_out: list[dict[str, object]] = []
        for ticker, fy, ped in ticker_years:
            if ticker not in companies:
                continue
            row: dict[str, object] = {
                "ticker": ticker,
                "fiscal_year": fy,
                "period_end_date": ped,
                "sector": companies[ticker] or "",
            }
            for c in CORE_CONCEPTS:
                r = conn.execute(
                    """
                    SELECT value FROM fundamentals
                    WHERE ticker=? AND concept=? AND fiscal_year=? AND fiscal_period='FY'
                    ORDER BY filed_date DESC LIMIT 1
                    """,
                    (ticker, c, fy),
                ).fetchone()
                row[c] = float(r[0]) if r and r[0] is not None else None

            gp = gross_profit_fy(conn, ticker, fy)
            td = total_debt_fy(conn, ticker, fy)
            row["gross_profit"] = gp
            row["total_debt"] = td
            row["has_gross_profit"] = 1 if gp is not None else 0
            row["has_total_debt"] = 1 if td is not None else 0
            row["has_ebit"] = 1 if row["ebit"] is not None else 0
            rows_out.append(row)

    headers = [
        "ticker", "fiscal_year", "period_end_date", "sector",
        "revenue", "cogs", "gross_profit",
        "total_assets", "total_equity",
        "long_term_debt", "short_term_debt", "total_debt",
        "net_income", "cfo", "capex", "ebit",
        "diluted_shares",
        "has_gross_profit", "has_total_debt", "has_ebit",
    ]
    with OUTPUT_PATH.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=headers)
        w.writeheader()
        for r in rows_out:
            w.writerow(r)

    # Özet istatistik
    total = len(rows_out)
    gp_ok = sum(1 for r in rows_out if r["has_gross_profit"])
    td_ok = sum(1 for r in rows_out if r["has_total_debt"])
    ebit_ok = sum(1 for r in rows_out if r["has_ebit"])
    print(f"Wrote {total} rows to {OUTPUT_PATH}")
    print(f"  has_gross_profit: {gp_ok}/{total} ({gp_ok/total:.1%})")
    print(f"  has_total_debt:   {td_ok}/{total} ({td_ok/total:.1%})")
    print(f"  has_ebit:         {ebit_ok}/{total} ({ebit_ok/total:.1%})")


if __name__ == "__main__":
    build()
