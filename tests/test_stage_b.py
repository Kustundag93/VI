"""Stage B composite scoring testleri."""
from __future__ import annotations

from _helpers import make_temp_db as _temp_db

import sqlite3

import pytest

from vi.layer1 import DIMENSION_WEIGHTS, compute_stage_b_scores, run_stage_b


def _seed_fund(conn, ticker, year, concept, value):
    conn.execute(
        """INSERT INTO fundamentals (ticker, concept, fiscal_year, fiscal_period,
                                     period_end_date, value, source_tag, filing_accession, last_refreshed)
           VALUES (?, ?, ?, 'FY', ?, ?, 'x', NULL, '2026-04-17')""",
        (ticker, concept, year, f"{year}-12-31", value),
    )


def _seed_metric(conn, ticker, year, name, value):
    conn.execute(
        """INSERT INTO company_metrics (ticker, fiscal_year, metric_name, value, computed_at)
           VALUES (?, ?, ?, ?, '2026-04-17')""",
        (ticker, year, name, value),
    )


def _seed_price(conn, ticker, date, close):
    conn.execute(
        """INSERT INTO prices (ticker, trade_date, open, high, low, close, adj_close, volume)
           VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
        (ticker, date, close, close, close, close, close),
    )


def _seed_stage_a_result(conn, ticker, roic_t, roic_tm1, roic_tm2, wacc=0.08):
    conn.execute(
        """INSERT INTO stage_a_results
            (ticker, evaluation_date, evaluation_year, passed,
             reasons_failed, warnings,
             piotroski_fscore, roic_t, roic_tm1, roic_tm2,
             wacc, wacc_source, cfo_ni_ratio_3y, has_red_flag_combo)
           VALUES (?, '2026-04-17', 2023, 1, '[]', '[]', 8,
                   ?, ?, ?, ?, 'damodaran', 1.1, 0)""",
        (ticker, roic_t, roic_tm1, roic_tm2, wacc),
    )


def _seed_strong_company(conn, ticker, *, revenue_growth=True,
                          roic_growing=True, buyback=True):
    """3 yıl full data + prices + metrics + stage_a_result."""
    base_revenue = 1000
    for y_offset, y in enumerate([2021, 2022, 2023]):
        rev_mult = 1 + (0.10 * y_offset if revenue_growth else 0)
        roic = (0.15 + 0.02 * y_offset) if roic_growing else 0.15
        shares = (100 - 5 * y_offset) if buyback else 100

        _seed_fund(conn, ticker, y, "revenue", base_revenue * rev_mult)
        _seed_fund(conn, ticker, y, "cogs", 600 * rev_mult)
        _seed_fund(conn, ticker, y, "net_income", 100 * rev_mult)
        _seed_fund(conn, ticker, y, "cfo", 120 * rev_mult)
        _seed_fund(conn, ticker, y, "capex", 20 * rev_mult)
        _seed_fund(conn, ticker, y, "diluted_shares", shares)
        _seed_fund(conn, ticker, y, "long_term_debt", 200)
        _seed_fund(conn, ticker, y, "short_term_debt", 50)
        _seed_fund(conn, ticker, y, "cash_and_equivalents", 100)
        _seed_fund(conn, ticker, y, "ebit", 200 * rev_mult)
        _seed_fund(conn, ticker, y, "depreciation_amortization", 30)

        _seed_metric(conn, ticker, y, "piotroski_fscore", 8)
        _seed_metric(conn, ticker, y, "roic_classical", roic)
        _seed_metric(conn, ticker, y, "roc_greenblatt", 0.30)

    _seed_price(conn, ticker, "2026-04-15", 50.0)
    _seed_stage_a_result(conn, ticker, 0.15, 0.15, 0.15, wacc=0.08)


# ---- Spec constants ----

def test_weights_sum_to_one():
    assert abs(sum(DIMENSION_WEIGHTS.values()) - 1.0) < 1e-10


def test_five_dimensions():
    assert set(DIMENSION_WEIGHTS.keys()) == {
        "ucuzluk", "kalite", "finansal_saglik", "momentum", "anti_trap",
    }


def test_spec_weight_values():
    assert DIMENSION_WEIGHTS["ucuzluk"] == 0.25
    assert DIMENSION_WEIGHTS["kalite"] == 0.25
    assert DIMENSION_WEIGHTS["finansal_saglik"] == 0.20
    assert DIMENSION_WEIGHTS["momentum"] == 0.15
    assert DIMENSION_WEIGHTS["anti_trap"] == 0.15


# ---- Empty / single ticker ----

def test_empty_list_returns_empty():
    conn = _temp_db()
    assert compute_stage_b_scores(conn, []) == []


def test_single_ticker_gets_scored():
    conn = _temp_db()
    _seed_strong_company(conn, "AAA")
    conn.commit()
    results = compute_stage_b_scores(conn, ["AAA"])
    assert len(results) == 1
    r = results[0]
    assert r.ticker == "AAA"
    # With single ticker, percentile calc needs 2+ values → some dims may be None
    # but result object exists
    assert r.ucuzluk is not None
    assert r.kalite is not None


# ---- Ranking ----

def test_stronger_company_outranks_weaker():
    conn = _temp_db()
    _seed_strong_company(conn, "STRONG", revenue_growth=True,
                          roic_growing=True, buyback=True)
    _seed_strong_company(conn, "WEAK", revenue_growth=False,
                          roic_growing=False, buyback=False)
    # Weak: lower margins, higher NI divisor issue
    conn.execute("UPDATE fundamentals SET value = 50 WHERE ticker='WEAK' AND concept='net_income'")
    conn.commit()
    results = compute_stage_b_scores(conn, ["STRONG", "WEAK"])
    composites = {r.ticker: r.composite_score for r in results}
    assert composites["STRONG"] is not None
    assert composites["WEAK"] is not None
    assert composites["STRONG"] > composites["WEAK"]
    # Rank 1 = strongest
    assert results[0].ticker == "STRONG"
    assert results[0].rank == 1
    assert results[1].rank == 2


def test_rank_none_for_unscored():
    conn = _temp_db()
    # No data for "EMPTY"
    _seed_strong_company(conn, "FULL")
    conn.commit()
    results = compute_stage_b_scores(conn, ["FULL", "EMPTY"])
    by_ticker = {r.ticker: r for r in results}
    # EMPTY has no metrics → composite None
    assert by_ticker["EMPTY"].composite_score is None
    assert by_ticker["EMPTY"].rank is None


# ---- Dimension structure ----

def test_dimension_has_weight_and_metric_values():
    conn = _temp_db()
    _seed_strong_company(conn, "X")
    _seed_strong_company(conn, "Y")   # for normalization
    conn.commit()
    results = compute_stage_b_scores(conn, ["X", "Y"])
    x = next(r for r in results if r.ticker == "X")
    assert x.ucuzluk.weight == 0.25
    assert "earnings_yield" in x.ucuzluk.metric_values
    assert "fcf_yield" in x.ucuzluk.metric_values
    # Percentiles computed
    assert "earnings_yield" in x.ucuzluk.metric_percentiles


def test_composite_normalization_ignores_missing_dimensions():
    """Sprint 2: Magic Formula composite EY (net_income + shares + price) +
    ROC_Greenblatt gerektirir. Diğer 5-dim girdiler eksik olsa bile composite
    hesaplanır — DimensionScore audit trail None kalır ama composite çalışır."""
    conn = _temp_db()
    # Magic Formula için minimum girdi: NI, shares, price, ROC_Greenblatt
    for t, ni, roc in [("AAA", 100, 0.30), ("BBB", 50, 0.15)]:
        _seed_fund(conn, t, 2023, "net_income", ni)
        _seed_fund(conn, t, 2023, "diluted_shares", 10)
        _seed_price(conn, t, "2026-04-15", 50.0)
        _seed_metric(conn, t, 2023, "roic_classical", roc)
        _seed_metric(conn, t, 2023, "roc_greenblatt", roc * 1.5)
    conn.commit()
    results = compute_stage_b_scores(conn, ["AAA", "BBB"])
    aaa = next(r for r in results if r.ticker == "AAA")
    assert aaa.composite_score is not None


# ---- Normalization sanity ----

def test_invert_metric_net_debt_to_ebitda():
    """Lower net_debt_to_ebitda → better (invert)."""
    conn = _temp_db()
    # Two companies: HIGH debt vs LOW debt
    for t, debt in [("HIGH", 1000), ("LOW", 100)]:
        for y in (2021, 2022, 2023):
            _seed_fund(conn, t, y, "long_term_debt", debt)
            _seed_fund(conn, t, y, "short_term_debt", 0)
            _seed_fund(conn, t, y, "cash_and_equivalents", 0)
            _seed_fund(conn, t, y, "ebit", 200)
            _seed_fund(conn, t, y, "depreciation_amortization", 30)
            _seed_fund(conn, t, y, "revenue", 1000)
    conn.commit()
    results = compute_stage_b_scores(conn, ["HIGH", "LOW"])
    high = next(r for r in results if r.ticker == "HIGH")
    low = next(r for r in results if r.ticker == "LOW")
    # LOW debt → higher percentile (inverted)
    high_pct = high.finansal_saglik.metric_percentiles["net_debt_to_ebitda"]
    low_pct = low.finansal_saglik.metric_percentiles["net_debt_to_ebitda"]
    assert low_pct is not None and high_pct is not None
    assert low_pct > high_pct


def test_results_sorted_descending():
    conn = _temp_db()
    _seed_strong_company(conn, "A")
    _seed_strong_company(conn, "B")
    _seed_strong_company(conn, "C")
    conn.commit()
    results = compute_stage_b_scores(conn, ["A", "B", "C"])
    scores = [r.composite_score for r in results if r.composite_score is not None]
    assert scores == sorted(scores, reverse=True)


# ---- Sector stratification ----

def _seed_company_row(conn, ticker, sector="Information Technology"):
    conn.execute(
        """INSERT INTO companies (ticker, name, cik, gics_sector, gics_sub_industry,
                                   damodaran_industry, country, date_added_sp500, status)
           VALUES (?, ?, '1', ?, 'Sub', NULL, 'US', '2000-01-01', 'active')""",
        (ticker, f"{ticker} Co", sector),
    )


def test_sector_stratified_default():
    """Default (sector_internal): büyük sektörler kendi içinde, küçükler fallback."""
    conn = _temp_db()
    # 5 IT, 2 Finance companies → IT sector_internal, FIN universe_fallback
    for i in range(5):
        t = f"IT{i}"
        _seed_company_row(conn, t, sector="Information Technology")
        _seed_strong_company(conn, t)
    for i in range(2):
        t = f"FIN{i}"
        _seed_company_row(conn, t, sector="Financials")
        _seed_strong_company(conn, t)
    conn.commit()

    results = compute_stage_b_scores(conn, [f"IT{i}" for i in range(5)] + [f"FIN{i}" for i in range(2)])
    by_ticker = {r.ticker: r for r in results}

    # IT sector has 5 >= min_sector_size → sector_internal composite
    assert by_ticker["IT0"].sector == "Information Technology"
    assert by_ticker["IT0"].normalization == "sector_internal"
    assert by_ticker["IT0"].sector_rank is not None
    assert by_ticker["IT0"].sector_peer_count == 5
    # Financials has only 2 < 5 → universe_fallback
    assert by_ticker["FIN0"].sector == "Financials"
    assert by_ticker["FIN0"].normalization == "universe_fallback"
    assert by_ticker["FIN0"].sector_rank is None
    # Küçük sektörün peer count bilgi olarak yazılmalı
    assert by_ticker["FIN0"].sector_peer_count == 2


def test_sector_stratified_disabled():
    """sector_stratified=False → dim audit evren bazında; composite yine
    sector_internal default'a tabi (orthogonal flags)."""
    conn = _temp_db()
    _seed_company_row(conn, "A")
    _seed_strong_company(conn, "A")
    _seed_company_row(conn, "B")
    _seed_strong_company(conn, "B")
    conn.commit()
    # 2 IT şirketi → default min_sector_size=5'in altında → universe_fallback
    results = compute_stage_b_scores(
        conn, ["A", "B"], sector_stratified=False,
    )
    for r in results:
        assert r.sector == "Information Technology"
        # sector_stratified=False dim audit'i evren yaptığı için burada sector tutulur
        # ama dim audit universe-wide. Composite küçük sektörden universe_fallback'e düştü.
        assert r.normalization == "universe_fallback"


def test_sector_stratified_no_sector_in_db():
    """Ticker'ın companies kaydı yoksa sector None → universe_fallback."""
    conn = _temp_db()
    _seed_strong_company(conn, "NO_META")
    # No companies row for NO_META
    conn.commit()
    results = compute_stage_b_scores(conn, ["NO_META"])
    assert results[0].sector is None
    # Sektör yok + default sector_internal → universe_fallback
    assert results[0].normalization == "universe_fallback"
    assert results[0].sector_rank is None


def test_sector_peers_affect_percentile():
    """IT peer ile daha iyi olunca IT sektöründe daha yüksek percentile alır."""
    conn = _temp_db()
    # 5 IT companies, one significantly better ROIC
    for i in range(5):
        t = f"IT{i}"
        _seed_company_row(conn, t, sector="Information Technology")
        _seed_strong_company(conn, t)
    # Make IT0 extra strong
    conn.execute(
        "UPDATE company_metrics SET value = 0.50 WHERE ticker='IT0' AND metric_name='roic_classical' AND fiscal_year=2023"
    )
    conn.commit()

    results = compute_stage_b_scores(conn, [f"IT{i}" for i in range(5)])
    it0 = next(r for r in results if r.ticker == "IT0")
    # IT0 should be in high percentile for kalite dim (ROIC)
    assert it0.kalite.score is not None
    # At least one metric percentile at high end
    roic_pct = it0.kalite.metric_percentiles.get("roic_5y_mean")
    assert roic_pct is not None and roic_pct >= 0.5


def test_min_sector_size_override():
    """Düşük min_sector_size ile küçük sektörler de kendi içinde normalize."""
    conn = _temp_db()
    for i in range(2):
        t = f"S{i}"
        _seed_company_row(conn, t, sector="Small Sector")
        _seed_strong_company(conn, t)
    conn.commit()
    # Default min 5 → universe_fallback
    r_default = compute_stage_b_scores(conn, ["S0", "S1"])
    assert r_default[0].normalization == "universe_fallback"
    # min=2 → sector_internal
    r_small = compute_stage_b_scores(conn, ["S0", "S1"], min_sector_size=2)
    assert r_small[0].normalization == "sector_internal"
    assert r_small[0].sector_peer_count == 2


# ---- Persistence (run_stage_b) ----

def test_run_stage_b_persists_results():
    conn = _temp_db()
    _seed_strong_company(conn, "AAA")
    _seed_strong_company(conn, "BBB")
    conn.commit()

    results = run_stage_b(conn, ["AAA", "BBB"], persist=True)
    assert len(results) == 2

    rows = conn.execute(
        "SELECT ticker, rank, composite_score, normalization FROM stage_b_results"
    ).fetchall()
    assert len(rows) == 2
    tickers = {r["ticker"] for r in rows}
    assert tickers == {"AAA", "BBB"}
    # Rank 1 ve 2 atandı
    ranks = sorted(r["rank"] for r in rows if r["rank"] is not None)
    assert ranks == [1, 2]


def test_run_stage_b_persist_false_skips_write():
    conn = _temp_db()
    _seed_strong_company(conn, "AAA")
    conn.commit()

    run_stage_b(conn, ["AAA"], persist=False)
    rows = conn.execute("SELECT COUNT(*) FROM stage_b_results").fetchone()[0]
    assert rows == 0


def test_run_stage_b_upsert_on_rerun():
    """Aynı evaluation_date için ikinci koşuş üzerine yazar, row çoğalmaz."""
    conn = _temp_db()
    _seed_strong_company(conn, "AAA")
    conn.commit()

    run_stage_b(conn, ["AAA"], persist=True)
    run_stage_b(conn, ["AAA"], persist=True)
    rows = conn.execute("SELECT COUNT(*) FROM stage_b_results").fetchone()[0]
    assert rows == 1


def test_run_stage_b_records_dimension_scores():
    conn = _temp_db()
    _seed_strong_company(conn, "AAA")
    _seed_strong_company(conn, "BBB")
    conn.commit()

    run_stage_b(conn, ["AAA", "BBB"], persist=True)
    row = conn.execute(
        """SELECT ucuzluk_score, kalite_score, finansal_saglik_score,
                  momentum_score, anti_trap_score, composite_score
           FROM stage_b_results WHERE ticker='AAA'"""
    ).fetchone()
    # Dimension skorları 0-1 aralığında (kalite gibi bazıları None olabilir
    # tek-ticker distribution sorunundan dolayı, ama hepsi None olmamalı)
    dim_vals = [row[k] for k in row.keys() if k != "composite_score"]
    non_none = [v for v in dim_vals if v is not None]
    assert non_none, "en az bir boyut skoru yazılmalı"
    assert all(0 <= v <= 1 for v in non_none)
    assert row["composite_score"] is not None


# ---- Compounder signal bonus (Stage 3) ----

def _seed_kalite_only(conn, ticker, *, roic_5y=0.15, roc=0.25):
    """Stage B için minimum kalite seed'i — sadece kalite dimension doldurulur."""
    for y in (2019, 2020, 2021, 2022, 2023):
        _seed_metric(conn, ticker, y, "roic_classical", roic_5y)
    _seed_metric(conn, ticker, 2023, "roc_greenblatt", roc)


def _seed_kalite_universe(conn):
    """Percentile ranking için 5-ticker bir dağılım: LOW..TOP her biri farklı seviye."""
    levels = [
        ("LOW", 0.05, 0.10),
        ("MID1", 0.10, 0.15),
        ("MID2", 0.15, 0.25),     # Test subject — bonus uygulanacak
        ("HIGH", 0.20, 0.35),
        ("TOP", 0.25, 0.45),
    ]
    for t, roic, roc in levels:
        _seed_kalite_only(conn, t, roic_5y=roic, roc=roc)
    return [t for t, _, _ in levels]


def test_compounder_bonus_capital_returning_boosts_kalite():
    """capital_returning_compounder (signal=2.0) kalite'ye +0.10 ekler."""
    conn = _temp_db()
    tickers = _seed_kalite_universe(conn)
    # Control run: hiç sinyal yok
    conn.commit()
    r_before = compute_stage_b_scores(conn, tickers, sector_stratified=False)
    mid2_before = next(r for r in r_before if r.ticker == "MID2").kalite.score

    # Sadece MID2'ye capital-returning signal ekle
    _seed_metric(conn, "MID2", 2023, "incremental_roic_signal", 2.0)
    conn.commit()
    r_after = compute_stage_b_scores(conn, tickers, sector_stratified=False)
    mid2_after = next(r for r in r_after if r.ticker == "MID2").kalite.score

    assert mid2_before is not None and mid2_after is not None
    # Bonus +0.10 — clamp tetiklenmediği sürece fark tam
    expected = min(1.0, mid2_before + 0.10)
    assert mid2_after == pytest.approx(expected, abs=0.001)


def test_compounder_bonus_light_vs_returning_vs_normal():
    """returning (+0.10) > light (+0.05) > normal (0) ordering."""
    conn = _temp_db()
    tickers = _seed_kalite_universe(conn)
    # Baseline
    conn.commit()
    r_base = compute_stage_b_scores(conn, tickers, sector_stratified=False)
    base_kalite = {r.ticker: r.kalite.score for r in r_base}

    # Aynı baseline ticker'ına 2 farklı signal test
    _seed_metric(conn, "MID1", 2023, "incremental_roic_signal", 1.0)  # light
    _seed_metric(conn, "MID2", 2023, "incremental_roic_signal", 2.0)  # returning
    conn.commit()
    r_after = compute_stage_b_scores(conn, tickers, sector_stratified=False)
    after_k = {r.ticker: r.kalite.score for r in r_after}

    # MID1 +0.05, MID2 +0.10, HIGH unchanged
    assert after_k["MID1"] - base_kalite["MID1"] == pytest.approx(0.05, abs=0.001)
    assert after_k["MID2"] - base_kalite["MID2"] == pytest.approx(0.10, abs=0.001)
    assert after_k["HIGH"] == pytest.approx(base_kalite["HIGH"], abs=0.001)


def test_compounder_bonus_shrinking_penalty():
    """shrinking_unprofitable (signal=-1.0) kalite'den -0.05 düşer."""
    conn = _temp_db()
    tickers = _seed_kalite_universe(conn)
    conn.commit()
    r_base = compute_stage_b_scores(conn, tickers, sector_stratified=False)
    base = next(r for r in r_base if r.ticker == "MID2").kalite.score

    _seed_metric(conn, "MID2", 2023, "incremental_roic_signal", -1.0)
    conn.commit()
    r_after = compute_stage_b_scores(conn, tickers, sector_stratified=False)
    after = next(r for r in r_after if r.ticker == "MID2").kalite.score

    expected = max(0.0, base - 0.05)
    assert after == pytest.approx(expected, abs=0.001)


def test_compounder_bonus_clamped_to_01():
    """Kalite 1.0'a yakınsa bonus clamp'lenir, taşmaz."""
    conn = _temp_db()
    tickers = _seed_kalite_universe(conn)
    _seed_metric(conn, "TOP", 2023, "incremental_roic_signal", 2.0)  # zaten en üstte
    conn.commit()
    results = compute_stage_b_scores(conn, tickers, sector_stratified=False)
    top = next(r for r in results if r.ticker == "TOP").kalite.score
    assert 0.0 <= top <= 1.0


def test_compounder_bonus_no_signal_unchanged():
    """Sinyal yoksa kalite skoru değişmez (backward compat)."""
    conn = _temp_db()
    tickers = _seed_kalite_universe(conn)
    conn.commit()
    results = compute_stage_b_scores(conn, tickers, sector_stratified=False)
    mid2 = next(r for r in results if r.ticker == "MID2")
    # Sinyalsiz — kalite normal hesap
    assert mid2.kalite.score is not None
    # compounder_signal metric_values'a eklenmemeli
    assert "compounder_signal" not in mid2.kalite.metric_values


# ---- Sprint 3: sektör-içi ranking (sector_internal) ----------------------

def test_ranking_mode_universe_explicit():
    """ranking_mode='universe' → tüm evren tek havuzda rank, sector_rank None."""
    conn = _temp_db()
    # IT 3 ticker + FIN 3 ticker (yeterli olsa da universe modda bucketlanmaz)
    for i in range(3):
        _seed_company_row(conn, f"IT{i}", sector="Information Technology")
        _seed_strong_company(conn, f"IT{i}")
    for i in range(3):
        _seed_company_row(conn, f"FIN{i}", sector="Financials")
        _seed_strong_company(conn, f"FIN{i}")
    conn.commit()
    tickers = [f"IT{i}" for i in range(3)] + [f"FIN{i}" for i in range(3)]
    results = compute_stage_b_scores(
        conn, tickers, ranking_mode="universe", min_sector_size=2,
    )
    for r in results:
        assert r.normalization == "universe"
        assert r.sector_rank is None
        assert r.sector_peer_count is None


def test_sector_internal_rank_within_sector():
    """Sector_internal: aynı rank evren yerine sektör içinde dağıtılır."""
    conn = _temp_db()
    # 5 IT ticker — sektör için yeterli peer
    for i in range(5):
        _seed_company_row(conn, f"IT{i}", sector="Information Technology")
        _seed_strong_company(conn, f"IT{i}")
    # NI'yi farklılaştırarak EY farklılaştır — IT0 en yüksek NI → en yüksek EY
    conn.execute("UPDATE fundamentals SET value=200 WHERE ticker='IT0' AND concept='net_income' AND fiscal_year=2023")
    conn.execute("UPDATE fundamentals SET value=50 WHERE ticker='IT4' AND concept='net_income' AND fiscal_year=2023")
    conn.commit()

    results = compute_stage_b_scores(conn, [f"IT{i}" for i in range(5)], min_sector_size=5)
    by_t = {r.ticker: r for r in results}

    # Tüm IT ticker'ları sector_internal, peer_count=5, sector_rank 1-5
    for i in range(5):
        assert by_t[f"IT{i}"].normalization == "sector_internal"
        assert by_t[f"IT{i}"].sector_peer_count == 5
        assert 1 <= by_t[f"IT{i}"].sector_rank <= 5

    # Sektör içinde unique rank'ler (1..5)
    ranks = sorted(by_t[f"IT{i}"].sector_rank for i in range(5))
    assert ranks == [1, 2, 3, 4, 5]
    # En yüksek NI → en iyi EY → en iyi composite (tüm ROC eşit seedlendiği için)
    assert by_t["IT0"].sector_rank < by_t["IT4"].sector_rank


def test_sector_internal_vs_universe_different_composites():
    """İki tane 3'er ticker'lık sektör — sector_internal'da her sektörden
    en iyi ticker en üstte. Universe modda ise karma rank."""
    conn = _temp_db()
    for i in range(3):
        _seed_company_row(conn, f"AAA{i}", sector="Sector A")
        _seed_strong_company(conn, f"AAA{i}")
    for i in range(3):
        _seed_company_row(conn, f"BBB{i}", sector="Sector B")
        _seed_strong_company(conn, f"BBB{i}")
    # Sektör A daha yüksek NI → daha yüksek EY (universe modda A hep üstte)
    for i in range(3):
        conn.execute(
            "UPDATE fundamentals SET value=? WHERE ticker=? AND concept='net_income' AND fiscal_year=2023",
            (300 - i * 50, f"AAA{i}"),   # 300, 250, 200
        )
        conn.execute(
            "UPDATE fundamentals SET value=? WHERE ticker=? AND concept='net_income' AND fiscal_year=2023",
            (150 - i * 30, f"BBB{i}"),   # 150, 120, 90
        )
    conn.commit()

    tickers = [f"AAA{i}" for i in range(3)] + [f"BBB{i}" for i in range(3)]

    r_univ = compute_stage_b_scores(conn, tickers, ranking_mode="universe")
    r_sec = compute_stage_b_scores(conn, tickers, ranking_mode="sector_internal", min_sector_size=3)

    # Universe modda: top-3 hep AAA (en yüksek EY).
    universe_top3 = [r.ticker for r in r_univ[:3]]
    assert all(t.startswith("AAA") for t in universe_top3)

    # Sector_internal modda: sector_rank=1 her iki sektörde de var (AAA0 ve BBB0)
    sec_by_t = {r.ticker: r for r in r_sec}
    assert sec_by_t["AAA0"].sector_rank == 1
    assert sec_by_t["BBB0"].sector_rank == 1
    # Her iki sektörün en iyisi sector_internal composite'te benzer (~1.0)
    # Normalization sector_internal olmalı
    for t in tickers:
        assert sec_by_t[t].normalization == "sector_internal"


def test_sector_internal_small_sector_fallback_pool():
    """Küçük sektör ticker'ları universe_fallback havuzunda kendi aralarında
    rank'lenir (büyük sektör ticker'larıyla karışmaz)."""
    conn = _temp_db()
    # 5 IT (büyük), 2 Energy (küçük), 3 Financials (küçük)
    for i in range(5):
        _seed_company_row(conn, f"IT{i}", sector="Information Technology")
        _seed_strong_company(conn, f"IT{i}")
    for i in range(2):
        _seed_company_row(conn, f"EN{i}", sector="Energy")
        _seed_strong_company(conn, f"EN{i}")
    for i in range(3):
        _seed_company_row(conn, f"FI{i}", sector="Financials")
        _seed_strong_company(conn, f"FI{i}")
    conn.commit()

    tickers = (
        [f"IT{i}" for i in range(5)]
        + [f"EN{i}" for i in range(2)]
        + [f"FI{i}" for i in range(3)]
    )
    results = compute_stage_b_scores(conn, tickers, min_sector_size=5)
    by_t = {r.ticker: r for r in results}

    # IT: sector_internal, peer=5
    for i in range(5):
        assert by_t[f"IT{i}"].normalization == "sector_internal"
        assert by_t[f"IT{i}"].sector_peer_count == 5
    # EN + FI: universe_fallback, sector_peer_count kendi sektörlerinden (info)
    for i in range(2):
        assert by_t[f"EN{i}"].normalization == "universe_fallback"
        assert by_t[f"EN{i}"].sector_peer_count == 2
    for i in range(3):
        assert by_t[f"FI{i}"].normalization == "universe_fallback"
        assert by_t[f"FI{i}"].sector_peer_count == 3


def test_sector_internal_persisted_columns():
    """sector_rank + sector_peer_count DB'ye yazılır."""
    conn = _temp_db()
    for i in range(5):
        _seed_company_row(conn, f"IT{i}", sector="Information Technology")
        _seed_strong_company(conn, f"IT{i}")
    conn.commit()

    run_stage_b(conn, [f"IT{i}" for i in range(5)], persist=True, min_sector_size=5)
    rows = conn.execute(
        "SELECT ticker, sector_rank, sector_peer_count, normalization "
        "FROM stage_b_results ORDER BY sector_rank"
    ).fetchall()
    assert len(rows) == 5
    for row in rows:
        assert row["normalization"] == "sector_internal"
        assert row["sector_peer_count"] == 5
        assert 1 <= row["sector_rank"] <= 5
    ranks = [r["sector_rank"] for r in rows]
    assert sorted(ranks) == [1, 2, 3, 4, 5]
