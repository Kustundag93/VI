# Faz 2 Sonuç Raporu — Modern Ucuzluk Araştırması

Tarih: 2026-04-22
Commit seri: `46668ef`..`0d3084d`
Branch: `research/modern-cheapness`

## 1. Özet (TL;DR)

**Faz 0 tezi:** "MAG7 taramada 'pahalı' çıkıyor, bu bir sistem hatası — Triangle
MoS modern compounder'ları cezalandırıyor."

**Faz 2 bulgu:** Tez **yanlış**. Backtest'te SPY'yi en çok geçen strateji
(QARP, +12.46%/yıl) 2023-2025'te MAG7'nin **hiçbirini** tutmadı.
Mevcut Triangle MoS'un MAG7'yi pahalı etiketlemesi **doğru sinyal** —
piyasa 2023+ itibarıyla MAG7'yi gerçekten fazla fiyatlandı.

**Aksiyon:** Mevcut sistem **korunur**. QARP sinyali weekly rapora bilgi
katmanı olarak eklenir (Plan B). MAG7'yi yakalama iddiası düşer.

## 2. Test edilen 8 hipotez — tam özet

| # | Hipotez | Sonuç | Anahtar rakam |
|---|---------|-------|---------------|
| H1 | GPA decile spread | BORDERLINE | mean +2.97%, t=+0.85 |
| H15 | Practitioner top-3 decile | FAIL | 3/9 yıl pass |
| H11 | Ensemble > E/P | BORDERLINE | Sharpe ✓ absolute return ✗ |
| H8 | Wide-moat proxy > SPY | FAIL | 1/5 yıl beats |
| H2 | Sector-neutral GPA | MODEST | +3.23% vs SPY, Sharpe 0.91 |
| H3 | Two-sided GPA + B/P | VOLATILE | +6.88% vs SPY, Sharpe 0.69 (MDD sorunu) |
| **H5** | **QARP (GPA ∩ E/P)** | **STRONG** | **+12.46% vs SPY, Sharpe 1.19, 8/9 yıl** |
| H14 | FCF spread ≥ 10Y+2% | MODEST | +2.64% vs SPY, Sharpe 0.85 |

**Puanlama:** 1 STRONG (H5), 2 MODEST (H2, H14), 2 BORDERLINE (H1, H11),
2 FAIL (H8, H15), 1 VOLATILE (H3).

## 3. QARP derinlemesine

**Formülasyon:**
- Universe: S&P 500 aktif, Financials + REIT hariç
- Top-quintile GPA (Gross Profit / Total Assets)
- **∩** Top-quintile E/P (Net Income / Market Cap)
- Eşit ağırlık; yıllık rebalance

**9-yıl performans (2017-2025):**
- Mean return: +27.83%/yıl (SPY +15.37%)
- Sharpe: 1.19 (SPY 0.90)
- Beats SPY: 8/9 (%89)
- Mean alpha: +12.46%/yıl
- Portföy büyüklüğü: 5-14 ticker/yıl (çok concentrated)

**MAG7 yakalaması:**
- 2023, 2024, 2025: 0/7 MAG7 üye QARP içinde
- QARP'in tuttukları 2023-2025 dönemde: BBY, DECK, ORLY, MO, TPL,
  NKE, CAT, TGT, WMT, MRNA, LRCX, CNC, TSCO, CVS
- **Yorum:** QARP *value + quality* intersection; MAG7'nin yüksek
  multiple'ları (P/E > 25-40) E/P filtresini geçirmiyor. MAG7'nin
  GPA'ları yüksek ama piyasa bu kaliteyi tam fiyatlandırmış.

**Caveat'lar (ciddi!):**
- **Sample 9 yıl:** Akademik çalışmalar 40+ yıl window kullanır.
  9 gözlemde Sharpe farkının istatistik anlamı düşük.
- **Survivorship bias:** 2017-2025'te delist olan veya S&P 500'den
  çıkan şirketler universe'de yok; gerçek QARP return'ü muhtemelen
  düşük, ama ensemble lehine olduğu için mutlak rakamlar biased high.
- **Portfolio size 5-14 ticker:** Çok concentrated; tek bir
  outlier (2020 pandemic crash rebound +89.5%) toplam mean'i
  şişiriyor.
- **MAG7'siz piyasa rejimi değişebilir:** 2017-2025'in çoğunda MAG7
  rally vardı; onlar olmadan kalan universe QARP lehine asimetrik
  performans göstermiş olabilir. Gelecek dönemde factor rotation tersine
  dönerse QARP geçici durur.

## 4. Karar — Plan B uygulaması

### 4.1 Ne değişmiyor
- `src/vi/layer1/` Stage A/B/C filter kuralları aynı
- Triangle MoS hesabı aynı
- Kelly sizing, checklist, thesis disiplini aynı
- Backtest hedefleri aynı

### 4.2 Ne ekleniyor
- **QARP decile/rank** weekly_report.py ticker tablosunda yeni kolon
- Formül: her evaluation date için tüm universe'te
  - `gpa_rank_pct` (0.0-1.0 percentile)
  - `ey_rank_pct` (0.0-1.0 percentile)
  - `qarp_flag` = 1 if `gpa_rank_pct >= 0.80 AND ey_rank_pct >= 0.80`
- Bu flag'i analiste (agent) sunarız; karar değiştirmez, sinyal verir

### 4.3 Neden "karar değiştirmez":
- QARP'ın sağladığı alfa istatistiksel olarak yeterince güçlü değil
  (9 gözlem, p-value sınırda)
- Concentrated portföyün single-ticker risk'i yüksek
- QARP'ı dogma haline getirmek, Triangle MoS'un "belki pahalıdır ama
  üzerine şans atıyorum" tuzağına düşer
- Ama ek sinyal olarak analist **bakıp** notunu yazabilir

### 4.4 Ne kaldı gelecek için
- **Gerçek PIT universe:** `universe_changes` tablosunu 2016-2025 S&P 500
  additions/removals ile doldur. QARP'ı tekrar koş; alfa kalıyorsa
  H5'i "onaylanmış" statüsüne al.
- **Bond spread entegrasyonu:** H14 modest pozitif — makro rejim filtresi
  olarak düşünülebilir (düşük DGS10 → Ensemble/QARP fazla iyimser;
  yüksek DGS10 → daha seçici).
- **Damodaran payment mapping override:** V/MA/MCO/SPGI için doğru WACC.
- **Visa share count backfill:** dei:EntityCommonStockSharesOutstanding
  resolver'da mevcut ama fundamentals'a düşmemiş — SEC backfill'da
  özel case.

## 5. Sayısal özet tablosu (9 yıl, eval 2017-04-30..2025-04-30)

```
Strategy           Mean    Sharpe   Beats_SPY   Mean_vs_SPY
QARP (H5)        +27.83%    1.19       8/9       +12.46%
H3 2-sided       +22.25%    0.69       6/9        +6.88%
H2 SectorN       +18.60%    0.91       6/9        +3.23%
H14 BondSpread   +18.00%    0.85       6/9        +2.64%
H11 Ensemble*    +23.48%    1.02       5/6        +8.42%
GPA Top (H1)     +18.08%    0.88       6/9        +2.72%
E/P Top (base)*  +28.77%    0.89       5/6       +13.40%
SPY              +15.37%    0.90        —           —
```
*H11 ve E/P baseline sadece 6 yıl window (2020-2025, MIG gap 3Y hist gerektirdi)

## 6. Sıradaki adımlar

1. **Plan B implementasyonu (bu hafta):**
   - `src/vi/metrics/qarp.py` - QARP rank/flag hesaplayıcı
   - `scripts/weekly_report.py` - QARP kolonu mini ekleme
   - Test: mevcut weekly raporu 2026-04-22 eval'inde QARP flag'leri doğrulama
2. **Adım 4'te tekrar toplan:** 3-6 ay sonra bu araştırmayı yeni
   eval_date ile tekrar koş. QARP alfasının devam edip etmediğini
   gör. Devam ediyorsa filter, kayboluyorsa silip atla.
3. **Teknik borç ödeme (opsiyonel):** Gerçek PIT universe kurulumu,
   V share backfill, Damodaran override.

## 7. Öğrenim — tartışılır tez

**"Şu an MAG7 gerçekten pahalı" vs "sistem kırık".**
Araştırma tezin ikincisini (sistem kırık) reddediyor — ama **birincinin**
doğruluğunu da 2026 fiyatlarında kendi başına kanıtlamıyor. Backtest
pencerede "MAG7'yi tutmayan" stratejilerin piyasayı yenmesi, MAG7'nin 2026
itibarıyla da pahalı olduğunu garantilemiyor. Factor rotation rejimi değişebilir.

**Ama sinyal şu:** sistemin MAG7 reddetmesi "dogma" değil "data-driven
karar". Felsefe dokümanının (Part II) 4. tenet'i (margin of safety) ve
Part IV'ün "asla yapılmayacak" listesi (glamour/momentum chase) bu durumu
zaten kodluyor. Sistem bu felsefeye sadık.

Onay ver:
  → **"B uygula"** = `src/vi/metrics/qarp.py` + weekly_report.py kolonu ekle
  → **"dur"** = burada kalalım, karar belgesini commit'le, Faz 2'yi kapat
  → **"farklı"** = özel yönlendirme
