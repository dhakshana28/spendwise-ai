"""Realistic, varied chronological expense forecasting & unseen categoriser benchmarks.

All datasets below are clearly labelled synthetic benchmark profiles used strictly for
automated ML evaluation — NEVER inserted into any user's financial records.
"""

from __future__ import annotations

import math

import numpy as np

from app.ml_engine.analytics_and_forecast import forecast_expenses
from app.ml_engine.categorizer import TransactionCategorizer
from app.ml_engine.train_models import UNSEEN_EVAL_SAMPLES


def _make_monthly_txns(amounts: list[float], start_year: int = 2025, start_month: int = 1) -> list[dict]:
    txns: list[dict] = []
    y, m = start_year, start_month
    for amt in amounts:
        txns.append({
            "transaction_type": "expense",
            "amount_paise": int(round(max(100.0, amt) * 100)),
            "transaction_date": f"{y:04d}-{m:02d}-10",
            "is_essential": True,
        })
        txns.append({
            "transaction_type": "income",
            "amount_paise": 95000 * 100,
            "transaction_date": f"{y:04d}-{m:02d}-01",
            "is_essential": True,
        })
        m += 1
        if m > 12:
            m = 1
            y += 1
    return txns


def test_forecast_seasonal_salaried_household():
    """18 months with summer AC peak (May/Jun), Diwali spike (Oct/Nov), mild inflation & noise."""
    rng = np.random.default_rng(2026)
    amounts = []
    for i in range(18):
        month_num = (i % 12) + 1
        base = 34000.0 + i * 350.0
        summer = 5500.0 if month_num in (4, 5, 6) else 0.0
        diwali = 12000.0 if month_num in (10, 11) else 0.0
        noise = float(rng.normal(0, 1800.0))
        amounts.append(base + summer + diwali + noise)

    fc = forecast_expenses(_make_monthly_txns(amounts), horizon_months=3)
    assert fc["status"] == "ok"
    assert fc["months_of_history"] == 18
    assert len(fc["model_comparison"]) == 3
    for row in fc["model_comparison"]:
        assert row["mae"] is not None and row["mae"] > 0
        assert row["rmse"] is not None and row["rmse"] >= row["mae"]
    for step in fc["forecasts"]:
        assert step["lower_bound"] <= step["predicted_expenses"] <= step["upper_bound"]


def test_forecast_rising_lifestyle_with_irregular_shocks():
    """18 months with gradual drift plus two abrupt repair/medical outlier months."""
    rng = np.random.default_rng(42)
    amounts = [28000.0 + i * 700.0 + float(rng.normal(0, 1500.0)) for i in range(18)]
    amounts[5] += 22000.0   # Car repair shock
    amounts[13] += 18000.0  # Medical shock

    fc = forecast_expenses(_make_monthly_txns(amounts), horizon_months=3)
    assert fc["status"] == "ok"
    assert len(fc["forecasts"]) == 3
    assert all(f["predicted_expenses"] > 20000 for f in fc["forecasts"])
    assert all(math.isfinite(m["mae"]) and math.isfinite(m["rmse"]) for m in fc["model_comparison"])


def test_forecast_volatile_freelancer_profile():
    """High month-to-month variance simulating irregular freelancer household expenses."""
    rng = np.random.default_rng(99)
    amounts = [float(max(12000.0, 32000.0 + rng.normal(0, 9500.0))) for _ in range(18)]
    fc = forecast_expenses(_make_monthly_txns(amounts), horizon_months=3)
    assert fc["status"] == "ok"
    assert all(m["rmse"] > 0 for m in fc["model_comparison"])
    assert fc["forecasts"][0]["upper_bound"] > fc["forecasts"][0]["lower_bound"]


def test_forecast_short_history_falls_back_honestly():
    """4 months (<6) must NOT fabricate ML MAE/RMSE metrics."""
    txns = _make_monthly_txns([22000, 25000, 23500, 24000])
    fc = forecast_expenses(txns, horizon_months=3)
    assert fc["status"] == "ok"
    assert fc["selected_model"] == "moving_average_baseline"
    assert fc["model_comparison"][0]["mae"] is None
    assert fc["model_comparison"][0]["rmse"] is None


def test_unseen_narration_generalization_no_leakage():
    """Verify trained categorizer + rule fallback handles unseen Indian banking narrations."""
    cat = TransactionCategorizer()
    assert cat.is_loaded
    correct = 0
    for desc, expected in UNSEEN_EVAL_SAMPLES:
        tx_type = "income" if expected in {"Salary", "Business", "Freelancing", "Rental income", "Interest income"} else "expense"
        pred = cat.predict(desc, tx_type)
        if pred["category"] == expected:
            correct += 1
    acc = correct / len(UNSEEN_EVAL_SAMPLES)
    # Must achieve strong real-world generalization (>75%) on never-seen narrations
    assert acc >= 0.75, f"Unseen narration accuracy dropped to {acc:.2%}"
