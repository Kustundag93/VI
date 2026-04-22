"""MIG + WACC + PIT universe entegre sanity testi.

Çalıştır:
    python research/cheapness/sanity_mig.py

Çıktı: Mauboussin'in "practitioner benchmark" hipotezi için 6 öne çıkan
compounder (MA, V, MCO, MSFT, SPGI, INTU) + 3 kontrol (KO, META, GOOGL)
üzerinde MIG report.
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT))

from vi.api import vi_db  # noqa: E402
from research.cheapness.reverse_dcf import mig_report  # noqa: E402
from research.cheapness.wacc import ticker_wacc  # noqa: E402


BENCHMARK_TICKERS = [
    # Mauboussin/Kantesaria compounders
    "MA", "V", "MCO", "MSFT", "SPGI", "INTU",
    # Kontrol — farklı sektör/karakter
    "KO", "META", "GOOGL", "AAPL", "NVDA",
]

AS_OF = "2026-04-22"
FY_BASE = 2024


def main() -> None:
    with vi_db() as conn:
        print(f"MIG report — FCF base FY{FY_BASE}, price as_of {AS_OF}")
        print(f"{'TICKER':<6} {'WACC':>6} {'FCF0':>10} {'MCap':>10} {'MIG':>7} {'Hist5Y':>7} {'Gap':>7}")
        for t in BENCHMARK_TICKERS:
            wacc = ticker_wacc(conn, t)
            r = mig_report(conn, t, FY_BASE, AS_OF, wacc)
            if r is None:
                print(f"{t:<6} {wacc:>6.1%}  insufficient data")
                continue
            mig = f"{r.implied_g:.1%}" if r.implied_g is not None else "n/a"
            hist = f"{r.historical_g_5y:.1%}" if r.historical_g_5y is not None else "n/a"
            gap = f"{r.gap:+.1%}" if r.gap is not None else "n/a"
            print(
                f"{t:<6} {wacc:>6.1%} "
                f"${r.fcf0/1e9:>8.1f}B "
                f"${r.market_cap/1e9:>8.0f}B "
                f"{mig:>7} {hist:>7} {gap:>7}"
            )


if __name__ == "__main__":
    main()
