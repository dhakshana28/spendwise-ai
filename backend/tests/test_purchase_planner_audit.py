"""Exhaustive audit tests for all 11 loan types, 8 repayment structures, coarse-to-fine search & tax gating."""

from __future__ import annotations

import os
import time

import pytest
from fastapi.testclient import TestClient

os.environ["APP_ENV"] = "test"
os.environ["ALLOW_DEV_AUTH"] = "true"
os.environ["STORAGE_BACKEND"] = "local"

from app.config.settings import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.purchase_planner.cashflow_simulator import (  # noqa: E402
    AllocationPlan,
    SimulationInputs,
    simulate_plan,
)
from app.purchase_planner.loan_product_engine import (  # noqa: E402
    LOAN_PRODUCT_CATALOG,
    LoanSpec,
    build_universal_loan_schedule,
)
from app.purchase_planner.strategy_optimizer import optimise_capital_allocation  # noqa: E402
from app.purchase_planner.tax_estimation_engine import (  # noqa: E402
    TaxConfig,
    estimate_annual_loan_tax_saving,
)
from app.repositories.store import LocalSQLiteStore, override_store  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    get_settings.cache_clear()
    store = LocalSQLiteStore(tmp_path / "audit.sqlite3")
    override_store(store)
    with TestClient(app) as tc:
        yield tc
    override_store(None)
    store.close()


USER = {"Authorization": "Bearer dev:audit_user"}


@pytest.mark.parametrize("loan_type", list(LOAN_PRODUCT_CATALOG.keys()))
def test_all_11_loan_types_compute_cleanly(loan_type: str):
    cat = LOAN_PRODUCT_CATALOG[loan_type]
    tenure = min(60, int(cat["default_tenure_months"]))
    res = build_universal_loan_schedule(
        LoanSpec(
            loan_type=loan_type,
            principal=300_000,
            annual_rate_pct=10.0,
            tenure_months=tenure,
            repayment_structure="reducing_monthly",
            processing_fee_percent=1.0,
            collateral_value=500_000,
        )
    )
    assert res["principal"] == 300_000.0
    assert res["monthly_emi"] > 0
    assert res["effective_apr_pct"] > 10.0  # Upfront 1% fee MUST push APR above nominal 10%
    assert res["schedule"][-1]["closing_balance"] == 0.0


@pytest.mark.parametrize(
    "structure",
    [
        "reducing_monthly",
        "reducing_daily",
        "flat_rate",
        "interest_only",
        "bullet",
        "balloon",
        "moratorium_capitalized",
        "moratorium_interest_only",
        "staged_disbursement",
    ],
)
def test_all_repayment_structures_close_to_zero_and_valid_apr(structure: str):
    spec = LoanSpec(
        loan_type="custom",
        principal=500_000,
        annual_rate_pct=10.0,
        tenure_months=36,
        repayment_structure=structure,
        moratorium_months=6 if ("moratorium" in structure or structure == "staged_disbursement") else 0,
        balloon_percent=25.0 if structure == "balloon" else 0.0,
        staged_disbursements=[{"month": 0, "amount": 250_000}, {"month": 3, "amount": 250_000}]
        if structure == "staged_disbursement"
        else None,
    )
    res = build_universal_loan_schedule(spec)
    assert len(res["schedule"]) == 36
    assert res["schedule"][-1]["closing_balance"] == 0.0
    assert res["effective_apr_pct"] >= 9.0
    if structure == "flat_rate":
        assert res["effective_apr_pct"] > 17.0  # Flat 10% MUST reveal much higher effective APR
    if structure == "bullet":
        assert res["schedule"][0]["emi_paid"] == 0.0
        assert res["schedule"][-1]["emi_paid"] > 500_000.0
    if structure == "interest_only":
        assert res["schedule"][0]["principal_component"] == 0.0
        assert res["schedule"][-1]["principal_component"] == 500_000.0


def test_coarse_to_fine_search_evaluates_hundreds_within_budget():
    inp = SimulationInputs(
        purchase_purpose="car",
        purchase_price=1_000_000,
        available_capital=1_000_000,
        monthly_income=110_000,
        essential_expenses=35_000,
        discretionary_expenses=10_000,
        emergency_reserve_required=200_000,
        loan_annual_rate_pct=9.2,
        loan_tenure_months=60,
        horizon_months=60,
        asset_annual_change_pct=-10.0,
    )
    t0 = time.perf_counter()
    res = optimise_capital_allocation(inp, enable_grid_search=True, max_grid_evals=220)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    stats = res["search_stats"]
    assert stats["combinations_evaluated"] >= 150
    assert stats["coarse_count"] >= 100
    assert stats["fine_count"] >= 1
    assert any(s["strategy_key"] == "M_grid_optimal" for s in res["strategies"])
    assert elapsed_ms < 5000.0


def test_30_year_housing_coarse_to_fine_stays_bounded_and_fast():
    inp = SimulationInputs(
        purchase_purpose="house",
        purchase_price=8_000_000,
        available_capital=2_500_000,
        monthly_income=220_000,
        essential_expenses=60_000,
        emergency_reserve_required=400_000,
        loan_type="home_loan",
        loan_annual_rate_pct=8.6,
        loan_tenure_months=360,
        horizon_months=360,
        asset_annual_change_pct=5.0,
    )
    res = optimise_capital_allocation(inp, include_stress=False, include_break_even=False, enable_grid_search=True)
    assert res["search_stats"]["combinations_evaluated"] >= 50
    assert res["search_stats"]["combinations_evaluated"] <= 110
    assert res["computation_ms"] < 6000.0


def test_tax_deductions_never_assumed_without_old_regime_and_flag():
    assert estimate_annual_loan_tax_saving("home_loan", 250_000, 1, TaxConfig(tax_slab_percent=30.0, tax_regime="new", enable_loan_tax_deductions=True))["estimated_tax_saving"] == 0.0
    assert estimate_annual_loan_tax_saving("home_loan", 250_000, 1, TaxConfig(tax_slab_percent=30.0, tax_regime="old", enable_loan_tax_deductions=False))["estimated_tax_saving"] == 0.0
    assert estimate_annual_loan_tax_saving("education_loan", 100_000, 9, TaxConfig(tax_slab_percent=30.0, tax_regime="old", enable_loan_tax_deductions=True))["estimated_tax_saving"] == 0.0  # > 8 yrs
    assert estimate_annual_loan_tax_saving("education_loan", 100_000, 8, TaxConfig(tax_slab_percent=30.0, tax_regime="old", enable_loan_tax_deductions=True, apply_cess=False))["estimated_tax_saving"] == 30_000.0


def test_selected_account_and_asset_filtering_excludes_locked_items(client):
    a1 = client.post("/api/v1/accounts", headers=USER, json={"bank_name": "SBI", "nickname": "SBI", "account_type": "savings", "opening_balance": 400_000}).json()
    client.post("/api/v1/accounts", headers=USER, json={"bank_name": "HDFC", "nickname": "HDFC", "account_type": "savings", "opening_balance": 600_000})
    liq = client.post("/api/v1/assets", headers=USER, json={"name": "Liquid Fund", "category": "mutual_fund", "purchase_value": 100_000, "current_value": 150_000, "is_liquid": True, "has_lock_in": False}).json()
    locked = client.post("/api/v1/assets", headers=USER, json={"name": "PPF Locked", "category": "ppf", "purchase_value": 200_000, "current_value": 250_000, "is_liquid": False, "has_lock_in": True}).json()

    # Select ONLY SBI (4L) + Liquid (1.5L) + Locked PPF (2.5L must be excluded!) -> 5.5L exact!
    res = client.post(
        "/api/v1/planner/purchase/optimise",
        headers=USER,
        json={
            "purchase_purpose": "car",
            "purchase_price": 800_000,
            "use_actual_user_data": True,
            "selected_account_ids": [a1["id"]],
            "selected_asset_ids": [liq["id"], locked["id"]],
            "include_stress": False,
        },
    )
    assert res.status_code == 200
    assert res.json()["available_capital"] == pytest.approx(550_000.0)


def test_sip_pool_no_double_counting_and_swp_principal_split():
    inp = SimulationInputs(
        purchase_price=500_000,
        available_capital=1_000_000,
        monthly_income=80_000,
        essential_expenses=30_000,
        horizon_months=24,
        equity_annual_return_pct=0.0,
        swp_annual_return_pct=0.0,
        tax_config=TaxConfig(tax_slab_percent=0.0),
    )
    plan = AllocationPlan(
        strategy_key="pool_swp",
        strategy_label="Pool + SWP",
        description="test",
        down_payment=500_000,
        sip_funding_pool=240_000,
        sip_monthly=10_000,
        swp_initial=120_000,
        swp_monthly_withdrawal=5_000,
    )
    res = simulate_plan(inp, plan)
    # At 0% return, ALL SWP withdrawals are 100% principal consumed, 0% gain!
    assert res["investment_summary"]["swp_principal_consumed"] == pytest.approx(120_000.0)
    assert res["investment_summary"]["swp_gain_component"] == pytest.approx(0.0)
    assert res["investment_summary"]["total_contributions"] == pytest.approx(360_000.0)
