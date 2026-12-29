# SpendWise AI — System Architecture

```mermaid
flowchart LR
    subgraph Mobile["Flutter Mobile App (Material 3)"]
        UI["Screens & FL Chart Views"]
        State["Provider Controllers\n(AuthController, ThemeController)"]
        Client["REST ApiClient (package:http)"]
        SecStore["FlutterSecureStorage\n(ID Token only)"]
        UI --> State --> Client
        Client --> SecStore
    end

    subgraph Backend["FastAPI Backend (/api/v1)"]
        Auth["Firebase ID Token\nVerification & Ownership"]
        Ledger["Atomic Ledger Service\n(Integer Paise)"]
        FinEng["Financial Engine\n(Decimal Loans, FD/RD/SIP/SWP)"]
        Opt["Constraint-Based Optimiser\n(Strategies A–F)"]
        Stress["Stress Test Simulator"]
        ML["ML Engine\n(TF-IDF+LogReg, IsoForest, Forecasting)"]
        Docs["Statement Parser\n(PyMuPDF, CSV Presets, OpenCV)"]
        Rep["ReportLab PDF Generator"]
        AI["AI Assistant\n(Gemini + Deterministic Fallback)"]
    end

    subgraph Storage["Persistence Layer"]
        FS["Cloud Firestore\n(users/{uid}/{collection})"]
        SQL["LocalSQLiteStore\n(Dev/Tests Only)"]
        GCS["Firebase Storage\n(Statements & Reports)"]
    end

    Client -->|HTTPS + Bearer Token| Auth
    Auth --> Ledger & FinEng & Opt & Stress & ML & Docs & Rep & AI
    Ledger --> FS & SQL
    Docs --> GCS
```

## 15-Module Consolidation Map (From Previous 20 Modules)

SpendWise AI preserves all existing working features while organising them into **exactly 15 functional modules** across the **5 bottom navigation tabs (`Home`, `Accounts`, `Planner`, `AI`, `Profile`)**:

| # | Final Module (15) | Tab | Consolidates Previous Module(s) |
| --- | --- | --- | --- |
| 1 | User Authentication & Profile Management | Profile | User Authentication + Financial Profile Management |
| 2 | Financial Dashboard | Home | Home Dashboard |
| 3 | Bank Account & Cash Management | Accounts | Bank Account Management + Cash & Wallet Management (+ DICGC & Auto-Sweep FD) |
| 4 | Income & Expense Management | Home | Income & Expense Management (+ Budget & Recurring Detection) |
| 5 | Bank Statement Processing | Home | Financial Document Analysis + AI Transaction Categorisation |
| 6 | Smart Loan Planner | Planner | Smart Loan Planning + Predictive Loan Affordability (+ Flat vs Reducing APR) |
| 7 | Smart Investment Planner | Planner | Smart Investment Planning (FD, RD, SIP, Step-up SIP, STP, SWP, Lump Sum, FD Ladder, Bonds, Govt Schemes) |
| 8 | Smart Purchase & Wealth Optimisation | Planner | Loan & Investment Optimisation Engine (Constraint, Coarse-to-Fine Grid, Pareto, Break-Even, Cash-Flow, Stress) |
| 9 | Assets & Liability Management | Accounts | Asset & Liability Management (+ Credit Card Payoff) |
| 10 | Financial Goal Planning | Planner | Financial Goal Planning (+ Retirement & Child Future Planning) |
| 11 | ML-Based Expense Forecasting | Home | Future Expense Prediction (Moving Average, Ridge Linear, Random Forest) |
| 12 | Financial Health & Risk Analysis | Planner | Financial Health Assessment + Spending Behaviour Anomaly Detection (Isolation Forest) + Financial Stress Testing |
| 13 | AI Financial Assistant & Education | AI | Gemini AI Assistant + Financial Glossary & Bilingual Product Explainers |
| 14 | Financial Analytics & Reports | Home / Profile | Spending Analytics + PDF Report Generation & Sharing |
| 15 | Notifications & Settings | Profile | Notifications & Reminders + App Settings, Privacy, Data Export & Deletion |

## Key Architectural Guarantees
1. **Single Authoritative Source of Truth:** Bank/cash balances come exclusively from active `financial_accounts`. Non-cash assets come from `assets` (skipping linked duplicates). Monthly cash flows exclude internal transfers. Profile estimates remain strictly separated from recorded transactions.
2. **Atomic Transfers & Mutations:** Internal transfers debit source and credit destination within one atomic transaction (`BEGIN IMMEDIATE` in SQLite, `@firestore.transactional` in Firestore). Replay protection uses idempotency keys.
3. **Strict User Isolation:** Every API endpoint derives `user_id` exclusively from the verified auth token — never from a client parameter. Firestore & Storage rules independently enforce `request.auth.uid == userId` with default-deny fallback.
4. **Clear Separation of Concerns:** Deterministic Python formulas handle financial math; scikit-learn models (`TF-IDF + LogisticRegression`, `Ridge / RandomForest`, `IsolationForest`) handle classification, forecasting, and anomaly detection; constraint-based optimisation compares feasible strategies; Gemini explains verified backend outputs.
