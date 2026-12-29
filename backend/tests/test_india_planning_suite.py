"""Automated tests for integrated Indian personal-finance planning engines & APIs."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.ai_assistant.assistant import compute_verified_facts
from app.config.settings import Settings, get_settings
from app.financial_engine.india_planning import (
    analyze_credit_card_payoff,
    analyze_dicgc_exposure,
    calculate_bond,
    calculate_child_goal_plan,
    calculate_fd_ladder,
    calculate_govt_scheme,
    calculate_retirement_plan,
    calculate_step_up_sip,
    calculate_stp,
    compare_flat_vs_reducing,
    simulate_auto_sweep,
)
from app.main import app
from app.repositories.store import LocalSQLiteStore, override_store


@pytest.fixture()
def client(tmp_path):
    settings = Settings(
        app_env="test",
        storage_backend="local",
        local_db_path=str(tmp_path / "india_suite.sqlite3"),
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


HDR = {"Authorization": "Bearer dev:u_india"}


def test_step_up_sip_beats_flat_sip_and_rejects_dual_mode():
    res_pct = calculate_step_up_sip(10000, 12.0, 120, annual_step_up_percent=10.0)
    assert res_pct["step_up_total_invested"] > res_pct["normal_sip_total_invested"]
    assert res_pct["step_up_projected_value"] > res_pct["normal_sip_projected_value"]
    assert res_pct["extra_wealth_vs_normal_sip"] > 0

    res_amt = calculate_step_up_sip(10000, 12.0, 120, annual_step_up_amount=1000.0)
    assert res_amt["mode"] == "fixed_amount"
    assert res_amt["final_monthly_sip"] == 19000.0

    with pytest.raises(ValueError):
        calculate_step_up_sip(10000, 12.0, 60, annual_step_up_percent=10.0, annual_step_up_amount=1000.0)


def test_stp_caps_at_source_corpus_and_tracks_exit_load():
    res = calculate_stp(
        source_initial_corpus=100000,
        transfer_amount=30000,
        source_annual_return=6.0,
        destination_annual_return=12.0,
        tenure_months=6,
        exit_load_percent=1.0,
    )
    assert res["source_exhausted_month"] is not None
    assert res["ending_source_balance"] == 0.0
    assert res["total_exit_loads"] > 0
    assert "NOT fresh income" in res["income_note"]


def test_fd_ladder_calendar_and_overallocation_guard():
    res = calculate_fd_ladder(
        total_amount=300000,
        rungs=[
            {"amount": 100000, "annual_interest_rate": 6.8, "tenure_months": 12},
            {"amount": 100000, "annual_interest_rate": 7.1, "tenure_months": 24},
            {"amount": 100000, "annual_interest_rate": 7.4, "tenure_months": 36},
        ],
        reinvest_rate_pct=6.5,
        horizon_months=36,
    )
    assert len(res["maturity_calendar"]) == 3
    assert res["total_ending_post_tax_value"] > 300000

    with pytest.raises(ValueError):
        calculate_fd_ladder(
            total_amount=100000,
            rungs=[{"amount": 150000, "annual_interest_rate": 7.0, "tenure_months": 12}],
        )


def test_bond_ytm_discount_exceeds_coupon_and_discloses_risks():
    res = calculate_bond(
        face_value=1000,
        purchase_price=950,
        coupon_rate_pct=8.0,
        years_to_maturity=5,
        payout_frequency="yearly",
    )
    assert res["yield_to_maturity_pct"] > res["coupon_rate_pct"]
    assert res["capital_gain_or_loss_at_maturity"] == 50.0
    assert len(res["risk_disclosures"]) == 3


def test_govt_schemes_eligibility_and_override():
    ppf = calculate_govt_scheme("ppf", 150000)
    assert ppf["rate_used_pct"] == 7.1
    assert ppf["gross_maturity_amount"] > ppf["total_invested"]

    scss_warn = calculate_govt_scheme("scss", 500000, holder_age=45)
    assert scss_warn["warnings"]

    ssy_override = calculate_govt_scheme("ssy", 100000, annual_interest_rate_override=8.0, girl_child_age=12)
    assert ssy_override["rate_is_override"] is True
    assert ssy_override["warnings"]

    with pytest.raises(ValueError):
        calculate_govt_scheme("ppf", 100)  # Below ₹500 minimum


def test_dicgc_aggregates_same_bank_and_excludes_cash_and_mf():
    res = analyze_dicgc_exposure(
        accounts=[
            {"bank_name": "SBI", "account_type": "savings", "is_wallet": False, "current_balance": 350000},
            {"bank_name": "sbi ", "account_type": "current", "is_wallet": False, "current_balance": 250000},
            {"bank_name": "Cash Wallet", "account_type": "cash_wallet", "is_wallet": True, "current_balance": 40000},
        ],
        assets=[
            {"name": "SBI FD", "bank_name": "SBI", "category": "fixed_deposit", "current_value": 100000},
            {"name": "Index MF", "category": "mutual_fund", "current_value": 500000},
        ],
    )
    # SBI total = 3.5L + 2.5L + 1L = 7L -> 5L insured, 2L excess!
    assert res["total_eligible_deposits"] == 700000.0
    assert res["total_insured_amount"] == 500000.0
    assert res["total_uninsured_excess"] == 200000.0
    assert res["excluded_non_deposit_assets_and_cash"] == 540000.0


def test_auto_sweep_simulation_earns_more_without_moving_funds():
    res = simulate_auto_sweep(
        savings_balance=300000,
        threshold_amount=50000,
        savings_rate_pct=3.0,
        fd_rate_pct=7.0,
        tenure_months=12,
        reverse_sweep_amount=0,
    )
    assert res["immediate_savings_retained"] == 50000.0
    assert res["potential_sweep_amount"] == 250000.0
    assert res["estimated_additional_gross_interest"] > 0


def test_flat_vs_reducing_reveals_higher_true_apr():
    res = compare_flat_vs_reducing(principal=500000, annual_rate_pct=10.0, tenure_months=36, processing_fee_percent=1.0)
    assert res["flat_rate"]["effective_apr_pct"] > res["reducing_balance"]["effective_apr_pct"]
    assert res["extra_cost_of_flat_rate"] > 0


def test_credit_card_minimum_due_trap_vs_fixed_payment():
    res = analyze_credit_card_payoff(
        outstanding_balance=50000,
        monthly_interest_rate_pct=3.5,
        fixed_monthly_payment=6000,
        extra_monthly_payment=1000,
    )
    assert res["fixed_payment_plan"]["paid_off"] is True
    assert res["estimated_interest_saved"] is not None
    assert res["estimated_interest_saved"] > 0


def test_retirement_and_child_goal_planners():
    ret = calculate_retirement_plan(
        current_age=30,
        retirement_age=60,
        life_expectancy=85,
        current_monthly_expenses=40000,
        existing_savings=500000,
    )
    assert ret["required_retirement_corpus"] > 10_000_000
    assert ret["required_monthly_investment"] > 0

    child = calculate_child_goal_plan(
        child_current_age=5,
        goal_target_age=18,
        current_estimated_cost=1500000,
        existing_savings=200000,
        monthly_capacity=10000,
    )
    assert child["inflation_adjusted_cost"] > 1500000
    assert child["monthly_capacity_shortfall"] is not None


def test_api_endpoints_and_ai_routing_hints(client: TestClient):
    meta = client.get("/api/v1/india-rules/metadata")
    assert meta.status_code == 200
    assert meta.json()["dicgc"]["limit_per_bank_per_capacity"] == 500000.0

    # Create 2 accounts at same bank + check live DICGC API
    client.post("/api/v1/accounts", headers=HDR, json={"bank_name": "HDFC", "nickname": "Sal", "opening_balance": 400000})
    client.post("/api/v1/accounts", headers=HDR, json={"bank_name": "HDFC", "nickname": "Sav", "opening_balance": 300000})
    dicgc = client.post("/api/v1/accounts/dicgc-exposure", headers=HDR, json={})
    assert dicgc.status_code == 200
    assert dicgc.json()["total_uninsured_excess"] == 200000.0

    assert client.post("/api/v1/investments/step-up-sip", headers=HDR, json={"monthly_investment": 5000, "expected_annual_return": 11, "tenure_months": 60, "annual_step_up_percent": 10}).status_code == 200
    assert client.post("/api/v1/investments/govt-scheme", headers=HDR, json={"scheme_code": "ppf", "amount": 50000}).status_code == 200
    assert client.post("/api/v1/goals/retirement", headers=HDR, json={"current_age": 30, "retirement_age": 25, "life_expectancy": 80, "current_monthly_expenses": 30000}).status_code == 422

    facts_dicgc = compute_verified_facts("How much of my bank deposits is covered under deposit insurance?", {})
    assert "DICGC" in facts_dicgc.get("suggested_screen", "")
    facts_cc = compute_verified_facts("How can I understand the cost of my credit card debt?", {})
    assert "Credit Card" in facts_cc.get("suggested_screen", "")


def test_dicgc_ownership_capacity_and_duplicate_id_prevention():
    res = analyze_dicgc_exposure(
        accounts=[
            {"id": "acc_1", "bank_name": "ICICI", "ownership_capacity": "individual", "current_balance": 400000},
            {"id": "acc_1", "bank_name": "ICICI", "ownership_capacity": "individual", "current_balance": 400000},  # duplicate ID ignored
            {"id": "acc_2", "bank_name": "ICICI", "ownership_capacity": "joint", "current_balance": 300000},
        ],
        accrued_interest_by_bank={"icici::individual": 150000},
    )
    # Individual: 4L + 1.5L accrued = 5.5L (5L covered, 0.5L excess). Joint: 3L (3L covered, 0 excess).
    assert res["total_eligible_deposits"] == 850000.0
    assert res["total_insured_amount"] == 800000.0
    assert res["total_uninsured_excess"] == 50000.0


def test_ai_chat_executes_real_engines_for_authenticated_user(client: TestClient):
    uid_hdr = {"Authorization": "Bearer dev:u_ai_exec"}
    client.put("/api/v1/profile", headers=uid_hdr, json={"full_name": "Arun", "age": 30, "monthly_living_expenses_estimate": 40000, "monthly_take_home_salary": 100000})
    client.post("/api/v1/accounts", headers=uid_hdr, json={"bank_name": "SBI", "nickname": "SBI Main", "opening_balance": 650000})
    client.post("/api/v1/accounts", headers=uid_hdr, json={"bank_name": "Cash", "nickname": "Wallet", "account_type": "cash_wallet", "opening_balance": 20000})
    client.post("/api/v1/liabilities", headers=uid_hdr, json={"name": "HDFC Card", "category": "credit_card", "original_principal": 40000, "outstanding_balance": 40000, "annual_interest_rate": 42.0})

    # DICGC live execution via AI Chat
    r_dicgc = client.post("/api/v1/assistant/message", headers=uid_hdr, json={"message": "How much of my bank deposits is covered under deposit insurance?", "include_financial_context": True, "consent_confirmed": True})
    assert r_dicgc.status_code == 200
    assert r_dicgc.json()["verified_facts"]["dicgc_analysis"]["total_uninsured_excess"] == 150000.0

    # Auto-sweep per-account execution via AI Chat
    r_sw = client.post("/api/v1/assistant/message", headers=uid_hdr, json={"message": "Simulate auto-sweep FD for my idle money", "include_financial_context": True, "consent_confirmed": True})
    assert r_sw.status_code == 200
    assert len(r_sw.json()["verified_facts"]["auto_sweep_analysis"]["per_account"]) == 1

    # Credit card payoff execution via AI Chat
    r_cc = client.post("/api/v1/assistant/message", headers=uid_hdr, json={"message": "How can I understand the cost of my credit card debt?", "include_financial_context": True, "consent_confirmed": True})
    assert r_cc.status_code == 200
    assert r_cc.json()["verified_facts"]["credit_card_analysis"][0]["outstanding_balance"] == 40000.0

    # Retirement execution via AI Chat
    r_ret = client.post("/api/v1/assistant/message", headers=uid_hdr, json={"message": "How much should I save for retirement?", "include_financial_context": True, "consent_confirmed": True})
    assert r_ret.status_code == 200
    assert r_ret.json()["verified_facts"]["retirement_analysis"]["required_retirement_corpus"] > 10_000_000


def test_purchase_optimizer_includes_step_up_sip_and_stp():
    from app.purchase_planner.cashflow_simulator import SimulationInputs
    from app.purchase_planner.strategy_optimizer import generate_strategy_templates

    inp = SimulationInputs(
        purchase_price=1_000_000,
        available_capital=1_000_000,
        monthly_income=100_000,
        essential_expenses=35_000,
        discretionary_expenses=10_000,
        emergency_reserve_required=200_000,
        horizon_months=60,
    )
    keys = {p.strategy_key for p in generate_strategy_templates(inp)}
    assert "G3_step_up_sip" in keys
    assert "M_loan_stp" in keys
    assert "J_fd_ladder" in keys
    assert "C_loan_swp" in keys


def test_retirement_explanation_child_eligibility_and_tanglish_routing():
    from app.ai_assistant.assistant import _UNAVAILABLE_MODELS
    from app.financial_engine.india_planning import calculate_child_goal_plan, calculate_retirement_plan

    ret = calculate_retirement_plan(
        current_age=30,
        retirement_age=60,
        life_expectancy=85,
        current_monthly_expenses=40000,
        employment_type="self_employed",
        expected_salary_growth_pct=8.0,
    )
    assert "monthly living expenses" in ret["plain_explanation"]
    assert ret["employment_type"] == "self_employed"

    child_short = calculate_child_goal_plan(
        child_current_age=14,
        goal_target_age=18,
        current_estimated_cost=800000,
        goal_category="college_education",
        risk_preference="conservative",
    )
    opts = {o["option"]: o["eligible"] for o in child_short["eligible_options"]}
    assert opts["Fixed Deposit (FD)"] is True
    assert opts["PPF (Public Provident Fund)"] is False  # 15-yr lock-in > 4 yrs
    assert opts["Sukanya Samriddhi Yojana (SSY)"] is False  # child age >= 10
    assert opts["Equity Mutual Fund SIP"] is False  # <5 yrs & conservative

    f_tanglish = compute_verified_facts("Enaku 5 lakh iruku, enna financial options iruku?", {"liquid_funds": 500000})
    assert f_tanglish.get("suggested_screen") == "Planner → Investment Calculators"
    assert isinstance(_UNAVAILABLE_MODELS, set)


def test_exact_year_wise_timelines_match_terminal_engine_outputs():
    from app.financial_engine.india_planning import calculate_child_goal_plan, calculate_retirement_plan
    from app.purchase_planner.cashflow_simulator import AllocationPlan, SimulationInputs, simulate_plan

    # 1. Combined loan + investment strategy yearly_summary invariants
    inp = SimulationInputs(
        purchase_price=1_000_000,
        available_capital=1_000_000,
        monthly_income=100_000,
        essential_expenses=35_000,
        discretionary_expenses=10_000,
        emergency_reserve_required=200_000,
        horizon_months=60,
        loan_annual_rate_pct=9.2,
    )
    plan = AllocationPlan(
        strategy_key="C_test",
        strategy_label="Loan + SWP + SIP",
        description="Test combined plan",
        down_payment=300_000,
        emergency_reserve=200_000,
        swp_initial=300_000,
        lump_sum_initial=200_000,
        sip_monthly=2_000,
        risk_level="medium",
    )
    sim = simulate_plan(inp, plan, include_monthly=False)
    ys = sim["yearly_summary"]
    assert len(ys) == 5
    last = ys[-1]
    assert last["year"] == 5
    assert last["cumulative_contributions"] == sim["investment_summary"]["total_contributions"]
    assert last["cumulative_withdrawals"] == sim["investment_summary"]["total_swp_withdrawn"]
    assert last["cumulative_borrowing_cost"] == sim["loan_summary"]["total_borrowing_cost"]
    assert last["debt_remaining"] == sim["loan_summary"]["outstanding_debt_at_horizon"]

    # 2. Retirement yearly_timeline matches required corpus at retirement age
    ret = calculate_retirement_plan(
        current_age=30,
        retirement_age=60,
        life_expectancy=85,
        current_monthly_expenses=40_000,
        existing_savings=200_000,
    )
    yt = ret["yearly_timeline"]
    assert len(yt) == (60 - 30) + (85 - 60)
    at_ret = [r for r in yt if r["age"] == 60][0]
    assert at_ret["phase"] == "accumulation"
    assert abs(at_ret["ending_balance"] - ret["required_retirement_corpus"]) <= 50.0
    assert yt[-1]["phase"] == "retirement"

    # 3. Child goal yearly_timeline matches inflation-adjusted cost at goal age
    child = calculate_child_goal_plan(
        child_current_age=5,
        goal_target_age=18,
        current_estimated_cost=1_500_000,
        existing_savings=100_000,
    )
    ct = child["yearly_timeline"]
    assert len(ct) == 13
    assert ct[-1]["child_age"] == 18
    assert abs(ct[-1]["projected_value"] - child["inflation_adjusted_cost"]) <= 10.0


def test_ml_model_info_anomaly_review_and_purchase_forecast_context(client: TestClient):
    uid_hdr = {"Authorization": "Bearer dev:u_ml_audit"}
    # 1. Model info endpoint exposes real trained categorizer + benchmarks
    r_info = client.get("/api/v1/ml/model-info", headers=uid_hdr)
    assert r_info.status_code == 200
    info = r_info.json()
    assert info["categorizer_loaded"] is True
    assert info["categorizer"]["selected_classifier"] == "LogisticRegression"
    assert info["categorizer"]["holdout_macro_f1"] is not None
    assert "isolation_forest_benchmark" in info["controlled_benchmarks"]

    # 2. Seed 16 expenses including 1 clear outlier, verify IsolationForest + confirm/dismiss
    acc = client.post("/api/v1/accounts", headers=uid_hdr, json={"bank_name": "SBI", "nickname": "Main", "opening_balance": 500000}).json()
    outlier_id = None
    for i in range(16):
        amt = 25000 if i == 15 else 400 + (i % 4) * 50
        txn = client.post(
            "/api/v1/transactions",
            headers=uid_hdr,
            json={
                "account_id": acc["id"],
                "transaction_type": "expense",
                "amount": amt,
                "category": "Food",
                "description": f"Food spend {i}",
                "transaction_date": f"2026-06-{(i % 28) + 1:02d}",
            },
        ).json()
        if i == 15:
            outlier_id = txn["id"]

    r_an = client.get("/api/v1/analytics", headers=uid_hdr)
    assert r_an.status_code == 200
    assert r_an.json()["anomalies"]["method"] == "isolation_forest"

    r_rev = client.post(
        "/api/v1/analytics/anomalies/review",
        headers=uid_hdr,
        json={"transaction_id": outlier_id, "status": "dismissed"},
    )
    assert r_rev.status_code == 200
    r_an2 = client.get("/api/v1/analytics", headers=uid_hdr)
    ids_after = {item["transaction_id"] for item in r_an2.json()["anomalies"]["items"]}
    assert outlier_id not in ids_after

    # 3. Purchase optimiser attaches explicit ML forecast metadata (clearly separated)
    r_opt = client.post(
        "/api/v1/planner/purchase/optimise",
        headers=uid_hdr,
        json={
            "purchase_purpose": "car",
            "purchase_price": 800000,
            "available_capital": 500000,
            "monthly_income": 90000,
            "essential_expenses": 30000,
            "horizon_months": 48,
        },
    )
    assert r_opt.status_code == 200
    assert "ml_expense_forecast_context" in r_opt.json()


def test_ai_context_gating_skips_greetings_and_keeps_personal_queries():
    from app.ai_assistant.assistant import needs_financial_context

    assert needs_financial_context("Hi.") is False
    assert needs_financial_context("What can you do?") is False
    assert needs_financial_context("Explain SIP in simple language.") is False
    assert needs_financial_context("Analyse my monthly expenses.") is True
    assert needs_financial_context("Can I afford a 10 lakh car?") is True
    assert needs_financial_context("Enaku 5 lakh iruku, enna financial options iruku?") is True





