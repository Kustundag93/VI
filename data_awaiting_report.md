# Data Awaiting — Eksik Data Analizi

**Toplam:** 89 şirket Stage A'da `awaiting_data` statüsünde.

## Özet — Eksik Grup Dağılımı

| Grup | Sayı | Neden |
|------|------|-------|
| Hiç fundamentals yok (pivot_year_missing) | 61 | Piotroski metric hiç hesaplanmamış — bu ticker için SEC fundamentals henüz çekilmemiş |
| 2025 FY bekleniyor | 4 | Yeni 10-K henüz dosyalanmadı (Q1-2026 rapor cycle) |
| 2024 FY eksik | 8 | 2024 10-K gelmedi — backfill sırasında tekrar denenmeli |
| 2023 FY eksik | 9 | 2023 verisi eksik — eski dosya hatası |
| Eski yıllar eksik (2020 öncesi) | 7 | Tarihsel veri boşluğu |

---

## Grup 1 — Hiç Fundamentals Yok (pivot_year_missing)

**61 şirket.** Piotroski metric hiçbir FY için hesaplanmamış.

| Ticker | ROIC | NI | CFO | Piotroski |
|--------|------|-----|-----|-----------|
| AKAM | pivot year missing | pivot year missing | pivot year missing | X |
| ALGN | pivot year missing | pivot year missing | pivot year missing | X |
| ANET | pivot year missing | pivot year missing | pivot year missing | X |
| APA | pivot year missing | pivot year missing | pivot year missing | X |
| BKNG | pivot year missing | pivot year missing | pivot year missing | X |
| CDNS | pivot year missing | pivot year missing | pivot year missing | X |
| CRL | pivot year missing | pivot year missing | pivot year missing | X |
| CTAS | pivot year missing | pivot year missing | pivot year missing | X |
| CTSH | pivot year missing | pivot year missing | pivot year missing | X |
| DASH | pivot year missing | pivot year missing | pivot year missing | X |
| DDOG | pivot year missing | pivot year missing | pivot year missing | X |
| DE | pivot year missing | pivot year missing | pivot year missing | X |
| DECK | pivot year missing | pivot year missing | pivot year missing | X |
| DHI | pivot year missing | pivot year missing | pivot year missing | X |
| DXCM | pivot year missing | pivot year missing | pivot year missing | X |
| EA | pivot year missing | pivot year missing | pivot year missing | X |
| EXPD | pivot year missing | pivot year missing | pivot year missing | X |
| FOX | pivot year missing | pivot year missing | pivot year missing | X |
| FOXA | pivot year missing | pivot year missing | pivot year missing | X |
| GEV | pivot year missing | pivot year missing | pivot year missing | X |
| GM | pivot year missing | pivot year missing | pivot year missing | X |
| GRMN | pivot year missing | pivot year missing | pivot year missing | X |
| HII | pivot year missing | pivot year missing | pivot year missing | X |
| HUM | pivot year missing | pivot year missing | pivot year missing | X |
| HWM | pivot year missing | pivot year missing | pivot year missing | X |
| INCY | pivot year missing | pivot year missing | pivot year missing | X |
| IQV | pivot year missing | pivot year missing | pivot year missing | X |
| ISRG | pivot year missing | pivot year missing | pivot year missing | X |
| KR | pivot year missing | pivot year missing | pivot year missing | X |
| LEN | pivot year missing | pivot year missing | pivot year missing | X |
| LIN | pivot year missing | pivot year missing | pivot year missing | X |
| LULU | pivot year missing | pivot year missing | pivot year missing | X |
| LYV | pivot year missing | pivot year missing | pivot year missing | X |
| MPWR | pivot year missing | pivot year missing | pivot year missing | X |
| MRNA | pivot year missing | pivot year missing | pivot year missing | X |
| MTD | pivot year missing | pivot year missing | pivot year missing | X |
| NOW | pivot year missing | pivot year missing | pivot year missing | X |
| NVR | pivot year missing | pivot year missing | pivot year missing | X |
| NWS | pivot year missing | pivot year missing | pivot year missing | X |
| NWSA | pivot year missing | pivot year missing | pivot year missing | X |
| ORCL | pivot year missing | pivot year missing | pivot year missing | X |
| PCAR | pivot year missing | pivot year missing | pivot year missing | X |
| PHM | pivot year missing | pivot year missing | pivot year missing | X |
| PLTR | pivot year missing | pivot year missing | pivot year missing | X |
| PSKY | pivot year missing | pivot year missing | pivot year missing | X |
| Q | pivot year missing | pivot year missing | pivot year missing | X |
| ROL | pivot year missing | pivot year missing | pivot year missing | X |
| SLB | pivot year missing | pivot year missing | pivot year missing | X |
| SNA | pivot year missing | pivot year missing | pivot year missing | X |
| SNDK | pivot year missing | pivot year missing | pivot year missing | X |
| SOLV | pivot year missing | pivot year missing | pivot year missing | X |
| STZ | pivot year missing | pivot year missing | pivot year missing | X |
| SW | pivot year missing | pivot year missing | pivot year missing | X |
| TER | pivot year missing | pivot year missing | pivot year missing | X |
| TPL | pivot year missing | pivot year missing | pivot year missing | X |
| TTD | pivot year missing | pivot year missing | pivot year missing | X |
| TXT | pivot year missing | pivot year missing | pivot year missing | X |
| ULTA | pivot year missing | pivot year missing | pivot year missing | X |
| VRSN | pivot year missing | pivot year missing | pivot year missing | X |
| VRTX | pivot year missing | pivot year missing | pivot year missing | X |
| WSM | pivot year missing | pivot year missing | pivot year missing | X |

## Grup 2 — 2025 FY Bekleniyor

| Ticker | ROIC | NI | CFO | Piotroski |
|--------|------|-----|-----|-----------|
| CASY | Yıl: 2025,2024,2023 | - | - | - |
| CRWD | Yıl: 2025 | Yıl: 2025 | Yıl: 2025 | - |
| CVX | Yıl: 2025,2024,2023 | - | - | - |
| PSX | Yıl: 2025,2024,2023 | - | - | - |

## Grup 3 — 2024 FY Eksik

| Ticker | ROIC | NI | CFO | Piotroski |
|--------|------|-----|-----|-----------|
| AOS | Yıl: 2024 | Yıl: 2024 | Yıl: 2024 | - |
| AXON | Yıl: 2024,2023 | - | - | - |
| BG | Yıl: 2024,2023 | - | - | - |
| FCX | Yıl: 2024 | Yıl: 2024 | Yıl: 2024 | - |
| KVUE | Yıl: 2024,2023 | - | - | - |
| MNST | Yıl: 2024,2023 | - | - | - |
| TKO | Yıl: 2024,2023 | - | - | - |
| VLTO | Yıl: 2024,2023 | - | - | - |

## Grup 4 — 2023 FY Eksik

| Ticker | ROIC | NI | CFO | Piotroski |
|--------|------|-----|-----|-----------|
| ADI | Yıl: 2023 | - | - | - |
| ALB | Yıl: 2023 | - | - | - |
| CRH | Yıl: 2023 | - | - | - |
| CVNA | Yıl: 2023 | - | - | - |
| GEHC | Yıl: 2023 | - | - | - |
| HSIC | Yıl: 2023 | - | - | - |
| MMM | Yıl: 2023 | - | - | - |
| PAYX | - | Yıl: 2023 | - | - |
| TTWO | Yıl: 2023 | - | - | - |

## Grup 5 — Eski Yıllar Eksik

| Ticker | ROIC | NI | CFO | Piotroski |
|--------|------|-----|-----|-----------|
| CSX | Yıl: 2017,2016 | - | - | - |
| EXPE | Yıl: 2017 | - | - | - |
| F | Yıl: 2019,2018 | - | - | - |
| FFIV | Yıl: 2020 | - | - | - |
| LITE | Yıl: 2020 | - | - | - |
| LUV | Yıl: 2017 | - | - | - |
| RVTY | Yıl: 2017,2016 | - | - | - |