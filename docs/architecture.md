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

## Final 15-Module Architecture (5 Bottom Navigation Tabs)

SpendWise AI preserves all existing working features and organises them into **exact 15 functional modules** across the **5 bottom navigation tabs (`Home`, `Accounts`, `Planner`, `AI`, `Profile`)**:

| # | Final Module (15) | Tab | Includes |
| --- | --- | --- | --- |
| 1 | User Authentication, Profile & Settings | Profile | Firebase Auth, Financial Profile, Notifications Preferences, Theme, Language (EN/TA), Privacy, Export, Deletion |
| 2 | Financial Dashboard, Analytics & Reports | Home | Dashboard overview, Spending Analytics, PDF Report Generation & Sharing |
| 3 | Accounts, Cash & Asset Management | Accounts | Multiple bank accounts, Cash wallets, Internal transfers, Assets/Liabilities, DICGC Cover, Auto-Sweep FD |
| 4 | Income & Expense Management | Home | CRUD transactions, Recurring detection, Search/Filters, Categories |
| 5 | Bank Statement Processing | Home | PDF/CSV/Scanned OCR (ML Kit), TF-IDF + LogisticRegression categorisation & review |
| 6 | Smart Loan Planner | Planner | All loan types, Flat vs Reducing APR, Prepayment, Credit Card Payoff, Timelines & Donut Chart |
| 7 | Smart Investment Planner | Planner | FD, RD, SIP, Step-up SIP, STP, SWP, Lump Sum, FD Ladder, Bonds, Govt Schemes |
| 8 | Smart Purchase & Wealth Optimisation | Planner | Constraint optimisation, Coarse-to-Fine Grid, Pareto, Break-Even, Cash-Flow, Stress & ML/Calendar/Safe-to-Spend context |
| 9 | Financial Goal Planning | Planner | Goals, Emergency Fund, Retirement Planner, Child Future Planner |
| 10 | ML Expense Forecasting & Financial Health | Home / Planner | Moving Average, Ridge Linear, Random Forest, Isolation Forest anomaly review, Stress Testing, Health Score |
| 11 | AI Financial Assistant & Education | AI | Gemini AI (EN/TA/Tanglish), verified tool execution, Explain with AI, 25-term bilingual Glossary |
| 12 | AI Safe-to-Spend Engine | Home | Liquidity & cash-flow capacity (today/weekly/monthly/next payday), reserve breakdown, interactive what-if sliders |
| 13 | Intelligent Budget Planner | Home | Dynamic proposal (never auto-saves), category progress bars, overrun alerts, editable sliders, custom categories |
| 14 | Predictive Financial Calendar | Planner | Confirmed + inferred recurring + maturity/goal events, leap-year/month-end handling, daily cash-flow projection & reminders |
| 15 | Portfolio Risk Analysis | Accounts | Asset allocation donut, HHI concentration, liquidity vs locked, DICGC reuse, honest rule-based stress simulations |

## Key Architectural Guarantees
1. **Single Authoritative Source of Truth:** Bank/cash balances come exclusively from active `financial_accounts`. Non-cash assets come from `assets` (skipping linked duplicates). Monthly cash flows exclude internal transfers. Profile estimates remain strictly separated from recorded transactions.
2. **Atomic Transfers & Mutations:** Internal transfers debit source and credit destination within one atomic transaction (`BEGIN IMMEDIATE` in SQLite, `@firestore.transactional` in Firestore). Replay protection uses idempotency keys.
3. **Strict User Isolation:** Every API endpoint derives `user_id` exclusively from the verified auth token — never from a client parameter. Firestore & Storage rules independently enforce `request.auth.uid == userId` with default-deny fallback.
4. **Clear Separation of Concerns:** Deterministic Python formulas handle financial math; scikit-learn models (`TF-IDF + LogisticRegression`, `Ridge / RandomForest`, `IsolationForest`) handle classification, forecasting, and anomaly detection; constraint-based optimisation compares feasible strategies; Gemini explains verified backend outputs.
