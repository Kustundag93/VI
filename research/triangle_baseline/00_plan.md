# Faz 3 — Triangle MoS Baseline + QARP Hit-Rate

Tarih: 2026-04-22
Branch: `research/triangle-baseline`
Önceki faz özeti: [../cheapness/FINAL_decision.md](../cheapness/FINAL_decision.md)

## 0. Motivasyon

Faz 2 bitiminde QARP rozetini weekly rapora ekledik. **Ama augment ettiğimiz
sistemin (Triangle MoS) 2017-2025 baseline performansını hiç ölçmedik.**

Eksik sorular:
1. Triangle MoS bu pencerede SPY'yi geçiyor mu?
2. "MoS ≥ %20" tipi bir eşik, yıldan yıla hit rate nedir?
3. QARP flag'li 13 ticker'ı Triangle MoS ne diyor? Örtüşme mi çatışma mı?
4. Triangle MoS sinyali olmadan, sadece QARP hangi alfayı üretirdi?

Baseline bilmeden "rozet ekledim" demek metodolojik boşluk.

## 1. Kapsam (scope)

### Yapılacak (bu faz):
- **1a:** Triangle MoS'u yıllık point-in-time (PIT) hesaplayan helper (eval_date baz)
- **1b:** 2017-2025, her yıl 30 Nisan evaluation → PIT triangle snapshot
- **1c:** MoS ≥ %20 / ≥ %30 eşikleriyle filtrelenmiş portföy, 1Y forward return, equal weight
- **1d:** SPY benchmark + 9-yıl mean / Sharpe / beats_SPY rate
- **1e:** Bugünkü (2026-04-22) QARP flag'li 13 ticker'ın **şu anki** Triangle MoS'larını listele; örtüşme/çatışma tablosu

### Yapılmayacak (ileri fazlar):
- Tam moat tier lookup PIT (şu an sabit "medium" CAP=10 default)
- Survivorship bias fix (aynı Faz 2 gibi current S&P 500 universe)
- Transaction cost modeling
- Walk-forward train/test split
- Fama-French decomposition

## 2. Metodolojik varsayımlar (şeffaf)

| Varsayım | Değer | Gerekçe |
|----------|-------|---------|
| Rebalance tarihi | Yılda 1, 30 Nisan | Faz 2 ile paralel (10-K'lar mart sonunda bellidir) |
| Filing lag | 90 gün | `DEFAULT_FILING_LAG_DAYS` sabitini takip |
| Universe | S&P 500 aktif, Financials + REIT hariç | Faz 2 ile paralel |
| Moat tier | Sabit "medium" (CAP=10) | PIT moat DB'de yok; "medium" nötr default |
| WACC | Damodaran sektör mapping (current snapshot) | PIT WACC ileride yapılır |
| Growth clamp | `SECTOR_GROWTH_CLAMPS` (mevcut) | Tutarlılık |
| Base FCF | 3-yıl ortalama (`method=avg_3y`) | Spec default |
| Initial growth | `infer_initial_growth` (hist CAGR median) | Spec default |
| Terminal growth | min(DGS10, 4%) | Spec "terminal ≤ risk-free" |
| Forward return | 1-yıl (eval+1y) adj_close | Faz 2 ile paralel |

### Bilinen caveats:
- **Moat tier sabiti** Triangle MoS'u sistematik biçimde sapmalı yapabilir. Wide-moat compounder'lar (MSFT, GOOGL) "medium" alırsa CAP 10 yıl — gerçek sistem bunları 20 yıl CAP'le değerler. Sonuç: baseline rakamlar gerçek sistemden ~%10-15 daha konservatif olacak. Bu kabul ediyoruz, not eder geçeriz.
- **WACC current-date snapshot**, ama 2017-2025 Damodaran WACC'ları değişti. Bu ikincil bir bias.
- **Survivorship bias** Faz 2'den devreden sorun.

## 3. Başarı kriterleri

Triangle MoS'un "mantıklı" performans gösterdiğini söyleyebilmek için:

| Metrik | Minimum beklenti |
|--------|------------------|
| MoS ≥ %20 portföyünün SPY'ye karşı mean alpha | > 0% (pozitif) |
| Beats SPY yıl sayısı | ≥ 5/9 |
| Sharpe | ≥ SPY Sharpe (0.90 civarı) |
| Annualized return | > SPY return |

Eşikler aşılamadıysa → "Triangle MoS mevcut parametre setiyle alfa üretmiyor" sonucuna ulaşırız. Bu çok önemli bir bulgu olur.

## 4. Tahmini süre

| İş | Süre |
|-----|------|
| 1a (PIT wrapper) | 3-4 saat |
| 1b-1c (backtest) | 2-3 saat (hesap yoğun) |
| 1e (QARP × Triangle örtüşme) | 30 dk |
| Rapor + commit | 1 saat |

Toplam: 1 gün işi.

## 5. Çıktılar

- `research/triangle_baseline/pit_triangle.py` — PIT wrapper
- `research/triangle_baseline/run_backtest.py` — yıllık rebalance simülasyonu
- `research/triangle_baseline/run_qarp_overlap.py` — QARP × Triangle kesişim
- `data/research/triangle_baseline/backtest_results.csv`
- `research/triangle_baseline/FINDINGS.md` — sonuç raporu

## 6. Karar adımı

Faz 3 sonunda:
- Triangle MoS baseline güçlüyse → QARP rozet değerini sorgula (redundant mi?)
- Baseline zayıfsa → Triangle MoS parametrelerini (WACC, CAP, growth) yeniden düşün
- QARP × Triangle örtüşme yüksekse → QARP zaten kapsanıyor; rozeti geri çek
- Örtüşme düşükse → QARP gerçek bağımsız sinyal; rozet yerinde

Faz 4 (sonraki faz) adayları — Faz 3 bulgusuna göre sıralama değişir:
1. MAG7 parametre audit (Damodaran WACC override)
2. Walk-forward CV (Faz 2 QARP eşiğinin stabilitesi)
3. PIT universe (survivorship bias fix)
4. Fama-French decomposition

## 7. Bu dokümanın durumu

- [x] Plan yazıldı
- [ ] 1a tamamlandı
- [ ] 1b-1c tamamlandı
- [ ] 1e tamamlandı
- [ ] FINDINGS.md yazıldı
