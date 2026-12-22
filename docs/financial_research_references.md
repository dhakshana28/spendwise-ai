# SpendWise AI – Financial Research & Regulatory References

> **Last Verified / Access Date:** 2026-12-22  
> **Jurisdiction:** India (INR)  
> **Disclaimer:** Regulatory thresholds and tax rates below are configurable assumptions derived from official public references. They are **not** personalised tax, legal, or lending advice, and never represent guaranteed bank approval or investment returns.

---

## 1. Official Primary Sources

| Body | Resource | URL | Key Rules Applied in SpendWise AI |
|---|---|---|---|
| **Reserve Bank of India (RBI)** | Main Portal & Master Directions | https://www.rbi.org.in/ | Reducing-balance interest principles, housing finance LTV caps, tiered gold loan LTV caps |
| **RBI** | Key Facts Statement (KFS) for Loans & Advances (`RBI/2024-25/18`, Apr 15, 2024) | https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12663&Mode= | Mandatory APR disclosure aggregating interest + processing fees + upfront/bundled charges; prohibition on undisclosed fees |
| **RBI** | Pre-payment Charges on Loans Directions (2025) & Floating-Rate Retail Rules | https://www.rbi.org.in/ | Zero prepayment penalty on floating-rate term loans to individual non-business borrowers; upfront KFS disclosure of fixed/other loan foreclosure charges |
| **SEBI** | Investor Education Portal | https://investor.sebi.gov.in/ | Mutual fund market risk disclosure, exit loads, non-guaranteed returns |
| **AMFI** | Mutual Fund Taxation & Investor Guide | https://www.amfiindia.com/ | Equity vs non-equity mutual fund classification (≥65% domestic equity), capital gains tax rules |
| **Income Tax Department** | Official Tax Portal | https://www.incometax.gov.in/ | Sections 24(b), 80E, 194A, 194K, slab-rate FD/RD interest taxation, TDS vs final liability |

---

## 2. Implemented Product & Regulatory Rules (Version: `IN-FY2025-26-v1`)

### 2.1 Loan-to-Value (LTV) Guidelines (Advisory Constraints)
- **Home Loans** (RBI Master Directions on Housing Finance):
  - Loan ≤ ₹30,00,000 → Max LTV **90%** (min 10% margin)
  - Loan ₹30,00,001 to ₹75,00,000 → Max LTV **80%** (min 20% margin)
  - Loan > ₹75,00,000 → Max LTV **75%** (min 25% margin)
- **Consumption Gold Loans** (RBI Lending Against Gold & Silver Collateral Directions, 2025):
  - Loan ≤ ₹2,50,000 → Max LTV **85%**
  - Loan ₹2,50,001 to ₹5,00,000 → Max LTV **80%**
  - Loan > ₹5,00,000 → Max LTV **75%**
  - Ongoing LTV monitoring risk is surfaced in stress tests when collateral price drops.
- **Note:** Lender-specific FOIR/eligibility rules and credit scores vary by institution and are therefore user-configurable rather than hardcoded.

### 2.2 Effective APR Calculation (RBI KFS Methodology)
- Standard nominal interest rate excludes upfront processing, documentation, and bundled charges.
- `loan_product_engine.py` computes **true Annual Percentage Rate (APR)** via bounded bisection IRR on the exact monthly cash-flow stream (net disbursement `P - upfront_fees` at month 0, followed by actual scheduled outflows including moratorium/prepayment/balloon legs).
- Flat-rate loan quotes are converted into their true reducing-balance effective APR so borrowers are never misled by flat quotes.

### 2.3 Repayment Structures
- **Monthly reducing-balance EMI:** `EMI = P × r × (1+r)^n / ((1+r)^n − 1)`, with exact zero-interest fallback `EMI = P / n`.
- **Daily reducing-balance approximation:** Uses `Actual/365` daily rate accrual compounded across each calendar month length (`30.4375` avg days or exact day counts).
- **Flat rate:** `Total Interest = P × flat_rate × (n/12)`, with true effective APR computed from the resulting monthly cash flows.
- **Interest-only:** Monthly interest serviced; full principal repaid at maturity (or converted afterward).
- **Bullet repayment:** No periodic principal; accrued principal (+ deferred interest if applicable) due at end of tenure.
- **Balloon repayment:** Amortised schedule with a user-defined residual balloon lump sum due on the final instalment.
- **Moratorium & Staged Disbursements:** Supports education loans and under-construction home loans with pre-EMI interest servicing or interest capitalisation into principal.

### 2.4 Indian Taxation Assumptions (FY 2025–26 / FY 2026–27)
- **Fixed Deposits & Recurring Deposits:**
  - Interest is fully taxable at the user's configured income tax slab under *Income from Other Sources*.
  - **TDS (Section 194A, effective April 1, 2025 — Union Budget 2025):** Threshold raised to **₹50,000/yr** (general citizens) and **₹1,00,000/yr** (senior citizens 60+), deducted at **10%** with valid PAN (**20%** without PAN). TDS is explicitly tracked separately from final tax liability.
- **Equity-Oriented Mutual Funds (≥65% domestic equity, post-July 23, 2024 rules):**
  - Holding ≤ 12 months (**STCG**): **20%** (+ optional cess toggle, default 4% health & education cess configurable).
  - Holding > 12 months (**LTCG**): **12.5%** on annual gains exceeding **₹1,25,000** exemption (no indexation).
- **Debt / Non-Equity Mutual Funds (acquired on/after April 1, 2023):**
  - Taxed at the user's configured income tax slab regardless of holding period.
- **Mutual Fund Dividends (IDCW, Section 194K):** 10% TDS above ₹10,000/yr; final tax at slab rate.
- **Home Loan Interest Deduction (Section 24b):** Up to **₹2,00,000/yr** for self-occupied property (Old Tax Regime only; disabled by default under New Tax Regime).
- **Education Loan Interest Deduction (Section 80E):** Full interest deduction (no monetary cap) for up to **8 consecutive financial years** (Old Tax Regime only).

---

## 3. Core Accounting & Simulation Assumptions

1. **No Double Counting:** Every rupee of eligible capital is assigned to at most one initial bucket (`down_payment + upfront_fees + fd_allocation + lump_sum_allocation + swp_corpus + emergency_reserve + residual_cash == eligible_capital`).
2. **Equal Comparison Horizon & Surplus Policy:** Every strategy is simulated over the exact same planning horizon (`1–360` months), using the exact same monthly income/expense budget. When a strategy has lower EMI (e.g., full cash or higher down payment) or ends its loan earlier, released monthly cash flow is retained or reinvested under the **same configured `surplus_policy`** (`cash` / `fd` / `sip`).
3. **SWP Depletion & Principal Distinction:** SWP withdrawals are explicitly split into *return component* vs *principal depletion*. Withdrawals are never reported as profit.
4. **No Guaranteed Returns:** Equity/MF returns are user-configurable projections evaluated across conservative, base, optimistic, negative-return, and seeded Monte Carlo stress scenarios.
