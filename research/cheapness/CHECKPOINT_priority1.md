# Priority 1 Checkpoint — Faz 2 Ara Rapor

Tarih: 2026-04-22
Commit seri: `46668ef` → `49d0556` → `fbd4b22` → `4479ccd`

## 1. Test edilen hipotezler

| # | Hipotez | Başarı eşiği | Sonuç |
|---|---------|--------------|-------|
| H1 | GPA decile spread > 0 | ≥60% yıl, mean > 3%, t > 1.5 | **BORDERLINE** (67%, +2.97%, t=+0.85) |
| H15 | Practitioner 6/9 top-3 decile | ≥5/9 yıl pass | **FAIL** (3/9 yıl pass) |
| H11 | Ensemble > klasik baseline (E/P) | Sharpe üstün + spread > 0 | **BORDERLINE** (Sharpe ✓, absolute return ✗) |
| H8 | Wide-moat proxy beats SPY | ≥6/9 yıl, düşük MDD | **FAIL** (1/5 yıl, mean −1.33%) |

**4 Priority 1+1 hipotez sonucu: 2 BORDERLINE, 2 FAIL. Tam PASS yok.**

## 2. En çarpıcı bulgu — beklenti vs gerçek

### Beklenti (Faz 1 literatür):
- Novy-Marx GPA + Mauboussin ROIC persistence + ensemble yaklaşımı
  klasik "ucuz E/P" metriğini belirgin şekilde geçmeliydi
- Son 10 yılda "value premium"un kaybolması modern quality/compounder
  factor'ları ile telafi edilebilirdi

### Gerçek:
- **Klasik E/P, hem GPA-alone hem Ensemble'ı absolute return'de geçti**
- 2020-2025'te E/P top-decile SPY'yi **+13.4%/yıl** geçti
- Aynı dönemde Ensemble SPY'yi +8.4%/yıl geçti
- Wide-moat filter (ROIC > WACC+3%, 5 yıl) SPY'nin altında kaldı

## 3. Neden böyle oldu? 3 olası açıklama

1. **Sample size sorunu:** 5-9 yıllık gözlem, factor premium'ların
   anlamlı farklılaşması için çok az. Akademik çalışmalar 40+ yıl
   window kullanır. Bizim t-stat'lar tamamen low power.
2. **Survivorship bias:** Mevcut S&P 500 üyeleri zaten hayatta
   kalmış olanlar. Gerçek universe daha kötü performans gösterenleri
   de içerirdi; bu farkı belki ensemble lehine çevirirdi (kalitenin
   downside protection avantajı).
3. **2020-2022 mean reversion rally'si:** Pandemic sonrası ucuz
   sermayenin rotasyonu klasik E/P'yi geçici olarak yeniden
   favorize etti. 2023-2025'te bu ters dönüyor (son 3 yıl
   GPA spread negatif, E/P top da geriliyor).

## 4. Payment networks / dual-class quirks

- **V (Visa) diluted_shares = 0 satır** → V her H11 eval'inde dışarıda
- **MA/V/MCO/SPGI WACC %5.0** (Damodaran "Financial Svcs." mapping) —
  gerçek WACC %7-9 — MIG hesapları bu şirketler için anlamsız
- **MA 2020-2022 D10, sonra D7-D8** — GPA formülü son yıllarda MA'yı
  underrate ediyor (total_assets büyüdü daha hızlı GP'den)

## 5. Karar noktası

Mevcut araştırma sonuçları 2 yolu açıyor:

### A) **DUR, mevcut sistemi koruyorum**
Ek çalışma yapmadan mevcut Triangle MoS altyapısını koruyalım.
Gerekçe: Hiçbir modern metrik klasik "ucuz" (E/P tipi) filtreyi
net biçimde geçmedi; eldeki backtest'ler istatistiksel güçte
yetersiz. MAG7'yi her taramada "pahalı" etiketlemek belki
doğru sinyal — dönem hakkında çok şey söylüyor.

### B) **Küçük değişiklik: Ensemble sinyali "bilgi" olarak ekle**
Mevcut Triangle MoS kararı değişmesin; ama weekly raporda
ek kolon olarak "Ensemble decile" gösterelim. MAG7 Ensemble
top-decile'da ise, "Triangle MoS pahalı diyor ama ensemble
yüksek kalite" → analiste manuel katman düşüncesi için ipucu.

### C) **Priority 2'ye devam: 8 hipotezi tamamla**
Geri kalan 4 hipotez (H2 controlled GPA, H3 two-sided ranking,
H5 QARP cross, H14 bond spread yield) bugün çalıştırılmadı.
Bunları da ekle, belki P2'de bir sinyal var.

### D) **Pivot: Faz 1'i genişlet, farklı metrikler ara**
Akademik/practitioner tarafında gözden kaçırdığımız ne var?
— Fama-French 5 factor; Asness FCF quality adjustment;
Hussman CAPE variants. Yeni hipotezler keşfet.

## 6. Teknik borçlar (her yolda ele alınmalı)

- Point-in-time universe'i gerçek universe_changes ile besle
- Damodaran payment network mapping'ini manuel override et (V/MA/MCO/SPGI)
- V için share count backfill (EntityCommonStockSharesOutstanding resolver)
- Tarihsel WACC serisi (Faz 2 sonunda Damodaran arşivinden)

## 7. Öneri

**Benim tavsiyem: B (Ensemble bilgi katmanı) + C (Priority 2 tamamla).**

- B, düşük risk, bilgilendirici — değişim değil ek metrik
- C, karar almadan önce Priority 2'yi bitirelim ki 8 hipotez resminin
  tamamını görelim. Belki 4 kalan hipotezde farklı sinyal çıkar.

Onay ver:
  → "B+C devam" = öneriyi uygula
  → "A" = durup konsolide et
  → "D" = yeni literatür turu
  → "başka" = özel yönlendirme
