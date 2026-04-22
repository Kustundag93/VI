# 04 — Mauboussin: ROIC Persistence ve Base Rates

Bu doküman, modern compounder analizinin en derin kaynaklarından Michael Mauboussin'in çalışmalarını ele alıyor. Konu: **"Yüksek ROIC ne kadar sürebilir?"** sorusu, yani mevcut DCF'mizin en büyük zayıflığı.

---

## 1. Michael Mauboussin kim?

Amerikalı yatırım stratejisti ve akademisyen:
- **1992-2012:** Credit Suisse'te baş yatırım stratejisti
- **2012-2020:** BlueMountain Capital Management
- **2020-bugün:** Morgan Stanley Counterpoint Global (Bill Miller ekibi), aynı zamanda Columbia Business School profesörü

Yazdığı kitaplar:
- **"More Than You Know"** (2006) — yatırım + psikoloji
- **"The Success Equation"** (2012) — şans vs beceri ayrımı
- **"Expectations Investing"** (Al Rappaport ile, 2001, 2021) — ters DCF tekniği (→ [05](05_reverse_dcf.md))
- **"The Base Rate Book"** (2016) — bu dokümanın merkezi

Ayrıca yıllık güncellediği araştırma raporları:
- **"Measuring the Moat"** (2002, 2013, 2020) — moat nasıl ölçülür
- **"Calculating Return on Invested Capital"** (2014)
- **"The Math of Value and Growth"** (2015)

Mauboussin'in özel ünü: **akademik titizliği pratik yatırım kararlarıyla birleştirmesi**. Peter Bernstein, Charlie Munger ve Seth Klarman'ın övgüsünü aldı.

---

## 2. Temel tez: Değer yaratma denklemi

Mauboussin'in yıllardır tekrarladığı çıpa formül:

```
Değer yaratma = (ROIC − WACC) × Yatırılan Sermaye × Süre × Reinvestment Rate
```

Parçaları:
- **ROIC − WACC (spread):** şirket sermaye maliyetinin ne kadar üstünde getiri üretiyor? Geniş spread = güçlü moat.
- **Yatırılan Sermaye:** şirketin büyüklüğü. Küçük şirket geniş spread'le az para üretir, büyük şirket dar spread'le çok.
- **Süre (duration / fade):** bu spread **ne kadar süreyle** sürdürülebilir? İşte bu dokümanın merkezi.
- **Reinvestment Rate:** kazancın ne kadarı büyümeye dönüyor? (Chuck Akre'nin ["three-legged stool"unun](06_practitioners.md) orta bacağı.)

**Kritik içgörü:** ROIC spread'i günümüzde çoğu yatırımcı ölçüyor. Reinvestment rate'i de. Ama **"duration"** — yani bu spread'in ne kadar süreceği — neredeyse her zaman **sezgisel/keyfi** tahmin ediliyor. Mauboussin'in katkısı: bunu **base rate** ile kalibre etmek.

---

## 3. Base rate kavramı — "iç sesin değil, istatistiğin konuşsun"

### Tanım
**Base rate** (baz oran) = bir olayın **geçmiş istatistiksel sıklığı**. Örnek:
- "Büyük şirketlerin 5 yılda ortalama %15'ten fazla büyüme oranı = ?"
- "Top-decile ROIC şirketlerin 10 yıl sonra hala top-quintile'da kalma oranı = ?"

Daniel Kahneman (Thinking Fast and Slow) bu kavramı popülerleştirdi. Kahneman'ın tezi: insanlar öngörü yaparken **kendi öyküsüyle** çalışır ("bu şirket özel çünkü…"), **base rate'i ihmal eder**. Sistematik yanılgı.

### Mauboussin'in uygulaması
Mauboussin, 2016 "Base Rate Book"ta büyük şirket metriklerinin tarihsel dağılımını tablolaştırıyor:

**Örnek: Revenue growth 5-year CAGR, by sales size**

| Sales Size | Median 5Y CAGR | Top-decile 5Y CAGR |
|------------|----------------|--------------------|
| $500M-$1B | ~%9 | ~%30 |
| $5B-$10B | ~%6 | ~%20 |
| $25B-$50B | ~%5 | ~%15 |
| $100B+ | ~%3 | ~%10 |

**Mesaj:** "Şirket $3 trilyon sermayeli ve önümüzdeki 5 yıl %15 büyüyecek" tahmin yaparsan, base rate'e göre top-decile hedefi koymuş olursun. Bu özel bir iddiadır; gerekçelendirmen lazım.

### Neden önemli?
Value yatırımcısı sık sık kendi DCF'inde büyüme tahminine 10 yıl boyunca sabit rakam yazar. Bu rakamın base rate'e göre nerede durduğunu **bilmezse**, tahmini keyfidir. Base rate yaklaşımı disiplin getirir.

---

## 4. ROIC persistence — Mauboussin'in en önemli bulguları

Mauboussin 2014 ve 2020'de geniş çaplı ROIC persistence çalışmaları yayınladı. 1965-2017 ABD verisiyle yapılan analizler.

### Ana bulgu 1 — Mean reversion güçlü, ama eksik
Her yıl ROIC decile'larını oluşturup **10 yıl sonra aynı şirketlerin nerede olduğuna** bakıyor:

| Başlangıç Decile | 10 Yıl Sonra Ortalama Decile |
|-------------------|------------------------------|
| Top (1) — ROIC ~%25+ | ~3.5 |
| 2 | ~4 |
| 5 (medyan) | ~5.5 |
| 9 | ~6 |
| Bottom (10) — ROIC ~-%5 | ~6 |

Yorumu:
- Top-decile ROIC'den **ortalama 3.5. decile'a** geriler. Yani mean reversion var — ama **top'dan medyan'a değil**. Hala üst seviyede kalır.
- Bottom-decile'dan orta seviyeye yükselir. Kötü şirketler genelde iyileşir veya yok olur.

### Ana bulgu 2 — Persistence'in belirleyicileri
Hangi top-decile şirketler top-quintile'da kalıyor? Mauboussin'in analizinde:
- **Intangible intensity yüksek** (R&D, marka, IP) → daha fazla persistence
- **Market share dominant** (tek başına >%30) → daha fazla persistence
- **Switching cost yüksek** (yazılım, finansal kurumlar) → daha fazla persistence
- **Scale advantages** → daha fazla persistence
- **Commodity business** → düşük persistence (ROIC hızla ortalamaya gerler)

Bu liste Buffett'ın "moat" kategorileriyle birebir örtüşür. Mauboussin bunu **ampirik** olarak doğrulamış.

### Ana bulgu 3 — Fade rate'i öngörmek
Mauboussin'in önerisi: DCF'te "terminal ROIC = WACC" varsayımı yerine, **empirical fade model** kullan:
- Şirketin mevcut ROIC'i (örnek: %30)
- Mevcut moat tier'ı (wide, medium, narrow, none — bizim mevcut sistemimizdeki gibi)
- Moat tier'a göre **fade half-life** (yarı ömür):
  - Wide moat: ~10-15 yıl (ROIC spread'inin yarıya inmesi)
  - Medium moat: ~5-8 yıl
  - Narrow moat: ~3-5 yıl
  - No moat: ~1-2 yıl (hızlıca WACC'a gerler)

Formüle dökersek:
```
ROIC_t = WACC + (ROIC_0 − WACC) × exp(−t / half_life)
```

Bu bir **exponential decay model**. Zaman geçtikçe ROIC spread'i kademeli olarak WACC'a yaklaşır, ama asla hemen çakmaz.

### Ana bulgu 4 — Static terminal growth DCF'leri sistematik olarak değer altı
Çoğu DCF'de:
- Explicit phase: 10 yıl büyüme tahmini
- Terminal: WACC − terminal growth (2-3%) formülü
- İmplicit: 10. yıldan sonra **ROIC = WACC** (yani spread = 0)

Bu varsayım compounder'lar için **çok iyimser aşağı yönlü** (yani şirketi değer altı fiyatlar). MSFT gibi bir şirketin ROIC'i 10 yıl sonra birden WACC'a çakılacak varsayımı ampirik olarak yanlış.

---

## 5. Moat tier ile bağlantı — bizim kodumuzla örtüşme

Bizim `vi/moat.py` modülümüz şirketleri **wide / medium / narrow / none** olarak sınıflandırıyor. Bu tam Mauboussin'in önerdiği sınıflandırma!

Şu anda moat tier'ımızı sadece **DCF'nin Competitive Advantage Period'una (CAP)** besliyoruz:
- wide → 15 yıl
- medium → 8 yıl
- narrow → 4 yıl
- none → 0 yıl

Bu iyi bir başlangıç ama Mauboussin'in yaklaşımı daha nüanslı:
- **Binary CAP yerine exponential fade** — wide moat'lı şirket 15. yıl birden WACC'a çakmaz, kademeli geriler
- **Fade başlangıç zamanı** da önemli — şirket şu anda ROIC zirvesinde mi yoksa zaten geriliyor mu?

Bunu DCF'e entegre etmek **orta seviye bir değişiklik** — mevcut DCF kodunu refactor edilecek ama çok derin değil.

---

## 6. Uygulama: "ROIC Persistence Score"

Mauboussin'in çerçevesinden bir metrik türetelim:

```
Persistence Score = f(
    current_ROIC_spread,        # ROIC - WACC
    moat_tier,                  # wide/medium/narrow/none
    ROIC_stability_10Y,         # son 10 yılın ROIC standart sapması
    reinvestment_rate,          # (Capex + R&D) / Operating Cash Flow
    intangible_intensity,       # Intangibles / Total Assets
    market_share_proxy          # revenue rank in sector
)
```

Bu skor yüksekse:
- DCF'te daha uzun fade half-life kullan
- "Ucuzluk" hesabında daha tolerant ol (yüksek MoS beklentisi azalt)
- Hisse "pahalı görünse bile" kaliteye primi anla

---

## 7. Bizim için ne anlam ifade ediyor?

### Mevcut sistemimizin zayıflığı
Triangle MoS'un üç bileşeninden **DCF**, mevcut halde compounder'ları sistematik olarak değer altı buluyor. Nedeni:
- Terminal growth = %2-3 (statik)
- Implicit ROIC fade → WACC (10 yılda tam gerileme)
- Moat tier → sadece CAP süresi, fade rate değil

Bu üçü birleşince, MSFT gibi bir şirketin DCF değeri **yarıya veya dörtte birine** kadar düşebilir (gerçek ekonomik değerden).

### Nasıl iyileştirebiliriz?
Üç seçenek:

**Seçenek A — Minimal müdahale:**
Mevcut DCF'deki terminal growth'u moat tier'a bağla:
- Wide → terminal growth %4-5
- Medium → %3
- Narrow/None → %2

Kodda: `src/vi/valuation/dcf.py` 1-2 satır değişiklik.

**Seçenek B — Orta seviye (Mauboussin-ish):**
Exponential ROIC fade modeli:
- Her şirket için fade half-life = f(moat_tier)
- 10 yıllık explicit phase'i bu fade ile simüle et
- Terminal phase: ROIC = WACC (zaten spread yok)

Kodda: `src/vi/valuation/dcf.py` refactor, ~50-100 satır.

**Seçenek C — Derin (persistence score ile):**
Persistence score hesapla, bu skoru doğrudan DCF'e besle. Her şirket farklı fade parametresi alır.

Bu araştırmanın en iyi bulgusu Seçenek A muhtemelen. Basit, yorumu net, test edilebilir.

---

## 8. Test edilebilir hipotezler (Faz 2 girdisi)

> **H7 (Persistence score):** S&P 500 universe'ünde, ROIC persistence score (10Y stability + moat tier composite) top-quintile'daki şirketler, bottom-quintile'dan yıllık ~%2-3 daha fazla forward return getirir.

> **H8 (Moat-scaled terminal growth):** Mevcut DCF'deki terminal growth'u moat tier'a bağlayan versiyonda hesaplanan MoS, triangle MoS'tan daha iyi forward return sinyali verir — özellikle yüksek-kaliteli şirketlerde (top-quintile ROIC).

> **H9 (Exponential fade):** Mauboussin'in exponential fade formülüyle hesaplanan "adjusted DCF"in, static-terminal DCF ile karşılaştırıldığında, compounder-tipi şirketler (yüksek ROIC + yüksek reinvestment) için MAG7-benzeri profillerde daha iyi valuation accuracy üretmesi.

---

## 9. Test planı — Faz 2

**Adım 1. Persistence score hesaplaması**
```python
# research/cheapness/metrics.py
def roic_persistence_score(conn, ticker, eval_date):
    """Mauboussin-style ROIC durability proxy."""
    roic_history = get_roic_series(conn, ticker, years=10)
    if len(roic_history) < 5:
        return None
    
    current_spread = roic_history[-1] - get_wacc(conn, ticker)
    stability = 1 / (1 + np.std(roic_history))  # düşük std → yüksek skor
    
    moat_tier_score = {"wide": 1.0, "medium": 0.7, "narrow": 0.4, "none": 0.0}
    moat = moat_tier_score.get(get_moat_tier(conn, ticker), 0.0)
    
    return 0.4 * current_spread + 0.3 * stability + 0.3 * moat
```

**Adım 2. Backtest — persistence score olarak**
- Her eval tarihinde persistence score'a göre quintile
- Top-quintile forward 1Y/3Y
- Bottom-quintile ile spread

**Adım 3. Moat-scaled DCF varyantı**
- Mevcut `src/vi/valuation/dcf.py`'yi **read-only olarak çağır**, kendi wrapper'ımda terminal growth'u override et
- Her ticker için alternatif DCF değeri hesapla
- Alternatif MoS = (alt_dcf − price) / alt_dcf

**Adım 4. Karşılaştırma**
- Triangle MoS vs Alternative MoS
- Hangi forward return'leri daha iyi tahmin ediyor?

**Adım 5. Rapor**
- `data/research/cheapness/04_roic_persistence_results.csv`
- `research/cheapness/04_findings.md`

---

## 10. Zayıf noktalar ve dikkat edilecekler

### "Persistence" geriye bakan metrik
10Y ROIC stabilitesi **geçmişi** ölçer. Gelecek garantisi değil. Eastman Kodak 1995'te mükemmel persistence'a sahipti; 2005'e gelindiğinde silindi. **Dijital disruption riski** her şirketi her an vurabilir.

Mauboussin bunu kabul ediyor: base rate, kesin tahmin değil — sadece "ortalama ne olmuş" sinyali.

### Moat tier sübjektif mi?
Bizim moat tier tahsisimiz kısmen kural-tabanlı (ROIC spread + durability), kısmen LLM tabanlı (bizim agent kararı). Bu yüzden some noise var. Mauboussin bu gürültüyü base rate yoluyla yumuşatıyor — tek bir şirkete güvenme, portföy düzeyinde bak.

### Half-life rakamları Mauboussin'in değil, varsayım
Yukarıda "wide moat = 10-15 yıl half-life" dedim. Bu rakam Mauboussin'in 2020 Measuring the Moat raporundaki empirical fade distribution'ından yaklaşık olarak çıkarılıyor, ama kesin değildir. **Kendi universe'ümüzde kendi base rate'imizi hesaplamamız lazım.**

### DCF'in intrinsic belirsizliği
Mauboussin'in yaklaşımı DCF'i "iyileştirir" ama **kesin** yapmaz. DCF'te her zaman 5-10 keyfi varsayım var (büyüme, capex, working capital, vs.). Persistence adjustment bunlardan sadece birini düzeltir.

---

## 11. Özet

- **Mauboussin'in çıpası:** Değer yaratma = ROIC spread × süre × reinvestment × capital. "Süre" kısmı yatırımcıların en çok göz ardı ettiği kısım.
- **Ana bulgu:** ROIC'te mean reversion güçlü ama eksik. Top-decile 10 yılda ortalama ~3.5. decile'a geriler — ortalamaya değil. Intangible-yoğun, market-dominant şirketler **daha yavaş geriler**.
- **Bizim için içgörü:** Mevcut DCF'miz static terminal growth varsayımıyla compounder'ları değer altı fiyatlıyor. Moat-tier-scaled terminal growth veya exponential fade modeli, bu hatayı azaltabilir.
- **Faz 2 testi:** Persistence score geliştirilmesi, moat-scaled DCF alternatifi, mevcut triangle MoS'a karşı backtest.

---

**Bir sonraki doküman:** [05_reverse_dcf.md](05_reverse_dcf.md) — Mauboussin + Rappaport'un "Expectations Investing" yaklaşımı: DCF'i tersine çalıştırıp piyasanın beklentilerini okuma.
