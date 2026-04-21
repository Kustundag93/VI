"""Resolver coverage diagnostic — awaiting_data ticker'lar için concept-level
gerçek durum sınıflandırması.

Her (ticker, eksik_concept) çifti için SEC companyfacts JSON'ına bakarak 4
sınıftan birine atar:

  RESOLVED_NOW    — resolver zinciri aslında match ediyor, DB'ye yazılmamış.
                    Sebep: eski collector run, stale data. Fix: refresh.
  RESOLVER_MISS   — resolver chain'de olmayan ama semantic-ilgili us-gaap
                    tag'i mevcut. Fix: tag'i chain'e ekle.
  TRUE_ZERO       — semantic-ilgili hiçbir tag yok, corroboration da yok
                    (ör. long_term_debt için interest_expense de 0).
                    Fix: resolver'da 0 döndür.
  FILING_GAP      — tag semantic-olarak var ama son fiscal year için filing
                    yok. Fix: bekle (shirket henüz 10-K filelamadı).

Usage:
    python scripts/diagnose_resolver_coverage.py [--limit N]
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from vi.collectors.sec_edgar import fetch_companyfacts
from vi.collectors.sec_shared import make_sec_session
from vi.config import DATA_DIR
from vi.db import connect
from vi.resolver import TAG_CHAINS, _extract_us_gaap, resolve_with_source

log = logging.getLogger("diagnose")
logging.basicConfig(level=logging.INFO, format="%(message)s")

CACHE_DIR = DATA_DIR / "cache" / "sec_companyfacts"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Piotroski zorunlu alanları (Stage A'nın awaiting_data nedeni genelde bu 9)
PIOTROSKI_REQUIRED = [
    "revenue", "cogs", "net_income", "total_assets", "cfo",
    "long_term_debt", "current_assets", "current_liabilities",
    "diluted_shares",
]

# Semantic match için: her canonical concept -> us-gaap tag'inde aranan keyword'ler.
# RESOLVER_MISS tespiti için. Düşük false-positive tutmak amacıyla dar tutuldu.
SEMANTIC_HINTS: dict[str, tuple[str, ...]] = {
    "revenue":             ("Revenue", "Sales"),
    "cogs":                ("Cost",),
    "net_income":          ("NetIncome", "ProfitLoss"),
    "total_assets":        ("Assets",),  # çok geniş; filtrele
    "cfo":                 ("NetCashProvided", "CashProvidedByOperating"),
    "long_term_debt":      ("LongTermDebt", "LongTermNotes", "LongTermBorrowings",
                            "SeniorNotes", "DebtInstrument", "NotesPayable",
                            "LongTermLineOfCredit"),
    "current_assets":      ("AssetsCurrent",),
    "current_liabilities": ("LiabilitiesCurrent",),
    "diluted_shares":      ("Shares", "SharesOutstanding"),
}


def _cache_path(cik: int) -> Path:
    return CACHE_DIR / f"CIK{cik:010d}.json"


def _load_or_fetch_companyfacts(cik: int, session) -> Optional[dict]:
    p = _cache_path(cik)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    try:
        cf = fetch_companyfacts(cik, session)
    except FileNotFoundError:
        log.warning("CIK %d companyfacts 404", cik)
        return None
    p.write_text(json.dumps(cf), encoding="utf-8")
    return cf


def _all_us_gaap_tags(company_facts: dict) -> dict[str, list[dict]]:
    return _extract_us_gaap(company_facts)


def _latest_fy_for_tag(entries: list[dict]) -> Optional[int]:
    """Verilen tag entry listesinden en yeni FY yılını döndürür."""
    fy = [e.get("fy") for e in entries if e.get("fp") == "FY" and e.get("fy")]
    return max(fy) if fy else None


def _find_semantic_tags(
    concept: str, us_gaap: dict, target_fy: int
) -> list[tuple[str, int, float]]:
    """`SEMANTIC_HINTS[concept]` keyword'lerinden herhangi biri içeren
    us-gaap tag'lerini döndürür. Tag adı, son FY, o FY'deki (fiat-agnostic)
    son reported değer."""
    hints = SEMANTIC_HINTS.get(concept, ())
    matches: list[tuple[str, int, float]] = []
    for tag, payload in us_gaap.items():
        if not any(h in tag for h in hints):
            continue
        # Entries: payload["units"][{"USD"|...}] = [{"val","fy","fp","end","filed"}]
        units = payload.get("units", {})
        best: Optional[tuple[int, float, str]] = None
        for _unit, entries in units.items():
            for e in entries:
                if e.get("fp") != "FY":
                    continue
                fy = e.get("fy")
                if fy is None:
                    continue
                val = e.get("val")
                if val is None:
                    continue
                if best is None or fy > best[0]:
                    best = (fy, float(val), e.get("filed", ""))
        if best is not None:
            matches.append((tag, best[0], best[1]))
    return matches


def classify_ticker_concepts(
    ticker: str, cik: int, missing: list[str], session
) -> dict[str, dict]:
    """Her eksik concept için {classification, detail} döner."""
    cf = _load_or_fetch_companyfacts(cik, session)
    if cf is None:
        return {c: {"class": "NO_COMPANYFACTS"} for c in missing}

    us_gaap = _all_us_gaap_tags(cf)

    # Latest FY heuristic: en yaygın mevcut temel kalemden
    probe_tag = "Assets" if "Assets" in us_gaap else next(iter(us_gaap), None)
    latest_fy = _latest_fy_for_tag(
        us_gaap.get(probe_tag, {}).get("units", {}).get("USD", [])
    ) if probe_tag else None
    if latest_fy is None:
        return {c: {"class": "NO_COMPANYFACTS"} for c in missing}

    out: dict[str, dict] = {}
    for concept in missing:
        # 1) Resolver chain ŞİMDİ çalışsa değer üretir mi?
        resolved = resolve_with_source(concept, cf, latest_fy, "FY")
        if resolved is not None:
            out[concept] = {
                "class": "RESOLVED_NOW",
                "detail": f"{resolved.source_tag} = {resolved.value:.0f} (FY{latest_fy})",
            }
            continue
        # 2) Bir önceki FY deneyelim (filing henüz yoksa)
        prev = resolve_with_source(concept, cf, latest_fy - 1, "FY")
        if prev is not None:
            # Son FY için başarısız ama t-1 var → 10-K filed değil (FILING_GAP)
            # ama prev'de başarılıysa resolver chain'in kendisi sağlam. Son FY
            # filing gap olarak işaretle.
            out[concept] = {
                "class": "FILING_GAP",
                "detail": f"FY{latest_fy-1} OK ({prev.source_tag}), FY{latest_fy} yok",
            }
            continue
        # 3) Semantic match: resolver dışında keyword-benzeri tag var mı?
        sem = _find_semantic_tags(concept, us_gaap, latest_fy)
        # `total_assets` için Assets prefix çok geniş: sadece "Assets" veya
        # "AssetsCurrent"i zaten chain'de aradık → true miss değil.
        if sem:
            # En son FY'si target olan tag'leri öne çek
            sem_sorted = sorted(sem, key=lambda x: -x[1])
            top = sem_sorted[:3]
            detail = "; ".join(f"{t}[FY{fy}]={v:.0f}" for t, fy, v in top)
            out[concept] = {
                "class": "RESOLVER_MISS",
                "detail": detail,
                "suggested_tags": [t for t, _, _ in top],
            }
            continue
        # 4) Hiçbir semantic tag yok → TRUE_ZERO candidate
        out[concept] = {"class": "TRUE_ZERO"}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None,
                    help="Debug için ilk N ticker ile sınırla")
    args = ap.parse_args()

    conn = connect(DATA_DIR / "vi.db")
    conn.row_factory = None

    # Latest-per-ticker awaiting_data + CIK
    rows = conn.execute("""
        SELECT s.ticker, c.cik, s.reasons_failed
        FROM stage_a_results s
        JOIN (
            SELECT ticker, MAX(evaluation_date) md
            FROM stage_a_results GROUP BY ticker
        ) m ON s.ticker=m.ticker AND s.evaluation_date=m.md
        JOIN companies c ON c.ticker=s.ticker
        WHERE s.status='awaiting_data' AND c.cik IS NOT NULL
        ORDER BY s.ticker
    """).fetchall()

    if args.limit:
        rows = rows[:args.limit]

    log.info("Diagnostic hedefi: %d awaiting_data ticker", len(rows))

    # awaiting_data reason -> Piotroski zorunlu concept eşleme
    # Stage A awaiting_data reason'ları yüksek seviyeli (piotroski_latest, roic_3y…)
    # Biz her ticker için PIOTROSKI_REQUIRED'in her birini test edeceğiz.
    session = make_sec_session()

    # Aggregate metrics
    class_counter: Counter = Counter()
    per_concept: dict[str, Counter] = defaultdict(Counter)
    suggested_tags: Counter = Counter()  # RESOLVER_MISS için tag önerileri
    ticker_details: dict[str, dict] = {}

    for i, (ticker, cik, _reasons) in enumerate(rows, 1):
        log.info("[%d/%d] %s (CIK=%s)", i, len(rows), ticker, cik)
        try:
            result = classify_ticker_concepts(
                ticker, int(cik), PIOTROSKI_REQUIRED, session
            )
        except Exception as e:
            log.warning("  %s hata: %s", ticker, e)
            continue
        ticker_details[ticker] = result
        for concept, info in result.items():
            cls = info["class"]
            class_counter[cls] += 1
            per_concept[concept][cls] += 1
            if cls == "RESOLVER_MISS":
                for tag in info.get("suggested_tags", []):
                    suggested_tags[tag] += 1

    # --- REPORT -------------------------------------------------------------
    print("\n=== CLASSIFICATION SUMMARY ===")
    total = sum(class_counter.values())
    for cls, n in class_counter.most_common():
        print(f"  {cls:18s}  {n:5d}  ({100*n/total:.1f}%)")

    print("\n=== PER CONCEPT BREAKDOWN ===")
    print(f"{'concept':22s} {'RESOLVED':>9s} {'MISS':>6s} {'TRUE_0':>7s} {'GAP':>5s} {'NO_CF':>6s}")
    for concept in PIOTROSKI_REQUIRED:
        c = per_concept[concept]
        print(f"{concept:22s} {c['RESOLVED_NOW']:9d} {c['RESOLVER_MISS']:6d} "
              f"{c['TRUE_ZERO']:7d} {c['FILING_GAP']:5d} {c['NO_COMPANYFACTS']:6d}")

    print("\n=== TOP RESOLVER_MISS TAG ÖNERİLERİ ===")
    for tag, n in suggested_tags.most_common(15):
        print(f"  {n:3d}  {tag}")

    # Save per-ticker JSON
    out_path = DATA_DIR / "reports" / "resolver_coverage_diagnostic.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps({
            "summary": dict(class_counter),
            "per_concept": {k: dict(v) for k, v in per_concept.items()},
            "suggested_tags": dict(suggested_tags.most_common(30)),
            "per_ticker": ticker_details,
        }, indent=2),
        encoding="utf-8",
    )
    print(f"\nDetay JSON: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
