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


def test_safe_to_spend_no_emi_double_counting_when_logged_as_expense():
    today_iso = date(2026, 6, 15).isoformat()
    accounts = [{"id": "a1", "status": "active", "current_balance_paise": 200_000 * 100}]
    liabilities = [{"id": "l1", "name": "Car Loan", "monthly_emi_paise": 15_000 * 100}]
    # EMI mistakenly logged as generic expense with category "Loan repayments"
    txns = [
        {
            "transaction_type": "expense",
            "category": "Loan repayments",
            "is_essential": True,
            "amount_paise": 15_000 * 100,
            "transaction_date": today_iso,
        }
    ]
    res = compute_safe_to_spend(
        accounts=accounts,
        transactions=txns,
        liabilities=liabilities,
        goals=[],
        profile={"monthly_take_home_salary": 80_000, "monthly_living_expenses_estimate": 25_000, "preferred_emergency_months": 3},
        today=date(2026, 6, 15),
    )
    by_label = {b["label"]: b["amount"] for b in res["reserved_breakdown"]}
    assert by_label["Remaining Loan EMIs & Cards"] == 0.0


def test_purchase_optimiser_integrates_budget_sts_calendar_and_portfolio_risk(client: TestClient):
    u = {"Authorization": "Bearer dev:u_integ_opt"}
    client.post("/api/v1/accounts", headers=u, json={"bank_name": "SBI", "nickname": "Main", "opening_balance": 300000})
    client.post(
        "/api/v1/assets",
        headers=u,
        json={"name": "Small Cap Stock", "category": "stocks", "purchase_value": 400000, "current_value": 500000, "is_liquid": True},
    )
    client.post(
        "/api/v1/liabilities",
        headers=u,
        json={"name": "Home Loan", "category": "home_loan", "outstanding_balance": 1000000, "monthly_emi": 20000, "annual_interest_rate": 8.5},
    )
    assert (
        client.put(
            "/api/v1/profile",
            headers=u,
            json={
                "full_name": "Opt User",
                "monthly_take_home_salary": 90000,
                "monthly_living_expenses_estimate": 20000,
                "existing_obligations_estimate": 20000,
                "preferred_emergency_months": 6,
            },
        ).status_code
        == 200
    )
    # Budget includes 35k essentials + 20k Loan repayments (must NOT double count!) + 10k Savings
    client.put(
        "/api/v1/budgets/current",
        headers=u,
        json={
            "categories": [
                {"category": "Rent", "limit": 20000},
                {"category": "Food", "limit": 15000},
                {"category": "Loan repayments", "limit": 20000},
                {"category": "Savings & investments", "limit": 10000},
            ]
        },
    )
    # Goal stored in `financial_goals` collection
    client.post(
        "/api/v1/goals",
        headers=u,
        json={"name": "Emergency Topup", "target_amount": 300000, "existing_savings": 50000, "target_date": "2028-12-31"},
    )
    # Heavy recurring calendar outflow that causes shortfall dates
    client.post(
        "/api/v1/calendar/events",
        headers=u,
        json={"title": "Annual Insurance", "direction": "outflow", "amount": 350000, "day_of_month": 10, "is_recurring": True},
    )

    r = client.post(
        "/api/v1/planner/purchase/optimise",
        headers=u,
        json={
            "purchase_purpose": "car",
            "purchase_price": 800000,
            "use_actual_user_data": True,
            "horizon_months": 60,
            "loan_annual_rate_pct": 9.5,
            "loan_tenure_months": 60,
        },
    )
    assert r.status_code == 200
    body = r.json()
    ic = body["integrated_context"]
    # Essential floor MUST be 35,000 (Rent + Food), strictly excluding Loan repayments (20k) & Savings (10k)!
    assert ic["budget_essential_floor_applied"] == 35000.0
    assert ic["portfolio_risk_label"] == "High Concentration"
    assert len(ic["calendar_shortfall_dates"]) >= 1
    assert ic["emergency_target_protected"] >= 200000.0
    assert len(ic["integration_adjustments"]) >= 3
    # Equity-heavy & borrowing strategies carry real integrated warnings
    all_warnings = [w for s in body["strategies"] for w in s.get("warnings", [])]
    assert any("Calendar predicts cash-flow shortfall" in w for w in all_warnings)
    assert any("High Concentration" in w for w in all_warnings)


def test_ai_chat_executes_budget_calendar_and_financial_goals(client: TestClient):
    u = {"Authorization": "Bearer dev:u_ai_intel"}
    client.post("/api/v1/accounts", headers=u, json={"bank_name": "ICICI", "nickname": "Ops", "opening_balance": 150000})
    client.put(
        "/api/v1/budgets/current",
        headers=u,
        json={"categories": [{"category": "Food", "limit": 5000}, {"category": "Rent", "limit": 15000}]},
    )
    # Create an expense exceeding Food budget in current month
    today_iso = date.today().isoformat()
    client.post(
        "/api/v1/transactions",
        headers=u,
        json={
            "account_id": client.get("/api/v1/accounts", headers=u).json()[0]["id"],
            "transaction_type": "expense",
            "category": "Food",
            "description": "Restaurants",
            "amount": 6500,
            "transaction_date": today_iso,
        },
    )
    client.post(
        "/api/v1/calendar/events",
        headers=u,
        json={"title": "Office Internet Bill", "direction": "outflow", "amount": 1200, "day_of_month": 18, "is_recurring": True},
    )
    client.post(
        "/api/v1/goals",
        headers=u,
        json={"name": "New Laptop", "target_amount": 120000, "existing_savings": 20000, "target_date": "2027-12-31"},
    )

    # 1. Budget tool executes real evaluation
    r_b = client.post(
        "/api/v1/assistant/message",
        headers=u,
        json={"message": "How is my budget and am I overspending?", "include_financial_context": True, "consent_confirmed": True},
    )
    assert r_b.status_code == 200
    ba = r_b.json()["verified_facts"]["budget_analysis"]
    assert ba["has_saved_budget"] is True
    assert ba["total_spent"] == 6500.0
    assert any(a["category"] == "Food" and a["severity"] == "critical" for a in ba["alerts"])
    assert "Budget Status" in r_b.json()["reply"]

    # 2. Calendar tool includes real custom event
    r_c = client.post(
        "/api/v1/assistant/message",
        headers=u,
        json={"message": "What payments are coming up on my calendar next week?", "include_financial_context": True, "consent_confirmed": True},
    )
    assert r_c.status_code == 200
    titles = [e["title"] for e in r_c.json()["verified_facts"]["calendar_analysis"]["upcoming_events"]]
    assert "Office Internet Bill" in titles

    # 3. Safe-to-Spend tool includes real `financial_goals` monthly contribution
    r_s = client.post(
        "/api/v1/assistant/message",
        headers=u,
        json={"message": "How much can I spend today?", "include_financial_context": True, "consent_confirmed": True},
    )
    assert r_s.status_code == 200
    assert "safe_to_spend_analysis" in r_s.json()["verified_facts"]
    assert "Safe-to-Spend" in r_s.json()["reply"]


def test_calendar_event_update_reschedule_and_cross_user_isolation(client: TestClient):
    u1 = {"Authorization": "Bearer dev:u_cal_1"}
    u2 = {"Authorization": "Bearer dev:u_cal_2"}

    created = client.post(
        "/api/v1/calendar/events",
        headers=u1,
        json={"title": "Broadband", "direction": "outflow", "amount": 999, "day_of_month": 5, "is_recurring": True},
    )
    assert created.status_code == 201
    ev_id = created.json()["id"]

    # Cross-user edit/delete must return 404
    assert (
        client.put(
            f"/api/v1/calendar/events/{ev_id}",
            headers=u2,
            json={"title": "Hacked", "direction": "outflow", "amount": 1, "day_of_month": 1, "is_recurring": True},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/calendar/events/{ev_id}", headers=u2).status_code == 404

    # Owner edit succeeds
    upd = client.put(
        f"/api/v1/calendar/events/{ev_id}",
        headers=u1,
        json={"title": "Fiber Broadband", "direction": "outflow", "amount": 1199, "day_of_month": 12, "is_recurring": True},
    )
    assert upd.status_code == 200
    assert upd.json()["title"] == "Fiber Broadband"
    assert upd.json()["amount"] == 1199.0

    # Reschedule via review override_day reflects on calendar
    ev_key = f"custom_{ev_id}_2026-12"
    rev = client.post(
        "/api/v1/calendar/events/review",
        headers=u1,
        json={"event_key": ev_key, "status": "confirmed", "override_day": 20},
    )
    assert rev.status_code == 200
    cal = client.get("/api/v1/calendar?month=2026-12", headers=u1).json()
    match = [e for e in cal["events"] if e["event_key"] == ev_key]
    assert len(match) == 1
    assert match[0]["event_date"] == "2026-12-20"

    # Owner delete succeeds
    assert client.delete(f"/api/v1/calendar/events/{ev_id}", headers=u1).status_code == 200


def test_assistant_intent_routing_and_ml_forecast_in_purchase_optimiser(client: TestClient):
    from app.ai_assistant.assistant import (
        classify_assistant_collections,
        needs_financial_context,
    )

    # Pure concept queries skip Firestore reads completely
    assert needs_financial_context("Hi") is False
    assert needs_financial_context("What is SIP?") is False
    assert needs_financial_context("Explain FD and RD") is False
    assert needs_financial_context("Explain SIP in simple English.") is False
    # Personal & Tanglish queries load ONLY relevant collections
    assert needs_financial_context("How much money can I safely spend this month?") is True
    assert needs_financial_context("Enaku 10 lakh iruku. Car loan epdi plan panradhu?") is True
    assert needs_financial_context("Explain my retirement calculation in Tamil.") is True

    p_cols, p_budget = classify_assistant_collections("Explain my portfolio risk")
    assert set(p_cols) == {"financial_accounts", "assets"}
    assert p_budget is False

    b_cols, b_budget = classify_assistant_collections("Am I overspending my budget?")
    assert b_budget is True
    assert "calendar_events" not in b_cols

    # ML expense forecast genuinely influences Smart Purchase optimiser feasibility
    u = {"Authorization": "Bearer dev:u_ml_opt"}
    acc_id = client.post(
        "/api/v1/accounts",
        headers=u,
        json={"bank_name": "HDFC", "nickname": "Main", "opening_balance": 500000},
    ).json()["id"]
    assert (
        client.put(
            "/api/v1/profile",
            headers=u,
            json={
                "full_name": "ML User",
                "monthly_take_home_salary": 95000,
                "monthly_living_expenses_estimate": 20000,
                "preferred_emergency_months": 6,
            },
        ).status_code
        == 200
    )
    # Seed 8 distinct historical months of realistic essential expenses (~₹48k–₹56k/mo)
    for idx, (yr, mo, amt) in enumerate([
        (2026, 3, 46000),
        (2026, 4, 48000),
        (2026, 5, 50000),
        (2026, 6, 49500),
        (2026, 7, 52000),
        (2026, 8, 53500),
        (2026, 9, 55000),
        (2026, 10, 56000),
    ]):
        client.post(
            "/api/v1/transactions",
            headers=u,
            json={
                "account_id": acc_id,
                "transaction_type": "expense",
                "category": "Rent" if idx % 2 == 0 else "Food",
                "is_essential": True,
                "description": f"Living {mo}",
                "amount": amt,
                "transaction_date": f"{yr}-{mo:02d}-10",
            },
        )
    r = client.post(
        "/api/v1/planner/purchase/optimise",
        headers=u,
        json={
            "purchase_purpose": "car",
            "purchase_price": 900000,
            "use_actual_user_data": True,
            "horizon_months": 60,
        },
    )
    assert r.status_code == 200
    body = r.json()
    ml_ctx = body["ml_expense_forecast_context"]
    assert ml_ctx["source"] == "ml_expense_forecast"
    assert ml_ctx["applied_to_feasibility"] is True
    assert any("ML-forecasted" in msg for msg in body["integrated_context"]["integration_adjustments"])


def test_conversational_fallback_is_question_specific_never_generic_summary(client: TestClient):
    from app.ai_assistant.assistant import needs_financial_context

    # Pure greetings & concept questions skip personal Firestore reads
    assert needs_financial_context("Hi") is False
    assert needs_financial_context("What is SIP?") is False
    assert needs_financial_context("What is a home loan?") is False
    assert needs_financial_context("What is the difference between FD and RD?") is False
    assert needs_financial_context("Enaku SWP pathi simple ah sollu.") is False

    u = {"Authorization": "Bearer dev:u_ai_conv"}
    client.post("/api/v1/accounts", headers=u, json={"bank_name": "HDFC", "nickname": "Sal", "opening_balance": 350000})
    assert (
        client.put(
            "/api/v1/profile",
            headers=u,
            json={
                "full_name": "Conv User",
                "monthly_take_home_salary": 85000,
                "monthly_living_expenses_estimate": 30000,
                "existing_obligations_estimate": 15000,
            },
        ).status_code
        == 200
    )

    # 1. Greeting -> friendly intro, NO profile dump, NO generic summary header
    r_hi = client.post("/api/v1/assistant/message", headers=u, json={"message": "Hi", "include_financial_context": True, "consent_confirmed": True}).json()
    assert "SpendWise AI Summary" not in r_hi["reply"]
    assert "Liquid funds" not in r_hi["reply"]
    assert "Hello!" in r_hi["reply"]
    assert r_hi["mode"] == "deterministic_fallback"
    assert r_hi["error_code"] == "missing_key"
    assert len(r_hi["follow_up_prompts"]) >= 2

    # 2. SIP -> specific SIP answer, NO balances
    r_sip = client.post("/api/v1/assistant/message", headers=u, json={"message": "What is SIP?", "include_financial_context": True, "consent_confirmed": True}).json()
    assert "Systematic Investment Plan" in r_sip["reply"]
    assert "₹3,50,000" not in r_sip["reply"]
    assert "_Note:" not in r_sip["reply"]

    # 3. FD vs RD -> Markdown comparison table
    r_fdrd = client.post("/api/v1/assistant/message", headers=u, json={"message": "What is the difference between FD and RD?", "include_financial_context": False, "consent_confirmed": False}).json()
    assert "| Feature |" in r_fdrd["reply"]
    assert r_fdrd["verified_facts"] == {}

    # 4. Home loan -> explains down payment, EMI, interest & tenure
    r_hl = client.post("/api/v1/assistant/message", headers=u, json={"message": "What is a home loan?", "include_financial_context": False, "consent_confirmed": False}).json()
    assert "Down payment" in r_hl["reply"] and "EMI" in r_hl["reply"]

    # 5. Tanglish SWP -> Tanglish explanation without personal balances
    r_swp = client.post("/api/v1/assistant/message", headers=u, json={"message": "Enaku SWP pathi simple ah sollu.", "include_financial_context": True, "consent_confirmed": True}).json()
    assert "Systematic Withdrawal Plan" in r_swp["reply"]
    assert "Liquid funds" not in r_swp["reply"]

    # 6. Monthly surplus -> ONLY cash flow & exact surplus (85k - 30k - 15k = 40k), NO generic dump
    r_sur = client.post("/api/v1/assistant/message", headers=u, json={"message": "What is my monthly surplus?", "include_financial_context": True, "consent_confirmed": True}).json()
    assert "₹40,000" in r_sur["reply"]
    assert "Emergency runway" not in r_sur["reply"]

    # 7. Diagnostics endpoint never exposes API keys
    r_diag = client.get("/api/v1/assistant/diagnostics", headers=u)
    assert r_diag.status_code == 200
    assert r_diag.json()["gemini_configured"] is False
    assert r_diag.json()["status"] == "missing_key"
    assert "aiza" not in str(r_diag.json()).lower()
    assert "x-goog-api-key" not in str(r_diag.json()).lower()


def test_context_off_still_calls_gemini_and_runs_explicit_emi():
    from unittest.mock import MagicMock, patch

    from app.ai_assistant.assistant import generate_assistant_reply, needs_financial_context

    # Standalone EMI calculation needs zero personal Firestore reads
    q_emi = "Calculate EMI for a 5 lakh loan at 9% for 5 years."
    assert needs_financial_context(q_emi) is False

    settings = Settings(
        app_env="test",
        storage_backend="local",
        gemini_api_key="dummy-key",
        gemini_model="gemini-3.5-flash-lite",
    )
    ok_resp = MagicMock(status_code=200)
    ok_resp.raise_for_status.return_value = None
    ok_resp.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": "Your monthly EMI is ₹10,379.18."}]}}]
    }

    # Context OFF MUST still call Gemini for greetings, concepts, Tanglish, AND explicit math!
    with patch("httpx.Client.post", return_value=ok_resp) as mock_post:
        for q in (
            "Hi",
            "What is SIP?",
            "Explain FD and RD.",
            q_emi,
            "Enaku SWP pathi simple ah sollu.",
        ):
            res = generate_assistant_reply(
                settings=settings,
                question=q,
                snapshot={},
                include_context=False,
                consent_confirmed=False,
            )
            assert res["mode"] == "gemini"
            assert res["model"] == "gemini-3.5-flash-lite"
            assert res["context_shared"] is False
            if q == q_emi:
                emi_info = res["verified_facts"]["explicit_emi_calculation"]
                assert emi_info["loan_principal"] == 500000.0
                assert abs(emi_info["monthly_emi"] - 10379.18) < 0.05
        assert mock_post.call_count == 5

    # Even if Gemini is offline, Context OFF explicit EMI returns exact math (NOT "enable context sharing")!
    outage_settings = Settings(app_env="test", storage_backend="local", gemini_api_key="")
    res_fb = generate_assistant_reply(
        settings=outage_settings,
        question=q_emi,
        snapshot={},
        include_context=False,
        consent_confirmed=False,
    )
    assert "₹10,379.18" in res_fb["reply"]
    assert "did not enable financial context" not in res_fb["reply"].lower()




