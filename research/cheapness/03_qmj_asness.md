# 03 — QMJ: Quality Minus Junk (Asness / Frazzini / Pedersen)

Bu doküman, Novy-Marx'ın [profitability bulgusunu](02_novy_marx.md) genişleten ve bugünkü "quality factor" akımının temelini atan çalışmayı ele alır: **"Quality Minus Junk"** (AQR, 2013 working paper, Review of Accounting Studies 2019).

QMJ Türkçe tam çevirisiyle: **"Kalite Eksi Çöp"**. Yani "kaliteli şirketlere uzun, kalitesiz ('çöp') şirketlere kısa pozisyon alan bir strateji, sistematik olarak para kazandırır" iddiası.

---

## 1. Kim yazdı?

Üç isim de AQR Capital Management'tan (dünyanın en büyük quant hedge fonlarından):

- **Clifford (Cliff) Asness** — AQR kurucusu. Fama-French geleneğinden gelen, Chicago PhD. Quantitative value investing'in modern pratiği ve savunucusu. "Value ölmedi, size yanlış ölçüyorsunuz" diyen sesin başında.
- **Andrea Frazzini** — AQR'ın baş araştırmacısı. "Betting Against Beta" ve diğer factor paper'larının yazarı.
- **Lasse Pedersen** — NYU Stern profesörü, "Efficiently Inefficient" kitabının yazarı. Likidite ve mikroyapı uzmanı.

Paper 2013'te working paper olarak çıktı, 2019'da hakemli dergide yayınlandı. Arada 6 yıl boyunca revize edildi — o yüzden bulguları güçlüdür.

---

## 2. Temel iddia: "Quality" fiyatlı bir faktör

Klasik finans modelleri şu faktörleri kabul eder:
- **Piyasa** (CAPM, Sharpe 1964)
- **Size** (küçük şirketler büyüklerden daha fazla kazandırır — Fama-French 1992)
- **Value** (düşük P/B, yüksek B/M — Fama-French 1992)
- **Momentum** (Jegadeesh-Titman 1993, Carhart 1997)
- **Profitability** (Novy-Marx 2013, Fama-French 2015)

Asness/Frazzini/Pedersen'in iddiası: bunların hiçbiri tek başına **"kalite"**yi tam yakalamaz. Quality daha geniş bir kavramdır ve **kendi başına fiyatlı bir risk primi** üretir.

Daha açık söylersek: "bir yatırımcının yüksek-kalite hisselere sahip olmak için düşük-kalite ("junk") hisselere göre ödediği fazladan fiyat, uzun vadede **yeterince** değil — yüksek kalite hisseler **olması gerekenden ucuz fiyatlanıyor**."

### Paper'ın slogan cümlesi
> *"Investors pay some premium for quality, but not enough — so quality stocks offer higher risk-adjusted returns than junk stocks."*

Bu bulgu, **"efficient market hypothesis"**nin (piyasalar tüm bilgileri fiyatlar) bir başka darbesi. Piyasa quality'yi sistematik olarak yetersiz fiyatlıyor.

---

## 3. Quality nasıl tanımlanıyor? — Dört ayak

QMJ paper'ının en önemli katkısı, **"quality"**nin ölçülebilir bir formülü. Dört alt-bileşen ortalamalıyor:

### 3.1 Profitability (Karlılık) — Novy-Marx'ın genişletilmiş hali
Sekiz alt-metrik:
1. **Gross profits / assets** (Novy-Marx'ın GPA'sı)
2. **Return on equity (ROE)** — net kar / özkaynak
3. **Return on assets (ROA)** — net kar / toplam varlık
4. **Cash flow / assets** — operasyonel nakit / varlık
5. **Gross margin** — gross profit / revenue
6. **Accruals düşüklüğü** — düşük tahakkuk (accruals) karlılık = daha güvenilir kazanç
7. **EBITDA margin**
8. Başka bir accrual quality proxy

Her şirket her metrikte z-score alır, sekiz z-score'un ortalaması **profitability skorudur**.

**Neden sekiz metrik?** Tek metrik gürültülü. Farklı karlılık açılarının ortalaması, daha stabil bir "gerçek karlılık" sinyali verir.

### 3.2 Growth (Büyüme) — ama "revenue growth" değil
Bu kısım kritik: Asness ve ekibi, **karlılığın büyümesine** bakıyor, top-line büyümeye değil.
- Gross profits'in 5 yıllık büyümesi
- ROE'nin 5 yıllık trendi
- EBITDA margin'in stabilitesi

**Revenue büyümesi ≠ kalite.** Bir şirket revenue'da patlasa bile ROE düşüyorsa, sermayeyi verimsiz kullanıyor demektir.

### 3.3 Safety (Güvenlik) — düşük risk, stabil iş
Dört alt-metrik:
1. **Düşük beta** (piyasa volatilitesine düşük duyarlılık)
2. **Düşük leverage** (borçlanma oranı)
3. **Düşük earnings volatilitesi** (karın istikrarı)
4. **Düşük bankruptcy risk** (Altman Z-score tarzı)

**"Safety" kalite'nin bileşenidir** çünkü safe bir şirket (düşük borç, stabil kar) kötü zamanlarda ayakta kalır — uzun vadeli compounding için zorunlu.

### 3.4 Payout (Dağıtım) — kötü sermaye tahsisinin önlenmesi
Üç alt-metrik:
1. **Net equity issuance** (tersi) — hisse satışı az, buyback çok olmalı
2. **Net debt issuance** (tersi) — borç azalıyor olmalı
3. **Payout ratio** — temettü + buyback iyi seviyede

**Kritik nokta:** Tüm karı kendine tutan bir şirket reinvest ediyor olabilir (pozitif) VEYA kötü akuizisyonlar yapıyor olabilir (negatif). Paper, "para iadesi yapan şirketlerin kalitesi daha yüksek" sonucuna varıyor — ama bu nüanslı: yüksek ROIC'li şirketin reinvest etmesi kalitenin dostudur.

### Skor formülü
```
Quality = mean(z(profitability), z(growth), z(safety), z(payout))
```

Her alt-bileşen universe genelinde z-score'a çevriliyor (ortalama 0, standart sapma 1), sonra dörtlü ortalama alınıyor. Bu final quality skoru.

---

## 4. Ana empirik bulgular

1956-2017 arası ABD datası + 24 ülke data:

### Bulgu 1 — Quality ayrı bir prim üretir
- Top-quintile quality − bottom-quintile quality (QMJ portföyü)
- **Yıllık ~%4-5 risk-adjusted spread** (ABD'de)
- Bu prim Fama-French 3-5 faktör modelleri ile kontrol edildiğinde **hala pozitif ve anlamlı**
- 24 ülkenin 23'ünde pozitif — robust bulgu

### Bulgu 2 — QMJ ile Value negatif korele
Bu Novy-Marx'ın bulgusunun genişletilmiş hali:
- Yüksek-kalite şirketler genellikle pahalıdır (yüksek P/B)
- Ucuz (düşük P/B) şirketler genellikle kalitesiz
- **İki faktör negatif korele** → portföyde beraber kullanıldığında diversifiye

### Bulgu 3 — Value + Quality = kuvvetli kombinasyon
Asness'in "QARP" (**Quality at Reasonable Price**) tezi burada doğar:
- Pure value alone: ~%4 alpha/yıl
- Pure quality alone: ~%4 alpha/yıl
- Value + Quality combination: **~%7-8 alpha/yıl**

Yani Novy-Marx'ın "profitability + value" bulgusunun daha geniş hali. Quality, profitability'den daha geniş bir kavram (growth + safety + payout de dahil).

### Bulgu 4 — 2008 sonrası pure value çökerken QMJ yaşadı
2010-2022 arasında pure value stratejiler S&P 500'ün altında getirirken, QMJ pozitif prim üretmeye devam etti. **Bu, "value öldü mü?" tartışmasını bir adım ileri taşıyor**: Value tek başına yetersiz oldu, ama Quality ile kombine edilince hala çalışıyor.

### Bulgu 5 — Flight-to-quality davranışı
Kriz dönemlerinde (2008 GFC, 2020 COVID, 2022 Fed hike) yüksek-quality hisseler **daha az düşer**. Bu da quality'nin neden bir "risk primi" sayılabileceğinin açıklaması — kötü zamanlarda daha iyi performans gösteren pozisyonların iyi zamanlarda biraz düşük getiri beklentisi olur, ama ampirik olarak quality tam tersini yapıyor.

---

## 5. Neden piyasa quality'yi yetersiz fiyatlıyor? — Üç hipotez

Paper sonunda birkaç olası açıklama veriyor:

### H1 — Yavaşlama (slow information diffusion)
Quality multidimensional bir kavram. Piyasanın çoğu yatırımcısı tek metrik bakar (P/E, ROE, vs.). Sekiz alt-metrikten oluşan quality sinyalinin tamamı fiyatlanması zaman alır.

### H2 — Davranışsal (kısa vadeli düşünme)
Yatırımcılar "sexy" büyüme veya "sexy ucuzluk" peşinde. Quality sıkıcı — "Coca-Cola, Johnson & Johnson" tarzı. Sıkıcı şirketler yetersiz sevilir.

### H3 — Yapısal (kurumsal kısıtlar)
Birçok institutional fon benchmark'a yakın kalmak zorunda. Benchmark (S&P 500) market-cap ağırlıklı — yani en büyük şirketlere yakın dururlar. Quality portföyü benchmark'tan sapar, tracking error riski vardır. Bu yüzden quality'ye uzun pozisyon alan fon azdır → yeterli talep yok → fiyat eksik kalır.

---

## 6. Eleştiriler ve zayıf noktalar

### Kaç faktör yeter?
QMJ'in dört alt-bileşeninin her birinin 3-8 alt-metriği var. Toplamda ~20 metrik. **Overfitting riski** var — bu kadar çok değişkeni optimize ederseniz tarihte bir yerde çalışacak bir formül bulursunuz.

Asness bu eleştiriyi kabul ediyor ve paper'da "robustness check" bölümünde tek tek her bileşeni çıkarıp test ediyor. Her alt-bileşen çıkarıldığında bile ana bulgu kalıyor (alpha biraz azalıyor).

### Quality tanımı net değil
"Quality" herkesin farklı tanımlayabildiği kavram. Benjamin Graham, Buffett, Peter Lynch, Terry Smith → hepsi "quality" der ama farklı ölçer. AQR'ın dörtlü tanımı **bir** tanım, doğru tanım olmayabilir.

### Implementation drag
Sekiz alt-metrik her biri ayrı veri noktası. Bazı veri sağlayıcılarında bunlar eksik veya gecikmeli. Büyük universe'lere pratik uygulama zor.

### Dönemsel underperformance
2010-2019 dönemin büyük kısmında QMJ güçlü performed. Ama 2020-21 mega-growth boom'unda kısa süreli underperform etti — çünkü growth/momentum hisseleri (bazıları yüksek-quality, bazıları değil) birlikte patladı.

### Replikasyon: MSCI Quality endeksinin "underperformance"u
MSCI Quality endeksi 2012 kuruldu. Uzun vade performansı benchmark'tan **biraz daha iyi** — ama QMJ'in iddia ettiği kadar dramatik değil. Olası sebep: MSCI basitleştirilmiş quality skoru kullanıyor.

---

## 7. Bizim için ne anlam ifade ediyor?

### Mevcut sistemimizde karşılıklar
Bizim `Stage B` skorlaması aslında QMJ'e benziyor:
- **Kalite skoru** ≈ QMJ'in profitability + growth bileşenleri (Piotroski, ROIC, margin)
- **Finansal sağlık skoru** ≈ QMJ'in safety bileşeni (leverage, FCF, Piotroski)
- **Anti-trap skoru** ≈ QMJ'in payout + accrual quality bileşeni (Beneish)
- **Ucuzluk skoru** = Value (QMJ'den ayrı, zaten o modelde ayrı duruyor)

Eksikler:
1. **Bileşenler arası çarpım/kombinasyon yok.** QMJ-style ensemble'da quality z-score'u value z-score'uyla **kombine** edilmeli, ayrı ayrı ağırlıklandırılmamalı.
2. **"Kalitenin büyümesi" (QMJ growth bileşeni) eksik.** Biz sadece statik kalite ölçüyoruz, kalitenin zaman içinde iyileşmesini/bozulmasını ölçmüyoruz.
3. **"Payout quality" sinyali** eksik. Net equity issuance, buyback trendi, debt trendi bizde sistematik takip edilmiyor.

### Stage B'yi nasıl iyileştirebilir?
QMJ paper'ının içgörüsüyle mevcut Stage B'yi şöyle revize edebiliriz:
- **Ucuzluk × Kalite** çarpım skoru (yumuşak eşik: her ikisi de top-50% olsun)
- **Growth-of-quality** alt-metriği: ROIC 5Y trendi, margin 5Y trendi
- **Payout quality** sinyali: share count azalıyor mu, net debt trendi ne?

Ama somutlaşmadan önce backtest yapmalıyız.

---

## 8. Test edilebilir hipotezler (Faz 2 girdisi)

> **H4 (QMJ core):** S&P 500 universe'ünde 2015-2025 arası, her eval tarihinde basitleştirilmiş QMJ skoru hesaplanan tickerların top-quintile'i, bottom-quintile'den istatistiksel olarak pozitif fark getirir. Beklenti: yıllık ~%2-3 spread (paper'dan daha az — large-cap'te etki zayıflar).

> **H5 (QARP — Quality at Reasonable Price):** "Top-50% QMJ skoru **kesişim** top-50% earnings yield" portföyü, ya pure QMJ top-50%'den ya da pure earnings yield top-50%'den daha yüksek risk-adjusted forward return verir.

> **H6 (Growth of quality):** ROIC'in son 5 yıldaki büyüme trendi pozitif olan şirketler, ROIC trendi düşen şirketlerden yıllık ~%2 daha fazla forward return verir (controlling for static ROIC level).

---

## 9. Test planı — Faz 2

**Adım 1. Veri kontrolü**
Mevcut kodda olanlar:
- ROE, ROA, ROIC, gross margin → ✅ (Piotroski ve moat modülleri hesaplıyor)
- Net equity issuance → ⚠️ share count değişimi `diluted_shares` trendi ile hesaplanabilir
- Net debt issuance → ⚠️ `total_debt` trendi
- Earnings volatility → ⚠️ 5-10Y net income serisi
- Beta → ✅ `betas` tablosu var

**Adım 2. Basitleştirilmiş QMJ skoru**
Paper'ın 20 metriğini **5 temsili metriğe** indir (overfitting önlemi):
```python
def simplified_qmj_score(conn, ticker, eval_date):
    # Profitability
    gpa = gross_profits_to_assets(conn, ticker, eval_date)
    roe_5y_avg = avg_roe_5y(conn, ticker, eval_date)
    
    # Growth (of quality)
    margin_trend = gross_margin_5y_trend(conn, ticker, eval_date)
    
    # Safety
    debt_to_equity = debt_equity_ratio(conn, ticker, eval_date)
    earnings_stability = earnings_volatility_5y_inv(conn, ticker, eval_date)
    
    # Each z-scored against S&P 500 universe
    z_scores = [z(metric, universe) for metric in [gpa, roe_5y_avg, -debt_to_equity, earnings_stability]]
    return mean(z_scores)
```

**Adım 3. Backtest**
- Her quarter QMJ'ye göre quintile yerleştirme
- Top-quintile, bottom-quintile forward 1Y/3Y
- QARP: top-50% QMJ ∩ top-50% earnings yield vs. diğer kombinasyonlar

**Adım 4. Rapor**
- `data/research/cheapness/03_qmj_results.csv`
- `research/cheapness/03_findings.md` → H4/H5/H6 için sonuçlar

---

## 10. Terry Smith'in QARP'ı — pratik örnek

Terry Smith (Fundsmith kurucusu), QMJ'in pratisyen versiyonunu 2010'dan bu yana çalıştırıyor:

> *"Buy good companies. Don't overpay. Do nothing."*

- **"Good companies"** = QMJ'deki quality tarafı. Smith'in metriği: ROCE > %20, gross margin > %40, bilanço temiz, intangible odaklı.
- **"Don't overpay"** = Value tarafı. Smith'in metriği: Free cash flow yield > bond yield.
- **"Do nothing"** = momentum/trading'den kaçın, 10+ yıl hold.

Fundsmith 2010'dan bu yana endeksleri (FTSE, MSCI World, S&P 500) yıllık ~%3-5 üstünde performed. Bu **QMJ'in yaşayan, pratik kanıtı**.

---

## 11. Özet

- **QMJ iddiası:** Quality, piyasada yetersiz fiyatlanan ayrı bir risk primi. 4 alt-bileşen: profitability, growth (of quality), safety, payout.
- **Temel bulgu:** Quality + Value kombinasyonu, her birinin tek başına olduğundan kuvvetli alpha üretir (yıllık ~%7-8 US'te).
- **Bizim için anlamı:** Mevcut Stage B dimension'larını çarpım/kombinasyon olarak yeniden düşünmek; "growth of quality" ve "payout quality" eksik bileşenleri eklemek.
- **Faz 2 testi:** Basitleştirilmiş QMJ skoru, QARP portföy kurulumu, backtest.

---

**Bir sonraki doküman:** [04_mauboussin_roic.md](04_mauboussin_roic.md) — Michael Mauboussin'in ROIC persistence çalışmaları: "yüksek ROIC ne kadar sürebilir, base rate ne söylüyor?"
