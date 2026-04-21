"""DCF valuation — spec Philosophy Layer 2a.

Yaklaşım (spec):
  - 10-yıl explicit projeksiyon (moat wide ise 15-yıl otomatik uzatılır)
  - Fade: yıllık growth initial → terminal, Competitive Advantage Period (CAP)
    boyunca lineer. CAP sonrası growth = terminal.
  - Terminal value: Gordon growth modeli, FCF_N × (1+g) / (WACC - g).
  - Terminal growth ≤ risk-free rate (spec sabit kısıt).
  - Discount rate: sektör WACC (Damodaran, fallback %10).

Moat tier → CAP (spec Layer 2b):
  wide (2+ strong powers) → 15 yıl, yavaş fade
  medium                   → 8 yıl
  narrow                   → 4 yıl
  none                     → 0 yıl (immediate terminal growth, no excess return)

Agent iş akışı:
  1. `infer_base_fcf(conn, ticker, method='avg_3y')` — normalize edilmiş başlangıç
  2. `infer_initial_growth(conn, ticker)` — geçmiş CAGR (öneri; agent override eder)
  3. `get_risk_free_rate(conn)` — DGS10'dan terminal_growth tavanı
  4. moat tier → CAP (agent moat analizinden verir)
  5. `compute_dcf(assumptions)` — EV, equity, per-share
  6. `sensitivity_grid(...)` — WACC × g_terminal → per-share matrisi
"""
from __future__ import annotations

import logging
import sqlite3
import statistics
from dataclasses import dataclass, field
from typing import Optional

log = logging.getLogger(__name__)


MOAT_CAP_YEARS: dict[str, int] = {
    # Ders 4 / 4.2: CAP kalibrasyonu güncellendi. Önceki {15, 8, 4, 0} muhafazakardı
    # (Graham yaklaşımına daha yakın). Morningstar "wide moat" ampirik ortalamasını
    # 20 yıl olarak raporluyor; MSFT Office 1990'dan beri (35+ yıl), KO 130+ yıl,
    # See's Candies 1972'den beri (50+ yıl). Yeni değerler literatür uyumlu.
    "wide": 20,
    "medium": 10,
    "narrow": 5,
    "none": 0,
}

# Ders 3 — Moat iki kanaldan değer yaratır: CAP (zaman) + WACC (risk primi).
# Şu ana kadar yalnızca CAP kullanılıyordu. Buffett'ın See's Candies argümanı:
# "wide moat şirketlerin cash flow'u OPENGÜRÜLEBİLİR, o yüzden iskonto düşüktür."
# KO tipi istikrar moat'ı ve MSFT tipi büyüme moat'ı aynı tier'da olabilir
# ama KO için CAP uzatmak az işe yarar (düşük büyüme), WACC düşürmek ciddi
# etki yapar. Discount değerleri Damodaran "Implied Cost of Equity" (2019)
# ve Morningstar "Moat Premium" literatüründen alındı (wide moat ≈ 80-120 bps
# daha düşük cost of equity).
MOAT_WACC_DISCOUNT: dict[str, float] = {
    "wide":   -0.010,   # -100 bps — risk primi düşük, cash flow certain
    "medium": -0.005,   # -50 bps
    "narrow":  0.000,   # nötr
    "none":   +0.005,   # +50 bps — risk primi yüksek
}

DEFAULT_PROJECTION_YEARS: int = 10
DEFAULT_WACC_FALLBACK: float = 0.10

# --- DCF math sanity guardrails ----------------------------------------------
# Amaç: Gordon growth formülü (FCF × (1+g) / (WACC - g)) paydeşi küçüldükçe
# terminal value uçar. Bu düzenleyiciler patolojik girdileri auto-correct eder
# ve DCFResult.warnings'te transparency sağlar.

# Guardrail A: terminal growth için WACC'tan minimum spread (%2.5).
# Gerekçe: Uzun vadede hiçbir şirket risk-free rate + %2.5'ten fazla sürdüremez.
# WACC utility'lerde (%4-5) küçük olduğu için terminal=%2.5 ile spread çok
# dar kalır → patolojik TV. Guardrail tetiklendiğinde terminal growth aşağı
# çekilir (WACC - 0.025 veya 0, hangisi büyükse).
MIN_WACC_TERMINAL_SPREAD: float = 0.025

# Guardrail B: initial growth yumuşak tavan (WACC - %0.5).
# Gerekçe: initial_growth > WACC ise explicit projeksiyon döneminde her yıl
# FCF iskontodan daha hızlı büyür → NPV ve per-share değer aşırı yükselir.
# Agent override'ı (`--growth X`) guardrail'i bypass edebilmeli → sadece
# otomatik infer edilen growth için tetiklenir; açık override ise sadece uyarı.
MAX_INITIAL_GROWTH_VS_WACC_HEADROOM: float = 0.005

# Guardrail C: negatif base_fcf DCF için anlamsız (capex-heavy utility'ler
# için tipik). Skip etmiyoruz ama DCFResult.reliable=False flag'iyle aşağı
# katmanlar "Relative'e düş" kararı verebilir.
# (Constants below for clarity; logic in compute_dcf.)


# --- Initial growth inference (Ders 2 / Konu 2.2) ---------------------------
# Growth inference'ı outlier'a dayanıklı hale getirmek için 3 farklı yöntem
# birleştirilir; medianı alınır. Tekil first-last CAGR dalgalı FCF'lerde
# yanıltıcı (AAPL 2021 COVID peak, KO 2020 pantry hoarding). 3 yöntem:
#   1. CAGR first-last                (klasik)
#   2. YoY growth median              (single-year anomalilere dayanıklı)
#   3. Linear regression slope / mean (orta yılları görür)
# Median üç tahminin ortancası → outlier yöntem sonucu bastırılır.

# Sektör-bazlı growth clamp'ler (GICS sector → (min, max)).
# Ampirik tarihsel growth dağılımlarından türetilmiş. Tek bir [-%10, +%30]
# clamp sektör-agnostik ve yanıltıcı: NVDA için %30 çok dar, KO için %30
# anlamsız; OXY için -%10 aşırı muhafazakar (commodity cycle -%20 olabilir).
SECTOR_GROWTH_CLAMPS: dict[str, tuple[float, float]] = {
    "Information Technology": (-0.05, 0.40),   # NVDA/CRM/ADBE için genişletildi
    "Communication Services": (-0.05, 0.30),   # META/GOOGL
    "Consumer Discretionary": (-0.10, 0.25),   # AMZN/TSLA
    "Consumer Staples":       (-0.05, 0.15),   # KO/PG — matür, düşük büyüme
    "Health Care":            (-0.10, 0.25),   # LLY/UNH — karışık
    "Industrials":            (-0.10, 0.20),   # CAT/DE/NDSN
    "Financials":             (-0.15, 0.20),   # V/MA dışındakiler dalgalı
    "Energy":                 (-0.20, 0.25),   # OXY/XOM — emtia döngüsü
    "Utilities":              (-0.05, 0.15),   # NEE — stabil düşük
    "Materials":              (-0.15, 0.20),   # Döngüsel
    "Real Estate":            (-0.10, 0.15),   # REIT'ler
}
# Sektörü bilinmeyen veya haritada olmayan → default
DEFAULT_GROWTH_CLAMPS: tuple[float, float] = (-0.10, 0.30)


@dataclass
class DCFAssumptions:
    base_fcf: float                   # başlangıç FCF (normalize edilmiş öneri)
    initial_growth_rate: float        # yıl 1 büyüme oranı
    cap_years: int                    # competitive advantage period
    terminal_growth: float            # g_∞ (≤ risk-free rate)
    wacc: float                       # discount rate (sektör baseline)
    net_debt: float                   # total debt - excess cash
    diluted_shares: float             # latest FY
    projection_years: Optional[int] = None  # None → max(10, cap_years)
    fade_shape: str = "s_curve"       # 'linear' | 's_curve' — fade eğrisi
    moat_tier: Optional[str] = None   # 'wide'|'medium'|'narrow'|'none' → WACC'e
                                      # MOAT_WACC_DISCOUNT uygula (Ders 3)

    @property
    def effective_projection_years(self) -> int:
        if self.projection_years is not None:
            return self.projection_years
        return max(DEFAULT_PROJECTION_YEARS, self.cap_years)


@dataclass
class DCFResult:
    enterprise_value: float
    equity_value: float
    per_share_value: float
    projected_fcf: list[float]        # yıl 1..N
    growth_rates: list[float]         # uygulanan growth rate
    terminal_value: float
    pv_explicit: float
    pv_terminal: float
    assumptions: DCFAssumptions       # Applied (post-guardrail) varsayımlar
    warnings: list[str] = field(default_factory=list)
    reliable: bool = True             # False → unreliable DCF (negatif FCF vs.)


def _fade_progress(year_idx_in_cap: int, cap_years: int, shape: str) -> float:
    """Fade eğrisi: 0'dan 1'e [0, cap_years-1] aralığında ilerleyiş.

    year_idx_in_cap: 0..cap_years-1 (year 1 → 0, year cap_years → cap_years-1)
    shape:
      'linear'  → lineer düz iniş
      's_curve' → Hermite smoothstep: 3x² - 2x³ (ilk yıllar momentum,
                  orta yıllar hızlı düşüş, son yıllar yumuşak yumuşak terminal)
    """
    if cap_years <= 1:
        return 1.0
    t = year_idx_in_cap / (cap_years - 1)  # normalize 0..1
    t = max(0.0, min(1.0, t))
    if shape == "s_curve":
        return 3 * t * t - 2 * t * t * t
    # linear (default fallback)
    return t


def project_fcf(
    base_fcf: float,
    initial_growth: float,
    cap_years: int,
    terminal_growth: float,
    projection_years: int = DEFAULT_PROJECTION_YEARS,
    fade_shape: str = "s_curve",
) -> tuple[list[float], list[float]]:
    """Yıl yıl FCF ve growth rate döndürür.

    Fade: initial → terminal, CAP yılları boyunca. İki eğri seçeneği:

      linear (eski davranış):
        year 1 → initial, year CAP → terminal, aradaki düz iniş
        Avantaj: basit. Dezavantaj: gerçek şirket büyüme eğrileri daha
        S-biçimli (momentum önce, düşüş sonra).

      s_curve (yeni default):
        Hermite smoothstep. İlk yıllar initial yakın kalır (momentum),
        CAP ortasında hızlı düşüş, son yıllar terminal'e yumuşak oturur.
        Morningstar 3-stage DCF'in basitleştirilmiş hali.

    cap_years=0: tüm yıllar terminal (no-moat).
    cap_years=1: year 1 zaten terminal.
    """
    if projection_years <= 0:
        raise ValueError("projection_years > 0 olmalı")

    fcfs: list[float] = []
    growths: list[float] = []
    prev = base_fcf
    for year in range(1, projection_years + 1):
        if cap_years > 0 and year <= cap_years:
            if cap_years > 1:
                progress = _fade_progress(year - 1, cap_years, fade_shape)
                g = initial_growth + (terminal_growth - initial_growth) * progress
            else:
                g = terminal_growth
        else:
            g = terminal_growth
        fcf = prev * (1 + g)
        fcfs.append(fcf)
        growths.append(g)
        prev = fcf
    return fcfs, growths


def _apply_guardrails(a: DCFAssumptions) -> tuple[DCFAssumptions, list[str], bool]:
    """Patolojik girdileri auto-correct eder. Döner: (adjusted_assumptions, warnings, reliable).

    Guardrails (vi/valuation/dcf.py başında açıklandı):
      A. WACC - terminal_growth < MIN_WACC_TERMINAL_SPREAD → terminal_growth aşağı
      B. initial_growth_rate > WACC - headroom → initial_growth_rate aşağı
      C. base_fcf ≤ 0 → reliable=False (hesaplama yapılır ama flag'lenir)
      D. WACC ≤ 0 → ValueError (matematiksel çözümsüz)
      E. diluted_shares ≤ 0 → ValueError
    """
    warnings: list[str] = []
    reliable = True

    if a.wacc <= 0:
        raise ValueError(f"WACC must be positive, got {a.wacc}")
    if a.diluted_shares <= 0:
        raise ValueError("diluted_shares > 0 olmalı")

    # Ders 3: moat tier'a göre WACC discount/premium (opt-in).
    # moat_tier=None → adjustment yok (backward compat).
    # Adjustment GUARDRAIL A öncesi uygulanır ki spread kontrolü adjusted
    # WACC üzerinden yapılsın.
    wacc = a.wacc
    if a.moat_tier is not None and a.moat_tier in MOAT_WACC_DISCOUNT:
        delta = MOAT_WACC_DISCOUNT[a.moat_tier]
        if delta != 0.0:
            new_wacc = max(0.001, wacc + delta)  # pozitif tut
            warnings.append(
                f"wacc_moat_adjusted: {wacc:.4f} -> {new_wacc:.4f} "
                f"(tier={a.moat_tier}, delta={delta*10000:+.0f}bps)"
            )
            wacc = new_wacc

    terminal_g = a.terminal_growth
    initial_g = a.initial_growth_rate

    # Guardrail A: min spread (moat-adjusted WACC üzerinden)
    if wacc - terminal_g < MIN_WACC_TERMINAL_SPREAD:
        new_tg = max(0.0, wacc - MIN_WACC_TERMINAL_SPREAD)
        warnings.append(
            f"terminal_growth_adjusted: {terminal_g:.4f} -> {new_tg:.4f} "
            f"(WACC-g spread < {MIN_WACC_TERMINAL_SPREAD:.1%}; WACC={wacc:.4f})"
        )
        terminal_g = new_tg

    # Guardrail B: initial growth > WACC uyarısı (auto-correct YOK).
    # Gerekçe: initial > WACC finite explicit dönemde NPV'yi yüksek tutar ama
    # matematiksel patoloji değildir. Tech compounder'lar (MSFT %10+ büyüme,
    # WACC %9) için bu normal. Auto-correct agent override'ını kırar. Sadece
    # audit için warning ekle — agent "growth varsayımım iyimser" bilsin.
    if initial_g > wacc:
        warnings.append(
            f"initial_growth_above_wacc: initial={initial_g:.4f} > "
            f"WACC={wacc:.4f} (aggressive assumption, NPV sensitive)"
        )

    # Guardrail C: negatif base_fcf flag (DCF unreliable — Relative kullanılmalı)
    if a.base_fcf <= 0:
        warnings.append(
            f"base_fcf_non_positive: {a.base_fcf:.0f} — DCF unreliable, "
            f"caller should prefer Relative valuation"
        )
        reliable = False

    adjusted = DCFAssumptions(
        base_fcf=a.base_fcf,
        initial_growth_rate=initial_g,
        cap_years=a.cap_years,
        terminal_growth=terminal_g,
        wacc=wacc,                  # moat-adjusted WACC
        net_debt=a.net_debt,
        diluted_shares=a.diluted_shares,
        projection_years=a.projection_years,
        fade_shape=a.fade_shape,
        moat_tier=a.moat_tier,
    )
    return adjusted, warnings, reliable


def compute_dcf(a: DCFAssumptions, *, apply_guardrails: bool = True) -> DCFResult:
    """Tam DCF hesabı. Gordon growth terminal value.

    apply_guardrails=True (default): patolojik girdiler (WACC ≈ g, initial > WACC,
    negatif FCF) auto-correct edilir ve `DCFResult.warnings`'te loglanır.
    `DCFResult.assumptions` APPLIED (guardrail sonrası) varsayımları yansıtır.

    apply_guardrails=False: ham hesap. `sensitivity_grid` gibi "bu varsayımda
    ne olurdu" testi yapan caller'lar için. Caller geçersiz kombinasyonları
    (w ≤ g vs.) kendi filtrelemeli.
    """
    if apply_guardrails:
        a, warnings, reliable = _apply_guardrails(a)
    else:
        if a.wacc <= a.terminal_growth:
            raise ValueError(
                f"WACC ({a.wacc}) terminal growth'tan ({a.terminal_growth}) büyük olmalı"
            )
        if a.diluted_shares <= 0:
            raise ValueError("diluted_shares > 0 olmalı")
        warnings = []
        reliable = True

    n = a.effective_projection_years
    fcfs, growths = project_fcf(
        a.base_fcf, a.initial_growth_rate, a.cap_years,
        a.terminal_growth, n, fade_shape=a.fade_shape,
    )

    pv_explicit = sum(
        fcf / ((1 + a.wacc) ** year)
        for year, fcf in enumerate(fcfs, start=1)
    )

    # Gordon growth terminal value (year N's FCF × growth / spread)
    fcf_terminal = fcfs[-1] * (1 + a.terminal_growth)
    tv = fcf_terminal / (a.wacc - a.terminal_growth)
    pv_tv = tv / ((1 + a.wacc) ** n)

    ev = pv_explicit + pv_tv
    equity = ev - a.net_debt
    per_share = equity / a.diluted_shares

    return DCFResult(
        enterprise_value=ev,
        equity_value=equity,
        per_share_value=per_share,
        projected_fcf=fcfs,
        growth_rates=growths,
        terminal_value=tv,
        pv_explicit=pv_explicit,
        pv_terminal=pv_tv,
        assumptions=a,
        warnings=warnings,
        reliable=reliable,
    )


def sensitivity_grid(
    a: DCFAssumptions,
    *,
    wacc_range: list[float],
    terminal_range: list[float],
) -> dict[tuple[float, float], Optional[float]]:
    """WACC × terminal_growth → per-share value matrisi.

    WACC <= terminal için None (Gordon kısıtı).
    """
    grid: dict[tuple[float, float], Optional[float]] = {}
    for w in wacc_range:
        for g in terminal_range:
            if w <= g:
                grid[(round(w, 4), round(g, 4))] = None
                continue
            # Sensitivity grid: "bu varsayımda değer ne" sorusu — guardrail
            # auto-correct YAPMAZ, ham hesaplama yapılır.
            r = compute_dcf(DCFAssumptions(
                base_fcf=a.base_fcf,
                initial_growth_rate=a.initial_growth_rate,
                cap_years=a.cap_years,
                terminal_growth=g,
                wacc=w,
                net_debt=a.net_debt,
                diluted_shares=a.diluted_shares,
                projection_years=a.projection_years,
                fade_shape=a.fade_shape,
            ), apply_guardrails=False)
            grid[(round(w, 4), round(g, 4))] = r.per_share_value
    return grid


# --- Data helpers (SQLite side) -------------------------------------------

def _historical_fcf(
    conn: sqlite3.Connection, ticker: str,
) -> list[tuple[int, float]]:
    """[(year, fcf=cfo-capex), ...] ascending. Eksik yıllar atlanır."""
    from vi.api import get_concept_series
    cfo_series = get_concept_series(conn, ticker, "cfo")
    capex_series = get_concept_series(conn, ticker, "capex")
    years = sorted(cfo_series.keys())
    out: list[tuple[int, float]] = []
    for y in years:
        cfo = cfo_series.get(y)
        if cfo is None:
            continue
        # CapEx yoksa 0 — bazı servis şirketlerinde makul
        capex = capex_series.get(y, 0.0)
        out.append((y, cfo - capex))
    return out


def infer_base_fcf(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    method: str = "avg_3y",
) -> Optional[float]:
    """Tarihsel FCF'den başlangıç noktası.

    method:
      - "latest": en son FY
      - "avg_3y": son 3 FY ortalama (volatiliteyi azaltır)
      - "avg_5y": son 5 FY ortalama
    """
    fcfs = _historical_fcf(conn, ticker)
    if not fcfs:
        return None

    if method == "latest":
        return fcfs[-1][1]
    if method == "avg_3y":
        take = [f for _, f in fcfs[-3:]]
    elif method == "avg_5y":
        take = [f for _, f in fcfs[-5:]]
    else:
        raise ValueError(f"Unknown method: {method}")
    if not take:
        return None
    return sum(take) / len(take)


def _growth_method_cagr(years_fcfs: list[tuple[int, float]]) -> Optional[float]:
    """Yöntem 1: klasik first-last CAGR."""
    if len(years_fcfs) < 2:
        return None
    first_year, first_fcf = years_fcfs[0]
    last_year, last_fcf = years_fcfs[-1]
    if first_fcf <= 0 or last_fcf <= 0:
        return None
    span = last_year - first_year
    if span <= 0:
        return None
    return (last_fcf / first_fcf) ** (1 / span) - 1


def _growth_method_yoy_median(years_fcfs: list[tuple[int, float]]) -> Optional[float]:
    """Yöntem 2: year-over-year growth rate'lerin medyanı.

    Single-year anomaliye dayanıklı. AAPL 2021 peak gibi outlier'lar
    medyan alınca bastırılır.
    """
    fcfs = [f for _, f in years_fcfs]
    yoys: list[float] = []
    for i in range(1, len(fcfs)):
        if fcfs[i - 1] > 0 and fcfs[i] > 0:
            yoys.append(fcfs[i] / fcfs[i - 1] - 1)
        elif fcfs[i - 1] > 0:  # negatif hale geldi → growth < -100% clamp
            yoys.append(-1.0)
        # prev <= 0 ise anlamsız, skip
    if len(yoys) < 2:
        return None
    return statistics.median(yoys)


def _growth_method_linreg(years_fcfs: list[tuple[int, float]]) -> Optional[float]:
    """Yöntem 3: linear regression slope / mean FCF.

    Orta yılları da hesaba katar. Düşük-gürültülü ortalamayı görür.
    """
    if len(years_fcfs) < 3:
        return None
    xs = [y for y, _ in years_fcfs]
    fcfs = [f for _, f in years_fcfs]
    mean_fcf = sum(fcfs) / len(fcfs)
    if mean_fcf <= 0:
        return None
    xbar = sum(xs) / len(xs)
    num = sum((xs[i] - xbar) * (fcfs[i] - mean_fcf) for i in range(len(xs)))
    den = sum((xs[i] - xbar) ** 2 for i in range(len(xs)))
    if den == 0:
        return None
    slope = num / den   # FCF per year
    return slope / mean_fcf  # growth rate fraction per year


def _get_sector_clamps(
    conn: sqlite3.Connection, ticker: str,
) -> tuple[float, float]:
    """Ticker'ın GICS sektörüne göre clamp aralığı. Bilinmiyorsa default."""
    row = conn.execute(
        "SELECT gics_sector FROM companies WHERE ticker = ?",
        (ticker.upper(),),
    ).fetchone()
    if row is None or not row["gics_sector"]:
        return DEFAULT_GROWTH_CLAMPS
    sector = row["gics_sector"]
    return SECTOR_GROWTH_CLAMPS.get(sector, DEFAULT_GROWTH_CLAMPS)


def infer_initial_growth(
    conn: sqlite3.Connection,
    ticker: str,
    *,
    n_years: int = 5,
    clamp_min: Optional[float] = None,   # None → sektör-bazlı auto
    clamp_max: Optional[float] = None,   # None → sektör-bazlı auto
) -> Optional[float]:
    """Historical FCF growth, 3-yöntem median + sektör-bazlı clamp.

    Yöntemler:
      1. CAGR first-last — klasik, tek-yıl anomalilere duyarlı
      2. YoY median     — outlier'a dayanıklı
      3. Linreg slope   — orta yılları görür

    Ortanca (median) alınır → hiçbir yöntem tek başına belirleyici değil.
    İki yöntem uyumluysa median o civarda olur; biri uçmuş olsa bile
    diğer ikisi onu bastırır.

    Clamp default sektör haritasından (SECTOR_GROWTH_CLAMPS):
      Tech/IT:        [-5%, +40%]   — NVDA/CRM gibi hızlı büyüyenler için
      Consumer Stap:  [-5%, +15%]   — KO/PG matür düşük büyüme
      Energy:         [-20%, +25%]  — OXY/XOM emtia döngüsü
      Utilities:      [-5%, +15%]   — NEE stabil
      ... vb

    Explicit clamp_min/max verilirse haritayı bypass eder (test / agent override).
    """
    fcfs_all = _historical_fcf(conn, ticker)
    take = fcfs_all[-n_years:]
    if len(take) < 2:
        return None

    estimates: list[float] = []
    for method in (_growth_method_cagr, _growth_method_yoy_median, _growth_method_linreg):
        val = method(take)
        if val is not None:
            estimates.append(val)

    if not estimates:
        return None

    raw = statistics.median(estimates)

    # Clamp
    if clamp_min is None or clamp_max is None:
        sector_min, sector_max = _get_sector_clamps(conn, ticker)
        if clamp_min is None:
            clamp_min = sector_min
        if clamp_max is None:
            clamp_max = sector_max

    return max(clamp_min, min(clamp_max, raw))


def infer_net_debt(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_year: Optional[int] = None,
) -> Optional[float]:
    """Net Debt = LT debt + ST debt - cash_and_equivalents.

    fiscal_year None → total_equity'nin mevcut olduğu son FY.
    """
    from vi.api import get_concept_series, get_fundamental
    if fiscal_year is None:
        series = get_concept_series(conn, ticker, "total_equity")
        if not series:
            return None
        fiscal_year = max(series.keys())

    ltd = get_fundamental(conn, ticker, "long_term_debt", fiscal_year)
    std = get_fundamental(conn, ticker, "short_term_debt", fiscal_year)
    cash = get_fundamental(conn, ticker, "cash_and_equivalents", fiscal_year)
    if ltd is None or std is None or cash is None:
        return None
    return ltd + std - cash


def latest_diluted_shares(
    conn: sqlite3.Connection,
    ticker: str,
) -> Optional[float]:
    from vi.api import get_concept_series
    series = get_concept_series(conn, ticker, "diluted_shares")
    if not series:
        return None
    return series[max(series.keys())]


def get_risk_free_rate(
    conn: sqlite3.Connection,
    observation_date: Optional[str] = None,
) -> Optional[float]:
    """10Y Treasury yield → decimal (FRED %'yi decimal'e çevirir).

    None → latest available.
    """
    from vi.api import get_macro, get_macro_latest
    if observation_date:
        val = get_macro(conn, "DGS10", observation_date)
    else:
        latest = get_macro_latest(conn, "DGS10")
        val = latest[1] if latest else None
    return val / 100 if val is not None else None
