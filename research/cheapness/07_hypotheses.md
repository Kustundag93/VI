# 07 — Hipotez Sentezi ve Faz 2 Test Tasarımı

Bu doküman, [02-06](README.md#dosya-yapısı) arasındaki kaynaklardan çıkarılan **16 test edilebilir hipotezi** bir araya getirir, önceliklendirir ve Faz 2 test planını ortaya koyar.

Bu bir "kapanış" dokümanı — Faz 1 araştırmanın çıktısı. Faz 2'nin direkt girdisi.

---

## 1. Hipotezlerin birleşik listesi

### Kaynağına göre

| Kod | Kaynak | Hipotez özü |
|-----|--------|-------------|
| H1 | Novy-Marx | Top-decile GPA, bottom-decile'dan yıllık pozitif forward return farkı |
| H2 | Novy-Marx | Top-quintile GPA ∩ top-quintile EY, ya sadece GPA'dan ya sadece EY'den daha yüksek risk-adjusted return |
| H3 | Novy-Marx | GPA + Triangle MoS ensemble > sadece Triangle MoS |
| H4 | QMJ | Basitleştirilmiş QMJ skoru top-quintile > bottom-quintile forward return spread'i pozitif |
| H5 | QMJ (QARP) | Top-50% QMJ ∩ top-50% EY > sadece QMJ veya sadece EY |
| H6 | QMJ (growth of quality) | ROIC 5Y trend pozitif olan şirketler, trend düşen şirketlerden daha iyi forward return |
| H7 | Mauboussin | ROIC persistence score top-quintile > bottom-quintile forward return |
| H8 | Mauboussin | Moat-scaled terminal growth DCF, static terminal DCF'den compounder segmentinde daha iyi |
| H9 | Mauboussin | Exponential fade DCF (empirical half-life ile), static DCF'den daha iyi |
| H10 | Reverse DCF | Implied growth gap top-quintile > bottom-quintile forward return |
| H11 | Reverse DCF | "MIG gap + Triangle MoS + GPA" ensemble > pure Triangle MoS |
| H12 | Reverse DCF | Düşük Triangle MoS + negatif gap kombinasyonu = value trap proxy |
| H13 | Terry Smith | `OEY × ROCE` compound metriği > ayrı ayrı ucuzluk × kalite skoru |
| H14 | Terry Smith | `FCF Yield − 10Y Treasury > 1%` basit screen'i yıllık ~%2-3 alpha |
| H15 | Pratisyen benchmark | Dört pratisyenin ortak pozisyonları (MA/V/MCO/MSFT/SPGI/INTU) bizim Stage B'mizde top-decile'da mı? |
| H16 | Kantesaria | ROIC > %25 şirketler, %15-25'den daha yüksek forward return (price nötr) |

---

## 2. Önceliklendirme — hangi hipotez neden önemli

**"Value of Information" bakışıyla:** Bir hipotez ne kadar çok nihai kararımızı değiştirecek?

### Öncelik 1 — Critical path (mutlaka test edilmeli)
Bunlardan biri reddedilirse, araştırmanın yönü değişir.

- **H11** (ensemble) — Yeni bir metrik önerecekse ensemble + MoS kombinasyonu olmalı, tek metrik değil. Bu hipotez testin **omurgası**.
- **H8** (moat-scaled terminal) — DCF'in modernizasyonu **en düşük implementasyon maliyeti olan** iyileştirme. Çalışıyorsa direkt alırız.
- **H15** (pratisyen benchmark) — Sistem bu isimler için "kabul edilebilir" sonuç vermiyorsa, sistem yanlış. Gold standard check.

### Öncelik 2 — Strong signal (yüksek değer)
- **H1, H2** (Novy-Marx GPA) — Faktör literatürünün en sağlam bulgusu. Kendi universe'ümüzde çalışıyor mu kritik soru.
- **H5** (QARP) — Terry Smith'in pratiğe geçirdiği QMJ. Replicability testi.
- **H14** (FCF spread) — En basit, en kolay test. Zayıf sinyal bile anlamlı.

### Öncelik 3 — Nuance (yararlı ama opsiyonel)
- **H6** (growth of quality) — QMJ'in bir bileşeni, ayrı test değerli ama kritik değil.
- **H7** (persistence score) — Composite metrik, construct validity tartışmalı. Bu noktada atlanabilir.
- **H10** (MIG gap) — Reverse DCF kendi başına güzel ama H11 ensemble'ının bir parçası zaten.
- **H12** (value trap) — İlginç ama negatif screen olarak — bizim stage C zaten bu işi yapıyor kısmen.
- **H13** (Smith compact) — Ensemble sonuçlarıyla bağlantılı.
- **H16** (ROIC > 25%) — Sigma kontrol olarak iyi.

### Opsiyonel — yüksek maliyet, düşük değer
- **H3, H4** (decile testler) — Ensemble testlerinin (H11) içinde zaten dolaylı test ediliyor. Ayrı test düşük ek değer.
- **H9** (exponential fade) — Implementasyon karmaşık. H8'den sonra bakılabilir.

**Karar:** Faz 2'nin ilk koşusu **Öncelik 1 + Öncelik 2** (8 hipotez). Başarı/başarısızlığa göre Öncelik 3'e karar verilir.

---

## 3. Test tasarımı — ortak methodology

Tüm hipotezler için ortak kurallar.

### Universe
- **S&P 500, point-in-time** (hangi tarihte hangi şirketler endeksteydi)
- **Period:** 2015-01-01 — 2025-12-31 (11 yıl, en az 2 full ekonomik döngü)
- **Rebalance frequency:** Quarterly (her 3 ayda bir universe ranking güncellenir)
- **Forward return windows:** 1Y, 3Y (Nomad/Akre için 5Y de test edilecek)

### Baseline karşılaştırma
Her hipotez için benchmark:
1. **Equal-weight S&P 500** — mutlak performans
2. **Mevcut Triangle MoS top-quintile** — bizim şu anki sistemimiz
3. **Market-cap weighted SPY** — real-world alternative

### Metrikler
Her portföy için:
- **Annualized return**
- **Sharpe ratio** (risk-adjusted)
- **Information ratio** (vs benchmark)
- **Maximum drawdown**
- **Hit rate** (pozitif getirili dönem %)
- **Bottom-decile vs top-decile spread** (Q1-Q5 spread)

### Statistical significance
- **t-test** top-decile vs bottom-decile spread
- **p-value < 0.05** istenir
- **Bootstrap confidence interval** — getiri farkının güven aralığı

### Robustness checks
- **Sector-neutral variant** — sector dağılımı sabitlenerek test
- **Equal-weight vs. Rank-weighted** — sıralama ağırlıklandırması ne kadar etkili
- **Period sub-sample** — 2015-2020 vs 2020-2025 (COVID öncesi-sonrası)

---

## 4. Hangi veriler lazım? — gap analizi

### Mevcut verimizde var
- Revenue, COGS, Gross Profit (çoğu için — gap varsa hesapla)
- Total Assets, Total Equity, Total Debt
- ROE, ROIC, ROCE (bizim metrics'te mevcut)
- Piotroski F-score, Beneish M-score
- Market cap, price, FCF, FCF per share
- WACC, moat tier
- 10Y historical fundamentals (çoğu ticker için)
- Sector, industry

### Eklenmeli / doğrulanmalı
- **Gross Profit resolver** — eğer `gross_profit` concept explicit yoksa, `revenue − cogs` chain'i
- **Diluted shares outstanding trend** — QMJ payout score için
- **Total debt trend** — net debt issuance proxy için
- **Earnings volatility (10Y std)** — QMJ safety için
- **Size decile tables** — reverse DCF base rate için, market cap dağılımı
- **Sector-size base rate tabloları** — Mauboussin style tablolar, kendi universe'ümüzden hesaplanmalı

### Python infra
- `scipy.optimize.brentq` — reverse DCF solver için
- `numpy`, `pandas` — descriptive stats
- `statsmodels` — regression, t-tests
- Mevcut backtest motoru (`scripts/run_backtest.py`) — adapter ile kullanılacak

---

## 5. Faz 2 — adım adım plan

### Adım 1 — Veri gap kapama (1/2 gün)
**Hedef:** Yukarıda listelenen "eklenmeli" verileri hazırla.

**İş:**
- `vi/resolver`'da gross_profit fallback chain'i doğrula (yoksa ekle)
- `diluted_shares`, `total_debt` trend hesaplama helper'ları
- `earnings_volatility_10y` helper'ı
- S&P 500 historical universe (point-in-time) tablosu
- Size decile tables

**Çıktı:** `data/research/cheapness/universe_2015_2025.csv` + gap analizi raporu

### Adım 2 — Metrik fonksiyonları (1 gün)
**Hedef:** Her aday ucuzluk metriği için standalone Python fonksiyonu.

**Dosya:** `research/cheapness/metrics.py`

**Fonksiyonlar:**
```python
def gross_profitability_yield(conn, ticker, as_of): ...    # H1, H2, H3
def simplified_qmj_score(conn, ticker, as_of): ...          # H4, H5, H6
def roic_persistence_score(conn, ticker, as_of): ...        # H7
def moat_scaled_dcf_mos(conn, ticker, as_of): ...           # H8
def exponential_fade_dcf_mos(conn, ticker, as_of): ...      # H9 (düşük öncelik)
def implied_growth(conn, ticker, as_of): ...                # H10, H11, H12
def mig_gap_score(conn, ticker, as_of): ...                 # H10, H11, H12
def smith_compact_score(conn, ticker, as_of): ...           # H13
def bond_spread_score(conn, ticker, as_of): ...             # H14
def high_roic_flag(conn, ticker, as_of): ...                # H16
```

**Testler:** Her biri için `tests/research/test_metrics.py` — 10 sample ticker üzerinde sanity check.

### Adım 3 — Decile backtest infrastructure (1/2 gün)
**Hedef:** Her metrik için portföy kurulumu + forward return hesaplama + rapor.

**Dosya:** `research/cheapness/backtest.py`

**Akış:**
1. Quarterly rebalance date'leri oluştur (2015Q1 → 2025Q4)
2. Her rebalance date'de:
   - Her ticker için metrik skoru hesapla
   - Quintile'a yerleştir
   - Forward 1Y/3Y return hesapla
3. Her quintile için: ortalama return, Sharpe, drawdown
4. Top-bottom spread testi

### Adım 4 — Öncelik 1 hipotezlerini koş (1/2 gün)
**Hedef:** H11, H8, H15 için sonuç üret.

**Çıktı:**
- `data/research/cheapness/p1_results.csv`
- `research/cheapness/p1_findings.md` — "H11 kabul/red, H8 kabul/red, H15 kabul/red" + grafiklerle

### Adım 5 — Öncelik 2 hipotezleri (1/2 gün)
**Hedef:** H1, H2, H5, H14 için sonuç.

**Çıktı:**
- `data/research/cheapness/p2_results.csv`
- `research/cheapness/p2_findings.md`

### Adım 6 — Ensemble optimization (1/2 gün)
**Hedef:** Hangi metrik kombinasyonu en iyi performans veriyor? Weighted ensemble tune etme (ama overfit'ten kaçınarak).

**Yöntem:**
- Simple equal-weight ensemble ilk denenir
- Sonra inverse-volatility weighting
- Over-engineering riskine dikkat — simple > complex

**Çıktı:** Önerilen ensemble formülü + backtest sonuçları.

### Adım 7 — Karar dokümanı (1/2 gün)
**Dosya:** `research/cheapness/03_decision.md`

**İçerik:**
1. Hangi hipotez kabul edildi, hangisi reddedildi
2. Önerilen yeni "ucuzluk" formülü (tek bir aday)
3. Entegrasyon seçenekleri (A/B/C) — [README'deki 3 seçenek](README.md)
4. Maliyet/fayda analizi
5. **Risk değerlendirmesi** — hangi senaryoda yeni sistem eskisinden kötü?
6. Implementasyon süresi tahmini

### Toplam süre tahmini
- Adım 1: 0.5 gün
- Adım 2: 1 gün
- Adım 3: 0.5 gün
- Adım 4: 0.5 gün
- Adım 5: 0.5 gün
- Adım 6: 0.5 gün
- Adım 7: 0.5 gün

**Toplam: ~4 iş günü** araştırma. Orijinal plandan 1 gün daha kısa.

---

## 6. Başarı / başarısızlık kriterleri

Araştırma çıktısını değerlendirirken kullanılacak eşikler.

### Kabul için minimum eşik (yeni metriği implement etmek için)
- Önerilen ensemble, 2015-2025 universe'ünde **mevcut Triangle MoS'tan daha yüksek Sharpe ratio** üretir
- Fark **istatistiksel olarak anlamlı** (p < 0.05)
- Fark **tutarlı** — 2015-2020 ve 2020-2025 sub-sample'larının ikisinde de pozitif
- **Maximum drawdown**, mevcut sistemden fazla değil

### Kuvvetli sinyal (güçlü implement kararı)
Yukarıya ek:
- Top-decile spread **yıllık ≥%3** üstün
- Sharpe ratio **≥0.2 fark** üstün
- Information ratio **≥0.5**

### Ret (mevcut sistem aynen kalsın)
- Yukarıdaki minimum eşiği geçemezse
- VEYA: Farklı sub-sample'larda işaret tutarsızlığı (bir dönemde +, diğerinde −)

### Nüanslı sonuç (ensemble gerektirir)
- Tek bir metrik tam kazanan değil
- Ama bazı metrikler **belirli segmentlerde** üstün (compounder için GPA, deep value için Triangle MoS)
- → **Segment-specific weights** araştırılabilir (opsiyonel Faz 3)

---

## 7. Faz 2 sonrası — karar ağacı

```
[Faz 2 sonucu]
    │
    ├─ "Net kazanan ensemble var"
    │       ↓
    │   [Faz 5'e geç] → src/vi/layer1/stage_b.py güncellemesi + feature flag
    │
    ├─ "Nüanslı, segment-specific çözüm işe yarar"
    │       ↓
    │   [Faz 4 ek araştırma]: Segment detection + segment-weighted ensemble
    │
    └─ "Hiç bir şey açık farkla kazanmıyor"
            ↓
        [Mevcut sistem aynen kalır] + araştırma arşivlenir
        (Ama öğrenme var: "stage B dimensions'ı düzeltemedik, belki başka yerden bakmalı")
```

---

## 8. Implementasyon sonrası ne olacak? (Faz 5 ön-planı)

**Karar kesinleşirse:**

### Sprint A — Kod entegrasyonu (~1 gün)
- `src/vi/layer1/stage_b.py` → `_score_ucuzluk()` güncellemesi
- Yeni metrik fonksiyonları `src/vi/stats/` altına taşı (research'ten prod'a)
- `vi.db._MIGRATIONS` ihtiyacı varsa kolon ekle
- `thresholds.json` feature flag: `ucuzluk_method`

### Sprint B — Regression test (~0.5 gün)
- `pytest` full suite
- Layer 1 pipeline smoke test
- MAG7 için yeni skor değişimlerini dokümante et

### Sprint C — Paralel koşu (~1 hafta — passive)
- Her Pazartesi haftalık çıktısında **hem eski hem yeni** skor rapor ediliyor
- 1 hafta sonra farklılık olduğu tickerlar manual olarak incelenir
- Anomali yoksa → yeni sistem tam aktif

### Sprint D — Izleme ve geri alım mekanizması
- Feature flag default = yeni metot
- `decision_logs`'ta yeni skor + eski skor yan yana kaydediliyor
- Problem olursa single-line config değişikliğiyle geri dön

---

## 9. Risk ve önlemler

### Risk 1 — Overfit to backtest
**Sorun:** 16 hipotez test ediliyor → biri her zaman şans eseri geçer.

**Önlem:**
- Bonferroni-style çoklu test düzeltmesi (p-value eşiğini 16'ya böl → 0.003)
- Sub-sample validation (2015-2020 vs 2020-2025 tutarlılığı)
- Out-of-sample paralel koşu (Faz 5'te 1 hafta)

### Risk 2 — Survivorship bias
**Sorun:** Şu anki S&P 500 üyelerini 2015'te alınmış gibi bakarsak, 2015'te başka endekste olan şirketleri görmezden geliriz.

**Önlem:** Point-in-time universe (Adım 1'de inşa edilecek). Delisted ticker'lar **dahil**.

### Risk 3 — Data latency
**Sorun:** 10-Q/10-K veriler 30-90 gün gecikmeli. Quarterly rebalance tarihinde o quarter'ın sonuçları yok.

**Önlem:** 60-day publication lag implement et. Her rebalance'ta son **2 quarter önce** yayımlanmış verileri kullan.

### Risk 4 — Sector concentration
**Sorun:** Quality metriği tech/financials'a aşırı ağırlık verebilir.

**Önlem:** Sector-neutral variant'ta da test et (Adım 3'te zaten var).

### Risk 5 — Decision bias
**Sorun:** "Şu araştırmanın sonucu bir şey olmalı" psikolojisi → marginal bulguyu implement etmek.

**Önlem:** Başarı eşiklerini **Faz 2 başlamadan** yukarıda belirledik. Değiştirmek yasak.

---

## 10. Özet — Faz 1'in çıktısı

✅ **6 doküman** (literatür + pratisyen + sentez)
✅ **16 test edilebilir hipotez**, önceliklendirilmiş
✅ **8 hipotez Faz 2'de test edilecek** (Öncelik 1 + 2)
✅ **Net test tasarımı**: universe, metodoloji, metrikler, eşikler
✅ **4 günlük Faz 2 planı**, adım adım
✅ **Karar ağacı**: Faz 2 sonrası ne olacak?
✅ **Risk çerçevesi**: 5 major risk + önlemleri

**Faz 1 durumu:** **Tamam**. Bir sonraki adım kullanıcı onayı → Faz 2'ye geç.

---

**Faz 2 başlangıç komutu:**
```bash
git status   # (şu an research/modern-cheapness branch'te)
# Adım 1: data gap closure başlasın
```

**Kullanıcı onayı beklenecek yerler:**
1. Bu hipotez önceliklendirmesi doğru mu? Öncelik 1-2 set'i yeterli mi?
2. Başarı eşikleri (Sharpe delta, IR, sub-sample consistency) uygun mu?
3. Adım 7 karar dokümanı yazılmadan önce ara rapor ister misin (Öncelik 1 tamamlanınca, Öncelik 2'ye başlamadan)?
