# Firestore Database Schema

All user records are strictly isolated under `users/{userId}/{subcollection}/{docId}`.

| Subcollection | Authoritative Purpose | Monetary Representation |
|---|---|---|
| `financial_profile` | Self-reported income/expense estimates, employment type, risk tolerance, emergency months (kept separate from transactions) | Decimal INR estimates |
| `settings` | Theme, date format, notification preferences, AI data consent | — |
| `financial_accounts` | Bank accounts & physical cash wallets (`account_type == "cash_wallet"`), opening & current balances | Integer paise (`opening_balance_paise`, `current_balance_paise`) |
| `transactions` | Auditable ledger of income, expense, loan principal/interest, investment flows, refunds & internal transfer legs | Integer paise (`amount_paise`) |
| `fund_transfers` | Linked atomic bank-to-bank, bank-to-cash, cash-to-bank & wallet-to-wallet transfers | Integer paise (`amount_paise`) |
| `categories` | User-defined custom income/expense categories | — |
| `assets` | FDs, RDs, mutual funds, stocks, gold, PPF, real estate & liquidity/penalty metadata | Integer paise (`purchase_value_paise`, `current_value_paise`) |
| `liabilities` | Active loans & credit card debts | Integer paise (`outstanding_balance_paise`, `monthly_emi_paise`) |
| `loans` | Saved loan plans & amortisation configurations | Float INR snapshot |
| `financial_goals` | Savings goals & emergency fund protection flags | Float INR |
| `statement_imports` | Parsed bank statement import audit records & warnings | — |
| `category_feedback` | User category overrides saved for future ML retraining | — |
| `predictions` | Chronological expense forecast snapshots | Float INR |
| `financial_health` | Explainable 0–100 financial health assessments | Float INR |
| `financial_scenarios` | Saved Strategy A–F optimisation comparisons | Float INR |
| `stress_tests` | Saved month-by-month stress simulations | Float INR |
| `ai_conversations` | User-assistant Q&A transcripts | — |
| `notifications` | Persisted read/dismissed alert markers | — |
| `reports` | Audit log of generated PDF reports | — |
| `reconciliations` | Manual balance reconciliation adjustment ledger | Integer paise (`difference_paise`) |
| `idempotency_keys` | Mutation replay protection for transfers & transactions | — |
