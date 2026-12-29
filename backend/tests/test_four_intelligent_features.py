"""Comprehensive tests for Modules 12–15:
- AI Safe-to-Spend Engine
- Intelligent Budget Planner
- Predictive Financial Calendar
- Portfolio Risk Analysis
+ AI Chat execution & strict cross-user data isolation.
"""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.config.settings import Settings, get_settings
from app.financial_engine.intelligent_features import (
    analyze_portfolio_risk,
    build_financial_calendar,
    compute_safe_to_spend,
    evaluate_budget_plan,
    generate_budget_proposal,
)
from app.main import app
from app.repositories.store import LocalSQLiteStore, override_store


@pytest.fixture()
def client(tmp_path):
    settings = Settings(
        app_env="test",
        storage_backend="local",
        local_db_path=str(tmp_path / "intel_suite.sqlite3"),
        allow_dev_auth=True,
        gemini_api_key="",
    )
    store = LocalSQLiteStore(settings.local_db_path)
    override_store(store)
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.pop(get_settings, None)
    override_store(None)
    store.close()


def test_safe_to_spend_multi_bank_cash_zero_balance_and_shortfall():
    # Multi-bank + cash wallet + upcoming EMI + emergency reserve
    accounts = [
        {"id": "a1", "status": "active", "current_balance_paise": 300_000 * 100},
        {"id": "w1", "status": "active", "current_balance_paise": 20_000 * 100},
        # Overdraft negative account MUST NOT reduce/fake liquid pool beyond 0
        {"id": "od1", "status": "active", "current_balance_paise": -15_000 * 100},
    ]
    liabilities = [{"id": "l1", "monthly_emi_paise": 15_000 * 100}]
    profile = {
        "monthly_take_home_salary": 90_000,
        "monthly_living_expenses_estimate": 30_000,
        "preferred_emergency_months": 3,
    }
    res = compute_safe_to_spend(
        accounts=accounts,
        transactions=[],
        liabilities=liabilities,
        goals=[],
        profile=profile,
        today=date(2026, 6, 15),
        salary_day_of_month=1,
    )
    assert res["available_liquid_cash"] == 320_000.0
    assert res["safe_to_spend_today"] > 0
    assert res["remaining_monthly_capacity"] > 0
    assert res["until_next_payday_capacity"] >= 0

    # Zero balance -> safe_to_spend strictly 0
    z = compute_safe_to_spend(
        accounts=[],
        transactions=[],
        liabilities=liabilities,
        goals=[],
        profile=profile,
        today=date(2026, 6, 15),
    )
    assert z["available_liquid_cash"] == 0.0
    assert z["safe_to_spend_today"] == 0.0
    assert z["projected_shortfall"] > 0

    # Delayed salary increases days_to_payday cleanly
    d = compute_safe_to_spend(
        accounts=accounts,
        transactions=[],
        liabilities=liabilities,
        goals=[],
        profile=profile,
        today=date(2026, 6, 15),
        salary_day_of_month=1,
        delayed_salary_days=10,
    )
    assert d["days_to_payday"] == res["days_to_payday"] + 10


def test_budget_proposal_overspending_and_never_auto_saves():
    txns = [
        {"transaction_type": "income", "category": "Salary", "amount_paise": 80_000 * 100, "transaction_date": "2026-04-01"},
        {"transaction_type": "expense", "category": "Food", "amount_paise": 9_000 * 100, "transaction_date": "2026-04-10"},
        {"transaction_type": "expense", "category": "Shopping", "amount_paise": 12_000 * 100, "transaction_date": "2026-04-12"},
        {"transaction_type": "income", "category": "Salary", "amount_paise": 80_000 * 100, "transaction_date": "2026-05-01"},
        {"transaction_type": "expense", "category": "Food", "amount_paise": 10_000 * 100, "transaction_date": "2026-05-11"},
        {"transaction_type": "expense", "category": "Shopping", "amount_paise": 15_000 * 100, "transaction_date": "2026-05-15"},
    ]
    prop = generate_budget_proposal(transactions=txns, liabilities=[], goals=[], profile={})
    assert prop["months_of_history"] == 2
    assert prop["has_sufficient_history"] is False  # < 3 months honestly flagged
    cats = {c["category"]: c["proposed_limit"] for c in prop["categories"]}
    assert cats["Food"] == 9500.0

    # Overspending alert on saved budget
    saved = {"categories": [{"category": "Shopping", "limit": 10_000}, {"category": "Custom Pet", "limit": 2_000}]}
    ev = evaluate_budget_plan(
        saved_budget=saved,
        transactions=[
            {"transaction_type": "expense", "category": "Shopping", "amount_paise": 13_500 * 100, "transaction_date": "2026-05-20"},
            {"transaction_type": "expense", "category": "Custom Pet", "amount_paise": 1_700 * 100, "transaction_date": "2026-05-21"},
        ],
        liabilities=[],
        goals=[],
        profile={"monthly_take_home_salary": 80_000},
        today=date(2026, 5, 22),
    )
    assert ev["has_saved_budget"] is True
    severities = {a["category"]: a["severity"] for a in ev["alerts"]}
    assert severities["Shopping"] == "critical"
    assert severities["Custom Pet"] == "warning"


def test_calendar_leap_year_month_end_recurring_and_review():
    # Leap year Feb 2024 day 31 clamps cleanly to 2024-02-29
    cal_leap = build_financial_calendar(
        month_str="2024-02",
        accounts=[{"id": "a1", "status": "active", "current_balance_paise": 5_000 * 100}],
        transactions=[
            {"transaction_type": "expense", "description": "Netflix Plan", "category": "Subscriptions", "amount_paise": 649 * 100, "transaction_date": "2023-12-15"},
            {"transaction_type": "expense", "description": "Netflix Plan", "category": "Subscriptions", "amount_paise": 649 * 100, "transaction_date": "2024-01-15"},
        ],
        liabilities=[{"id": "l1", "name": "Car Loan", "monthly_emi_paise": 15_000 * 100, "due_day_of_month": 31}],
        assets=[{"id": "fd1", "name": "SBI FD", "current_value_paise": 50_000 * 100, "maturity_date": "2024-02-20"}],
        goals=[{"id": "g1", "name": "Laptop", "target_amount": 60_000, "target_date": "2024-02-28"}],
        custom_events=[{"id": "c1", "title": "Salary", "direction": "inflow", "amount": 75_000, "day_of_month": 31, "is_recurring": True}],
        reviewed_events=[],
    )
    dates_by_title = {e["title"]: e["event_date"] for e in cal_leap["events"]}
    assert dates_by_title["Salary"] == "2024-02-29"
    assert dates_by_title["Car Loan EMI / Due"] == "2024-02-29"
    assert dates_by_title["SBI FD Maturity"] == "2024-02-20"
    assert any(e["event_type"] == "inferred_recurring" for e in cal_leap["events"])

    # Dismissing inferred recurring event hides it cleanly
    inf_key = next(e["event_key"] for e in cal_leap["events"] if e["event_type"] == "inferred_recurring")
    cal_after = build_financial_calendar(
        month_str="2024-02",
        accounts=[{"id": "a1", "status": "active", "current_balance_paise": 5_000 * 100}],
        transactions=[
            {"transaction_type": "expense", "description": "Netflix Plan", "category": "Subscriptions", "amount_paise": 649 * 100, "transaction_date": "2023-12-15"},
            {"transaction_type": "expense", "description": "Netflix Plan", "category": "Subscriptions", "amount_paise": 649 * 100, "transaction_date": "2024-01-15"},
        ],
        liabilities=[],
        assets=[],
        goals=[],
        custom_events=[],
        reviewed_events=[{"event_key": inf_key, "status": "dismissed"}],
    )
    assert all(e["event_key"] != inf_key for e in cal_after["events"])


def test_portfolio_risk_concentration_dedup_and_stress_shocks():
    assets = [
        {"id": "mf1", "name": "Index Fund", "category": "stocks", "current_value_paise": 800_000 * 100, "purchase_value_paise": 650_000 * 100, "is_liquid": True, "has_lock_in": False},
        # Duplicate ID MUST be ignored
        {"id": "mf1", "name": "Index Fund Dup", "category": "stocks", "current_value_paise": 800_000 * 100, "purchase_value_paise": 650_000 * 100, "is_liquid": True, "has_lock_in": False},
        # Bank-linked asset MUST be skipped to avoid double-counting
        {"id": "lnk1", "name": "Linked Savings", "category": "fixed_deposit", "current_value_paise": 200_000 * 100, "linked_account_id": "a1"},
        {"id": "ppf1", "name": "PPF", "category": "ppf", "current_value_paise": 200_000 * 100, "purchase_value_paise": 180_000 * 100, "is_liquid": False, "has_lock_in": True},
    ]
    res = analyze_portfolio_risk(
        assets=assets,
        accounts=[{"id": "a1", "bank_name": "SBI", "status": "active", "current_balance_paise": 600_000 * 100}],
        equity_shock_pct=-25.0,
        unexpected_withdrawal=50_000.0,
    )
    assert res["total_portfolio_value"] == 1_000_000.0
    assert res["liquid_value"] == 800_000.0
    assert res["locked_value"] == 200_000.0
    assert res["historical_market_metrics_available"] is False
    assert res["hhi_concentration_index"] >= 6000.0
    assert res["overall_risk_label"] == "High Concentration"
    # Stressed: 8L * 0.75 + 2L - 50k = 7.5L
    assert res["stress_simulation"]["stressed_portfolio_value"] == 750_000.0
    assert any("DICGC" in f["title"] for f in res["risk_flags"])


def test_intelligent_api_routes_and_user_isolation(client: TestClient):
    u1 = {"Authorization": "Bearer dev:u_intel_1"}
    u2 = {"Authorization": "Bearer dev:u_intel_2"}

    client.post("/api/v1/accounts", headers=u1, json={"bank_name": "HDFC", "nickname": "Salary", "opening_balance": 200000})
    client.post("/api/v1/assets", headers=u1, json={"name": "Equity MF", "category": "mutual_fund", "purchase_value": 100000, "current_value": 120000, "is_liquid": True})
    client.put("/api/v1/budgets/current", headers=u1, json={"categories": [{"category": "Food", "limit": 8000}]})
    client.post("/api/v1/calendar/events", headers=u1, json={"title": "Rent", "direction": "outflow", "amount": 18000, "day_of_month": 5})

    # u1 sees own data
    assert client.get("/api/v1/safe-to-spend", headers=u1).json()["available_liquid_cash"] == 200000.0
    assert client.get("/api/v1/budgets/current", headers=u1).json()["has_saved_budget"] is True
    assert len(client.get("/api/v1/calendar?month=2026-12", headers=u1).json()["events"]) >= 1
    assert client.get("/api/v1/portfolio/risk", headers=u1).json()["total_portfolio_value"] == 120000.0

    # u2 is strictly isolated
    assert client.get("/api/v1/safe-to-spend", headers=u2).json()["available_liquid_cash"] == 0.0
    assert client.get("/api/v1/budgets/current", headers=u2).json()["has_saved_budget"] is False
    assert len(client.get("/api/v1/calendar?month=2026-12", headers=u2).json()["events"]) == 0
    assert client.get("/api/v1/portfolio/risk", headers=u2).json()["total_portfolio_value"] == 0.0

    # AI Chat executes new engines directly
    r_ai = client.post(
        "/api/v1/assistant/message",
        headers=u1,
        json={"message": "How much can I spend today?", "include_financial_context": True, "consent_confirmed": True},
    )
    assert r_ai.status_code == 200
    assert "safe_to_spend_analysis" in r_ai.json()["verified_facts"]
