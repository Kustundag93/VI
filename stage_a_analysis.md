# Stage A Filter Analysis — S&P 500 Universe (730 tickers)

## Summary

| Outcome | Count | % | Action |
|---------|-------|---|--------|
| **PASS** | 315 | 43.2% | → Proceed to Stage B (composite scoring) |
| **Data Awaiting** | 142 | 19.5% | Waiting for data; retry on next backfill |
| **ROIC ≤ WACC + Spread** | 187 | 25.6% | Fails profitability test (4 yıl boyunca) |
| **Piotroski F-Score < 5** | 69 | 9.5% | Poor earnings quality |
| **Red Flag Combo** | 11 | 1.5% | (Restatement OR Auditor) + CFO Departure |
| **Other Issues** | 6 | 0.8% | Inactive status or missing metrics |
| **Total** | **730** | **100.0%** | |

---

## Filter Definitions (5 hard rules)

**Filter 1: Sector Screening**
- Excludes: Financials, Utilities, Real Estate
- Reason: Different capital structure, regulation, valuation models

**Filter 2: Data Completeness**
- Requires: 3 years of complete financial statements (for Piotroski)
- Status: `awaiting_data` if missing any component

**Filter 3: Piotroski F-Score ≥ 5**
- Screens for earnings quality (accruals, cash generation, leverage)
- **Failed by:** 69 tickers (9.5%)
- Example rejects: AKAM, ALGN, ANET

**Filter 4: ROIC > WACC + Sector Spread** (last 3 fiscal years)
- Tests sustainable profitability
- WACC sourced from: Damodaran (prefered) → company CAPM → fallback 10%
- Sector spreads applied (growth industries tolerate lower thresholds)
- **Failed by:** 187 tickers (25.6%)
- Example rejects: ADI, AKAM, AMD (returns below cost of capital)

**Filter 5: No "Red Flag Combo"** (last 2 years)
- Excludes: (Restatement OR Auditor Change) **AND** CFO Departure
- Signals management instability + accounting risk
- **Failed by:** 11 tickers (1.5%)
- Example rejects: ADM, AXON, DXCM, FAST

---

## Stage A → Stage B Flow

- **315 PASS tickers** feed into Stage B
- Stage B applies **5-dimensional composite scoring:**
  1. Valuation (Margin of Safety vs DCF/relative)
  2. Quality (Piotroski/red flags)
  3. Profitability (ROIC - WACC spread)
  4. Growth (top-line + FCF trends)
  5. Capital efficiency (asset turnover, working capital)
- Output: top 30–50 by composite score

---

## Data Quality Drilldown (142 awaiting)

| Reason | Count | Examples |
|--------|-------|----------|
| 2024 fundamentals not yet released | ~80 | Varies by fiscal calendar |
| Missing 2023 ROIC data | ~35 | ADI, ALB, CRH, CVNA |
| Pivoting fiscal year | ~27 | AKAM, BKNG (recently changed FY end) |

These will re-qualify on next backfill (Q1 → Q2 lag typical).

---

## Notable Patterns

### Why ROIC Filter Dominates (25.6% failure)
- **S&P 500 median ROIC ~11%**, median WACC ~8%
- But distribution is **skewed**: 
  - Tech/Software: ROIC 25%+, easily pass
  - Industrials/Energy: ROIC 6–9%, many fail sector-adjusted threshold
  - Cyclical at trough: temporary low ROIC (e.g., energy, autos)

### Why Piotroski Filter Is Milder (9.5% failure)
- F-Score ≥ 5 is **inclusive** (scores range 0–9)
- Filters out only bottom ~10% in accounting quality
- Stage B/C do deeper earnings quality checks

### Red Flag Combo (11 tickers) — High Signal
- Only **1.5%** of universe
- **High predictive power** for future distress
- Examples: ADM (restatement + CFO), AXON (auditor + CFO departure)

---

## Files Generated

- **stage_a_results.csv** — Full ticker list with category, status, reason
- **stage_a_analysis.md** — This summary (for reference)

---

## Next Steps

1. **Weekly run:** Repeat when new fundamentals released (auto via schedule)
2. **Stage B scoring:** Apply composite scoring to 315 PASS tickers
3. **Stage C anti-trap:** Apply cyclical/financial quality gates (opt-in)
4. **Layer 2 analysis:** Build valuation triangle per candidate
