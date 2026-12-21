# SpendWise AI – Smart Loan & Investment Planning Assistant

SpendWise AI is a full-stack financial decision-support mobile application built with **Flutter (Dart)**, **FastAPI (Python)**, **Scikit-learn**, **PyMuPDF**, **ReportLab**, **Firebase Security Rules**, and optional **Google Gemini AI** integration.

> **Honesty & Data Integrity Guarantee:** SpendWise AI contains zero hardcoded user balances, transactions, predictions, or recommendations. New users see clean empty states until they add accounts, wallets, or import statements.

## Repository Structure

```text
SpendWise/
├── backend/
│   ├── app/
│   │   ├── api/v1/                 # Versioned REST endpoints (/api/v1/*)
│   │   ├── ai_assistant/           # Gemini API + deterministic verified fallback
│   │   ├── config/                 # Environment-driven Pydantic settings
│   │   ├── document_processing/    # PyMuPDF, CSV (SBI/HDFC/ICICI/Axis), OpenCV OCR
│   │   ├── financial_engine/       # Exact Decimal loans, FD, RD, SIP, SWP, Lump Sum, Health
│   │   ├── ml_engine/              # TF-IDF+LogReg categoriser, Isolation Forest, Forecasting
│   │   ├── optimisation_engine/    # Constraint-based Strategies A–F grid-search optimiser
│   │   ├── repositories/           # Atomic LocalSQLiteStore & Cloud FirestoreStore
│   │   ├── schemas/                # Strict Pydantic request/response contracts
│   │   ├── security/               # Firebase ID token verification & rate limiting
│   │   ├── services/               # Atomic ledger service & ReportLab PDF generator
│   │   ├── stress_testing/         # Month-by-month stress simulator
│   │   └── utils/                  # Integer-paise monetary arithmetic, dates, IDs
│   ├── datasets/                   # Labelled ML categoriser training corpus (NOT user data)
│   ├── trained_models/             # Persisted categorizer.joblib + metrics.json
│   ├── tests/                      # 33 Pytest unit & end-to-end integration tests
│   ├── pyproject.toml
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── lib/
│   │   ├── core/                   # Theme, HTTP ApiClient, formatters, validators
│   │   ├── features/               # Auth, Dashboard, Accounts, Transactions, Analytics, Planner, AI, Profile
│   │   ├── providers/              # AuthController & ThemeController (Provider + SecureStorage)
│   │   ├── shared/widgets/         # Reusable Material 3 financial widgets
│   │   └── main.dart
│   ├── test/                       # Flutter unit & widget tests
│   └── pubspec.yaml
├── firebase/
│   ├── firestore.rules             # Owner-only rules across all 20 subcollections
│   ├── firestore.indexes.json      # Composite query indexes
│   └── storage.rules               # Owner-only statement/report storage rules
└── docs/
    ├── architecture.md
    ├── financial_formulas.md
    ├── ml_evaluation.md
    └── setup_guide.md
```

## Quick Start

### 1. Start the FastAPI Backend

```powershell
cd backend
Copy-Item .env.example .env
# For local development without Firebase credentials yet:
# Set STORAGE_BACKEND=local and ALLOW_DEV_AUTH=true in .env
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Interactive OpenAPI docs: `http://localhost:8000/docs`

### 2. Run Backend Verification

```powershell
cd backend
python -m ruff check app tests
python -m pytest -v
```

### 3. Train ML Categoriser

```powershell
cd backend
python app/ml_engine/train_models.py
```

### 4. Run Flutter Frontend

```powershell
cd frontend
flutter pub get --offline   # or `flutter pub get` when connected to pub.dev
flutter analyze
flutter test
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1
```

## Important Configuration Notes

- **Firebase Project:** Firebase CLI is logged in, but no `firebase.json`/`.firebaserc` project has been linked yet. Once you provide your Firebase Project ID (or confirm creating a new project), download `google-services.json`, deploy `firebase/firestore.rules` + `firebase/storage.rules`, and switch backend `.env` to `STORAGE_BACKEND=firestore` and `ALLOW_DEV_AUTH=false`.
- **Gemini API:** Add `GEMINI_API_KEY` only in `backend/.env` (never in Flutter). Without it, the assistant transparently uses verified deterministic backend calculations.
- **Offline Pub Environment:** Because Dart's Windows TLS stack could not validate the sandbox proxy certificate for `pub.dev`, the frontend uses verified cached versions of `provider`, `http`, `fl_chart`, `intl`, `flutter_secure_storage`, `shared_preferences`, `file_picker`, `google_fonts`, `path_provider`, `share_plus`, and `uuid`.
- **Scanned Statement OCR:** OpenCV image preprocessing is active; `paddleocr` is optional in `requirements.txt` due to Python 3.13 wheel availability on Windows. Digital PDFs and CSV statements (SBI, HDFC, ICICI, Axis, Generic) work out of the box.
