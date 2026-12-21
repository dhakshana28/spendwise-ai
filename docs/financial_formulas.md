# SpendWise AI — Financial Formulas & Modelling Reference

## 1. Exact Monetary Representation
- All bank account balances, wallet balances, and transaction amounts are stored in **integer paise** (`1 INR = 100 paise`).
- All loan and compounding calculations use Python `Decimal` arithmetic rounded with `ROUND_HALF_UP`.

## 2. Reducing-Balance Loan EMI
$$\text{EMI} = P \cdot r \cdot \frac{(1+r)^n}{(1+r)^n - 1}$$
where $P$ = principal, $r = \text{annual\_rate} / 1200$, $n$ = tenure in months.
When $r = 0$, $\text{EMI} = P / n$.
Final-month rounding tails are reconciled cleanly on the final scheduled instalment.

## 3. Investment Calculators
- **Cumulative FD:** $A = P \cdot (1 + r/m)^{m \cdot t}$ with optional tax slab applied to gross interest.
- **Non-Cumulative FD:** Periodic simple interest payout with optional tax deduction.
- **RD:** Sums the compounded future value of each monthly deposit based on beginning/end timing and compounding frequency.
- **SIP (end-of-month):** $FV = M \cdot \frac{(1+i)^n - 1}{i}$ where $i = (1 + r_{\text{ann}})^{1/12} - 1$. Beginning-of-month multiplies by $(1+i)$. Supports step-up, zero return, negative returns, and inflation adjustment.
- **SWP:** Month-by-month simulation applying monthly return, deducting scheduled withdrawal, detecting depletion month and EMI shortfall. Supports negative returns.
- **Lump Sum:** $FV = P \cdot (1+r)^t$ across conservative, moderate, and optimistic scenarios.

## 4. Net Worth & Liquid Funds
- $\text{Net Worth} = (\text{Bank Balances} + \text{Cash Wallets} + \text{Non-Duplicate Investments} + \text{Other Assets}) - \text{Total Outstanding Liabilities}$
- $\text{Liquid Funds} = \text{Planning-Eligible Bank/Cash Balances} + \sum \text{Liquid Unlocked Investments} \times (1 - \text{penalty\%})$
- Internal transfers (including ATM withdrawals) never count as income or expense.

## 5. Financial Health Score (0–100)
Personal planning indicator (NOT an official credit score):
- Savings Ratio: 25 pts
- Emergency Fund Coverage: 25 pts
- Debt-to-Income Ratio: 25 pts
- Net Worth & Solvency: 15 pts
- Expense Growth Stability: 10 pts

## 6. Constraint-Based Optimisation (Strategies A–F)
All six strategies share strictly identical starting capital, monthly budget, and planning horizon:
- Every rupee is allocated to at most one bucket (`emergency_reserve + down_payment + fd_allocation + swp_corpus + residual_cash == available_capital`).
- Strategy E performs grid search over down payment fraction, FD fraction, and monthly SIP fraction to surface feasible balanced outcomes.
- Constraints flagged explicitly: capital cap, emergency reserve protection, minimum liquid reserve, non-negative monthly cash flow, max acceptable EMI, and SWP depletion risk.
