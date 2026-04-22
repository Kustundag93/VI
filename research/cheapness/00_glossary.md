# Sözlük — Sıfırdan Finansal Terimler

Bu belgeyi araştırma sırasında başucunda tut. Bir terim karşına çıktığında buraya bak. Terimleri **gruplara** ayırdım: önce bilmen gereken en temel kavramlar, sonra iş karlılığı ölçüleri, sonra "fiyat vs değer" oranları, sonra akademik jargon.

> Felsefi çıpa: **"Fiyat, ödediğindir. Değer, aldığındır."** — Warren Buffett, 2008 mektubu. Tüm bu sözlük bu ikisinin arasındaki farkı anlamaya dair.

---

## 1. En temel kavramlar — bir hisse almak ne demek?

### Hisse (Stock / Share)
Bir şirketin ortaklığının en küçük birimi. 1 Apple hissesi aldığında Apple'ın yaklaşık 1/15,000,000,000'una sahip olursun. Payın kadar: (a) gelecekteki karlardan pay alma hakkı, (b) şirketi tasfiye etmeye gidersen varlıklardan pay alma hakkı, (c) oy hakkı.

### Fiyat (Price)
Borsada o hissenin o an el değiştirdiği tutar. Her saniye değişir. Arz/talep, haberler, duygu. **Fiyat her zaman bellidir — Bloomberg'e bakarsın, öğrenirsin.**

### Değer (Value / Intrinsic Value)
Şirketin gerçek ekonomik karşılığı. Gelecekte üretebileceği tüm nakit akışlarının bugünkü karşılığının toplamı. **Değer hiçbir zaman net değildir — tahmin edersin.** Farklı yatırımcılar aynı şirket için farklı değerler bulur; bu normaldir.

### Fiyat vs Değer ayrımı (kritik)
Bu ayrım tüm value investing'in temelidir:
- Piyasa bazen duygusal — fiyatı değerin çok altına veya üstüne çeker.
- Bir value yatırımcı, değeri hesaplar ve fiyat yeterince altındayken alır.
- Fiyat = değer olduğunda kimse para kazanmaz. Para **farktan** gelir.

### Margin of Safety (Güvenlik Marjı / MoS)
Benjamin Graham'ın icat ettiği kavram (1934). "Değerim yanlış olabilir, o yüzden fiyat değerin yeterince altında olsun — ben bile yanılsam para kaybetmeyeyim."

Formül: `MoS = (Değer − Fiyat) / Değer`

- MoS = 0.40 → fiyat değerin %60'ı, %40 güvenlik marjı var. Graham'a göre alınır.
- MoS = 0 → fiyat tam değerinde, risk/ödül dengede.
- MoS = −0.50 → fiyat değerin %150'si, şirket **değerinden %50 pahalı**. Graham'a göre satılır.

Bizim mevcut sistemimizde MAG7 hisselerinin çoğunun MoS'u **negatif** çıktı — yani mevcut hesaba göre hepsi "pahalı". Bu araştırma bu hesabın doğru olup olmadığını sorguluyor.

---

## 2. Kar ve nakit akışı metrikleri — şirket ne kazanıyor?

Bir şirketin "ne kazandığı" tek rakam değildir. Farklı tanımlar, farklı seviyelerde karlılığı ölçer. Aşağı inildikçe "ne kaldı" netleşir.

### Revenue (Hasılat / Satış)
Şirketin bir yılda müşterilerinden aldığı toplam para. Her şeyin tepesi. "Top line."

### COGS (Cost of Goods Sold — Satılan Malın Maliyeti)
Ürünü yapmak için direkt harcanan (hammadde, fabrika işçisi). Satış - COGS = **Gross Profit**.

### Gross Profit (Brüt Kar)
`Revenue − COGS`. Ürünün kendisinden ne kadar marj çıktığı. **Novy-Marx'ın 2013 paper'ında bu rakam öne çıkacak** — spoiler: bu satırdaki karlılık, alt satır net kardan daha güvenilir bir "ucuzluk" göstergesi olabilir.

### Operating Expenses (Faaliyet Giderleri — OpEx)
Satış yapmak için gereken diğer giderler: pazarlama, ar-ge, yönetim maaşları, ofis kirası.

### EBIT (Earnings Before Interest and Tax — Faiz ve Vergi Öncesi Kar)
`Revenue − COGS − OpEx`. Şirketin **işletme faaliyetinden** kazandığı. Borcu olan veya olmayan şirketleri adil karşılaştırmak için kullanılır (faiz giderini hariç tuttuğu için).

### EBITDA (EBIT + Depreciation + Amortization)
EBIT'e **nakit olmayan amortisman giderleri** eklenmiş hali. "Amortisman" = bir fabrikanın/ekipmanın her yıl değerinin biraz düşmesi, muhasebede gider yazılır ama aslında o yıl para çıkmaz. EBITDA "kaba nakit" gibi bir sinyal. **Buffett sevmez** — "depreciation is a real cost" derdi — çünkü ekipman gerçekten yıpranır, bir gün yenilenmesi gerekir.

### Net Income (Net Kar — Bottom Line)
`EBIT − Faiz − Vergi`. Şirketin yıllık sonunda hissedarlara kalan karı. Buradan temettü dağıtılabilir veya reinvestment yapılabilir.

### Free Cash Flow (FCF — Serbest Nakit Akışı)
Şirketten bir yılda çıkan **gerçek** nakit. Net kardan muhasebe oyunlarını temizler:
- İşletme nakit akışı (CFO) − sermaye harcaması (CapEx) = FCF
- "Büyümeyi finanse ettikten sonra hissedara kalan para"
- **Net kardan daha zor manipüle edilir** çünkü nakittir — ya banka hesabında vardır ya yoktur.

### Owner Earnings (Sahip Kazancı)
Buffett'ın kendi tanımı (1986 mektubu):
`Net Income + Amortizasyon − Maintenance CapEx − Working Capital değişimi`

"Eğer işletmeyi bu hızda sürdürmek için ne kadar yatırım şart? Bunu çıkar, kalanı gerçek sahip kazancı." FCF'nin biraz daha titizi.

---

## 3. Karlılık oranları — şirket sermayesini ne kadar verimli kullanıyor?

Bir şirket yılda $10M kar yapıyorsa bu iyi mi kötü mü? Cevap: kaç dolar sermayeyle kazanıyor?
- $100M sermayeyle $10M = %10 → orta
- $30M sermayeyle $10M = %33 → mükemmel

Dolayısıyla karlılığı **oran** olarak ölçmek lazım:

### ROE (Return on Equity — Özkaynak Karlılığı)
`Net Income / Shareholder Equity`. Şirket, hissedar özkaynağının her 1 dolarından kaç sent kar üretiyor?
**Dikkat:** borç alan şirkette ROE suni şişer (kaldıraç etkisi). Bu yüzden Buffett ve Munger ROE'yi tek başına sevmez.

### ROIC (Return on Invested Capital — Yatırılan Sermaye Karlılığı)
`NOPAT / (Equity + Debt − Cash)`. Borç + özkaynak toplamının her 1 dolarından kaç sent kar.
- NOPAT = Net Operating Profit After Tax = EBIT × (1−tax rate)
- **Kaldıraçtan bağımsız** — dürüst karlılık ölçüsü.
- **Mauboussin'in temel metriği.** "ROIC > WACC olan süre kadar değer yaratılır."

### ROCE (Return on Capital Employed)
`EBIT / Capital Employed`. ROIC'e çok yakın, sadece vergi öncesi bakar. Terry Smith'in sevdiği metrik.

### ROA (Return on Assets)
`Net Income / Total Assets`. Varlıkların her 1 dolarından ne üretiyor. Banka ve sermaye-yoğun işletmeler için kullanışlı.

### Gross Profitability (Gross Profits-to-Assets — GPA)
`Gross Profit / Total Assets`. Novy-Marx'ın 2013'te öne çıkardığı oran. "Üst satır karlılığını varlık tabanına oranla." Net kardan daha zor manipüle edilir, daha az gürültülüdür.

### WACC (Weighted Average Cost of Capital)
Şirketin **sermaye maliyeti**. Hem özkaynak hem borçla finanse oluyorsa, ikisinin ağırlıklı ortalaması.
- Özkaynak maliyeti: hisse sahipleri bu riski almak için ne getiri bekler? (CAPM: risk-free rate + beta × ERP)
- Borç maliyeti: bankadan faiz × (1−tax rate)
- **ROIC > WACC** ise şirket değer yaratıyor.
- **ROIC < WACC** ise şirket sermayeyi imha ediyor (satışlar büyüyor bile olsa!).

### ROIC−WACC "Spread"
Şirketin yarattığı değerin motoru. Geniş spread × uzun süre × reinvestment = compounder.

---

## 4. "Ucuzluk" metrikleri — piyasa fiyatı ne kadar değerin üstünde/altında?

### P/E (Price/Earnings — Fiyat/Kazanç oranı)
`Fiyat / Hisse başına net kar`. En popüler ucuzluk metriği.
- 15× P/E = "bu şirket 15 yıl boyunca bu karı tekrarlarsa ben paramı geri alırım" düşüncesi.
- Dikkat: **büyüyen şirketlerde yanıltıcı**. %15 büyüyen şirket 25× P/E'de 15 yılda paranı 4-5 katlayabilir; %0 büyüyen şirket 10× P/E'de sadece geri verir.

### Forward P/E
Geçen yılın karı yerine önümüzdeki yılın tahminini kullanır. Analist tahminine dayanır, gürültülü.

### Shiller P/E (CAPE — Cyclically Adjusted P/E)
Robert Shiller'in metriği. Son 10 yılın enflasyon-düzeltilmiş kar ortalamasını kullanır. Tek yılın konjonktürel etkisini siler. **Piyasa seviyesi analizinde** çok kullanılır.

### P/B (Price/Book — Fiyat/Defter Değeri)
`Fiyat / Hisse başı defter değeri`. "Bu şirket bugün tasfiye olsa hissedara ne kalır?"
- Graham'ın zamanında çok iyi işe yaradı — şirketler fabrika+envanterle doluydu, kitap değeri gerçeği yansıtırdı.
- **Bugün bozuldu** — marka, yazılım, R&D, ağ etkisi bilançoda görünmez. MSFT'in kitap değeri $250B; gerçek değeri $3T. Fark = intangibles.

### EV/EBIT (Enterprise Value / EBIT)
`(Piyasa değeri + Borç − Nakit) / EBIT`. **Sermaye yapısından bağımsız** ucuzluk. İki şirket aynı işi yapıyorsa ve biri borçluyla biri nakitle finanse ediyorsa, EV/EBIT'leri aynı çıkar. P/E'den daha dürüst.

### Earnings Yield (Kazanç Getirisi)
`1 / (P/E)` veya `Net Income / Market Cap`. P/E'nin tersi. Yüzde olarak okunur.
- 20× P/E → %5 earnings yield. "$100 yatırırsam yıllık $5 kazanç üretir."
- **Bond yield ile kıyaslamak kolay** — 10-yıllık tahvil %4.5 veriyorsa, %5 earnings yield'li şirket tahvilden biraz daha iyi. Eğer şirket büyüyorsa çok daha iyi.

### FCF Yield (Serbest Nakit Getirisi)
`FCF / Market Cap`. Earnings yield'in nakit versiyonu. Daha güvenilir.

### Owner Earnings Yield
`Owner Earnings / Market Cap`. Buffett'ın kendi cheapness tanımı.

### EV/EBITDA
`EV / EBITDA`. Buffett sevmez (amortismanı çıkardığı için), ama özel sermaye (private equity) dünyasında standart.

### PEG (P/E to Growth)
`P/E / büyüme oranı (%)`. Peter Lynch'in metriği. Büyümeyi içeriye alır. 20× P/E %20 büyüyorsa PEG = 1 (adil); %10 büyüyorsa PEG = 2 (pahalı).

---

## 5. Compounder ve moat terminolojisi

### Compounder
Uzun süre yüksek ROIC'i sürdürebilen, kazandığını tekrar yatırıma dönüştürerek büyümeye devam eden şirket. Matematiksel olarak:
- Yıllık getiri ≈ ROIC × reinvestment rate (yıl başına)
- %30 ROIC × %70 reinvestment → %21 yıllık equity compounding

Örnekler: Visa, Mastercard, Microsoft (son 10Y), Moody's, Costco.

### Moat (Ekonomik Hendek)
Buffett'ın metaforu. Şirketin yüksek ROIC'ini koruyan yapısal avantaj. Ana tipler:
- **Marka (intangible assets):** Coca-Cola, LVMH
- **Switching cost (geçiş maliyeti):** Microsoft Office, Oracle, Salesforce
- **Network effect (ağ etkisi):** Visa, Facebook, LinkedIn
- **Cost advantage:** Walmart, Costco, Amazon
- **Efficient scale:** rekabetin doğal sınırı olan pazarlar (pipeline'lar, borsalar)

Moat testi = şirket 10 yıl önce neredeydi, 10 yıl sonra nerede? ROIC stabil kalmış mı?

### Reinvestment Rate (Yeniden Yatırım Oranı)
`(1 − temettü payout ratio)`. Kazancın ne kadarı şirkette kalıp büyümeye gidiyor.
- Temettü verenler: düşük reinvestment
- Büyüme şirketleri: yüksek reinvestment
- **Akre'nin "three-legged stool"**: yüksek ROE + yüksek reinvestment + iyi yönetim. Üçü bir arada compounder demektir.

### Value Trap (Değer Tuzağı)
Ucuz görünen ama aslında değerini eritmekte olan hisse.
- Düşük P/E + düşen ROE → tuzak
- Örnek: 2010'larda enerji şirketleri ucuzdu, daha ucuz oldular; 2000'lerin gazete şirketleri; Kodak.
- "Ucuzluk" tek başına yeterli değil, **ROIC'in korunduğunu** da görmek lazım.

### Growth Trap (Büyüme Tuzağı)
Büyüyor görünen ama ROIC'siz büyüyen şirket.
- Büyüme iyi görünür, ama ROIC < WACC ise her satılan doların değeri şirketten çıkar.
- Örnek: 1999 dot-com, WeWork, bazı SaaS şirketleri.

---

## 6. Akademik faktör yatırım jargonu

### Factor (Faktör)
Hisse getirilerini açıklayan ortak bir değişken. Akademisyenler faktör modelleri kurar:
- Fama-French 3 faktör (1992): piyasa, büyüklük, value
- Fama-French 5 faktör (2015): + profitability + investment
- Carhart 4 faktör: + momentum
- AQR: + quality

Bir faktöre "prim" atfetmek = tarihsel olarak o faktör piyasadan daha fazla kazandırmış demek.

### Value Factor (Value Faktörü)
Klasik tanım: düşük P/B'li hisseler. Fama ve French'in 1992'deki "value premium" iddiası. Ama 2008-2022 arası **bu faktör sıfır veya negatif getiriydi** — tartışmalı hale geldi.

### Quality Factor
Yüksek profitability + stabil earnings + düşük kaldıraç. Asness/Frazzini/Pedersen (2019) QMJ paper'ında formalleştirildi. **2000 sonrasında value'dan daha güçlü.**

### Momentum Factor
Son 6-12 ayda yükselen hisseler yükselmeye devam eder eğilimi. Behavioral finance bulgusu. Value + momentum negatif korele — portföyde beraber kullanmak diversifiye eder.

### Premium (Prim)
Bir faktöre yatırım yapanın piyasanın üstünde kazandığı getiri. Örnek: 1927-2020 arası value premium ~%3-4/yıl (ama dönemlere göre çok değişken).

### Decile / Quintile
Veriyi 10 veya 5 eşit parçaya bölme. Akademik çalışmalarda "top decile" ve "bottom decile" karşılaştırması klasiktir: "En ucuz %10 vs en pahalı %10 yıllık kaç bps fark?"

### Forward Return
"Bu tarihte alıp X ay/yıl sonra satarsam kaç kazanırım?" sorusu. Backtest'in birincil çıktısı.

### IR (Information Ratio)
`Excess return / Tracking error`. Bir stratejinin benchmark'a göre getirisinin riske göre kalitesi. >0.5 iyi, >1.0 çok iyi.

### Hit Rate (İsabet Oranı)
Pozitif getirili pozisyonların yüzdesi. %55 bile iyi bir strateji olabilir (eğer kazançlar kayıplardan büyükse).

### Base Rate (Baz Oran)
Bir olay tarihsel olarak ne sıklıkta gerçekleşmiş. Mauboussin'in en sevdiği kavram: "Bu şirket %30 büyüyecek" diyorsun, ama tarihsel olarak $10B gelir üzeri şirketlerin %95'i 5 yıl boyunca %15'ten fazla büyüyememiş. Base rate'ine bakmadan tahmin yapma.

### Reverse DCF
Normal DCF: büyümeyi tahmin et, bugünkü değeri hesapla.
Reverse DCF: bugünkü fiyatı al, "hangi büyüme bu fiyatı haklı çıkarır?" sor. Bulduğun rakamı base rate ile karşılaştır. Eğer piyasa beklentisi achievable değilse, hisse pahalı.

---

## 7. Bizim kod tabanımızdaki terimler

### Triangle MoS
Bizim mevcut "ucuzluk" hesabımız:
1. DCF per share değeri
2. Relative valuation (P/E × sektör median)
3. Liquidation value (asset-based floor)
Üçünün medyanı = "triangle median". MoS = (triangle − price) / triangle.

### Stage A / B / C
Layer 1 filtre pipeline'ımız:
- **Stage A:** hard filter — Piotroski ≥ threshold, ROIC > WACC, CFO/NI sağlıklı, ciddi red flag yok
- **Stage B:** 5-dimensional composite skor — ucuzluk, kalite, finansal sağlık, momentum, anti-trap
- **Stage C:** anti-trap kapısı — Beneish M-score, yönetim kalitesi, red flag

### Piotroski F-Score
9-soruluk bir finansal sağlık skoru (Joseph Piotroski, 2000). 0-9 arası. 8-9 = sağlıklı. Stage A eşiğimiz 5.

### Beneish M-Score
8-değişkenli muhasebe manipülasyon modeli (Messod Beneish, 1999). `M > -1.78` = manipülasyon riski bayrağı. NVDA bu yüzden elendi.

### Red Flag Count
Bizim management modülümüzün sayım sistemi. Exec değişimi, auditor change, DSO artışı, inventory artışı, Beneish flag → her biri 1 puan. 3+ = concerning.

---

Bu sözlük 7 gruptan oluştu. Okurken her grup kendi başına anlaşılır, ama gerçek kavrayış **gruplar arası ilişkiyi** görmekle gelir:
- Fiyat vs Değer (1)
- Değer = gelecekteki nakit akışı (2)
- Nakit akışı kalitesi = ROIC × reinvestment (3)
- Ucuzluk = fiyat'ın bu akışa oranı (4)
- Compounder = uzun vadeli yüksek ROIC + reinvestment (5)
- Akademi bu resmi faktörler üzerinden modeller (6)
- Bizim kod ise bir tür triangle MoS üzerinden skorluyor (7) — ve bu skorun modern şirketlerde yetersiz kaldığını test etmek üzereyiz.
