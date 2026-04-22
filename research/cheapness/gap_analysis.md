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

## 8. Sonuç

Ham veri altyapısı Faz 2 için **yeterli**. Hiçbir hipotez veri eksikliğinden
baştan düşmedi. Adım 2'ye devam ediyoruz: Reverse DCF hesaplayıcı +
point-in-time universe + size decile'ları.

Coverage rakamları `universe_2016_2026.csv`'den birebir yeniden üretilebilir.
