# SpendWise AI — Automated Testing & Verification Report

Date: 2026-12-21

## Summary of Actual Test Results

| Suite | Command | Result |
|---|---|---|
| Backend Static Lint | `python -m ruff check app tests` | **Passed** (`All checks passed!`, 0 errors) |
| Backend Unit & Integration Tests | `python -m pytest -q` | **Passed** (`33 passed in 5.99s`) |
| ML Categoriser Training | `python app/ml_engine/train_models.py` | **Passed** (`categorizer.joblib` & `metrics.json` generated; holdout acc `0.6364`, weighted F1 `0.5986`, 5-fold CV F1 `0.5497 ± 0.0714`) |
| Flutter Static Analysis | `flutter analyze` | **Passed** (`No issues found!`, 0 errors / 0 warnings / 0 infos) |
| Flutter Unit & Widget Tests | `flutter test --reporter expanded` | **Passed** (`7 passed! All tests passed!`) |
| Firebase Indexes Validation | PowerShell `ConvertFrom-Json` | **Passed** |
| Firebase Rules Delimiter Check | Automated check by `firestore-rules-author` | **Passed** (balanced braces/parens/brackets across all 20 subcollections) |

## Verified Mandatory Financial Invariants
- Bank-to-cash ATM withdrawal (`₹10,000`) decreases bank balance by `₹10,000`, increases cash wallet by `₹10,000`, keeps total assets unchanged, and records **zero income/expense**.
- Idempotency key replay on `/api/v1/transfers` does not duplicate transfers.
- Insufficient-fund transfers return HTTP `400` unless overdraft is explicitly configured.
- Transaction updates and deletions atomically adjust account balances and reconcile with `/ledger-check`.
- Duplicate bank statement CSV re-imports skip already-recorded transactions (`skipped_duplicates == 2`).
- Reducing-balance EMI (`₹10,00,000`, `9%`, `60 mo` → `₹20,758.36`), zero-interest EMI (`₹1,20,000`, `0%`, `12 mo` → `₹10,000.00`), exact final-month amortisation closure (`closing_balance == 0.0`), and prepayment savings verified.
- Cumulative/non-cumulative FD, RD, SIP (beginning/end/zero-return), SWP (depletion & negative return), Lump Sum, Goals, and Emergency Fund verified.
- Strategy A–F optimiser enforces non-overlapping allocation summing to `available_capital` and respects protected emergency reserves.
- Stress test simulator flags unsustainable job-loss depletion and market-loss corpus reductions.
- New users receive zero fabricated balances, empty arrays, `score: null`, and `status: "insufficient_data"`.
- Cross-user isolation verified (`user_bob` cannot list or read `user_alice`'s account).
- ReportLab PDF generation returns valid `%PDF-` binary output.

## Not Executed / Blocked by Environment
- **Firebase Cloud Deploy & Rules Emulator Tests:** No `firebase.json` / `.firebaserc` project has been selected yet.
- **Live Gemini API Verification:** No `GEMINI_API_KEY` configured in environment; verified deterministic fallback path.
- **PaddleOCR Execution:** `paddleocr` is optional and not installed in this Python 3.13 Windows environment; OpenCV preprocessing and digital PDF/CSV extraction are implemented and verified.
- **Android APK Build & On-Device Integration Tests:** No Android emulator/device or release signing keystore (`key.properties`) attached; Gradle Maven download requires online access outside the sandbox proxy.
