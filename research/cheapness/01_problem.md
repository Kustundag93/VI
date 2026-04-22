# Problem Tanımı — Neden Yeni Bir "Ucuzluk" Tanımına İhtiyacımız Var?

Bu doküman, araştırmanın motivasyonunu sıfırdan anlatır. Her teknik terim geçtiğinde ya açıklar ya [sözlüğe](00_glossary.md) yönlendirir.

---

## 1. Bir hatırlatma: "ucuzluk" nedir?

Bir hisse aldığında iki şey vardır:
- **Fiyat** — borsada o an görülen tutar ($175.43)
- **Değer** — şirketin gelecekte üretmesi beklenen nakdin bugünkü karşılığı ($?)

Değer direkt görülmez; hesaplanır. Farklı yatırımcılar farklı hesaplar.

**Bir hisse "ucuz" demek**, onun fiyatının **hesaplanan değerinden belirgin oranda düşük** olması demek. Buna [Margin of Safety](00_glossary.md#margin-of-safety) denir.

Graham'ın 1934'te yazdığı Security Analysis kitabından bu yana value investing'in iskeleti budur. Buffett buna "quality" (şirketin kendi kalitesi) eklemiştir. Modern compounder yatırımcılar daha da ileri gitmiş, "ucuzluğu" dinamik şekilde tanımlamıştır.

**Anahtar soru şu:** Fiyat ve değer arasındaki farkı nasıl ölçeceğiz?

---

## 2. Bizim mevcut sistemimiz ne yapıyor?

`src/vi/valuation/triangle.py` dosyası bir hisse için üç farklı değer hesaplar:

1. **DCF (Discounted Cash Flow — İndirgenmiş Nakit Akışı):** Önümüzdeki ~10 yıl için beklenen serbest nakit akışlarını hesapla, bunları bugünkü değere indirge (iskonto et), topla. Şirketin "işletme değeri" çıkar.

2. **Relative Valuation (Karşılaştırmalı Değerleme):** Bu şirketin sektöründeki ortalama P/E oranını al, bu şirketin karıyla çarp. "Sektör böyle fiyatlanıyor, buna göre şu kadar etmeli."

3. **Liquidation Value (Tasfiye Değeri):** Şirket bugün kapansa ve tüm varlıklarını satsa, borçlarını ödese, ne kalır? Minimum taban.

Bu üçünün **medyanını** alıyoruz (ortadaki değeri). Bu "triangle median value".

Sonra: `MoS = (triangle_median − current_price) / triangle_median`

Sonuç:
- **Pozitif MoS** → "ucuz"
- **Sıfır MoS** → adil fiyat
- **Negatif MoS** → "pahalı"

Bu sistem 1990-2010 arası akademik ve pratik olarak **iyi işledi.** Value investing literatüründe standart yaklaşımdır.

---

## 3. Peki sorun ne? — MAG7 gerçeği

22 Nisan 2026 haftalık taramamızda MAG7'nin (Apple, Microsoft, Google, Amazon, Meta, Nvidia, Tesla) **her biri** kötü not aldı:

```
AAPL   MoS=-0.94  →  fiyat değerin yaklaşık 2× üstünde
MSFT   MoS=-0.39
GOOGL  MoS=-0.83
GOOG   MoS=-2.49  →  fiyat değerin 3.5× üstünde
AMZN   MoS=-0.78
META   MoS=+0.23  →  tek pozitif, ama marjinal
NVDA   Stage C fail (manipülasyon şüphesi)
TSLA   Stage C fail (yönetim kalitesi)
```

**Ama:** 2015-2025 arası bu 7 şirket toplamda S&P 500 getirisini 3-4 kat aştı. Eğer sistemimiz "pahalı" dediğinde gerçekten **pahalı olsalardı**, bu getiri mümkün olamazdı. Demek ki:

> Ya bu şirketler pahalıydı ve sadece şanslıydılar, ya da "ucuzluk" tanımımız yanlış.

Tek bir döneme bakıp "şans" demek kolay. Ama aynı desen MAG7 dışında da görülür:
- Costco 2005-2025: triangle MoS sürekli negatif, getiri ~%15/yıl
- Moody's, Visa, Mastercard: sürekli "pahalı", sürekli kazandırmış
- LVMH, Ferrari, Hermes: aynı hikaye

Bu artık tek seferlik anomali değil — **sistemik bir hata** işareti.

---

## 4. Neden ekonomi değişti? — 1930 vs 2020

Graham'ın sistemini tasarladığı dönem (1930-1960):
- Ekonominin motoru **fabrika ve envanter**.
- Büyük şirketler: çelik (US Steel), demiryolu, tekstil, otomobil.
- "Kitap değeri" (yani bilançoda duran varlıkların toplamı) gerçek değerin iyi bir yaklaşımıydı — çünkü değer somut şeylerdi (ekipman, bina, stok).
- Büyümek için ciddi yatırım gerekiyordu. Yüksek ROE'li şirket bile her yeni $1 satış için $0.50+ sermaye harcamak zorundaydı (sermaye-yoğun).
- Düşük P/E + düşük P/B = güvenli bahis — çünkü bilanço "korunak" gibiydi.

Bugünün ekonomisi (2000-2025):
- Motor: **yazılım, marka, ağ etkisi, veri**.
- Büyük şirketler: MSFT, Apple, Google, Visa, Nike.
- Microsoft 1997'de R&D'ye $2.5B harcadı. Bugün yılda $30B+ harcıyor. Bu harcamanın %99'u bilançoya "varlık" olarak girmez — anında "gider" yazılır. Yani MSFT'in kitap değerinde görünmez **ama gerçek değer üretir**: Office, Azure, GitHub, Copilot.
- Asset-light iş modeli: Visa yeni bir kart için $10 maliyet, yıllık $500 fee kazanıyor. Bunu büyütmek için neredeyse sermaye gerekmez.
- Sonuç: **kitap değeri gerçeği yansıtmaz hale geldi.** P/B oranı yanıltıcı.

**Somut örnek:** Microsoft 2024 verileriyle
- Piyasa değeri: ~$3 trilyon
- Kitap değeri: ~$250 milyar
- P/B = 12× (Graham'a göre aşırı pahalı, "kesin alma")
- Ama: ROIC %30+, yıllık FCF $70B+, 20 yıldır ROIC stabil
- Her yıl karın %60'ını tekrar yatırıyor, her yıl ROIC düşmüyor → compounder imzası

Graham'ın sistemi MSFT'i reddeder. Reddeden yatırımcı son 20 yılda 20× paradan olur.

---

## 5. Akademik kanıt: Value factor "öldü mü"?

Akademik literatürde de aynı soru dönüyor.

### Klasik value premium
Fama-French 1992 paper'ına göre, 1927-1990 arası "düşük P/B" hisseleri (value) "yüksek P/B" hisselerinden (growth) yıllık ~%4 daha fazla kazandırdı. Bu "value premium" on yıllarca kabul gördü.

### 2008-2022: iniş
Pek çok araştırma (AQR, Research Affiliates, Damodaran) aynı sonucu veriyor: **2008 sonrası value premium çöktü.** Pure value stratejiler 10-15 yıl boyunca S&P 500'ün altında getirdi.

Birkaç olası açıklama:
- **Yapısal ekonomi değişimi** (yukarıdaki intangibles argümanı)
- **Düşük faiz** → büyüme hisselerinin gelecekteki kazançları yüksek bugünkü değerde görünür
- **Value factor kalabalıklaşması** — strateji overcrowded oldu, getiri eridi
- **P/B metriğinin eskimesi** — ölçü aleti bozuldu, varlık sınıfı değil

### Ama profitability ve quality premiumları ayakta
Aynı dönemde:
- **Novy-Marx (2013)**: Gross Profits / Assets, value factor'dan daha güçlü ve pozitif.
- **Asness / Frazzini / Pedersen — QMJ (2019)**: Quality factor (karlı + stabil + iyi yönetilen şirketler) pozitif prim üretmeye devam etti.
- **Mauboussin**: ROIC persistence ile filtreledğinde, classic value tekrar işe yarıyor.

Demek ki "ucuzluk **tek başına**" yetersiz hale geldi. **"Ucuzluk + kalite"** çalışmaya devam ediyor. Kalite parametresini kendi sistemimize düzgün entegre etmiyorsak, MAG7'leri kaçırıyoruz.

---

## 6. Neden kendi sistemimiz MAG7'yi kaçırıyor — teknik açıdan

Triangle MoS'u düşündükçe, mevcut formülün üç sorunu netleşiyor:

### Sorun 1 — DCF zaafı: terminal value ve büyüme çarpıtması
DCF'te "terminal value" (10. yıldan sonrası) genellikle toplam değerin %60-80'ini oluşturur. Bizim DCF'mizde terminal büyüme varsayılanı %2-3 civarı (enflasyon gibi). Bu **compounder için absürt düşük**. MSFT'in terminal büyümesi %5-7 olsa DCF değeri ikiye katlanır.

Yani: sistem **"herkes ortalama olacak"** varsaydığı için compounder'ları cezalandırıyor.

### Sorun 2 — Relative valuation "sektör" kavramı yetersiz
GOOGL'u "Communication Services" sektör medyanıyla kıyasladığımızda, o sektörde geleneksel medya şirketleri de var (Disney, Netflix, vs.). GOOGL'un ekonomi dinamiği onlara benzemiyor — ama kıyas onları karşılaştırıyor.

### Sorun 3 — Liquidation value intangible'ları görmez
"Tasfiye değeri" muhasebedeki varlıklar üzerinden hesaplanır. MSFT'i tasfiye etsen Office ve Azure'un brand value'sunu kaybedersin — ama onları satsan $1 trilyon ederler. Liquidation value sıfıra yakın bir "taban" verir ama gerçek taban çok yukarıda.

Üçü birleşince: triangle median **sistematik olarak compounder değerini düşük hesaplar**.

---

## 7. Çıkış yolu — araştırma hipotezleri

Buraya kadar söylediklerimizin özeti:
- MoS hesaplamamız 1930 mantığı, 2025 şirketi değerlendiremiyor
- Akademik literatür "pure value öldü, quality+value yaşıyor" diyor
- Pratisyenler (Buffett sonrası kuşak) compounder'ları ayrı bir çerçeveyle değerlendiriyor

**Test edeceğimiz 4 ana alternatif "ucuzluk" çerçevesi:**

1. **Novy-Marx — Profitability-Adjusted Cheapness**
   Ham P/E yerine, gross profitability ile ağırlıklandırılmış earnings yield. "Karlı olanların düşük fiyatı gerçekten ucuzdur."

2. **QMJ (Asness / AQR) — Quality + Value composite**
   Value skoru + Quality skoru = tek bir composite. Değer tuzaklarını quality ile eler.

3. **Mauboussin — ROIC-Adjusted DCF**
   Terminal ROIC varsayımını, tarihsel ROIC persistence base rate ile yerine koy. Compounder'a daha adil bir DCF.

4. **Reverse DCF — Expectations Investing**
   Mevcut fiyat hangi büyümeyi ima ediyor? Bu büyüme base rate ile uyumlu mu? Uyumsuzsa → ya çok ucuz ya çok pahalı.

5. (**Bonus**) **Owner's Earnings × ROCE — Terry Smith tarzı**
   Fundsmith'in kamuya açıklanmış yöntemi. Sadece FCF yield bakmak değil, FCF yield × ROCE = tek sayı.

Her birini sonraki dokümanlarda (02-06) detaylı işleyeceğiz. Sonra 07'de test edilebilir hipotezlere indirgeyip Faz 2'ye gireceğiz.

---

## 8. Bu araştırmanın bana söyleyeceği üç şey

Bu araştırmayı bitirdiğimde şunlardan birini söyleyeceğim:

**A — Net kazanan var:**
"X metriği son 10 yılda tüm rejimlerde (bull, bear, growth, value) mevcut triangle MoS'tan daha iyi performans gösterdi. Implement edelim."

**B — Nüanslı değişim:**
"Hiçbir tek metrik kesin kazanan değil, ama X + Y ensemble + kategoriye göre farklı ağırlık en iyi sonuç veriyor. Daha sofistike bir spec lazım."

**C — Mevcut sistem aslında iyi:**
"Test ettiğim hiçbir modern alternatif, mevcut triangle MoS'u açık farkla yenmedi. MAG7 gerçekten pahalı olabilir — veya ucuzluk dışında başka bir filtrede sorun var (ör. quality weighting)."

Üçü de meşru çıktılar. Veriye bakmadan karar vermeyeceğiz.

---

**Sonraki adım:** [02_novy_marx.md](02_novy_marx.md) — Profitability factor: gross profit-to-assets yatırım için neden value'dan daha iyi bir çıpa?
