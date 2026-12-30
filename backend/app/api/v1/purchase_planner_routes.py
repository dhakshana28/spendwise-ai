"""Smart Purchase & Wealth Planner REST APIs (/api/v1/planner/*)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pydantic import Field, model_validator

from app.config.settings import Settings, get_settings
from app.ml_engine.analytics_and_forecast import forecast_expenses
from app.purchase_planner.break_even_engine import solve_break_even_return
from app.purchase_planner.cashflow_simulator import (
    ENGINE_VERSION,
    AllocationPlan,
    SimulationInputs,
    simulate_plan,
)
from app.purchase_planner.loan_product_engine import LOAN_PRODUCT_CATALOG
from app.purchase_planner.purchase_pdf_report import generate_purchase_plan_pdf
from app.purchase_planner.risk_analysis_engine import (
    run_seeded_monte_carlo,
    run_strategy_stress_suite,
)
from app.purchase_planner.strategy_optimizer import (
    DEFAULT_PRIORITY_WEIGHTS,
    generate_strategy_templates,
    optimise_capital_allocation,
)
from app.purchase_planner.tax_estimation_engine import TaxConfig, tax_metadata
from app.repositories.store import BaseStore, get_store
from app.schemas.common import APIModel, MessageResponse
from app.security.auth import AuthenticatedUser, get_current_user
from app.services.ledger_service import (
    compute_financial_snapshot,
    fetch_user_collections_parallel,
)
from app.utils.dates import utc_now_iso
from app.utils.ids import new_id

router = APIRouter(prefix="/planner", tags=["Smart Purchase & Wealth Planner"])

INVESTMENT_PRODUCT_CATALOG = {
    "fd": {"label": "Fixed Deposit (FD)", "risk": "Low", "return_type": "Contractual", "tax_note": "Interest taxed at slab; Section 194A TDS > ₹50k/yr (₹1L senior) w.e.f. Apr 1, 2025"},
    "rd": {"label": "Recurring Deposit (RD)", "risk": "Low", "return_type": "Contractual", "tax_note": "Interest taxed at slab"},
    "sip": {"label": "Mutual Fund SIP", "risk": "Moderate-High", "return_type": "Market-linked (non-guaranteed)", "tax_note": "Equity LTCG 12.5% > ₹1.25L/yr (>12m), STCG 20% (<=12m)"},
    "swp": {"label": "Systematic Withdrawal Plan (SWP)", "risk": "Moderate-High", "return_type": "Market-linked (monitors depletion)", "tax_note": "Gain portion taxed; withdrawals include principal"},
    "lump_sum": {"label": "Lump-Sum Mutual Fund", "risk": "Moderate-High", "return_type": "Market-linked (non-guaranteed)", "tax_note": "Equity vs Debt tax rules apply"},
    "liquid_savings": {"label": "Liquid / Emergency Reserve", "risk": "Very Low", "return_type": "Liquidity buffer", "tax_note": "Prioritise safety over yield"},
}


class TaxPayload(APIModel):
    tax_slab_percent: float = Field(default=0.0, ge=0.0, le=45.0)
    tax_regime: str = Field(default="new", pattern="^(new|old)$")
    is_senior_citizen: bool = False
    apply_cess: bool = True
    enable_loan_tax_deductions: bool = False


class PurchasePlannerRequest(APIModel):
    purchase_purpose: str = "car"
    purchase_price: float = Field(gt=0)
    additional_purchase_costs: float = Field(default=0.0, ge=0.0)
    use_actual_user_data: bool = True
    selected_account_ids: list[str] | None = None
    selected_asset_ids: list[str] | None = None
    available_capital: float | None = Field(default=None, ge=0.0)
    monthly_income: float | None = Field(default=None, ge=0.0)
    essential_expenses: float | None = Field(default=None, ge=0.0)
    discretionary_expenses: float | None = Field(default=None, ge=0.0)
    existing_emi: float | None = Field(default=None, ge=0.0)
    monthly_maintenance_cost: float = Field(default=0.0, ge=0.0)
    monthly_rent_saved: float = Field(default=0.0, ge=0.0)
    emergency_reserve_required: float | None = Field(default=None, ge=0.0)
    min_liquid_reserve: float = Field(default=0.0, ge=0.0)
    max_acceptable_emi: float | None = Field(default=None, gt=0.0)
    horizon_months: int = Field(default=60, ge=1, le=360)
    income_growth_annual_pct: float = Field(default=0.0, ge=-20.0, le=30.0)
    inflation_annual_pct: float = Field(default=6.0, ge=0.0, le=20.0)
    asset_annual_change_pct: float = Field(default=-10.0, ge=-40.0, le=30.0)
    loan_type: str = "car_loan"
    loan_annual_rate_pct: float = Field(default=9.2, ge=0.0, le=40.0)
    loan_tenure_months: int = Field(default=60, ge=1, le=360)
    repayment_structure: str = "reducing_monthly"
    rate_type: str = Field(default="floating", pattern="^(fixed|floating)$")
    processing_fee_percent: float = Field(default=0.5, ge=0.0, le=10.0)
    processing_fee_flat: float = Field(default=0.0, ge=0.0)
    documentation_charges: float = Field(default=0.0, ge=0.0)
    prepayment_penalty_percent: float = Field(default=0.0, ge=0.0, le=10.0)
    moratorium_months: int = Field(default=0, ge=0, le=60)
    balloon_percent: float = Field(default=0.0, ge=0.0, le=80.0)
    staged_disbursements: list[dict[str, float]] | None = None
    fd_annual_rate_pct: float = Field(default=7.0, ge=0.0, le=20.0)
    fd_renewal_rate_pct: float | None = Field(default=None, ge=0.0, le=20.0)
    rd_annual_rate_pct: float = Field(default=6.8, ge=0.0, le=20.0)
    equity_annual_return_pct: float = Field(default=11.0, ge=-30.0, le=35.0)
    swp_annual_return_pct: float = Field(default=8.0, ge=-30.0, le=30.0)
    mf_asset_class: str = Field(default="equity", pattern="^(equity|debt)$")
    mf_exit_load_percent: float = Field(default=0.0, ge=0.0, le=5.0)
    mf_expense_ratio_percent: float = Field(default=0.0, ge=0.0, le=3.0)
    surplus_policy: str = Field(default="cash", pattern="^(cash|fd|sip)$")
    tax: TaxPayload = Field(default_factory=TaxPayload)
    min_dp_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    max_dp_pct: float = Field(default=100.0, ge=0.0, le=100.0)
    priority_weights: dict[str, float] | None = None
    custom_allocation: dict[str, float] | None = None
    include_monthly: bool = False
    include_stress: bool = True
    include_monte_carlo: bool = False
    custom_shock: dict[str, Any] | None = None
    save_simulation: bool = False
    title: str | None = None

    @model_validator(mode="after")
    def validate_dp_bounds(self):
        if self.min_dp_pct > self.max_dp_pct:
            raise ValueError("Minimum down payment percentage cannot exceed maximum down payment percentage.")
        return self


def _build_inputs(
    payload: PurchasePlannerRequest,
    store: BaseStore,
    uid: str,
    *,
    preloaded: dict[str, list[dict[str, Any]]] | None = None,
    preloaded_profile: dict[str, Any] | None = None,
) -> SimulationInputs:
    snap: dict[str, Any] = {}
    profile: dict[str, Any] = {}
    if payload.use_actual_user_data:
        snap = compute_financial_snapshot(
            store, uid, preloaded=preloaded, preloaded_profile=preloaded_profile
        )
        profile = snap.get("profile_estimates") or {}

    if payload.available_capital is not None:
        avail = payload.available_capital
    elif payload.use_actual_user_data and (
        payload.selected_account_ids is not None or payload.selected_asset_ids is not None
    ):
        # Sum ONLY user-selected active accounts/wallets & eligible liquid assets (zero double counting!)
        total_sel = 0.0
        if payload.selected_account_ids is not None:
            wanted_acc = set(payload.selected_account_ids)
            acc_src = preloaded["financial_accounts"] if preloaded is not None else store.list_docs(uid, "financial_accounts")
            for acc in acc_src:
                if acc.get("id") in wanted_acc and acc.get("status", "active") == "active":
                    total_sel += float(acc.get("current_balance_paise", 0)) / 100.0
        if payload.selected_asset_ids is not None:
            wanted_asset = set(payload.selected_asset_ids)
            ast_src = preloaded["assets"] if preloaded is not None else store.list_docs(uid, "assets")
            for asset in ast_src:
                if asset.get("id") in wanted_asset and asset.get("is_liquid", True) and not asset.get("has_lock_in", False):
                    if "current_value_paise" in asset:
                        total_sel += float(int(asset.get("current_value_paise", 0))) / 100.0
                    else:
                        total_sel += float(asset.get("current_value", 0.0))
        avail = max(0.0, total_sel)
    else:
        avail = float(snap.get("liquid_funds", 0.0))
    inc = (
        payload.monthly_income
        if payload.monthly_income is not None
        else (float(snap.get("monthly_income", 0.0)) or float(profile.get("monthly_income", 0.0)))
    )
    ess = (
        payload.essential_expenses
        if payload.essential_expenses is not None
        else (float(snap.get("essential_expenses", 0.0)) or float(profile.get("monthly_expenses", 0.0)))
    )
    disc = payload.discretionary_expenses if payload.discretionary_expenses is not None else max(0.0, float(snap.get("monthly_expenses", 0.0)) - ess)
    ex_emi = (
        payload.existing_emi
        if payload.existing_emi is not None
        else (float(snap.get("upcoming_emi_total", 0.0)) or float(profile.get("existing_obligations", 0.0)))
    )
    em_months = int(profile.get("preferred_emergency_months", 6))
    em_req = (
        payload.emergency_reserve_required
        if payload.emergency_reserve_required is not None
        else (ess + ex_emi) * em_months
    )

    return SimulationInputs(
        purchase_purpose=payload.purchase_purpose,
        purchase_price=payload.purchase_price,
        additional_purchase_costs=payload.additional_purchase_costs,
        available_capital=avail,
        monthly_income=inc,
        essential_expenses=ess,
        discretionary_expenses=disc,
        existing_emi=ex_emi,
        monthly_maintenance_cost=payload.monthly_maintenance_cost,
        monthly_rent_saved=payload.monthly_rent_saved,
        emergency_reserve_required=em_req,
        min_liquid_reserve=payload.min_liquid_reserve,
        max_acceptable_emi=payload.max_acceptable_emi,
        horizon_months=payload.horizon_months,
        income_growth_annual_pct=payload.income_growth_annual_pct,
        inflation_annual_pct=payload.inflation_annual_pct,
        asset_annual_change_pct=payload.asset_annual_change_pct,
        loan_type=payload.loan_type,
        loan_annual_rate_pct=payload.loan_annual_rate_pct,
        loan_tenure_months=payload.loan_tenure_months,
        repayment_structure=payload.repayment_structure,
        rate_type=payload.rate_type,
        processing_fee_percent=payload.processing_fee_percent,
        processing_fee_flat=payload.processing_fee_flat,
        documentation_charges=payload.documentation_charges,
        prepayment_penalty_percent=payload.prepayment_penalty_percent,
        moratorium_months=payload.moratorium_months,
        balloon_percent=payload.balloon_percent,
        staged_disbursements=payload.staged_disbursements,
        fd_annual_rate_pct=payload.fd_annual_rate_pct,
        fd_renewal_rate_pct=payload.fd_renewal_rate_pct,
        rd_annual_rate_pct=payload.rd_annual_rate_pct,
        equity_annual_return_pct=payload.equity_annual_return_pct,
        swp_annual_return_pct=payload.swp_annual_return_pct,
        mf_asset_class=payload.mf_asset_class,
        mf_exit_load_percent=payload.mf_exit_load_percent,
        mf_expense_ratio_percent=payload.mf_expense_ratio_percent,
        surplus_policy=payload.surplus_policy,
        tax_config=TaxConfig(
            tax_slab_percent=payload.tax.tax_slab_percent,
            tax_regime=payload.tax.tax_regime,
            is_senior_citizen=payload.tax.is_senior_citizen,
            apply_cess=payload.tax.apply_cess,
            enable_loan_tax_deductions=payload.tax.enable_loan_tax_deductions,
        ),
    )


@router.get("/loan-types")
async def get_loan_types():
    return {"items": LOAN_PRODUCT_CATALOG, "engine_version": ENGINE_VERSION}


@router.get("/investment-types")
async def get_investment_types():
    return {
        "items": INVESTMENT_PRODUCT_CATALOG,
        "default_priority_weights": DEFAULT_PRIORITY_WEIGHTS,
        "tax_metadata": tax_metadata(),
    }


@router.post("/purchase/simulate")
async def simulate_purchase(
    payload: PurchasePlannerRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    inp = _build_inputs(payload, store, user.uid)
    c = payload.custom_allocation or {}
    plan = AllocationPlan(
        strategy_key="custom_simulation",
        strategy_label=payload.title or "Custom Capital Allocation",
        description="Single deterministic month-by-month cash-flow simulation.",
        down_payment=float(c.get("down_payment", inp.purchase_price * 0.25)),
        emergency_reserve=float(c.get("emergency_reserve", min(inp.available_capital, inp.emergency_reserve_required))),
        fd_initial=float(c.get("fd_initial", 0.0)),
        fd_mode=str(c.get("fd_mode", "cumulative")),
        lump_sum_initial=float(c.get("lump_sum_initial", 0.0)),
        swp_initial=float(c.get("swp_initial", 0.0)),
        swp_monthly_withdrawal=float(c.get("swp_monthly_withdrawal", 0.0)),
        swp_auto_match_emi=bool(c.get("swp_auto_match_emi", False)),
        sip_funding_pool=float(c.get("sip_funding_pool", 0.0)),
        sip_monthly=float(c.get("sip_monthly", 0.0)),
        sip_step_up_annual_pct=float(c.get("sip_step_up_annual_pct", 0.0)),
        rd_monthly=float(c.get("rd_monthly", 0.0)),
        loan_prepay_monthly=float(c.get("loan_prepay_monthly", 0.0)),
        loan_prepay_lump_sum=float(c.get("loan_prepay_lump_sum", 0.0)),
    )
    return simulate_plan(inp, plan, include_monthly=payload.include_monthly)


@router.post("/purchase/optimise")
async def optimise_purchase(
    payload: PurchasePlannerRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    preloaded: dict[str, list[dict[str, Any]]] | None = None
    prof: dict[str, Any] | None = None
    if payload.use_actual_user_data:
        preloaded, prof = fetch_user_collections_parallel(
            store,
            user.uid,
            [
                "financial_accounts",
                "assets",
                "liabilities",
                "transactions",
                "financial_goals",
                "budgets",
                "calendar_events",
                "calendar_reviews",
            ],
            include_profile=True,
        )

    inp = _build_inputs(payload, store, user.uid, preloaded=preloaded, preloaded_profile=prof)
    txns = preloaded.get("transactions", []) if preloaded is not None else []
    fc = forecast_expenses(txns, horizon_months=3, profile_monthly_income=inp.monthly_income) if txns else None

    sts: dict[str, Any] | None = None
    cal: dict[str, Any] | None = None
    pr: dict[str, Any] | None = None
    budget_ess_floor = 0.0
    ml_ess_applied = False
    integration_adjustments: list[str] = []

    if payload.use_actual_user_data and preloaded is not None:
        from datetime import date as _d

        from app.financial_engine.intelligent_features import (
            analyze_portfolio_risk,
            build_financial_calendar,
            compute_budget_essential_total,
            compute_safe_to_spend,
        )
        from app.utils.dates import month_key as _mk

        accs = preloaded.get("financial_accounts", [])
        assets = preloaded.get("assets", [])
        liabs = preloaded.get("liabilities", [])
        goals = preloaded.get("financial_goals", [])
        saved_budget = next((b for b in preloaded.get("budgets", []) if b.get("id") == "current"), None)

        budget_ess_floor = compute_budget_essential_total(saved_budget)
        if payload.essential_expenses is None and budget_ess_floor > inp.essential_expenses:
            integration_adjustments.append(
                f"Raised essential expenses floor from ₹{inp.essential_expenses:,.0f} to saved budget essentials "
                f"₹{budget_ess_floor:,.0f} (excluding EMIs & savings to avoid double-counting)."
            )
            inp.essential_expenses = budget_ess_floor

        # Feed ML predicted monthly essential expenses into feasibility inputs when user did not override.
        if (
            payload.essential_expenses is None
            and fc
            and fc.get("status") == "ok"
            and fc.get("forecasts")
        ):
            fc_next_exp = float(fc["forecasts"][0]["predicted_expenses"])
            total_rec = inp.essential_expenses + inp.discretionary_expenses
            ess_share = (
                max(0.4, min(0.95, inp.essential_expenses / total_rec))
                if total_rec > 0
                else 0.70
            )
            ml_pred_ess = round(fc_next_exp * ess_share, 2)
            if ml_pred_ess > inp.essential_expenses:
                integration_adjustments.append(
                    f"Raised essential expenses floor to ML-forecasted ₹{ml_pred_ess:,.0f}/mo "
                    f"(from {fc.get('selected_model')} next-month prediction ₹{fc_next_exp:,.0f})."
                )
                inp.essential_expenses = ml_pred_ess
                ml_ess_applied = True

        sts = compute_safe_to_spend(
            accounts=accs,
            transactions=txns,
            liabilities=liabs,
            goals=goals,
            profile=prof,
            saved_budget=saved_budget,
        )
        if payload.emergency_reserve_required is None and sts["emergency_target"] > inp.emergency_reserve_required:
            integration_adjustments.append(
                f"Protected emergency reserve target raised to ₹{sts['emergency_target']:,.0f} from Safe-to-Spend analysis."
            )
            inp.emergency_reserve_required = float(sts["emergency_target"])

        cal = build_financial_calendar(
            month_str=_mk(_d.today()),
            accounts=accs,
            transactions=txns,
            liabilities=liabs,
            assets=assets,
            goals=goals,
            custom_events=preloaded.get("calendar_events", []),
            reviewed_events=preloaded.get("calendar_reviews", []),
        )
        pr = analyze_portfolio_risk(assets=assets, accounts=accs)

        if cal["shortfall_dates"]:
            integration_adjustments.append(
                f"Predictive Calendar flags cash-flow shortfall on {len(cal['shortfall_dates'])} date(s) "
                f"(first: {cal['shortfall_dates'][0]})."
            )
        if pr.get("has_portfolio") and (
            pr.get("overall_risk_label") == "High Concentration" or float(pr.get("liquidity_ratio_pct", 100.0)) < 20.0
        ):
            integration_adjustments.append(
                f"Portfolio Risk flagged '{pr['overall_risk_label']}' (liquidity {pr['liquidity_ratio_pct']}%, "
                f"HHI {pr['hhi_concentration_index']}); equity-heavy strategies carry warning penalties."
            )

    result = optimise_capital_allocation(
        inp,
        priority_weights=payload.priority_weights,
        custom_allocation=payload.custom_allocation,
        min_dp_pct=payload.min_dp_pct,
        max_dp_pct=payload.max_dp_pct,
        include_stress=payload.include_stress,
        include_break_even=True,
    )

    # Apply real Safe-to-Spend, Calendar shortfall & Portfolio Risk impacts directly to strategy feasibility/ranking.
    if payload.use_actual_user_data and sts is not None and cal is not None and pr is not None:
        high_conc = bool(
            pr.get("has_portfolio")
            and (pr.get("overall_risk_label") == "High Concentration" or float(pr.get("liquidity_ratio_pct", 100.0)) < 20.0)
        )
        has_cal_shortfall = bool(cal["shortfall_dates"])
        for strat in result["strategies"]:
            warnings = list(strat.get("warnings") or [])
            violations = list(strat.get("violations") or [])
            alloc = strat.get("allocation") or {}
            loan_s = strat.get("loan_summary") or {}
            new_emi = float(loan_s.get("monthly_emi") or 0.0)
            upfront = float(alloc.get("down_payment") or 0.0) + float(alloc.get("upfront_fees") or 0.0)

            # Safe-to-Spend affordability check on immediate shortfall
            if float(sts["projected_shortfall"]) > 0 and upfront > 0:
                warnings.append(
                    f"Safe-to-Spend shortfall of ₹{sts['projected_shortfall']:,.0f} already exists before this purchase."
                )
            if has_cal_shortfall and (new_emi > 0 or upfront > 0):
                warnings.append(
                    f"Calendar predicts cash-flow shortfall ({cal['shortfall_dates'][0]}); buffer before committing."
                )
                strat["weighted_score"] = round(max(0.0, float(strat.get("weighted_score", 0.0)) - 4.0), 1)

            # Enforce monthly Safe-to-Spend surplus protection when income is recorded
            if inp.monthly_income > 0 and new_emi > 0:
                monthly_headroom = inp.monthly_income - inp.essential_expenses - inp.discretionary_expenses - inp.existing_emi
                if new_emi > monthly_headroom + 0.05:
                    msg = (
                        f"New EMI (₹{new_emi:,.0f}) exceeds remaining monthly surplus (₹{max(0.0, monthly_headroom):,.0f}) "
                        "after essentials & existing EMIs."
                    )
                    if msg not in violations and not any("cash-flow shortfall" in v.lower() for v in violations):
                        violations.append(msg)

            # Portfolio risk warning & modest ranking adjustment for market-heavy strategies
            equity_exposed = (
                float(alloc.get("lump_sum_initial") or 0.0)
                + float(alloc.get("swp_initial") or 0.0)
                + float(alloc.get("monthly_sip") or 0.0)
            )
            if high_conc and equity_exposed > 0:
                warnings.append(
                    f"Existing portfolio risk is '{pr['overall_risk_label']}' "
                    f"(liquidity {pr['liquidity_ratio_pct']}%) — diversify before adding more market-linked exposure."
                )
                strat["weighted_score"] = round(max(0.0, float(strat.get("weighted_score", 0.0)) - 3.0), 1)

            strat["warnings"] = warnings
            strat["violations"] = violations
            strat["feasible"] = len(violations) == 0

        # Re-sort & refresh feasible badges after integrated checks
        result["strategies"].sort(key=lambda s: (s["feasible"], s["weighted_score"]), reverse=True)
        feas = [s for s in result["strategies"] if s["feasible"]]
        result["feasible_count"] = len(feas)
        if feas:
            result["best_by_criterion"]["balanced"] = feas[0]["strategy_key"]
            result["best_by_criterion"]["highest_net_worth"] = max(
                feas, key=lambda s: s["outcomes"]["final_post_tax_net_worth"]
            )["strategy_key"]
            result["best_by_criterion"]["lowest_borrowing_cost"] = min(
                feas, key=lambda s: s["loan_summary"]["total_borrowing_cost"]
            )["strategy_key"]
            result["best_by_criterion"]["lowest_emi"] = min(
                feas, key=lambda s: s["loan_summary"]["monthly_emi"]
            )["strategy_key"]
            result["best_by_criterion"]["max_liquidity"] = max(
                feas, key=lambda s: s["outcomes"]["ending_liquid_cash"]
            )["strategy_key"]
        else:
            result["best_by_criterion"] = {}

        result["integrated_context"] = {
            "safe_to_spend_monthly": sts["remaining_monthly_capacity"],
            "safe_to_spend_shortfall": sts["projected_shortfall"],
            "emergency_target_protected": inp.emergency_reserve_required,
            "budget_essential_floor_applied": budget_ess_floor,
            "calendar_outflows_current_month": cal["total_outflows"],
            "calendar_shortfall_dates": cal["shortfall_dates"][:5],
            "portfolio_risk_label": pr["overall_risk_label"],
            "portfolio_liquidity_ratio_pct": pr["liquidity_ratio_pct"],
            "integration_adjustments": integration_adjustments,
        }

    if fc and fc.get("status") == "ok" and fc.get("forecasts"):
        result["ml_expense_forecast_context"] = {
            "source": "ml_expense_forecast",
            "selected_model": fc.get("selected_model"),
            "months_of_history": fc.get("months_of_history"),
            "next_month_predicted_expenses": fc["forecasts"][0]["predicted_expenses"],
            "expected_monthly_surplus": fc["forecasts"][0]["expected_monthly_surplus"],
            "applied_to_feasibility": ml_ess_applied,
            "note": (
                "ML prediction of future monthly expenses (separate from deterministic loan/investment formulas "
                "and constraint-based optimisation)."
            ),
        }
    else:
        result["ml_expense_forecast_context"] = {
            "source": "insufficient_history",
            "selected_model": "none",
            "months_of_history": fc.get("months_of_history", 0) if fc else 0,
            "note": "Insufficient expense history for ML forecasting; optimisation uses provided/recorded values.",
        }
    if payload.save_simulation:
        sid = new_id("sim")
        # Compact summary only (never store 360-month arrays in a single Firestore doc)
        compact = {
            "id": sid,
            "type": "purchase_optimisation",
            "title": payload.title or f"{payload.purchase_purpose.title()} (₹{payload.purchase_price:,.0f})",
            "engine_version": ENGINE_VERSION,
            "purchase_purpose": payload.purchase_purpose,
            "purchase_price": payload.purchase_price,
            "total_purchase_cost": result["total_purchase_cost"],
            "available_capital": result["available_capital"],
            "horizon_months": result["horizon_months"],
            "feasible_count": result["feasible_count"],
            "best_by_criterion": result["best_by_criterion"],
            "strategy_summaries": [
                {
                    "strategy_key": s["strategy_key"],
                    "strategy_label": s["strategy_label"],
                    "feasible": s["feasible"],
                    "monthly_emi": s["loan_summary"]["monthly_emi"],
                    "total_borrowing_cost": s["loan_summary"]["total_borrowing_cost"],
                    "final_post_tax_net_worth": s["outcomes"]["final_post_tax_net_worth"],
                    "weighted_score": s["weighted_score"],
                }
                for s in result["strategies"]
            ],
            "inputs": payload.model_dump(exclude={"save_simulation"}),
            "created_at": utc_now_iso(),
        }
        store.set_doc(user.uid, "financial_scenarios", sid, compact)
        result["simulation_id"] = sid
    return result


@router.post("/purchase/compare")
async def compare_purchase_strategies(
    payload: PurchasePlannerRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return await optimise_purchase(payload, user, store)


@router.post("/purchase/stress-test")
async def stress_test_purchase(
    payload: PurchasePlannerRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    inp = _build_inputs(payload, store, user.uid)
    plans = generate_strategy_templates(inp, custom_allocation=payload.custom_allocation)
    target = plans[4] if len(plans) > 4 else plans[0]  # Diversified or first available
    stress = run_strategy_stress_suite(inp, target, custom_shock=payload.custom_shock)
    mc = run_seeded_monte_carlo(inp, target) if payload.include_monte_carlo else None
    return {**stress, "monte_carlo": mc}


@router.post("/purchase/break-even")
async def break_even_purchase(
    payload: PurchasePlannerRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    inp = _build_inputs(payload, store, user.uid)
    plans = generate_strategy_templates(inp, custom_allocation=payload.custom_allocation)
    baseline = plans[0]
    financed = plans[-1] if payload.custom_allocation else plans[4]
    return solve_break_even_return(inp, financed, baseline)


@router.post("/purchase/report/pdf")
async def purchase_report_pdf(
    payload: PurchasePlannerRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    inp = _build_inputs(payload, store, user.uid)
    res = optimise_capital_allocation(inp, priority_weights=payload.priority_weights, custom_allocation=payload.custom_allocation)
    pdf_bytes = generate_purchase_plan_pdf(res, user_email=user.email)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="SpendWise_Purchase_Optimisation_Report.pdf"'},
    )


class ExplainRequest(APIModel):
    optimisation_result: dict[str, Any]
    question: str = "Explain why the top feasible strategies are suitable or unsuitable, including risks, taxes, and break-even return."


@router.post("/purchase/explain")
async def explain_purchase_plan(
    payload: ExplainRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
):
    """Explain verified optimisation results via Gemini REST or deterministic summary."""
    res = payload.optimisation_result
    compact_facts = {
        "purpose": res.get("purchase_purpose"),
        "total_cost": res.get("total_purchase_cost"),
        "available_capital": res.get("available_capital"),
        "feasible_count": res.get("feasible_count"),
        "best_by_criterion": res.get("best_by_criterion"),
        "top_strategies": [
            {
                "label": s.get("strategy_label"),
                "feasible": s.get("feasible"),
                "emi": (s.get("loan_summary") or {}).get("monthly_emi"),
                "borrowing_cost": (s.get("loan_summary") or {}).get("total_borrowing_cost"),
                "net_worth": (s.get("outcomes") or {}).get("final_post_tax_net_worth"),
                "swp_depletion": (s.get("investment_summary") or {}).get("swp_depletion_month"),
                "taxes": (s.get("investment_summary") or {}).get("total_taxes_estimated"),
                "break_even": (s.get("break_even") or {}).get("break_even_annual_return_pct"),
                "violations": s.get("violations", []),
            }
            for s in (res.get("strategies") or [])[:6]
        ],
    }

    if not settings.gemini_api_key:
        return {
            "mode": "deterministic_fallback",
            "model": None,
            "explanation": _deterministic_plan_explanation(compact_facts),
            "warning": "Gemini API key not configured; returned verified deterministic explanation.",
        }

    try:
        import httpx

        system = (
            "You are SpendWise AI explaining verified capital allocation optimisation outputs. "
            "Use ONLY numbers inside VERIFIED_PLAN JSON. Never invent rates, returns, or guarantees. "
            "Format INR strictly using Indian commas (1 lakh = ₹1,00,000). Mention risks, taxes, "
            "break-even return, and why infeasible strategies were rejected."
        )
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": f"QUESTION: {payload.question}\nVERIFIED_PLAN: {compact_facts}"}]}],
            "generationConfig": {"temperature": 0.25, "maxOutputTokens": 700},
        }
        headers = {"x-goog-api-key": settings.gemini_api_key}
        with httpx.Client(timeout=settings.gemini_timeout_seconds) as client:
            for model in (settings.gemini_model, "gemini-3.5-flash-lite", "gemini-flash-lite-latest"):
                r = client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers=headers,
                    json=body,
                )
                if r.status_code == 404 and model != "gemini-flash-lite-latest":
                    continue
                r.raise_for_status()
                cands = r.json().get("candidates") or []
                parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
                txt = "".join(str(p.get("text", "")) for p in parts).strip()
                if txt:
                    return {"mode": "gemini", "model": model, "explanation": txt, "warning": None}
    except Exception as exc:
        return {
            "mode": "deterministic_fallback",
            "model": None,
            "explanation": _deterministic_plan_explanation(compact_facts),
            "warning": f"Gemini temporarily unavailable ({type(exc).__name__}); returned verified summary.",
        }
    return {
        "mode": "deterministic_fallback",
        "model": None,
        "explanation": _deterministic_plan_explanation(compact_facts),
        "warning": "Gemini returned empty output; returned verified summary.",
    }


def _deterministic_plan_explanation(facts: dict[str, Any]) -> str:
    strats = facts.get("top_strategies") or []
    lines = [
        f"Purchase: {facts.get('purpose')} | Cost: ₹{float(facts.get('total_cost') or 0):,.0f} | Available: ₹{float(facts.get('available_capital') or 0):,.0f}",
        f"Feasible strategies found: {facts.get('feasible_count', 0)}.",
    ]
    for s in strats[:4]:
        status_txt = "Feasible" if s.get("feasible") else f"Blocked ({'; '.join(s.get('violations') or [])})"
        be = f" | Break-even: {s['break_even']:.1f}% p.a." if s.get("break_even") is not None else ""
        lines.append(
            f"• {s.get('label')}: {status_txt} | EMI ₹{float(s.get('emi') or 0):,.0f} | "
            f"Borrowing Cost ₹{float(s.get('borrowing_cost') or 0):,.0f} | Post-Tax NW ₹{float(s.get('net_worth') or 0):,.0f}{be}"
        )
    lines.append("Note: Borrowing to invest carries market & rate risk; assumed returns are not guaranteed.")
    return "\n".join(lines)


@router.get("/simulations")
async def list_simulations(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    docs = store.list_docs(user.uid, "financial_scenarios")
    docs.sort(key=lambda d: d.get("created_at", ""), reverse=True)
    return {"items": docs}


@router.get("/simulations/{sim_id}")
async def get_simulation(
    sim_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    doc = store.get_doc(user.uid, "financial_scenarios", sim_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Simulation not found.")
    return doc


@router.delete("/simulations/{sim_id}", response_model=MessageResponse)
async def delete_simulation(
    sim_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    if not store.delete_doc(user.uid, "financial_scenarios", sim_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Simulation not found.")
    return MessageResponse(message="Simulation deleted.")
