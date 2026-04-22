# 05 — Reverse DCF: Expectations Investing

Bu doküman, DCF'in felsefesini **tersine çevirerek** değerleme yapan çerçeveyi ele alır: Al Rappaport ve Michael Mauboussin'in "Expectations Investing" yaklaşımı. Temel fikir: "Ne kadar etmeli?" sorusunu değil, "**Piyasa zaten ne bekliyor?**" sorusunu sor.

---

## 1. Al Rappaport ve "Shareholder Value"

### Yazarlar
- **Alfred Rappaport** — Northwestern Kellogg School of Management emeritus profesörü. "Creating Shareholder Value" (1986, 1998) kitabıyla **shareholder value maximization** fikrinin ana mimarı. Warren Buffett'ın Berkshire Hathaway mektuplarında ismini zikrettiği az sayıda akademisyen biri.
- **Michael Mauboussin** — [04](04_mauboussin_roic.md)'te tanıtıldı.

### Kitap
- **"Expectations Investing"** — 2001 (1. baskı), 2021 (2. baskı tam yenilenmiş)
- Alt başlık: *"Reading Stock Prices for Better Returns"*

Kitabın çıkış noktası bir soru: **"Bir hisse $X dolar işlem görüyorsa, piyasa o şirketin geleceği hakkında **ne varsaymış olmalı**?"**

---

## 2. Geleneksel DCF'in zayıflığı

Klasik DCF şöyle çalışır:

```
1. Önümüzdeki 10 yıl için FCF tahmini yap
2. Terminal value hesapla (perpetuity formülü)
3. WACC ile iskonto et
4. Toplam → "intrinsic value"
5. Price ile kıyasla → MoS veya fair value
```

**Zayıf noktalar:**
- **10 yıllık FCF tahmini** büyük ölçüde subjektif. Değişen varsayımlar %50+ değer farkı yaratabilir.
- **Terminal value** toplam değerin %60-80'ini oluşturur. Bu kısım en belirsiz olanıdır (gelecek 10+ yıl) ama en önemlisidir.
- **WACC** kendi başına 3-4 varsayıma bağlıdır (beta, risk premium, tax rate, capital structure).
- **Confirmation bias:** analist **istediği** sonuca giden varsayımlar seçer.

Sonuç: iki eşit titiz analist aynı şirket için **%50 farklı** intrinsic value üretebilir. Bu sistemde "doğru" cevap çoğu zaman gürültünün içinde kaybolur.

---

## 3. Ters DCF fikri — "Piyasa ne diyor?"

Rappaport ve Mauboussin'in devrimci önerisi: **DCF'i terstevirt**.

Yani:
- Bilinmeyen yerine **fiyatı** koy: $X (piyasa bunu biliyor, gözleniyor).
- Bilinmeyen olarak **büyüme oranını** tut.
- "Bu fiyatı doğrulayacak büyüme oranı nedir?" sorusunu çöz.

Adım adım:

### Adım 1 — Mevcut fiyatı al
Örnek: MSFT, $430 hisse fiyatı

### Adım 2 — Bildiğin her şeyi sabitle
- Current FCF: ~$70B
- Shares outstanding: ~7.4B
- FCF per share: ~$9.5
- WACC: tahmini %8.5 (sabitleyelim)
- Terminal growth: %3 (sabitleyelim — enflasyon üstünde)

### Adım 3 — Bilinmeyeni çöz
Soru: "Hangi **explicit-phase büyüme oranı** DCF'i $430'a eşitler?"

Matematiksel olarak:
```
430 = Σ [FCF_t / (1+WACC)^t] (t=1..10) + Terminal / (1+WACC)^10
```

Burada FCF_t = FCF_0 × (1+g)^t, ve g çözülmek istenen.

Denklem tek bilinmeyenli, numerik olarak çözülür. MSFT için yaklaşık sonuç: **g ≈ %11-12** (10 yıl için, sonra terminal %3'e iner).

### Adım 4 — Bu rakamı yorumla

**Market-Implied Growth (MIG)** = %11-12.

Şimdi soru: **Bu rakam gerçekçi mi?**

Karşılaştır:
- MSFT son 10 yıl actual FCF büyüme: ~%15/yıl
- MSFT son 5 yıl: ~%18/yıl
- Base rate (trilyon-dolar size): %4-8
- MSFT'in current growth runway: Azure (%30+ büyüme), Copilot (yeni), LinkedIn (stabil büyüme), Office 365 (doygun)

**Yorum:** MIG %11-12, tarihsel actual'dan düşük ama base rate'ten yüksek. Sinyal:
- Piyasa "MSFT önümüzdeki 10 yıl son 10 yıldan yavaş büyür, ama base rate'in üstünde" diyor.
- Bu **makul** bir beklenti. Piyasa aşırı iyimser değil.

---

## 4. Bu yaklaşımın gücü

### 1. DCF'in tahminleme belirsizliğini baypas eder
Forward DCF: "gelecek 10 yıl büyüme %X'ü bul" (zor).
Reverse DCF: "piyasa hangi büyümeyi fiyatlamış?" (matematiksel olarak tek bilinmeyen).

### 2. Karşılaştırma çıpası net
MIG rakamını **iki şeyle** karşılaştırırsın:
- **Geçmiş actual büyüme** — şirket bunu sürdürebilir mi?
- **Base rate** — bu büyüklükteki şirketlerin ortalaması

Iki çıpa varken tahmin hatası azalır.

### 3. Value trap tespitinde güçlü
Düşen sektörde bir hisse ucuz görünebilir (düşük P/E). Reverse DCF uygulandığında:
- MIG = %2 (düşük, piyasa kötü haber fiyatlamış)
- Base rate olumlu tarafta: %5
- Ama shirketi özel öyküsü (yapısal düşüş) → MIG bile yüksek olabilir

Sinyal netleşir: "ucuz" ama **fiyatlı beklenti bile sürdürülebilir değilse**, value trap.

### 4. Growth'a hakkını verir
Mauboussin'in klasik örneği: Amazon 2010'larda sürekli "aşırı pahalı" görünüyordu (yüksek P/E). Reverse DCF'te ise MIG ~%25 çıkıyordu. Amazon actual büyümesi %30+ → MIG alt sınırın altında → **aslında ucuz**.

---

## 5. İki örnek — pratik hesaplama

### Örnek A: Stabil büyümeci — Coca-Cola
- Current FCF per share: ~$2.2
- Price: ~$65
- WACC: ~%7
- Terminal: %2.5

Reverse DCF çözümü → **MIG ≈ %4-5**

**Yorum:**
- KO son 10 yıl FCF büyüme: %3-4
- Global soft drink market büyümesi: ~%3
- KO'nın yeni kategoriler (sağlık içecekleri, kahve): +1-2%
- **MIG makul → KO "fair fiyatlı"**

### Örnek B: Cyclical — Chevron
- Current FCF per share: $15 (yüksek, petrol fiyat ortalamasının üstünde)
- Price: $155
- WACC: ~%8.5
- Terminal: %1.5 (petrol talep düşer varsayımı)

Reverse DCF çözümü → **MIG ≈ %0-1**

**Yorum:**
- Chevron için büyüme varsayımı düşük → piyasa kötümser
- Ama: current FCF, high oil price'a bağlı — normalize edilince $8-10/share
- Normalized FCF üzerinden reverse DCF → **MIG ≈ %4-5** (talep edilir)
- Bu makul mi? Petrol sektörü sekular düşüşte ama kısa-orta vadede nakit üretici → **belirsiz**
- Reverse DCF "pahalı/ucuz" demek yerine "hangi senaryoda ucuz, hangisinde pahalı" diyalogunu açıyor

### Örnek C: Hyper-growth — Nvidia
- Current FCF per share: ~$2
- Price: $120
- WACC: ~%10

Reverse DCF çözümü → **MIG ≈ %30 (10 yıl)**

**Yorum:**
- NVDA son 3 yıl büyüme: %100+
- Base rate (trilyon size): %3-6
- **MIG %30 → piyasa "AI boom 10 yıl süren tamamen dönüşüm" fiyatlamış**
- Makul mu? Tartışmalı. Zorlu bir beklenti.
- Reverse DCF net sinyal veriyor: "bu hisse için tezin AI'ın gerçekten 10 yıl %30 büyümeyi sürdüreceği olmalı"

---

## 6. Base rate tabloları — karşılaştırma çıpası

Mauboussin'in "Base Rate Book"undan özet (simplified):

**FCF growth 10-year CAGR base rates (ABD, 1965-2015):**

| Company Size (Sales) | 25th pct | Median | 75th pct | 90th pct |
|----------------------|----------|--------|----------|----------|
| $1B-$5B              | %2       | %6     | %12      | %20      |
| $10B-$25B            | %1       | %5     | %10      | %16      |
| $100B+               | -%1      | %3     | %7       | %12      |

Kullanımı:
- MSFT MIG %11-12, $3T büyüklük → **90th percentile üstü**. Zorlu ama mümkün.
- GE 2000'de MIG %8, $400B → o zaman median üstü → **plausible** o an için (ama gerçekleşmedi; GE dağıldı).
- KO MIG %4-5, $200B → **median civarı** → muhafazakar beklenti.

**Kritik not:** Base rate "ortalama" verir. Bir şirket özel nedenlerle base rate üstünde performe edebilir (moat, pazar dinamiği). Ama özel sebebin **güçlü** olması gerekir. Base rate = default beklenti.

---

## 7. "Expectations Investing" süreci

Rappaport ve Mauboussin'in 4 adımlı süreci:

### 1. Fiyatın ima ettiği beklentileri oku (MIG hesapla)
Yukarıda anlattık. "Price implied expectations" (PIE).

### 2. Operational value driver'larını tanımla
Şirketi kazanç makinesi olarak parçalara ayır:
- Sales growth
- Operating margin
- Incremental investment (capex + WC değişimi)
- Cash tax rate

MIG tek sayı, ama underlying 3-4 driver var. Hangisi piyasanın **en sabit gördüğü**, hangisi en belirsiz?

### 3. Beklentilerin değişme olasılığını değerlendir
Surprise olası mı? Hangi yönde?
- Sales büyüme sürpriz yapacak mı? (market dinamikleri, şirket pozisyonlanması)
- Margin sürpriz? (rekabet, maliyet)
- Reinvestment sürpriz? (yatırım planı revizyonu)

### 4. Expectation-adjusted value hesapla, al/sat kararı al
Eğer analistin görüşü piyasadan farklıysa (daha iyimser/kötümser), bir fark/gap var. Bu gap = potansiyel getiri.

Sol el "ucuz mu pahalı mı" sorusu yerine, "**piyasa yanılıyor olabilir mi, hangi yönde?**" sorusu konur.

---

## 8. Bizim için ne anlam ifade ediyor?

### Mevcut sistemimizin problemi
Triangle MoS **statik** bir şey söyler: "bu hisse adil değerinin %X altında/üstünde". Ama **"adil değer"** neye göre? Analist varsayımlarına. Ve o varsayımların ne kadar iyimser/kötümser olduğunu yorumlamak zor.

Reverse DCF ise **piyasa vs analist farkı** perspektifi veriyor:
- "Analist'im %12 büyüme bekliyor, piyasa %8 fiyatlamış → +%4 gap, alım sinyali"
- "Analist'im %8 bekliyor, piyasa %12 fiyatlamış → -%4 gap, satış sinyali"

### Compounder'lar için nasıl işe yarar?
MAG7 örneği:
- AAPL MIG şu an tahmini: ~%4-6 (FCF growth)
- Apple son 10 yıl FCF growth: ~%6
- Base rate ($3T): ~%3
- **MIG ≈ actual → piyasa makul fiyatlama**

Yani "AAPL çok pahalı" demek yanlış olabilir; piyasa zaten Apple'ı **base rate üstünde ama actual'a yakın** fiyatlamış. Eğer tezin Apple'ın son 10 yıl performansını tekrarlayacağı yönündeyse, **yavaş ama pozitif getiri** beklerim.

Bu triangle MoS'tan çok daha net bir sinyal.

---

## 9. Reverse DCF'i Stage B'ye nasıl entegre ederiz?

Aday metrik:

```
Gap Score = (Base_Rate_Growth − MIG) / Base_Rate_Growth

Pozitif gap: MIG < base rate → piyasa kötümser → potansiyel ucuz
Negatif gap: MIG > base rate → piyasa iyimser → potansiyel pahalı
```

Veya: "Achievable Growth" (analist tahmini veya son 10Y actual) ile karşılaştırma:

```
Premium Gap = (Achievable − MIG) / Achievable

Pozitif → fiyat ucuz (piyasa düşük bekliyor, gerçekleşecek olan daha iyi)
Negatif → fiyat pahalı
```

Bu score triangle MoS'a **ek** olarak hesaplanabilir; ensemble'a girer.

---

## 10. Test edilebilir hipotezler (Faz 2 girdisi)

> **H10 (MIG gap):** S&P 500'de 2015-2025 arası, her eval tarihinde reverse DCF MIG'i hesaplayıp base rate ile karşılaştıran "gap score" üretirsek, top-quintile gap (yani piyasanın en kötümser fiyatladığı şirketler) bottom-quintile'dan yıllık ~%2-3 daha fazla forward return getirir.

> **H11 (Hybrid):** "MIG gap score + triangle MoS + profitability (GPA)" ensemble skorlaması, pure triangle MoS'tan daha iyi forward return sinyali verir — özellikle compounder segmentinde.

> **H12 (Value trap detection):** Düşük triangle MoS değerleri (ucuz görünen) + **negatif** gap score (MIG > achievable) kombinasyonu, gelecek 3 yılda underperform etme olasılığı yüksek value trap'leri tespit eder.

---

## 11. Test planı — Faz 2

**Adım 1. Reverse DCF solver**
```python
# research/cheapness/metrics.py
def implied_growth_rate(conn, ticker, eval_date, wacc, terminal_g=0.025):
    """Solve for explicit-phase growth rate that equates DCF to price."""
    price = get_latest_price(conn, ticker)
    fcf = get_latest_fcf_per_share(conn, ticker)
    shares = get_latest_shares(conn, ticker)
    
    from scipy.optimize import brentq
    
    def dcf_with_growth(g):
        # 10-yıl explicit + terminal
        value = 0
        for t in range(1, 11):
            value += fcf * (1+g)**t / (1+wacc)**t
        terminal = fcf * (1+g)**10 * (1+terminal_g) / (wacc - terminal_g)
        value += terminal / (1+wacc)**10
        return value - price
    
    try:
        return brentq(dcf_with_growth, -0.1, 0.5)  # %-10 ile %50 arası ara
    except ValueError:
        return None
```

**Adım 2. Base rate tablosu**
Mauboussin'in tablosundan başlayıp, kendi universe'ümüzde doğrulayalım:
```python
def base_rate_growth(size_decile, sector=None):
    """Returns (median, p75) FCF growth base rate."""
    # Kaynaklarımızdaki 10Y actual rollforward data
    ...
```

**Adım 3. Gap score hesaplama**
```python
def implied_growth_gap(conn, ticker, eval_date):
    mig = implied_growth_rate(conn, ticker, eval_date, wacc=get_wacc(...))
    if mig is None: return None
    size_decile = size_decile_for(conn, ticker, eval_date)
    base_rate, _ = base_rate_growth(size_decile, sector=...)
    return (base_rate - mig) / base_rate  # pozitif → ucuz
```

**Adım 4. Backtest**
- Gap score'a göre quintile yerleştirme
- Top-quintile forward 1Y/3Y return vs bottom-quintile

**Adım 5. Value trap detection**
- Düşük MoS + negatif gap kombinasyonu alan hisseler → forward 3Y return
- Kontrolörleri: sadece düşük MoS, sadece negatif gap

**Adım 6. Rapor**
- `data/research/cheapness/05_reverse_dcf_results.csv`
- `research/cheapness/05_findings.md`

---

## 12. Zayıf noktalar

### WACC varsayımı hala var
Reverse DCF WACC'ı sabit alıp growth'u çözüyor. Ama **WACC da varsayım**. Farklı WACC'larla farklı MIG çıkar. Hassasiyet analizi gerekir.

### Terminal growth varsayımı hala var
Terminal growth'u da sabitliyoruz (%2-3). Bu da varsayım. Ama en azından growth rate'ten **daha küçük bir varsayım** (10 yıl explicit phase çok baskın).

### Base rate'i nereden alıyoruz?
Mauboussin'in tablosunu direkt kullanamayız; 1965-2015 ABD genel piyasa. Bizim S&P 500 için kendi base rate'imizi hesaplamamız lazım. Bu **Faz 2'nin en önemli alt işlerinden**.

### Şirket-specific factor'ler
Bir şirket sector'ünün, sector size'ının average'ından farklı olabilir. MSFT sadece "$3T büyüklüğünde bir şirket" değil, **Azure + Office + GitHub + Copilot kombinasyonu**. Base rate bu özgünlüğü yakalamaz.

Çözüm: base rate sadece **sanity check**. Analistin kendi tezini (şirketin neden base rate üstünde olması beklendiğini) ayrı argümanla desteklemesi lazım.

### "FCF per share" yanıltıcı olabilir
Buyback yapan şirketlerin share count'u düşer → FCF/share şişer. Ama underlying FCF büyümüyor olabilir. Buyback yoluyla MIG hesabı manipüle olabilir. **Total FCF üzerinden hesaplamak daha temiz.**

---

## 13. Özet

- **Reverse DCF'in fikri:** DCF'i tersten çalıştır — fiyat bilinen, growth bilinmeyen olsun. Çıkan rakamı MIG (Market-Implied Growth) de.
- **Avantaj:** Analistin "gelecek nedir?" tahminini gereksizleştirir; bunun yerine "piyasa ne tahmin etmiş, makul mu?" sorusunu sorar.
- **Çıpalar:** Base rate + şirketin kendi geçmişi. İkisi arasında MIG nerede? Gap score.
- **Bizim için içgörü:** Triangle MoS'a **ek** bir sinyal olarak "gap score" hesaplanabilir. Value trap tespitinde özellikle güçlü.
- **Faz 2 testi:** Reverse DCF solver + base rate tablosu + gap score backtest.

---

**Bir sonraki doküman:** [06_practitioners.md](06_practitioners.md) — Akademik çerçevelerden pratisyen dünyaya: Terry Smith, Chuck Akre, Nick Sleep, Dev Kantesaria — yatırım mektuplarında ne yazıyor, kamuya açık datayla ne doğrulanabilir?
