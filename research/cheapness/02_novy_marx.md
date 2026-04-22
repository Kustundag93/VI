# 02 — Novy-Marx: Profitability Faktörü

Bu doküman, modern "ucuzluk" tartışmasının en önemli akademik kaynaklarından birini ele alıyor: Robert Novy-Marx'ın 2013 paper'ı **"The Other Side of Value: The Gross Profitability Premium"**.

Başlığı kelimesi kelimesine çevirirsek: **"Değerin Öbür Yüzü: Brüt Karlılık Primi"**. Yani akademisyen "value" (ucuzluk) derken, sadece "ucuz fiyat" arayan biri olduğunuzu varsaymayın — **ucuz fiyatın diğer yüzü olan yüksek karlılık** da en az o kadar önemli, diyor.

---

## 1. Robert Novy-Marx kim?

Rochester Üniversitesi'nde finans profesörü. Fama-French geleneğinden gelen bir akademisyen, ama geleneksel value factor'ı sorgulamasıyla meşhur.

2013'te Journal of Financial Economics'te yayınladığı bu paper, akademik finansın **"quality factor"** akımını başlattı. 2010 sonrası saf value stratejinin çöküşü kısmen bu paperla öngörüldü.

**Kısa özet:** Piyasada "ucuz mu, pahalı mı?" sorusunu yanıtlarken fiyat tarafına bakmak yarı hikayedir. Diğer yarısı şirketin **gerçek** karlılık seviyesidir. Ve Novy-Marx'ın ölçtüğü şekilde, bu karlılık **pure value factor kadar güçlü bir risk primi** üretir.

---

## 2. Metrik: GPA (Gross Profits to Assets)

Formül kısa:

```
GPA = Gross Profit / Total Assets
```

Burada:
- **Gross Profit (Brüt Kar)** = Revenue − COGS. Yani satış gelirleri eksi ürünü yapmanın **direkt** maliyeti (hammadde + fabrika işçisi). Gelir tablosunun en üstünde duran rakam. Ayrıntı: [sözlük § 2](00_glossary.md#2-kar-ve-nakit-akışı-metrikleri).
- **Total Assets (Toplam Varlıklar)** = Bilançodaki tüm aktifler — nakit, alacaklar, stok, ekipman, gayrimenkul, intangible. Şirketin elinde ne var.

Yorumu: "Bu şirketin sahip olduğu her 1 dolarlık varlıktan, ham/brüt kar olarak kaç sent çıkıyor?"

Örnek sezgisi:
- **Coca-Cola** — varlık tabanı hafif (büyük ölçüde marka, dağıtım, formül), brüt marjı yüksek → **GPA yüksek**
- **US Steel** — büyük fabrika varlıkları, rekabetçi brüt marj → **GPA düşük**
- **Microsoft** — varlığının yarısı nakit ve ileri teknoloji, her Office lisansının marjı dev → **GPA çok yüksek**

---

## 3. Neden "Net Income" değil de **Gross Profit**?

Novy-Marx'ın paper'ının zekası burada. Geleneksel karlılık ölçüleri **bottom-line** (alt satır) rakamlara bakar: Net Income, EPS, ROE. Ama Novy-Marx, bottom-line'ın **çok fazla yönetim müdahalesine** açık olduğunu gösteriyor:

**Yönetimin alt satırı oynatabileceği meşru (GAAP uyumlu) kanallar:**
- **Amortisman politikası:** bir ekipmanı 5 yılda mı 10 yılda mı yazacak? Net kar buna bağlı.
- **Vergi optimizasyonu:** gelirin hangi ülkede rapor edildiği (örnek: İrlanda patent box) net karı büyük ölçüde etkiler.
- **Goodwill impairment:** bir satın alımdan yıllar sonra "bu değersiz oldu" yazmak tek seferde devasa gider yaratır.
- **Restructuring charges:** yeniden yapılanma giderleri sıra dışı sayılır, analistler ayıklar — ama net karı çarpıtır.
- **Revenue recognition timing:** bir sözleşmeyi bu çeyrekte mi sonrakinde mi tanıyacak?

Bu kanalların her biri GAAP dahilinde meşru. Ama hepsi beraber, net karın **"gerçek ekonomik kazancı"** ne kadar yansıttığını ciddi şekilde bozar.

**Gross Profit ise iki şeyden ibaret:**
- Ne fiyata sattın?
- Malı yapmak sana ne maliyete oldu?

Bunların ikisi de **işletmenin reel ekonomisidir**, yönetimin takvim ve politika tercihleri değildir. **Gross margin yüksekse:**
- Ya ürünün fiyatlama gücü var (güçlü marka, düşük rekabet)
- Ya da maliyet avantajın var (ölçek, tedarik zinciri gücü)

İkisi de gerçek **moat** (hendek) göstergesi. Ayrıntı: [sözlük § 5](00_glossary.md#5-compounder-ve-moat-terminolojisi).

---

## 4. Neden payda **Total Assets**, Market Cap değil?

Gross Profit'i market cap'e bölersek "gross profit yield" olur — bu bir tür ucuzluk metriği. Ama Novy-Marx'ın amacı ucuzluğu ölçmek değil, **şirketin kendisinin karlılığını** ölçmek.

`Total Assets` (toplam varlıklar) **bilançonun stabil bacağı** — piyasa duygusundan etkilenmez. Market cap günlük %5 oynar, total assets yıl içinde genellikle %10-20 değişir.

Bu formülasyon, GPA'yı "fiyat tarafından bağımsız" bir karlılık ölçüsü yapar. Sonra bu bağımsız karlılık ölçüsünün kendi başına, forward return'leri nasıl tahmin ettiği test edilir.

---

## 5. Paper'ın ana empirik bulguları

Novy-Marx, 1963-2010 arası tüm NYSE+AMEX+NASDAQ hisselerini (~1000+ hisse her ay) GPA'ya göre sıraladı, **10 decile'a** böldü (en yüksek GPA'dan en düşüğe). Sonra her decile'ın sonraki aylardaki getirisini ölçtü.

### Bulgu 1 — GPA, value'yla kıyaslanabilir güçte alpha üretir
- Top-GPA decile, bottom-GPA decile'dan **yıllık ortalama %4.7 daha fazla** kazandırdı.
- Bu fark, Fama-French 3 faktörlü model (piyasa + size + value) ile kontrol edildiğinde bile devam ediyor: **aylık %0.31 alpha**.
- "Alpha" = modelin açıklayamadığı ek getiri. Yani klasik faktörler bu primi açıklayamıyor → GPA **ayrı bir faktör**.

### Bulgu 2 — GPA ile Value **negatif korele**
Bu kritik. Düşük P/B hisseler (klasik value) genellikle yapısal problemli sektörlerden gelir (enerji, bankacılık, tütün, gazete). Bunların gross profitability'si orta veya düşüktür.

Yüksek GPA hisseler genellikle büyüyen, iyi yönetilen, moat'lı şirketlerdir — ve **pahalıdırlar** (yüksek P/B).

İkisi birbirinden farklı şirket grupları arıyor. **Portföyde birleşirlerse diversifiye ediyorlar.**

### Bulgu 3 — İki faktör birleştirilince alpha **iki katına** çıkıyor
- Pure value alone: ~%4 alpha/yıl
- Pure GPA alone: ~%4 alpha/yıl
- Value ∩ GPA (ucuz VE karlı): **~%8 alpha/yıl**

Novy-Marx'ın ifadesiyle: **"Value investors should care about profitability. Growth investors should care about value."**

Çok az hisse bu iki filtreyi de geçer. Ama geçenler çok güçlüdür:
- Ucuz değil sadece — karlılığı sektör ortalamasının üstünde
- Karlı değil sadece — fiyatı o karlılığa göre pahalı değil
- Bu iki şart birlikte olduğunda: ya piyasa bir moat'ı kaçırıyor, ya hisse geçici olarak düşmüş

### Bulgu 4 — Büyümeye rağmen değil, büyümeyle beraber
Klasik value investor'lar "büyüme vs değer" ikilemi kurar. Novy-Marx'ın bulgusu bu ikilemi yıkar: **yüksek GPA şirketler genellikle hızlı büyüyen şirketlerdir** (çünkü karlıdırlar, yeniden yatırım yapabilirler).

Yani GPA + value = aslında "**ucuz fiyattan büyüme ve karlılık alma**".

---

## 6. Post-publication doğrulamalar

2013'ten bu yana:
- **Asness, Frazzini, Pedersen (2013-2019):** QMJ paper'ında (sonraki dokümanda işleyeceğiz) GPA'nın quality factor'un en önemli bileşeni olduğunu gösterdiler.
- **Research Affiliates (Rob Arnott):** 2015-2020 arası pure value çökerken, "profitability-enhanced value" pozitif kalmaya devam etti.
- **AQR (birçok paper):** Japon, Avrupa, gelişmekte olan piyasalarda da profit premium bulundu (ABD kadar güçlü olmasa da).
- **Dimensional Fund Advisors:** 2019'da "profitability premium"u resmi olarak faktör modellerine dahil etti.

Profitability artık akademik camianın büyük çoğunluğunun kabul ettiği **ayrı bir faktör**. Tartışmalı olan quality factor'ün genel tanımı (profitability + başka şeyler).

---

## 7. Neden bu bulgu bizim için önemli?

Bizim `Stage B` skorlama sistemimizde 5 dimension var: **ucuzluk, kalite, finansal sağlık, momentum, anti-trap**.

Problem şu:
- **"Ucuzluk" dimension'ı sadece fiyat tarafına bakıyor** (triangle MoS)
- **"Kalite" dimension'ı karlılık bakıyor** (ROIC, gross margin, vs.)
- Ama **bu ikisi ayrı dimension olarak toplanıyor**, çarpım/kombinasyon yok

Novy-Marx'ın bulgusu: **doğru yaklaşım bunları kombine etmek**. Yani bir hisse hem ucuz VE hem karlı olduğunda, **ikisinin ayrı puanından daha güçlü bir sinyal** var.

MAG7 açısından: Apple'ın GPA'sı çok yüksek (~%40-50), ama triangle MoS negatif. Bizim sistemimiz bu iki bilgiyi ayrı kategorize ediyor. Novy-Marx'a göre doğrusu: **"Yüksek GPA + marjinal negatif MoS"**, "orta GPA + çok pozitif MoS"dan daha iyi bir bahis olabilir.

Yani: "ucuz" tanımımızı **profitability-adjusted** yapmamız gerek.

---

## 8. Test edilebilir hipotezler (Faz 2 girdisi)

> **H1 (temel):** S&P 500 universe'ünde 2015-2025 arası, her eval tarihinde tickerları GPA'ya göre rank'lersek, top-decile'ın **forward 1Y ve 3Y** getirileri bottom-decile'dan istatistiksel olarak pozitif farkla üstün olur. Beklenti: yıllık ~%2-4 spread (Novy-Marx'ın 1963-2010 US'te bulduğundan daha düşük, çünkü biz sadece large-cap bakıyoruz).

> **H2 (kombinasyon):** "Top-quintile GPA **kesişim** top-quintile earnings yield" portföyü, ya pure GPA top-quintile'ından ya da pure earnings yield top-quintile'ından **daha yüksek** risk-adjusted forward return verir.

> **H3 (MoS ile): "Triangle MoS − GPA skoru ensemble** (iki skorun ortalaması), pure triangle MoS'un verdiği sıralamadan daha yüksek forward return veren top-decile üretir.

---

## 9. Test planı — Faz 2 için yol haritası

**Adım 1. Veri var mı?**
- `gross_profit` concept resolver zincirimizde var mı kontrol et (muhtemelen yok — bizim tagger Piotroski/Beneish/Greenblatt odaklı)
- Yoksa `revenue − cost_of_revenue` olarak hesapla
- `total_assets` → var
- Bu iki metriği S&P 500 için geçmiş 10 yıl serilerinden çıkar

**Adım 2. Metrik uygulama**
```python
# research/cheapness/metrics.py
def gross_profitability_yield(conn, ticker, evaluation_date):
    """GPA = Gross Profit / Total Assets. Novy-Marx 2013."""
    gp = get_fundamental(conn, ticker, "gross_profit", latest_fy(evaluation_date))
    ta = get_fundamental(conn, ticker, "total_assets", latest_fy(evaluation_date))
    if gp is None or ta is None or ta <= 0:
        return None
    return gp / ta
```

**Adım 3. Backtest**
- Her quarter'da S&P 500 universe'ünü GPA'ya göre decile'la
- Top-decile + bottom-decile forward 1Y ve 3Y return'leri
- Sonuç: decile spread, IR, hit rate, drawdown

**Adım 4. Rapor**
- `data/research/cheapness/02_novy_marx_results.csv`
- `research/cheapness/02_findings.md` → H1/H2/H3 için reddetme/kabul kararı

---

## 10. Zayıf noktalar ve dikkat edilecekler

### Large-cap'te sinyal zayıflar
Novy-Marx'ın sample'ı tüm US piyasası (mid+small cap dahil). Small cap'te profit premium daha belirgin. S&P 500 (500 en büyük firma) içinde etki büyüklüğü muhtemelen **yarı yarıya** azalacaktır. Yine de anlamlı olabilir.

### Dönem rejim sensitivitesi
- 2020-2021 growth mega-boom'unda bu tür faktör stratejileri kısa süreli underperform edebilir
- 2022-2023 drawdown'ında çok iyi savunur
- Tek yıl backtest **yanıltıcı**; 10+ yıl pencereye bakmak şart

### Muhasebe tanımı gürültüsü
- R&D bazı şirketlerde COGS'e, bazılarında OpEx'e girer. Bu GPA'yı farklı hesaplatabilir.
- Özellikle tech şirketlerde bu bir sorun — R&D büyük rakam
- Kontrol: Novy-Marx'ın orijinal formülünde bu detay adresleniyor mu? Paper'ı tekrar kontrol edelim Faz 2'de.

### Survivorship bias
- Bizim S&P 500 universe'ümüz historical — delisted ticker'lar olabilir ama "2015'ten bu yana hep S&P 500'de kalanlar" şeklinde filtreliyorsak bu bias olur
- Backtest kurulumunda point-in-time universe kullanmalıyız (o dönemde S&P 500'de olan ticker'lar)

---

## 11. Özet

- **Novy-Marx'ın iddiası:** profitability (özellikle gross profit-to-assets) pure value kadar güçlü bir risk primi. İki faktör negatif korele; beraber kullanıldığında alpha neredeyse iki katına çıkar.
- **Temel içgörü:** "ucuzluğu" fiyat tarafıyla tanımlamak yarım resim. Gerçek "ucuzluk" = fiyat düşük **ve** gerçek karlılık yüksek.
- **Bizim için anlamı:** Stage B'deki "ucuzluk" ve "kalite" dimension'larını ayrı değil, **kombine** değerlendirmemiz gerekebilir.
- **Faz 2 testi:** GPA metriğini kendi universe'ümüzde kur, decile backtest yap, mevcut triangle MoS'la karşılaştır.

---

**Bir sonraki doküman:** [03_qmj_asness.md](03_qmj_asness.md) — Asness / Frazzini / Pedersen'in Quality Minus Junk paper'ı: Novy-Marx'ı nasıl genişletti, "quality" nasıl daha geniş tanımlandı?
