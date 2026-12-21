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

## Key Architectural Guarantees
1. **Single Authoritative Source of Truth:** Bank/cash balances come exclusively from active `financial_accounts`. Non-cash assets come from `assets` (skipping linked duplicates). Monthly cash flows exclude internal transfers. Profile estimates remain strictly separated from recorded transactions.
2. **Atomic Transfers & Mutations:** Internal transfers debit source and credit destination within one atomic transaction (`BEGIN IMMEDIATE` in SQLite, `@firestore.transactional` in Firestore). Replay protection uses idempotency keys.
3. **Strict User Isolation:** Every API endpoint derives `user_id` exclusively from the verified auth token — never from a client parameter. Firestore & Storage rules independently enforce `request.auth.uid == userId` with default-deny fallback.
4. **Grounded AI Explanations:** Gemini never performs independent financial math; verified backend Python functions calculate all numbers first, and a deterministic fallback guarantees reliable answers without a Gemini key.
