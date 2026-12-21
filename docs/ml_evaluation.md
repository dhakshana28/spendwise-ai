# ML Evaluation & Honesty Report

## 1. Transaction Categoriser (`FeatureUnion(word + char_wb TF-IDF) + Classifier Benchmark`)
- Script: `backend/app/ml_engine/train_models.py`
- Artifact: `backend/trained_models/categorizer.joblib`
- Metrics file: `backend/trained_models/metrics.json`
- Corpus: `backend/datasets/transaction_categorizer_corpus.csv` (**488 unique deduplicated** Indian banking narration templates across 15 categories — strictly for model training/evaluation, never shown as user data).

### Improvement Summary (Before vs After)
| Iteration | Corpus | Features / Model | Holdout Acc | Holdout Weighted F1 | 5-Fold CV Mean F1 |
|---|---|---|---|---|---|
| Baseline (v1) | 130 | Word TF-IDF + LogisticRegression | 0.6364 | 0.5986 | 0.5497 ± 0.0714 |
| **Upgraded (v2)** | **488** | **Word+Char TF-IDF + SGD (LogLoss)** | **0.7869** | **0.7847** | **0.8281 ± 0.0288** |

### Full v2 Model Benchmark (Identical Leak-Free Stratified Splits)
| Model | Holdout Accuracy | Holdout Weighted F1 | 5-Fold CV Mean F1 | Std |
|---|---|---|---|---|
| **SGD_LogLoss (Selected)** | **0.7869** | **0.7847** | **0.8281** | 0.0288 |
| CalibratedLinearSVC | 0.8033 | 0.8049 | 0.8267 | 0.0316 |
| LogisticRegression | 0.7787 | 0.7774 | 0.8163 | 0.0323 |
| ComplementNB | 0.8033 | 0.8063 | 0.7972 | 0.0146 |

### Confidence-Based Categorisation Policy
1. **`p >= 0.55`:** Confident ML prediction (`needs_review: false`).
2. **Regex Merchant Fallback:** When ML confidence `< 0.55`, checks verified Indian merchant patterns (`source: "rule_fallback"`, `needs_review: false`).
3. **`0.35 <= p < 0.55`:** Returns suggested category flagged for manual review (`needs_review: true`, badge shown in Flutter review screen).
4. **`p < 0.35`:** Returns `"Other expenses"` / `"Other income"` with `source: "manual_review_required"` and `needs_review: true`.
5. User corrections are logged in `category_feedback` for future retraining.

## 2. Anomaly Detection
- Uses **Isolation Forest** (`contamination=0.10`, `random_state=42`) on log-amount and category-median ratio when **>= 15 expense transactions** exist.
- Falls back to transparent **IQR outlier rules** for 5–14 expenses.
- Displays `insufficient_data` when fewer than 5 expenses exist.

## 3. Expense Forecasting
- Strictly chronological train/test evaluation (zero future data leakage).
- Compares **Moving Average Baseline**, **Linear Regression**, and **Random Forest Regression** using **MAE** and **RMSE** when >= 6 months of history exist.
