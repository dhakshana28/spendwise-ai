"""Spending analytics, Isolation Forest anomaly detection & chronological expense forecasting.

Strict honesty rules:
- Never fabricate predictions or anomalies for new users with insufficient data.
- Forecast evaluation uses chronological train/test splits (never leaking future data).
- Unusual transactions are flagged for review — never automatically labelled fraudulent.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date
from typing import Any

import numpy as np
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.utils.dates import add_months, month_key, parse_date_flexible
from app.utils.money import paise_to_float, round_inr


def _monthly_series(transactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate actual transactions into chronological YYYY-MM buckets (excluding internal transfers)."""
    buckets: dict[str, dict[str, int]] = defaultdict(
        lambda: {"income": 0, "expense": 0, "essential": 0, "discretionary": 0, "loan": 0, "investment": 0}
    )
    for t in transactions:
        ttype = t.get("transaction_type")
        if ttype in {"transfer_in", "transfer_out"}:
            continue
        raw_date = t.get("transaction_date")
        if not raw_date:
            continue
        try:
            mk = month_key(str(raw_date))
        except Exception:
            continue
        try:
            amt = int(t.get("amount_paise", 0) or 0)
        except (TypeError, ValueError):
            continue
        if ttype in {"income", "refund"}:
            buckets[mk]["income"] += amt
        elif ttype == "expense":
            buckets[mk]["expense"] += amt
            if t.get("is_essential", True):
                buckets[mk]["essential"] += amt
            else:
                buckets[mk]["discretionary"] += amt
        elif ttype in {"loan_principal", "loan_interest"}:
            buckets[mk]["loan"] += amt
        elif ttype == "investment_contribution":
            buckets[mk]["investment"] += amt

    ordered = sorted(buckets.keys())
    return [
        {
            "month": mk,
            "income": paise_to_float(buckets[mk]["income"]),
            "expenses": paise_to_float(buckets[mk]["expense"]),
            "essential_expenses": paise_to_float(buckets[mk]["essential"]),
            "discretionary_expenses": paise_to_float(buckets[mk]["discretionary"]),
            "loan_outflow": paise_to_float(buckets[mk]["loan"]),
            "investment_contributions": paise_to_float(buckets[mk]["investment"]),
            "surplus": paise_to_float(buckets[mk]["income"] - buckets[mk]["expense"] - buckets[mk]["loan"]),
        }
        for mk in ordered
    ]


def analyze_spending(
    transactions: list[dict[str, Any]],
    months_window: int = 12,
    include_anomalies: bool = True,
    reviewed_anomalies: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Compute category breakdowns, monthly trends, recurring/subscription patterns & anomalies."""
    consumption = [t for t in transactions if t.get("transaction_type") == "expense"]
    if not transactions:
        return {
            "has_data": False,
            "message": "No transactions recorded yet. Add or import transactions to unlock spending insights.",
            "category_breakdown": [],
            "monthly_trends": [],
            "top_categories": [],
            "essential_total": 0.0,
            "discretionary_total": 0.0,
            "total_expenses": 0.0,
            "total_income": 0.0,
            "expense_growth_pct": None,
            "recurring_payments": [],
            "subscriptions": [],
            "anomalies": {"status": "insufficient_data", "method": "none", "items": [], "note": "Need transactions first."},
        }

    monthly = _monthly_series(transactions)[-months_window:]
    cat_totals: dict[str, int] = defaultdict(int)
    cat_counts: dict[str, int] = defaultdict(int)
    essential_paise = 0
    discretionary_paise = 0
    desc_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for t in consumption:
        amt = int(t.get("amount_paise", 0))
        cat = t.get("category", "Other expenses")
        cat_totals[cat] += amt
        cat_counts[cat] += 1
        if t.get("is_essential", True):
            essential_paise += amt
        else:
            discretionary_paise += amt
        norm_desc = " ".join(str(t.get("description", "")).lower().strip().split())[:40]
        if norm_desc:
            desc_groups[norm_desc].append(t)

    total_exp_paise = essential_paise + discretionary_paise
    total_inc_paise = sum(
        int(t.get("amount_paise", 0))
        for t in transactions
        if t.get("transaction_type") in {"income", "refund"}
    )

    breakdown = [
        {
            "category": cat,
            "amount": paise_to_float(paise),
            "count": cat_counts[cat],
            "percentage": round((paise / total_exp_paise * 100.0), 2) if total_exp_paise > 0 else 0.0,
        }
        for cat, paise in sorted(cat_totals.items(), key=lambda x: x[1], reverse=True)
    ]

    expense_growth_pct: float | None = None
    if len(monthly) >= 2 and monthly[-2]["expenses"] > 0:
        expense_growth_pct = round(
            (monthly[-1]["expenses"] - monthly[-2]["expenses"]) / monthly[-2]["expenses"] * 100.0, 2
        )

    # Detect recurring payments & subscriptions (explicitly flagged OR repeated across >= 2 distinct months)
    recurring_payments: list[dict[str, Any]] = []
    subscriptions: list[dict[str, Any]] = []
    for norm_desc, group in desc_groups.items():
        distinct_months = {month_key(g["transaction_date"]) for g in group}
        flagged = any(g.get("is_recurring") for g in group)
        if flagged or len(distinct_months) >= 2:
            avg_amt = paise_to_float(round(sum(int(g.get("amount_paise", 0)) for g in group) / len(group)))
            cat = group[0].get("category", "Other expenses")
            entry = {
                "description": group[0].get("description", norm_desc),
                "category": cat,
                "average_amount": avg_amt,
                "occurrences": len(group),
                "months_seen": len(distinct_months),
                "explicitly_marked": flagged,
            }
            recurring_payments.append(entry)
            if cat.lower() == "subscriptions":
                subscriptions.append(entry)

    anomalies = (
        detect_anomalies(consumption, reviewed_anomalies=reviewed_anomalies)
        if include_anomalies
        else {"status": "deferred", "method": "none", "items": [], "note": "Run on Spending Analytics screen."}
    )

    return {
        "has_data": True,
        "category_breakdown": breakdown,
        "top_categories": breakdown[:5],
        "monthly_trends": monthly,
        "essential_total": paise_to_float(essential_paise),
        "discretionary_total": paise_to_float(discretionary_paise),
        "total_expenses": paise_to_float(total_exp_paise),
        "total_income": paise_to_float(total_inc_paise),
        "expense_growth_pct": expense_growth_pct,
        "recurring_payments": sorted(recurring_payments, key=lambda x: x["average_amount"], reverse=True)[:15],
        "subscriptions": sorted(subscriptions, key=lambda x: x["average_amount"], reverse=True)[:15],
        "anomalies": anomalies,
    }


def detect_anomalies(
    expenses: list[dict[str, Any]],
    reviewed_anomalies: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Use Isolation Forest when sufficient history exists (>= 15 expenses); else rule check."""
    reviewed = reviewed_anomalies or {}
    if len(expenses) < 5:
        return {
            "status": "insufficient_data",
            "method": "none",
            "items": [],
            "note": "At least 5 expense transactions are needed for spending checks (15+ for Isolation Forest).",
        }

    amounts = np.array([paise_to_float(int(e.get("amount_paise", 0))) for e in expenses], dtype=float)
    items: list[dict[str, Any]] = []

    if len(expenses) >= 15:
        method = "isolation_forest"
        log_amounts = np.log1p(np.maximum(amounts, 0.0)).reshape(-1, 1)
        # Behavioral features: log-amount, category-median ratio, category frequency share, weekend indicator
        cat_vals: dict[str, list[float]] = defaultdict(list)
        for e, amt in zip(expenses, amounts, strict=False):
            cat_vals[e.get("category", "Other expenses")].append(amt)
        cat_medians = {k: float(np.median(v)) for k, v in cat_vals.items()}
        total_n = max(len(expenses), 1)
        ratios = np.array(
            [
                amt / max(cat_medians[e.get("category", "Other expenses")], 1.0)
                for e, amt in zip(expenses, amounts, strict=False)
            ],
            dtype=float,
        ).reshape(-1, 1)
        freq_shares = np.array(
            [len(cat_vals[e.get("category", "Other expenses")]) / total_n for e in expenses],
            dtype=float,
        ).reshape(-1, 1)
        is_weekend = np.array(
            [
                1.0 if parse_date_flexible(e["transaction_date"]).weekday() >= 5 else 0.0
                if e.get("transaction_date")
                else 0.0
                for e in expenses
            ],
            dtype=float,
        ).reshape(-1, 1)
        features = np.hstack([log_amounts, ratios, freq_shares, is_weekend])

        model = IsolationForest(contamination=0.10, random_state=42)
        preds = model.fit_predict(features)
        scores = model.decision_function(features)

        for e, amt, pred, score in zip(expenses, amounts, preds, scores, strict=False):
            tid = str(e["id"])
            review_state = reviewed.get(tid)
            if review_state == "dismissed":
                continue
            if pred == -1 and amt >= float(np.median(amounts)):
                cat_med = cat_medians[e.get("category", "Other expenses")]
                ratio = amt / max(cat_med, 1.0)
                items.append({
                    "transaction_id": tid,
                    "description": e.get("description", ""),
                    "category": e.get("category", "Other expenses"),
                    "transaction_date": e.get("transaction_date", ""),
                    "amount": float(round_inr(amt)),
                    "category_median": float(round_inr(cat_med)),
                    "ratio_to_median": round(float(ratio), 2),
                    "anomaly_score": round(float(score), 4),
                    "review_status": review_state or "pending",
                    "reason": (
                        f"{ratio:.1f}x your typical {e.get('category', 'category')} "
                        f"median of ₹{cat_med:,.0f}. Review only — not automatically flagged as fraud."
                    ),
                })
        note = "Detected using Isolation Forest on log-amount, category-median ratio, category frequency & weekend pattern. Unusual does not mean fraudulent."
    else:
        method = "rule_based_iqr"
        q1, q3 = float(np.percentile(amounts, 25)), float(np.percentile(amounts, 75))
        iqr = q3 - q1
        threshold = max(q3 + 1.5 * iqr, float(np.median(amounts)) * 2.5)
        for e, amt in zip(expenses, amounts, strict=False):
            tid = str(e["id"])
            review_state = reviewed.get(tid)
            if review_state == "dismissed":
                continue
            if amt > threshold:
                items.append({
                    "transaction_id": tid,
                    "description": e.get("description", ""),
                    "category": e.get("category", "Other expenses"),
                    "transaction_date": e.get("transaction_date", ""),
                    "amount": float(round_inr(amt)),
                    "category_median": float(round_inr(np.median(amounts))),
                    "anomaly_score": round(float((amt - threshold) / max(threshold, 1.0)), 4),
                    "review_status": review_state or "pending",
                    "reason": (
                        f"Exceeds simple IQR outlier threshold (₹{threshold:,.0f}). "
                        "Review only — not automatically flagged as fraud."
                    ),
                })
        note = "Fewer than 15 expenses available; used transparent IQR rule-based check instead of Isolation Forest."

    items.sort(key=lambda x: x["amount"], reverse=True)
    return {"status": "ok", "method": method, "items": items[:10], "note": note}


def forecast_expenses(
    transactions: list[dict[str, Any]],
    horizon_months: int = 3,
    profile_monthly_income: float = 0.0,
) -> dict[str, Any]:
    """Chronological expense forecasting comparing Moving Average, Linear & Random Forest."""
    series = _monthly_series(transactions)
    non_empty = [s for s in series if s["expenses"] > 0 or s["income"] > 0]
    n = len(non_empty)

    if n == 0:
        return {
            "status": "insufficient_data",
            "selected_model": "none",
            "horizon_months": horizon_months,
            "historical": [],
            "forecasts": [],
            "model_comparison": [],
            "expected_monthly_income": float(round_inr(profile_monthly_income)),
            "limitations": [
                "No historical expense records found. Add at least 1 month of expenses (6+ months recommended for ML forecasting)."
            ],
        }

    exp_vals = np.array([s["expenses"] for s in non_empty], dtype=float)
    inc_vals = np.array([s["income"] for s in non_empty], dtype=float)
    avg_income = float(np.mean(inc_vals[inc_vals > 0])) if np.any(inc_vals > 0) else profile_monthly_income
    last_month_str = non_empty[-1]["month"]
    last_date = parse_date_flexible(f"{last_month_str}-01")

    model_comparison: list[dict[str, Any]] = []
    forecasts: list[dict[str, Any]] = []
    limitations: list[str] = []

    if n < 6:
        selected_model = "moving_average_baseline"
        window = min(3, n)
        pred_val = float(np.mean(exp_vals[-window:]))
        std_val = float(np.std(exp_vals[-window:])) if window > 1 else pred_val * 0.10
        model_comparison.append({
            "model": "Moving Average Baseline",
            "mae": None,
            "rmse": None,
            "note": f"Used {window}-month average because only {n} month(s) of history exist.",
        })
        limitations.append(
            f"Only {n} month(s) of historical data available; ML models require at least 6 months for chronological evaluation."
        )
        for step in range(1, horizon_months + 1):
            fdate: date = add_months(last_date, step)
            low = max(0.0, pred_val - 1.28 * std_val)
            high = pred_val + 1.28 * std_val
            forecasts.append({
                "month": month_key(fdate),
                "predicted_expenses": float(round_inr(pred_val)),
                "lower_bound": float(round_inr(low)),
                "upper_bound": float(round_inr(high)),
                "expected_monthly_surplus": float(round_inr(avg_income - pred_val)),
            })
    else:
        # Build supervised lag features (chronological order strictly preserved)
        month_nums = np.array([int(s["month"].split("-")[1]) for s in non_empty], dtype=float)
        x_rows: list[list[float]] = []
        y_rows: list[float] = []
        for idx in range(2, n):
            lag1 = exp_vals[idx - 1]
            lag2 = exp_vals[idx - 2]
            roll_mean = float(np.mean(exp_vals[max(0, idx - 3):idx]))
            m_sin = math.sin(2.0 * math.pi * month_nums[idx] / 12.0)
            m_cos = math.cos(2.0 * math.pi * month_nums[idx] / 12.0)
            x_rows.append([float(idx), lag1, lag2, roll_mean, m_sin, m_cos])
            y_rows.append(float(exp_vals[idx]))

        x_arr = np.array(x_rows, dtype=float)
        y_arr = np.array(y_rows, dtype=float)
        split = max(2, int(len(x_arr) * 0.75))
        if split >= len(x_arr):
            split = len(x_arr) - 1

        x_train, x_test = x_arr[:split], x_arr[split:]
        y_train, y_test = y_arr[:split], y_arr[split:]

        # 1. Moving average baseline (evaluated on same holdout slice)
        ma_preds = np.array([float(row[3]) for row in x_test], dtype=float)
        ma_mae = float(mean_absolute_error(y_test, ma_preds))
        ma_rmse = float(root_mean_squared_error(y_test, ma_preds))
        model_comparison.append({"model": "Moving Average Baseline", "mae": round(ma_mae, 2), "rmse": round(ma_rmse, 2)})

        # 2. Regularized Linear Regression (Ridge with scaling prevents small-sample collinear blowup)
        lr = make_pipeline(StandardScaler(), Ridge(alpha=5.0))
        lr.fit(x_train, y_train)
        lr_preds = np.maximum(0.0, lr.predict(x_test))
        lr_mae = float(mean_absolute_error(y_test, lr_preds))
        lr_rmse = float(root_mean_squared_error(y_test, lr_preds))
        model_comparison.append({"model": "Ridge Linear Regression", "mae": round(lr_mae, 2), "rmse": round(lr_rmse, 2)})

        # 3. Random Forest Regression
        rf = RandomForestRegressor(n_estimators=80, max_depth=4, random_state=42)
        rf.fit(x_train, y_train)
        rf_preds = np.maximum(0.0, rf.predict(x_test))
        rf_mae = float(mean_absolute_error(y_test, rf_preds))
        rf_rmse = float(root_mean_squared_error(y_test, rf_preds))
        model_comparison.append({"model": "Random Forest Regression", "mae": round(rf_mae, 2), "rmse": round(rf_rmse, 2)})

        # Select lowest MAE model and refit on full chronological history
        best = min(model_comparison, key=lambda c: c["mae"])
        selected_model = best["model"]
        best_rmse = best["rmse"]

        if selected_model == "Ridge Linear Regression":
            final_model = make_pipeline(StandardScaler(), Ridge(alpha=5.0)).fit(x_arr, y_arr)
        elif selected_model == "Random Forest Regression":
            final_model = RandomForestRegressor(n_estimators=80, max_depth=4, random_state=42).fit(x_arr, y_arr)
        else:
            final_model = None

        history_buf = list(exp_vals)
        for step in range(1, horizon_months + 1):
            fdate = add_months(last_date, step)
            idx_val = float(n - 1 + step)
            lag1 = history_buf[-1]
            lag2 = history_buf[-2]
            roll_mean = float(np.mean(history_buf[-3:]))
            if final_model is None:
                pred = max(0.0, roll_mean)
            else:
                m_sin = math.sin(2.0 * math.pi * fdate.month / 12.0)
                m_cos = math.cos(2.0 * math.pi * fdate.month / 12.0)
                pred = max(0.0, float(final_model.predict([[idx_val, lag1, lag2, roll_mean, m_sin, m_cos]])[0]))
            history_buf.append(pred)
            spread = max(best_rmse, pred * 0.08) * (1.0 + 0.1 * (step - 1))
            forecasts.append({
                "month": month_key(fdate),
                "predicted_expenses": float(round_inr(pred)),
                "lower_bound": float(round_inr(max(0.0, pred - spread))),
                "upper_bound": float(round_inr(pred + spread)),
                "expected_monthly_surplus": float(round_inr(avg_income - pred)),
            })
        limitations.append(
            "Forecasts assume future spending resembles past chronological patterns and cannot predict sudden emergencies."
        )

    return {
        "status": "ok",
        "selected_model": selected_model,
        "horizon_months": horizon_months,
        "months_of_history": n,
        "last_recorded_month": last_month_str,
        "historical": non_empty[-12:],
        "forecasts": forecasts,
        "model_comparison": model_comparison,
        "expected_monthly_income": float(round_inr(avg_income)),
        "limitations": limitations,
    }
