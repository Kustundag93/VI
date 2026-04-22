# Faz 2 — Adım 1: Veri Gap Analizi

Tarih: 2026-04-22
Branch: `research/modern-cheapness`
Snapshot: `data/research/cheapness/universe_2016_2026.csv` (9,060 satır)

## 1. Amaç

Faz 2'de test edeceğimiz 8 hipotez (Priority 1+2) için gerekli türetilmiş
metriklerin — GPA, QMJ-safety, moat-scaled DCF, reverse DCF (MIG), FCF
yield — ham veri altyapısının şu an hangi kapsamı sunduğunu empirik olarak
ölçmek. "Sektörlerdeki boşluk tolere edilebilir mi, yoksa hipotez zaten
baştan sakat mı?" sorusuna cevap.

## 2. Ham veri çerçevesi

- **Universe:** 503 aktif S&P 500 company (companies.status='active').
- **Fundamentals:** FY 2016..2026, 27 logical concept, resolver 10+
  us-gaap tag fallback zincirli.
- **Prices:** 502 ticker, 2016-04-18..2026-04-21 (tam 10 yıl günlük).
- **Universe-year kesitleri:** 9,060 (ticker, fiscal_year) satırı.

## 3. Derived metriklerin coverage'ı

`research/cheapness/metrics.py` şu türetilmiş helper'ları sağlar:

| Helper | Kaynak | Coverage | Not |
|-------|--------|---------|-----|
| `gross_profit_fy` | revenue − cogs | 8,082/9,060 = **%89.2** | Financials'da düşük (banks' COGS ≠ gross COGS) |
| `gross_profitability_asset_yield_fy` (GPA) | GP / Total Assets | ≈%89.2 | TA coverage %100, bind gross_profit'e |
| `total_debt_fy` | LT debt + ST debt | 9,060/9,060 = **%100** | LT chain default=0, ST chain default=0 |
| `earnings_volatility_fy` (10Y) | stdev(NI/Rev) | 419 ticker ≥ 10Y = **%83** | Min 5 gözlem gerekli |
| `diluted_share_change_fy` | diluted_shares 5Y CAGR | dual-class fallback dahil | V/BRK.B için EntityCommonStockSharesOutstanding |
| `price_on_or_before` | prices.adj_close | %99.8 | 1 ticker price-less (AFL?) |

## 4. Sektör bazlı boşluklar

| Sektör | n | GP coverage | EBIT coverage | Yorum |
|-------|---|------------|---------------|-------|
| Information Technology | 1,232 | %99.7 | %100 | Temiz |
| Communication Services | 358 | %100 | %100 | Temiz |
| Consumer Staples | 662 | %99.7 | %98.2 | Temiz |
| Industrials | 1,476 | %92.7 | %99.3 | Kabul |
| Materials | 470 | %94.5 | %94.3 | Kabul |
| Health Care | 971 | %92.0 | %99.8 | Kabul |
| Consumer Discretionary | 894 | %91.1 | %91.4 | Kabul |
| Real Estate (REIT) | 621 | %86.6 | %78.3 | **REIT = Novy-Marx dışında** |
| Energy | 430 | %84.0 | %89.1 | Döngüsel — ayrı test |
| Utilities | 511 | %81.4 | %99.6 | Regulated — ayrı test |
| **Financials** | 1,435 | **%69.8** | %93.5 | **Novy-Marx dışında tutulur** |

## 5. Yıl bazlı boşluklar

| FY | n | GP % | EBIT % |
|----|---|-----|--------|
| 2016 | 856 | 85.2 | 94.9 |
| 2017 | 852 | 84.0 | 94.8 |
| 2018 | 863 | 88.6 | 94.4 |
| 2019 | 920 | 90.8 | 94.5 |
| 2020-2025 | ~920/yıl | ≥ 89.7 | ≥ 94.5 |
| 2026 | 14 (kısmi) | 100 | 100 |

Erken yıllarda (2016-2017) coverage ~%85 — SEC XBRL pre-2018 raporlamada
bazı tag'lar yeniden adlandırıldı. Kabul edilebilir, backtest'te her yılın
kendi universe'i ile çalışacağız (not: survivorship bias riski Adım 2'de
point-in-time universe ile ele alınacak).

## 6. Hipotez-başına veri hazırlığı

| Hipotez | Gerekli metrik | Hazır mı? |
|---------|--------------|-----------|
| H1/H2 (GPA decile) | GPA, market cap, fwd returns | Evet (financials hariç) |
| H5 (QARP) | GPA + existing triangle_mos + Piotroski | Evet — Piotroski DB'de mevcut |
| H8 (moat-scaled DCF) | Wide/medium/narrow moat tier | Kısmen — moat_assessments tablosu manuel; tarihsel backtest için moat proxy gerekecek (ROIC persistence stand-in) |
| H11 (ensemble) | MIG gap + triangle_mos + GPA | MIG hesabı eksik → Adım 2'de `reverse_dcf.py` yazılacak |
| H14 (FCF yield - 10Y spread) | FCF, market cap, 10Y yield | FCF = CFO − CapEx (veriler var); 10Y = macro_series DGS10 |
| H15 (practitioner benchmark) | 6-hisse validation | Sadece rank karşılaştırma — ekstra veri yok |

## 7. Gap'ler ve onlarla ne yapacağız

**Kapatılmayacak gap'ler (tolere edilebilir):**
- Financials' gross_profit düşüklüğü → Novy-Marx'ın orijinal metodolojisi
  zaten financials'ı hariç tutar. Filtreleyeceğiz.
- REIT'lerde EBIT düşük → H1-H2 testinde REIT'ler hariç.
- 2016 %85 GP coverage → her yıl kendi universe'i; cohort size hipotez
  testini düşürmeyecek (100+ ticker/decile hâlâ var).

**Kapatılacak gap'ler (Adım 2):**
- Point-in-time S&P 500 universe tablosu: `universe_changes` mevcut ama
  tarihsel snapshot hâlâ üretilmedi. Survivorship bias için kritik.
- Reverse DCF (MIG) hesaplayıcı: `research/cheapness/reverse_dcf.py` —
  H10-H12 için tek eksik hesap.
- WACC snapshot: her (sector, year) için Damodaran industry WACC
  lookup (`damodaran_datasets` tablosu mevcut).
- Market cap tarihsel: shares_outstanding × close → GPA decile'lerinde
  size-neutral hale getirmek için. `diluted_shares` × adj_close → hazır.

## 8. Adım 1 Sonuç

Ham veri altyapısı Faz 2 için **yeterli**. Hiçbir hipotez veri eksikliğinden
baştan düşmedi. Adım 2'ye devam ediyoruz: Reverse DCF hesaplayıcı +
point-in-time universe + size decile'ları.

Coverage rakamları `universe_2016_2026.csv`'den birebir yeniden üretilebilir.

---

## 9. Adım 2 — Yeni modüller

| Modül | Rolü | Durum |
|-------|------|-------|
| `reverse_dcf.py` | 2-stage DCF + bisection MIG solver, FCF/MCap helper'ları | ✅ |
| `universe.py` | PIT candidate extraction + size deciles + sector deciles | ✅ |
| `wacc.py` | Ticker → Damodaran industry → Cost of Capital lookup | ✅ |
| `sanity_mig.py` | 11-ticker smoke test (MA/V/MCO/MSFT/SPGI/INTU + kontroller) | ✅ |

MIG sanity sonuçları (FY2024 FCF, 2026-04-22 fiyat):

| Ticker | WACC | FCF0 | MCap | MIG | Hist5Y | Gap | Yorum |
|--------|------|------|------|-----|--------|-----|-------|
| MSFT | 9.3% | $74B | $3.2T | 16.5% | 14.1% | +2.4% | Fair |
| AAPL | 9.7% | $109B | $4.0T | 15.3% | 13.1% | +2.3% | Fair |
| GOOGL | 8.4% | $73B | $4.1T | 17.8% | 18.6% | -0.8% | Fair |
| META | 8.4% | $54B | $1.7T | 10.5% | 20.6% | -10.1% | **Underpriced growth** |
| KO | 6.3% | $4.7B | $322B | 13.9% | -10.8% | +24.7% | **Overpriced** (FCF declining) |
| INTU | 9.3% | $4.7B | $115B | 9.0% | 15.9% | -6.8% | Underpriced growth |
| NVDA | 10.6% | $27B | $4.9T | 40.0% | n/a | n/a | Extreme expectations |

## 10. Adım 2'de tespit edilen yeni gap'ler

### 10.1 Damodaran payment network mapping sorunu
**Sorun:** MA, V, MCO, SPGI hepsi "Financial Svcs. (Non-bank & Insurance)"
kategorisinde → WACC %5.0 atanıyor. Oysa bunlar payment network / rating
ajansları — gerçek WACC %7-9 aralığında olmalı (S&P'nin ~%7.5, Visa'nın ~%7.0
emsal çalışmalarda).

**Etki:** H11 (MIG ensemble) testinde payment compounder'lar için MIG
değerleri sistematik olarak düşük (low WACC → low MIG). MA için MIG=%-0.2
görünürde garip — gerçekte "piyasa yaklaşık sektör WACC'ın üstü hiç büyüme
istemiyor" diye yorumlanacak ama WACC yanlış.

**Çözüm:** Faz 2 Adım 3'te manuel override — payment networks ve rating
agencies için "Business & Consumer Services" WACC (%7.23) veya "Information
Services" (%7.00).

### 10.2 Visa diluted_shares = 0 satır
**Sorun:** V, `WeightedAverageNumberOfDilutedSharesOutstanding` tag'ını
raporlamıyor. Dual-class yapı: Class A + Class B + Class C. Resolver chain'de
`EntityCommonStockSharesOutstanding` fallback tanımlı ama SEC companyfacts
JSON'ında bu tag V için yakalanmamış (backfill sırasında).

**Etki:** V için MIG hesaplanamıyor → H11/H15 Priority 1 testlerinde V
eksik. Backtest'te ~1% azalmış universe.

**Çözüm:** Faz 2 Adım 3'te V için özel share resolver (CommonStockSharesIssued
veya prospectus-level manual value).

### 10.3 SPGI FY2024 eksik
**Sorun:** SPGI fundamentals 2025 ve 2023 var, 2024 satırı yok.

**Etki:** Yalnızca 2024 evaluation date için SPGI dışarıda. 2023, 2025
evaluation'larında kullanılabilir. Smith/Kantesaria benchmark testi (H15)
için 6 ticker'dan biri, bir yılda eksik ≠ hipotez ölü.

**Çözüm:** 10-K filing tarihini kontrol et — muhtemelen 2025 erken Q1'de
dosyalandı, resolver eski filing'den 2024 almadı. Adım 3'te düzeltilecek.

### 10.4 Survivorship bias (tarihsel)
Zaten bilinen kısıt: `universe_changes` tablosu yalnızca mevcut 503 ticker.
2016'da S&P 500'de olup 2020'de düşenler universe'ümüzde yok. Sonuçlar bu
nedenle OPTIMISTICALLY BIASED. Faz 3 karar belgesinde açıkça raporlanacak.

### 10.5 Tarihsel WACC yok
Damodaran snapshot yalnızca 2026-04-16. 2016-2024 dönemi için de aynı WACC
kullanılıyor. Faiz oranı 2020 %0.5 → 2025 %5 aralığında büyük drift — WACC
gerçekte değişti. Duyarlılık analizi (Adım 4) bu proxy'nin sonuçları
ne kadar bozduğunu ölçecek.

## 11. Size deciles — FY2024 validation

421 non-financial S&P 500 ticker (total_assets reported) → 419 market cap
hesaplanabildi (2 ticker BF.B, STZ — dual-class/notation issue). 10 decile
~42 ticker/decile:

- D1: $3.4B-$13.1B (LITE, DECK, ORLY, …, CPB, CAG, DVA)
- D10: $167.8B-$3.5T (DHR, DIS, CAT, …, GOOG, MSFT, AAPL)

Her decile ~42 ticker = Novy-Marx testinde ücretsiz/pahalı ayırımını
istatistiksel olarak meaningful yapmak için yeterli büyüklük.

## 12. Adım 2 Sonuç

Reverse DCF + PIT universe + WACC altyapısı çalışıyor. 5 yeni gap
tespit edildi, hepsi Faz 2 Adım 3 scope'unda düzeltilebilir. Hiçbiri
Priority 1 hipotezlerini (H8, H11, H15) baştan düşürmüyor. Adım 3'e
devam: Priority 1 hipotez testleri.

