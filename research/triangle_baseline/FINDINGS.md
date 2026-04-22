# Faz 3 — Triangle MoS (DCF-only) Baseline Bulguları

Tarih: 2026-04-22
Branch: `layer1-baseline-2026-04-21`
Plan: [00_plan.md](00_plan.md)

## TL;DR

1. **Triangle DCF baseline SPY'yi güvenilir biçimde yenmiyor.** MoS ≥ %20
   portföyü 2018-2025 arasında yıllık +%17.45 ortalama üretti (SPY +%15.63);
   mean_alpha **+%1.81**, ama beats_spy **3/8 yıl**, Sharpe **0.73** (SPY 0.86).
   Başarı kriterleri (≥5/9 yıl, Sharpe ≥ 0.90) **karşılanmadı**.
2. **Concentration sinyali çok zayıf.** MoS %20 eşiği universe'in **~%40'ını**
   seçiyor (137/396 ortalama). "Ucuz" filtresi olarak ayırıcılığı düşük.
3. **QARP × Triangle örtüşmesi çok yüksek.** 13 QARP flag'inden **12'si**
   Triangle'da da "ucuz" (MoS ≥ %20). 1 nötr, 0 çatışma. **QARP bağımsız
   sinyal üretmiyor görünüyor** — ama konsantrasyonu (13 vs 137) sistematik
   olarak daha dar.

## 1. Metodoloji özeti

- **Wrapper:** [pit_triangle.py](pit_triangle.py) — DCF-only PIT MoS,
  `vi.backtest.PointInTimeContext` üzerine kurulu.
- **Rebalance:** Her yıl 30 Nisan, 1-yıl forward hold, eşit ağırlık.
- **Universe:** S&P 500 *current* (Financials + REIT hariç) = 396.
- **Varsayımlar:** moat=medium (CAP=10), WACC=current Damodaran, base_fcf=avg_3y,
  initial_growth=3-method median + sector clamp, terminal=min(DGS10, 4%).
- **Split-adjustment fix:** `close` split-adjusted ama `diluted_shares` at-time
  → DCF equity_value × at-time shares / latest shares ile karşılaştırılıyor.
- **AAPL sanity:** 2019 +%30, 2021 -%82, 2023 -%6, 2025 -%17 → plausible.

## 2. Yıldan yıla sonuçlar (MoS ≥ %20)

| Eval date  | Picks | Portfolio | SPY    | Alpha  |
|------------|-------|-----------|--------|--------|
| 2017-04-30 | 0     | n/a       | +13.2% | n/a¹   |
| 2018-04-30 | 2     | +9.4%     | +13.3% | -3.9%  |
| 2019-04-30 | 141   | -4.5%     | +0.8%  | -5.3%  |
| 2020-04-30 | 106   | **+64.3%**| +46.0% | **+18.3%** |
| 2021-04-30 | 106   | +10.3%    | +0.0%  | +10.2% |
| 2022-04-30 | 169   | +5.9%     | +2.7%  | +3.2%  |
| 2023-04-30 | 175   | +20.3%    | +22.4% | -2.1%  |
| 2024-04-30 | 195   | +7.2%     | +11.9% | -4.7%  |
| 2025-04-30 | 209   | +26.7%    | +28.0% | -1.3%  |

¹ 2017: FY2015 `cfo` verisi DB'de yok → 3-yıl FCF hesaplanamadı. Veri backfill eksiği.

**Net etki:** 2020 COVID dip rally'si tek başına ortalama alphanın çoğunu
açıklıyor. Onu çıkarınca Triangle DCF özellikle 2018-2019 ve 2023-2025'te
SPY'nin altında.

## 3. QARP × Triangle örtüşme (bugün, 2026-04-22)

| Sonuç           | Sayı | Yorum                                           |
|-----------------|------|-------------------------------------------------|
| both_cheap      | 12   | Triangle de "MoS ≥ %20" diyor (ADBE, LULU, vs.) |
| fair            | 1    | DLTR (+%11 MoS, threshold altı)                 |
| qarp_only       | 0    | QARP ucuz + Triangle pahalı çatışması YOK       |
| no_dcf          | 0    | —                                                |

**Yorum:** QARP sinyali Triangle DCF ile neredeyse tam örtüşüyor. "Üst
quintile GPA + üst quintile E/P" seçtiği 13 şirketin hepsi zaten Triangle'ın
zengin "ucuz" kovasında. QARP'ın bağımsızlık iddiası empirik olarak zayıf.

Ama bir nüans var: QARP 13'e, Triangle 200+'a kadar yayılıyor. QARP'ın
gerçek değeri **konsantrasyon** — Triangle'ın ucuz kovasından top-%3'ü
seçiyor. Faz 2 QARP backtest'inin +%27.83/yıl sonucu, 5-14 ticker'a sıkışmış
"top of top" konsantrasyondan geliyor olabilir; yoksa "yeni sinyal"den değil.

## 4. Triangle DCF neden baseline'ı geçemedi?

Öne çıkan üç neden:

1. **Threshold çok gevşek.** MoS %20 → universe'in %40'ı geçiyor. Değer
   yatırımı tanımında "büyük emniyet marjı" %20 değil, muhtemelen %50+.
   Daha sert eşik denenmeli (%50, %60).
2. **Moat=medium sabit.** Wide-moat compounder'ların (MSFT, GOOGL) CAP'i 10
   yıldan 20'ye çıkınca DCF fair value +%40-60 artar. Plan'da kabul edilmiş
   bir kısıt ama 2023-2025 underperformance'ının büyük kısmı MAG7'yi
   "nötr moat" değerlemekten geliyor olabilir.
3. **Current-snapshot WACC.** 2018-2022 arası risk-free +%200-400bps yükseldi;
   DCF'ler günün WACC'unu kullandığı için 2018-2019 dönemi sistematik
   overvaluation üretti. 2019 alpha -%5.3 bu biasın göstergesi olabilir.

## 5. Aksiyon önerileri (Faz 4 adayları)

### Öncelik 1 — Threshold audit
MoS %20/30/40/50 eşiklerini aynı pencerede karşılaştır. "Ucuz" tanımının
keskinliği sonucu ne kadar değiştiriyor? 2-3 saatlik iş.

### Öncelik 2 — Moat tier override (MAG7 + widely-owned compounders)
Damodaran "tech/software + ROIC > 25% + 10y margin stable" = wide-moat
heuristic'i kur. 15-20 ticker'a override uygula; backtest'i tekrarla.
Eğer alpha büyük atlarsa, Triangle MoS'un kalibrasyonu cidden eksik.

### Öncelik 3 — QARP'ın "konsantrasyon mu sinyal mi" testi
"Triangle MoS ≥ %20'nin top 13'ü (en yüksek MoS)" vs QARP 13. Aynı pencerede
iki konsantre portföy karşılaştırması. Eğer benzerlerse → QARP redundant.
Farklılarsa → QARP'ın GPA kalite filtresi gerçek değer katıyor.

### Öncelik 4 (ertelenebilir)
- PIT universe (survivorship bias fix)
- PIT Damodaran WACC (historical sektör verisi)
- Walk-forward CV
- Transaction cost modeling
- Fama-French decomposition

## 6. QARP rozeti için karar

Faz 2 sonunda "QARP = bağımsız bilgi sinyali" hipotezi ile rozet eklendi.
Bu faz'ın bulgusu:

- **Sinyal bağımsızlığı iddiası zayıfladı.** 13/13 QARP ≈ 12/13 Triangle
  "ucuz". QARP Triangle'a ortogonal değil, alt-kümesi gibi davranıyor.
- **Ama konsantrasyon değeri hâlâ mümkün.** Öncelik 3 testi yapılmadan
  "redundant" deyip rozeti kaldırmak erken olur.

**Önerilen tutum:** QARP rozetini raporda tut, ama "bağımsız sinyal"
yerine **"konsantre kalite+fiyat filtre"** olarak yeniden konumlandır.
Öncelik 3 testi QARP'ın gerçek ayırıcılığını ortaya çıkarana kadar bu
pozisyonda beklet.

## 7. Çıktılar (bu faz)

- [pit_triangle.py](pit_triangle.py) — PIT DCF-only MoS wrapper
- [run_backtest.py](run_backtest.py) — yıllık rebalance simülasyonu
- [run_qarp_overlap.py](run_qarp_overlap.py) — QARP × Triangle overlap
- `data/research/triangle_baseline/backtest_results.csv`
- `data/research/triangle_baseline/qarp_overlap.csv`

## 8. Durum

- [x] Plan yazıldı
- [x] 1a (PIT wrapper)
- [x] 1b-1c (backtest)
- [x] 1e (QARP × Triangle)
- [x] FINDINGS yazıldı
- [ ] Karar: rozet tut/kaldır/yeniden konumlandır (kullanıcı onayı bekliyor)
