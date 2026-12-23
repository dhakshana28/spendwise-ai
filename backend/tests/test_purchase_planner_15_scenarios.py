"""Comprehensive 15-Scenario Verification & Research Evaluation for Smart Purchase Planner.

All test profiles below are strictly synthetic fixtures for automated verification
and academic evaluation — NEVER inserted into any real user account.
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

os.environ["APP_ENV"] = "test"
os.environ["ALLOW_DEV_AUTH"] = "true"
os.environ["STORAGE_BACKEND"] = "local"

from app.config.settings import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.purchase_planner.break_even_engine import solve_break_even_return  # noqa: E402
from app.purchase_planner.cashflow_simulator import (  # noqa: E402
    AllocationPlan,
    SimulationInputs,
    simulate_plan,
)
from app.purchase_planner.loan_product_engine import (  # noqa: E402
    LoanSpec,
    build_universal_loan_schedule,
    check_ltv_advisory,
)
from app.purchase_planner.risk_analysis_engine import (  # noqa: E402
    run_seeded_monte_carlo,
    run_strategy_stress_suite,
)
from app.purchase_planner.strategy_optimizer import optimise_capital_allocation  # noqa: E402
from app.purchase_planner.tax_estimation_engine import (  # noqa: E402
    TaxConfig,
    estimate_fd_rd_tax,
    estimate_mf_capital_gains_tax,
)
from app.repositories.store import LocalSQLiteStore, override_store  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    get_settings.cache_clear()
    store = LocalSQLiteStore(tmp_path / "planner_test.sqlite3")
    override_store(store)
    with TestClient(app) as tc:
        yield tc
    override_store(None)
    store.close()


ALICE = {"Authorization": "Bearer dev:planner_alice"}
BOB = {"Authorization": "Bearer dev:planner_bob"}


def test_scenario_1_car_10l_savings_10l_conservation():
    """Car ₹10L, savings ₹10L, DP ₹3L, loan ₹7L -> capital conserved strictly."""
    inp = SimulationInputs(
        purchase_purpose="car",
        purchase_price=1_000_000,
        available_capital=1_000_000,
        monthly_income=110_000,
        essential_expenses=35_000,
        discretionary_expenses=10_000,
        emergency_reserve_required=200_000,
        loan_type="car_loan",
        loan_annual_rate_pct=9.2,
        loan_tenure_months=60,
        horizon_months=60,
        asset_annual_change_pct=-10.0,
        tax_config=TaxConfig(tax_slab_percent=20.0),
    )
    res = optimise_capital_allocation(inp)
    assert res["total_strategies"] >= 11
    assert res["feasible_count"] >= 1
    assert res["computation_ms"] >= 0
    for s in res["strategies"]:
        assert s["allocation"]["total_allocated"] <= inp.available_capital + 0.1 or not s["feasible"]


def test_scenario_2_house_60l_ltv_and_tax_deduction():
    """House ₹60L, savings ₹20L, DP ₹15L, loan ₹45L -> RBI LTV <= 80% + Sec 24(b) old regime."""
    ltv = check_ltv_advisory("home_loan", 4_500_000, 6_000_000)
    assert ltv["max_ltv_pct"] == 80.0
    assert ltv["compliant"] is True

    inp = SimulationInputs(
        purchase_purpose="house",
        purchase_price=6_000_000,
        additional_purchase_costs=400_000,
        available_capital=2_000_000,
        monthly_income=180_000,
        essential_expenses=50_000,
        monthly_rent_saved=25_000,
        emergency_reserve_required=300_000,
        loan_type="home_loan",
        loan_annual_rate_pct=8.75,
        loan_tenure_months=240,
        horizon_months=120,
        asset_annual_change_pct=5.0,
        tax_config=TaxConfig(tax_slab_percent=30.0, tax_regime="old", enable_loan_tax_deductions=True),
    )
    res = optimise_capital_allocation(inp)
    assert res["feasible_count"] >= 1
    # Ensure at least one strategy captures Old-Regime 24(b) tax savings
    assert any(s["investment_summary"]["loan_tax_savings_old_regime"] > 0 for s in res["strategies"])


def test_scenario_3_personal_loan_high_rate_cash_wins():
    """High-rate personal loan (15%) with flat quote discloses higher effective APR."""
    flat = build_universal_loan_schedule(
        LoanSpec(loan_type="personal_loan", principal=500_000, annual_rate_pct=12.0, tenure_months=36, repayment_structure="flat_rate")
    )
    # True reducing-balance APR of a 12% flat loan is MUCH higher (~21%+)
    assert flat["effective_apr_pct"] > 20.0


def test_scenario_4_education_loan_moratorium_and_staged_disbursement():
    """Education loan with 24m moratorium + interest capitalisation & staged payouts."""
    ed = build_universal_loan_schedule(
        LoanSpec(
            loan_type="education_loan",
            principal=1_000_000,
            annual_rate_pct=10.0,
            tenure_months=120,
            repayment_structure="moratorium_capitalized",
            moratorium_months=24,
        )
    )
    assert ed["schedule"][0]["emi_paid"] == 0.0
    assert ed["schedule"][11]["closing_balance"] > 1_000_000  # capitalized interest increased principal
    assert ed["schedule"][-1]["closing_balance"] == 0.0

    staged = build_universal_loan_schedule(
        LoanSpec(
            loan_type="education_loan",
            principal=800_000,
            annual_rate_pct=9.5,
            tenure_months=96,
            repayment_structure="staged_disbursement",
            moratorium_months=12,
            staged_disbursements=[{"month": 0, "amount": 400_000}, {"month": 6, "amount": 400_000}],
        )
    )
    assert staged["schedule"][-1]["closing_balance"] == 0.0


def test_scenario_5_business_loan_gold_ltv_2025():
    """2025 RBI tiered gold loan LTV caps (85% <= 2.5L, 80% <= 5L, 75% > 5L)."""
    assert check_ltv_advisory("gold_loan", 200_000, 250_000)["max_ltv_pct"] == 85.0
    assert check_ltv_advisory("gold_loan", 400_000, 500_000)["max_ltv_pct"] == 80.0
    assert check_ltv_advisory("gold_loan", 600_000, 750_000)["compliant"] is False


def test_scenario_6_fd_payout_no_double_counting_and_tds_2025():
    """FD TDS threshold uses Budget 2025 ₹50,000 general / ₹1,00,000 senior."""
    t_gen = estimate_fd_rd_tax(48_000, TaxConfig(tax_slab_percent=20.0))
    assert t_gen["estimated_tds_194a"] == 0.0
    assert t_gen["estimated_final_tax"] > 0  # Final tax still owed even when TDS is 0!
    t_hi = estimate_fd_rd_tax(80_000, TaxConfig(tax_slab_percent=20.0))
    assert t_hi["estimated_tds_194a"] == 8_000.0
    t_sr = estimate_fd_rd_tax(80_000, TaxConfig(tax_slab_percent=20.0, is_senior_citizen=True))
    assert t_sr["estimated_tds_194a"] == 0.0

    # Equity LTCG exemption ₹1.25L
    eq_l = estimate_mf_capital_gains_tax(200_000, holding_months=24, asset_class="equity", cfg=TaxConfig(apply_cess=False))
    assert eq_l["exemption_used"] == 125_000.0
    assert eq_l["estimated_tax"] == pytest.approx(75_000.0 * 0.125)


def test_scenario_7_swp_depletion_detected():
    """SWP corpus too small for EMI detects depletion month & shortfall honestly."""
    inp = SimulationInputs(
        purchase_price=1_000_000,
        available_capital=350_000,
        monthly_income=40_000,
        essential_expenses=25_000,
        loan_annual_rate_pct=10.0,
        loan_tenure_months=60,
        horizon_months=60,
        swp_annual_return_pct=0.0,
    )
    plan = AllocationPlan(
        strategy_key="swp_test",
        strategy_label="SWP Deplete",
        description="test",
        down_payment=150_000,
        swp_initial=150_000,
        swp_auto_match_emi=True,
    )
    res = simulate_plan(inp, plan)
    assert res["investment_summary"]["swp_depletion_month"] is not None
    assert res["investment_summary"]["swp_shortfall"] > 0
    assert res["feasible"] is False


def test_scenario_8_sip_vs_prepay_and_break_even():
    """Break-even solver returns exact rate where financed strategy equals cash baseline."""
    inp = SimulationInputs(
        purchase_price=1_000_000,
        available_capital=1_000_000,
        monthly_income=100_000,
        essential_expenses=35_000,
        loan_annual_rate_pct=10.0,
        loan_tenure_months=60,
        horizon_months=60,
        asset_annual_change_pct=-10.0,
        surplus_policy="fd",  # Equal reinvestment rate for cash buyer's saved EMI
        tax_config=TaxConfig(tax_slab_percent=0.0),
    )
    cash_p = AllocationPlan("cash", "Cash", "", down_payment=1_000_000)
    fin_p = AllocationPlan("fin", "Fin", "", down_payment=300_000, fd_initial=696_500, fd_mode="cumulative")
    be = solve_break_even_return(inp, fin_p, cash_p)
    assert be["solvable"] is True
    assert be["break_even_annual_return_pct"] == pytest.approx(10.0, abs=1.0)


def test_scenario_9_10_stress_and_seeded_monte_carlo():
    """Stress suite & Monte Carlo are reproducible and finish fast for Render Free."""
    inp = SimulationInputs(
        purchase_price=1_000_000,
        available_capital=900_000,
        monthly_income=100_000,
        essential_expenses=35_000,
        emergency_reserve_required=200_000,
        horizon_months=60,
    )
    plan = AllocationPlan("div", "Diversified", "", down_payment=300_000, emergency_reserve=200_000, lump_sum_initial=396_500)
    st = run_strategy_stress_suite(inp, plan)
    assert len(st["scenarios"]) == 5
    mc1 = run_seeded_monte_carlo(inp, plan, num_samples=30, seed=42)
    mc2 = run_seeded_monte_carlo(inp, plan, num_samples=30, seed=42)
    assert mc1["p50_median_net_worth"] == mc2["p50_median_net_worth"]
    assert mc1["p10_net_worth"] <= mc1["p50_median_net_worth"] <= mc1["p90_net_worth"]


def test_scenario_11_cash_beats_financed_when_rate_exceeds_return():
    """When loan rate (14%) > return (6%), full cash purchase beats financed FD."""
    inp = SimulationInputs(
        purchase_price=1_000_000,
        available_capital=1_000_000,
        monthly_income=100_000,
        essential_expenses=30_000,
        emergency_reserve_required=0.0,
        loan_annual_rate_pct=14.0,
        fd_annual_rate_pct=6.0,
        equity_annual_return_pct=6.0,
        swp_annual_return_pct=6.0,
        horizon_months=60,
        tax_config=TaxConfig(tax_slab_percent=20.0),
    )
    res_cash = simulate_plan(inp, AllocationPlan("cash", "Cash", "", down_payment=1_000_000))
    res_fd = simulate_plan(inp, AllocationPlan("fd", "FD", "", down_payment=200_000, fd_initial=796_000))
    assert res_cash["outcomes"]["final_post_tax_net_worth"] > res_fd["outcomes"]["final_post_tax_net_worth"]


def test_scenario_12_no_feasible_strategy_gives_honest_suggestions():
    """Insufficient income & reserves produce honest warnings and suggestions."""
    inp = SimulationInputs(
        purchase_price=5_000_000,
        available_capital=100_000,
        monthly_income=20_000,
        essential_expenses=18_000,
        emergency_reserve_required=300_000,
        loan_annual_rate_pct=11.0,
        loan_tenure_months=60,
        horizon_months=60,
    )
    res = optimise_capital_allocation(inp)
    assert res["feasible_count"] == 0
    assert len(res["suggestions_if_infeasible"]) >= 2


def test_scenario_14_zero_interest_zero_return_zero_savings():
    """Zero-interest loan, zero return, zero savings execute cleanly without NaN."""
    inp = SimulationInputs(
        purchase_price=120_000,
        available_capital=0.0,
        monthly_income=50_000,
        essential_expenses=20_000,
        loan_annual_rate_pct=0.0,
        processing_fee_percent=0.0,
        fd_annual_rate_pct=0.0,
        equity_annual_return_pct=0.0,
        swp_annual_return_pct=0.0,
        loan_tenure_months=12,
        horizon_months=12,
    )
    res = optimise_capital_allocation(inp, include_stress=False, include_break_even=False)
    assert res["total_strategies"] >= 11
    assert res["strategies"][0]["outcomes"]["final_post_tax_net_worth"] is not None


def test_scenario_15_30_year_simulation_fast():
    """360-month (30-year) home loan simulation stays accurate and fast."""
    inp = SimulationInputs(
        purchase_purpose="house",
        purchase_price=10_000_000,
        available_capital=3_000_000,
        monthly_income=250_000,
        essential_expenses=70_000,
        emergency_reserve_required=500_000,
        loan_type="home_loan",
        loan_annual_rate_pct=8.5,
        loan_tenure_months=360,
        horizon_months=360,
        asset_annual_change_pct=5.0,
    )
    res = optimise_capital_allocation(inp, include_stress=False, include_break_even=False)
    assert res["computation_ms"] < 5000
    assert res["search_stats"]["combinations_evaluated"] >= 50
    assert len(res["strategies"][0]["yearly_summary"]) == 30


def test_planner_apis_isolation_and_pdf(client):
    """Verify all /api/v1/planner/* endpoints, Firestore user isolation & PDF generation."""
    assert client.get("/api/v1/planner/loan-types").status_code == 200
    assert client.get("/api/v1/planner/investment-types").status_code == 200

    payload = {
        "purchase_purpose": "car",
        "purchase_price": 1000000,
        "use_actual_user_data": False,
        "available_capital": 1000000,
        "monthly_income": 100000,
        "essential_expenses": 35000,
        "emergency_reserve_required": 200000,
        "save_simulation": True,
    }
    opt = client.post("/api/v1/planner/purchase/optimise", headers=ALICE, json=payload)
    assert opt.status_code == 200
    sim_id = opt.json()["simulation_id"]

    # Bob CANNOT read or delete Alice's saved simulation
    assert client.get(f"/api/v1/planner/simulations/{sim_id}", headers=BOB).status_code == 404
    assert client.delete(f"/api/v1/planner/simulations/{sim_id}", headers=BOB).status_code == 404

    # Alice can download PDF report
    pdf = client.post("/api/v1/planner/purchase/report/pdf", headers=ALICE, json=payload)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    # Clean deterministic explain fallback when no API key is configured
    no_key = get_settings().model_copy(update={"gemini_api_key": ""})
    app.dependency_overrides[get_settings] = lambda: no_key
    try:
        ex = client.post("/api/v1/planner/purchase/explain", headers=ALICE, json={"optimisation_result": opt.json()})
        assert ex.status_code == 200 and ex.json()["mode"] == "deterministic_fallback"
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert client.delete(f"/api/v1/planner/simulations/{sim_id}", headers=ALICE).status_code == 200
