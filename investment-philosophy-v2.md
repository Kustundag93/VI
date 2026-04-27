# Yatırım Felsefesi v2

**Tarih:** 2026-04-27
**Durum:** Felsefe taslağı — kullanıcı onayı sonrası canlı.
**Önceki sürüm:** `C:\Users\Kaan\Downloads\investment-philosophy 1.1.md` (devre dışı, referans olarak korunuyor).

---

## 1. Tek Paragrafta Ne Yapıyoruz

S&P 500 evreninde, **fiyatı makul olan**, **sağlam veya sağlamlaşan**, ve **önümüzdeki 6-18 ay içinde tezi doğrulayacak somut bir milestone'u olan** şirketleri buluyoruz. Default eylemimiz **pas geçmek**. Cash bir pozisyondur, her gün trade açma zorunluluğumuz yok. Karar verirken sayıları girdi olarak kullanırız ama yargının yerine geçmesine izin vermeyiz.

---

## 2. Meta Prensipler

Felsefenin altında yatan **dört iç tutarlılık** kuralı:

1. **Sayı yargının yerine geçmez.** Bazı sorular (yönetim kalitesi, iş modeli kalıcılığı) sayıya indirgenemez. Sayıyı yargıyı **beslemek** için kullanırız, **ikame** etmek için değil.

2. **Sebep > Sonuç.** Şirket analizinde "kâr eder mi" değil, "kâr ettiren mekanizma sağlam mı" diye sorarız. Sebepler doğruysa sonuçlar gelir; sonuca bakmak geç olur.

3. **Dinamik > Statik.** Tek bir oranla ("borç yüksek/düşük") karar vermek yerine, "para nereden geliyor, nereye gidiyor, ne kadar sürede kendini ödüyor" şeklinde **proses** olarak bakarız.

4. **Bağlam > Mutlak eşik.** "P/E < 15 ucuz" gibi sabit eşikler kullanmayız. Her metriği **rakipler**, **şirketin kendi geçmişi**, ve **sektörel norm** içinde yorumlarız.

---

## 3. Üç Ana Soru

Her hisse 3 sorunun **üçünden de** geçmeli. Birinde kalırsa **pas geç**.

### SORU 1 — Fiyatı makul mü?

Şirketin **ucuz olması zorunlu değil**, fair fiyat da yeterlidir. Ama "makul" demek için 4 bileşenin tutarlı resim çizmesi gerekir.

#### Bileşen 1.1 — Şirket ne kazanıyor?

"Gelir" tek bir sayı değildir. Her şirket için **çoklu kazanç ölçüsünü birlikte** hesaplarız:

- **Net Income** — defter karı, vergi sonrası
- **Free Cash Flow (FCF)** — gerçekten kasaya giren para, capex sonrası
- **Owner Earnings** — Buffett tanımı: NI + amortisman − bakım capex'i
- **EBIT / Operating Income** — sermaye yapısından bağımsız faaliyet karı
- **Sektörel özel ölçüler:**
  - Banka: Net Interest Income (NII)
  - REIT: Funds From Operations (FFO)
  - Sigorta: Combined Ratio
  - Maden: All-In Sustaining Cost (AISC)

Karar verirken hangisinin **anlamlı** olduğu şirketin doğasına bağlıdır. Tek bir ölçüye indirgemek yerine **çelişkileri soru olarak görürüz**:

- "Net income flat ama FCF büyüyor — niye?"
- "EBIT büyüyor ama net income düşüyor — faiz yükü mü, vergi mi?"

#### Bileşen 1.2 — Kazancının ne kadarını yatırıyor?

**Yatırım = geleceğin gelirini büyütmek için harcanan her şey.** Tanım niyet bazlıdır, muhasebe kategorisi bazlı değildir.

**Yeniden yatırım kovası** (5 kalem):
1. Capex (sabit varlık)
2. R&D (araştırma-geliştirme)
3. Working capital artışı (büyüme için sıkışan para)
4. M&A (satın almalar)
5. Pazarlama / marka inşası

**Capital return kovası** (yatırım sayılmaz, ayrı izlenir):
- Buyback
- Temettü

**Bakım / Büyüme ayrımı:** Capex'in tamamı yatırım değildir. Bakım capex'i ≈ amortisman (heuristic). Geri kalan = büyüme capex'i. Sadece büyüme capex'i "gelirin geleceğini büyütüyor".

#### Bileşen 1.3 — Yatırımın getirisi nedir?

Yatırım yapmak yetmez, **verimli** olması gerekir. Üç ölçüye birlikte bakarız:

- **Payback Period** — Yatırım kaç yılda kendini öder?
- **Incremental ROIC (ROIIC)** — Yeni sermaye ne getiri üretiyor?
- **Reinvestment Yield** — Sürdürülebilir büyüme oranı (yatırım × ROIIC ÷ sermaye)

**Ölçüm temeli:** FCF + Net Income birlikte. İkisi farklı sonuç veriyorsa bu zaten bir uyarıdır.

**Zaman penceresi:** Sektöre göre esnek (default 5 yıl):
- Yazılım / teknoloji: 3 yıl
- Tüketim / perakende: 5 yıl
- Sanayi / sermaye-yoğun: 5-7 yıl
- Petrol / enerji: 7 yıl
- Pharma / biotech: 5 yıl
- Banka / sigorta: 5 yıl

#### Bileşen 1.4 — Rakipler ne yapıyor?

Tek bir şirket vakum içinde değerlendirilemez. Yukarıdaki 3 bileşenin **rakiplerle farkı** sıralamayı belirler.

**Rakip eşleştirmesi pragmatik yaklaşımla yapılır:**

```
"X için peers kim?" sorusu geldiğinde:
  1. WebSearch: "competitors of X" / "comparable companies to X"
  2. İlk 3-5 isim al (tipik finans sitelerinin önerdiği peer set)
  3. O isimlerle finansal kıyas yap (ROIC, marj, büyüme, vb.)
```

Üzerine fazla düşünmeyiz. Peer kim olduğunun **aşırı doğru** olması gerekmiyor — kıyas asıl metriklerle yapılır. Standart finans sitelerinin (Yahoo Finance, Seeking Alpha, MarketChameleon) önerdiği peer set genellikle yeterli.

**Niye manuel tag sistemi değil (önceden planlanmıştı, terk edildi):**

- 3500 manuel tag yargıyı sayıya çevirme operasyonu — felsefe v2'nin meta prensibi "sayı yargının yerine geçmez" ile çelişir
- Hibrit şirketler tek kategoriye sokulamaz
- Tag'ler eskiyor, web fresh

**Peer tanımlama vs peer karşılaştırma ayrımı:**

```
LLM görevi:  Web'den 3-5 peer ismi çek (kısa, hızlı)
Kod görevi:  O peer set ile metrik kıyas (deterministic)
```

LLM kim olduğunu söyler, deterministic kod metrik kıyaslar. Peer setinin %100 doğru olması gerekmiyor — yaklaşık doğru yeterli.

---

### SORU 2 — Şirket sağlam mı, sağlamlaşıyor mu?

İki alt soru içerir.

#### 2A — Şu an sağlam (statik fotoğraf)

**Olmazsa olmaz 3 kriter:**

##### A — Borç durumu

Statik oran eşikleri (Debt/EBITDA, Interest Coverage vb.) **kullanılmaz**. Yerine:

- **Soru 1:** Borç **gelir büyütmek için** mi alındı? (manuel tag — 10-K okuyarak amaç tespit edilir)
- **Soru 2:** Gelirin büyüme hızı, borcun büyüme hızını **geçiyor mu**? (otomatik hesap)

İkisi de evet → borç sağlıklı. Birisi hayır → kırmızı bayrak.

**Borç amaç kategorileri (manuel etiketlenir):**
- Büyüme borcu (yeni fabrika, R&D, büyüme M&A) → meşru
- Savunma borcu (rakip alımı, market koruma) → gri
- Capital return borcu (buyback için borç) → şüpheli
- Yaşam borcu (zarar finansmanı) → kırmızı bayrak
- Default borcu (mevcut borçları çevirme) → kırmızı bayrak

**Sektörel adapter — Banka / Sigorta:**
Bankada "borç" işin ta kendisidir (mevduat = borç, kredi = varlık). Yukarıdaki mantık doğrudan uygulanamaz. Bu sektörler için **alternatif Q2A bileşenleri** kullanılır:
- Banka: Tier 1 Capital Ratio, Net Interest Margin (NIM), Loan-to-Deposit oranı, Loan loss reserves trendi, Non-Performing Loans (NPL) oranı
- Sigorta: Combined Ratio, Reserve adequacy, Investment portfolio kalitesi, Underwriting disiplini

Bu adapter'lerin tam içeriği Layer 2 inşası sırasında detaylandırılacak. Felsefenin omurgası (sebep > sonuç, dinamik > statik, bağlam > mutlak) bu sektörlerde de geçerlidir.

##### F — Gelir çeşitliliği

**Hard rule:** Tek ülkeli şirket → otomatik ret.

**Soft monitoring** (bilgi olarak izlenir, hard kapı değil):
- Müşteri konsantrasyonu (Top 1, Top 5, Top 10)
- Ürün / segment konsantrasyonu
- Müşteri tipi konsantrasyonu (B2B / B2C / B2G)
- Sektörel end-market konsantrasyonu

##### G — Yönetim kalitesi

**6 sinyalin tamamı olmazsa olmaz:**

1. **Sermaye allocation geçmişi** — ROIC trendi, M&A başarısı, hisse geri alım zamanlaması
2. **Hissedar uyumu** — insider ownership %, performansa bağlı maaş, dilution oranı
3. **İletişim kalitesi** — yıllık mektupta hata kabulü, earnings call dürüstlüğü, geçmiş tahminlerin tutması
4. **Operasyonel disiplin** — marj trendi, OPEX kontrolü, working capital yönetimi
5. **Uzun vadeli düşünme** — çeyrek hedeflerinin esiri değil, gerçek yatırım yapıyor
6. **Founder etkisi** (varsa) — kurucu liderliği, aile-kontrolü

**Ölçüm yöntemi:** Manuel okuma (Layer 2'de yapılır):
- Son 10-K (yıllık rapor)
- Proxy statement (CEO maaş yapısı)
- CEO/Chairman shareholder letter
- Son 4 çeyrek earnings call özetleri

**Çıktı:** 1-10 skor + 1 paragraf gerekçe + kırmızı bayraklar listesi.

> **Önemli:** Skor bir araç, gerçeğin kendisi değildir. İyi yönetim çok geniş bir kavramdır — milyonlarca parametresi vardır, formüle sıkıştırılamaz.

#### Soft Uyarı — Marj / Verimlilik (E)

Marj kendi başına olmazsa olmaz değildir, ama **rakiplerden 2x kötüyse uyarı bayrağı** düşer. Bu, "diversifiye-vasat" tuzağına karşı koruma.

#### 2B — Sağlamlaşma potansiyeli (catalyst-driven)

> Şirket şu an sağlam olmayabilir, ama **somut bir catalyst** ile sağlamlaşacaksa yatırım yapılabilir.

**Kabul edilen tip: Tip 2 (Catalyst-driven turnaround)**

- Yatırım ufku: **3-5 yıl genel vizyon**
- Operasyonel test penceresi: **6-18 ay milestone gözlemi**

**Yatırım yapma şartı:**

1. Tezde **3-5 spesifik milestone** tanımlanmış olmalı
2. İlk milestone'a **6-12 ay** içinde ulaşılması bekleniyor
3. Her milestone **gözlemlenebilir** olmalı (örn: "iyi gidiyor olmalı" YOK; "X kontratı açıklanmış olmalı" VAR)

**Çıkış kapısı (giriş tezinde önceden yazılır):**

- Beklenen 3 milestone'dan 2'si öngörülen sürede gerçekleşmediyse → çıkış
- Bir milestone açıkça başarısız olduysa (örn: kontrat iptal) → anında çıkış
- Yeni bilgi tezi temelden bozuyorsa → anında çıkış
- "Bekleyeyim, mutlaka olacak" tuzağına düşmemek için **çıkış tarihi önceden yazılır**

---

### SORU 3 — Neden şimdi?

Önümüzdeki **6-18 ay içinde** teze yönlü gözlemleyebileceğim somut bir milestone var mı?

- Var → **şimdi alım için meşru zaman**
- Yok → zaman daha gelmemiş, beklemeye değer

**Milestone örnekleri:**
- FDA ilaç onayı (tarih bilinen)
- Major müşteri kontratı açıklaması (yönetim sinyalledi)
- Süreç düğümü başarısı (Intel 18A gibi)
- Spin-off / divestiture tamamlanması
- Yönetim değişikliği sonrası ilk strateji açıklaması
- Patent cliff bitişi
- Regülasyon değişikliği (sektörel)

> **Catalyst = yol işareti, son durak değil.** Operasyonel tamamlanma 5-7 yıl sürebilir, ama piyasa **proof point**'lerle yol boyu rerating yapar. Intel örneği: foundry kârlı olmadan stock 4x yapabildi çünkü piyasa yol işaretlerini gördü.

---

## 4. Karar Matrisi (3 sorunun kombinasyonları)

| Q1 (Fiyat) | Q2 (Sağlam/laşacak) | Q3 (Şimdi mi) | Karar |
|---|---|---|---|
| Makul | Sağlam | Var | **AL** — ana hedef profili |
| Makul | Sağlamlaşıyor | Var | **AL** — turnaround fırsatı |
| Makul | Sağlam | Yok | **İZLE** — fiyat ve catalyst yakalanırsa al |
| Makul | Sağlamlaşıyor | Yok | **PAS** — milestone yokken bekleme tuzağı |
| Pahalı | Sağlam | Var | **GRİ** — kalite çok yüksek + catalyst çok güçlü olursa al, yoksa pas. Yargı kapısı |
| Pahalı | Sağlamlaşıyor | Var | **PAS** — pahalı + henüz sağlamlaşmamış + catalyst riski = üçlü risk, bu kombinasyon çok agresif |
| Makul | Sağlam değil | — | **PAS** — Q2 hard gate |
| — | Tek ülkeli | — | **OTOMATIK RET** — F hard rule |

---

## 5. Asla Yapmayacaklarımız

1. **Tek ülkeli şirkete yatırım yapmayacağız.** F hard rule.
2. **Catalyst'siz yatırım yapmayacağız.** "İyi şirket, beklerim" yetersiz.
3. **Hard rule'lardan birini geçemeyen şirkete "ama bence istisna olabilir" demeyeceğiz.** İstisna yok.
4. **Çıkış kapısı yazmadan giriş yapmayacağız.** Tezi yazarken çıkışı da yazarız.
5. **Sayıya yargıyı kestirmeyeceğiz.** Skor düşse bile "ama hisseyi seviyorum" diyemeyiz; skor yüksek olsa bile "ama hisseyi sevmiyorum" diyemeyiz. Skor + yargı = karar.
6. **Hiçbir şirketi körlemesine elemeyeceğiz.** Sektör (banka, sigorta, REIT, utility, vb.) tek başına dışlama gerekçesi değildir. Her şirket 3 ana sorudan geçer; sektörel özel mantıklar gerekiyorsa felsefe **adapter**'lerle genişletilir, sektör tamamen kapsam dışına atılmaz.
7. **Veri bayatsa karar vermeyeceğiz.** 10+ gün eski veriyle alım yapılmaz.
8. **Pas geçtiğimiz kararları da loglayacağız.** Süreç sonuçtan önemlidir; "neden pas geçtim" yargısı ileride değerlidir.

---

## 6. Workflow Notları

### Layer ayrımı

```
Layer 1 — Screening (haftalık, otomatik)
  → 500 şirket → ~30-50 aday
  → Q1 + Q2A için kaba sayısal filtreler
  → G için manuel okuma YAPILMAZ (zaman imkansız)
  → G için kaba quantitative proxy (ROIC trendi, dilution, insider %)
  
Layer 2 — Deep dive (ticker bazlı, manuel)
  → Aday başına saatler
  → G için tam manuel okuma (10-K + proxy + letter + earnings call)
  → Q3 için catalyst tespiti ve milestone yazımı
  → Tezin yazılması (giriş + çıkış kapısı)
  
Layer 3 — Karar (Layer 2 sonucu)
  → Tüm 3 sorunun yeşil olması
  → Pozisyon büyüklüğü (Kelly veya benzeri)
  
Layer 4 — Takip
  → Milestone gözlemi
  → Çıkış kapısı tetikleri
```

### Veri katmanı

**Korunan veri (silinmez):**
- SEC EDGAR 10-Q/10-K filings
- Damodaran sektör verileri
- Fiyat tarihçesi
- FRED makro

**Şüpheli veri (silinecek):**
- Eski DCF sonuçları
- Eski Triangle median
- Eski Stage A/B/C skorları
- Eski Layer 1 sıralamaları

Eski hesap motorları felsefe v2'ye uygun değildi (özellikle DCF patlamaları). Yeniden inşa edilecek.

---

## 7. Belirsizlik anında

Felsefede açık bir cevap yoksa:

1. **3 ana sorudan birine geri dön.** Hangi soruya cevap arıyorum?
2. **Meta prensipleri test et.** Sebep mi, sonuç mu? Statik mi, dinamik mi? Mutlak mı, bağlamsal mı?
3. **"Asla yapmayacaklar" listesinde mi?** Cevap orada olabilir.
4. **Hâlâ belirsizse: pas geç.** Default eylem pas geçmektir.

---

## 8. Bu doküman canlıdır

Felsefe değişebilir, ama değişiklikler **bilinçli** yapılmalı:

- Yeni bir prensip eklemek/çıkarmak için **gerekçe yazılır**
- Geçmiş kararlar yeni felsefeye göre yeniden değerlendirilir
- Doküman sürümlendirilir (v2.1, v2.2 vb.)

> Felsefe yaşar, ama **kapris**le değişmez. Her değişiklik bir öğrenmenin sonucu olmalı.

---

**Son not (revize 2026-04-27):** İlk taslakta peer eşleştirmesi için 7-boyutlu manuel tag sistemi planlanmıştı. MAG 7 ile yapılan pilot sonucu bu yaklaşım terk edildi — 3500 manuel kararla yargıyı sayıya çevirmeye çalışmak felsefenin "sayı yargının yerine geçmez" prensibiyle çelişiyordu. Yeni yaklaşım: peer identification LLM tarafından on-demand yapılır (yukarıda Bileşen 1.4'te detaylı). Pre-computed pilot tag'leri silindi.
