# ML Evaluation & Research Methodology Report (SpendWise AI — 15 Modules)

> **Data Honesty Statement:** All training corpora and benchmark series below are clearly labelled synthetic/curated Indian banking narration templates and controlled evaluation series used **strictly for reproducible ML training and benchmarking**. They are **never** inserted into any user's financial account or displayed as real user financial history. Real-world accuracy depends on each user's unseen merchants and historical depth.

---

## 1. ML Pipeline A — Transaction Categorisation
- **Script:** `backend/app/ml_engine/train_models.py`
- **Inference:** `backend/app/ml_engine/categorizer.py` (`GET /api/v1/ml/model-info`, `POST /api/v1/transactions/categorize`, `POST /api/v1/statements/parse`)
- **Artifact:** `backend/trained_models/categorizer.joblib`
- **Metrics:** `backend/trained_models/metrics.json`
- **Corpus:** `backend/datasets/transaction_categorizer_corpus.csv` — **553 unique deduplicated** narrations (deduplicated from 556 templates) across **15 categories**, plus a strictly held-out **60-sample unseen narration benchmark** (guaranteed zero overlap after text preprocessing).
- **Features:** `FeatureUnion` of Word TF-IDF (`ngram_range=(1,2)`, `sublinear_tf=True`, `max_features=8000`) + Character TF-IDF (`char_wb`, `ngram_range=(3,5)`, `min_df=2`, `max_features=12000`).
- **Selection Policy:** Highest mean 5-fold StratifiedKFold weighted F1 on identical leak-free splits.

### Reproduced Classifier Benchmark (`metrics.json`)
| Model | Holdout Acc | Holdout Weighted F1 | Unseen Acc (n=60) | Unseen Weighted F1 | 5-Fold CV Mean F1 | Std |
| --- | --- | --- | --- | --- | --- | --- |
| **LogisticRegression (Selected)** | **0.8058** | **0.8056** | **0.9500** | **0.9460** | **0.8497** | 0.0203 |
| SGD_LogLoss | 0.8201 | 0.8178 | 0.9500 | 0.9460 | 0.8478 | 0.0168 |
| CalibratedLinearSVC | 0.8273 | 0.8250 | 0.9500 | 0.9460 | 0.8338 | 0.0241 |
| ComplementNB | 0.8129 | 0.8090 | 0.9500 | 0.9460 | 0.8278 | 0.0170 |

Additional holdout metrics for selected `LogisticRegression`:
- **Holdout Macro F1:** `0.8154`
- **Holdout Weighted Precision:** `0.8219`
- **Holdout Weighted Recall:** `0.8058`
- **Full 15×15 Confusion Matrix:** stored in `backend/trained_models/metrics.json` under `confusion_matrix`.

### Confidence-Based Categorisation Policy
1. **`p >= 0.55`:** Confident ML prediction (`source: "ml_tfidf_model"`, `needs_review: false`).
2. **Regex Fallback (`p < 0.55`):** Checks verified Indian merchant patterns (`source: "rule_fallback"`, `needs_review: false`).
3. **`0.35 <= p < 0.55`:** Suggested category flagged for review (`source: "ml_suggested_review"`, `needs_review: true`).
4. **`p < 0.35`:** Assigned `"Other expenses"` / `"Other income"` (`source: "manual_review_required"`, `needs_review: true`).
5. User corrections are preserved without overwriting raw bank statements.

### Dataset & Model Limitations
- Templates are curated Indian narration patterns; ambiguous peer-to-peer UPI descriptions (e.g., personal names with no merchant clue) cannot be classified reliably from text alone.
- `unseen_accuracy = 0.95` measures performance on the 60-sample curated unseen test set and must **not** be represented as universal real-world accuracy.

---

## 2. ML Pipeline B — Chronological Expense Forecasting
- **Implementation:** `backend/app/ml_engine/analytics_and_forecast.py` (`forecast_expenses`)
- **API & UI:** `GET /api/v1/predictions`, integrated into `POST /api/v1/loans/affordability` & `POST /api/v1/planner/purchase/optimise` (`ml_expense_forecast_context`), visualised in `ExpenseForecastScreen` (historical vs forecast `fl_chart` `LineChart`, MAE/RMSE comparison, expandable Model Information).
- **Features (zero future-data leakage):** time index, `lag1`, `lag2`, 3-month rolling average, cyclical `sin/cos` month-of-year encoding.
- **Evaluation:** Strictly chronological 75/25 holdout split (no random shuffling). Selects lowest-MAE model dynamically rather than always choosing the most complex model.
- **Insufficient Data Handling:** `< 6` months uses Moving Average Baseline (with honest notice); `0` months returns `insufficient_data` (never fabricates history).

### Controlled Synthetic Forecasting Benchmarks (`ml_benchmarks.json`)
| Pattern (18 mo) | Selected Model | MA Baseline MAE / RMSE | Ridge MAE / RMSE | Random Forest MAE / RMSE |
| --- | --- | --- | --- | --- |
| `steady_salaried` | **Random Forest Regression** | 358.33 / 420.65 | 261.51 / 304.81 | **249.32** / 308.21 |
| `trending_growth` | **Ridge Linear Regression** | 1837.50 / 1865.98 | **1431.62** / 1497.16 | 3539.69 / 3712.16 |
| `seasonal_festive` | **Ridge Linear Regression** | 1044.17 / 1215.52 | **841.34** / 876.06 | 1071.75 / 1087.18 |

*Research takeaway:* On trending and seasonal series, Ridge Linear Regression outperforms Random Forest because decision trees cannot extrapolate beyond training target bounds — justifying dynamic lowest-MAE selection.

---

## 3. ML Pipeline C — Unusual Spending Detection (`IsolationForest`)
- **Implementation:** `backend/app/ml_engine/analytics_and_forecast.py` (`detect_anomalies`)
- **API & UI:** `GET /api/v1/analytics`, `POST /api/v1/analytics/anomalies/review` (confirm/dismiss persisted per UID), surfaced in `SpendingAnalyticsScreen`.
- **Algorithm:** scikit-learn `IsolationForest(contamination=0.10, random_state=42)` when `>= 15` expenses exist; transparent IQR rule-based fallback for `5–14` expenses; `insufficient_data` below `5`.
- **4 Behavioral Features:** `log1p(amount)`, `amount / category_median`, `category_frequency_share`, `is_weekend`.
- **Controlled Synthetic Benchmark (`ml_benchmarks.json`):** 30 transactions (27 normal + 3 injected high-spend outliers across Food/Transport/Shopping) → `method: isolation_forest`, `TP = 3`, `FP = 0`, `FN = 0` (`recall = 1.0`, `precision = 1.0`).
- **Limitation:** Real labelled banking fraud datasets are not integrated; flagged items mean **unusual relative to personal spending history**, never confirmed fraud.

---

## 4. Reproducibility
Run from `backend/`:
```powershell
python app/ml_engine/train_models.py
```
Regenerates:
- `backend/trained_models/categorizer.joblib`
- `backend/trained_models/metrics.json`
- `backend/trained_models/ml_benchmarks.json`
- `backend/datasets/transaction_categorizer_corpus.csv`
