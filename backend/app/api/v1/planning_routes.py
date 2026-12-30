"""Loans, investments, goals, optimisation, stress testing & AI assistant routes."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.ai_assistant.assistant import (
    check_gemini_connectivity,
    classify_assistant_collections,
    generate_assistant_reply,
    needs_financial_context,
)
from app.config.india_financial_rules import get_rules_metadata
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
from app.financial_engine.investments import (
    calculate_emergency_fund,
    calculate_fd,
    calculate_goal_metrics,
    calculate_lumpsum,
    calculate_rd,
    calculate_sip,
    calculate_swp,
)
from app.financial_engine.loans import (
    analyze_loan,
    build_amortization_schedule,
    evaluate_affordability,
)
from app.ml_engine.analytics_and_forecast import forecast_expenses
from app.optimisation_engine.optimizer import optimise_loan_investment_strategies
from app.repositories.store import BaseStore, get_store
from app.schemas.common import MessageResponse
from app.schemas.planning import (
    AssistantMessageRequest,
    AutoSweepRequest,
    BondRequest,
    ChildGoalPlanRequest,
    CreditCardPayoffRequest,
    DicgcRequest,
    FDLadderRequest,
    FDRequest,
    FlatVsReducingRequest,
    GoalCreate,
    GoalUpdate,
    GovtSchemeRequest,
    LoanAffordabilityRequest,
    LoanCalculateRequest,
    LoanPrepaymentRequest,
    LoanSaveRequest,
    LumpSumRequest,
    OptimisationRequest,
    RDRequest,
    RetirementPlanRequest,
    SIPRequest,
    StepUpSIPRequest,
    STPRequest,
    StressTestRequest,
    SWPRequest,
)
from app.security.auth import AuthenticatedUser, get_current_user
from app.services.ledger_service import (
    compute_financial_snapshot,
    fetch_user_collections_parallel,
)
from app.stress_testing.simulator import run_stress_test
from app.utils.dates import parse_date_flexible, utc_now_iso
from app.utils.ids import new_id

router = APIRouter()


# --- Loans ---
@router.post("/loans/calculate", tags=["Loans"])
async def calculate_loan(
    payload: LoanCalculateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return analyze_loan(
            purchase_amount=payload.purchase_amount,
            down_payment=payload.down_payment,
            annual_interest_rate=payload.annual_interest_rate,
            tenure_months=payload.tenure_months,
            processing_fee_percent=payload.processing_fee_percent,
            processing_fee_flat=payload.processing_fee_flat,
            existing_emi=payload.existing_emi,
            monthly_prepayment=payload.monthly_prepayment,
            lump_sum_prepayment=payload.lump_sum_prepayment,
            prepayment_month=payload.prepayment_month,
            prepayment_mode=payload.prepayment_mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/loans/prepayment", tags=["Loans"])
async def calculate_prepayment(
    payload: LoanPrepaymentRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        baseline = build_amortization_schedule(payload.principal, payload.annual_interest_rate, payload.tenure_months)
        revised = build_amortization_schedule(
            payload.principal,
            payload.annual_interest_rate,
            payload.tenure_months,
            monthly_prepayment=payload.monthly_extra,
            lump_sum_prepayment=payload.lump_sum_amount,
            lump_sum_month=payload.lump_sum_month,
            prepayment_mode=payload.mode,
        )
        return {
            "mode": payload.mode,
            "baseline_emi": baseline["monthly_emi"],
            "revised_emi": revised["revised_emi"],
            "baseline_tenure_months": baseline["actual_tenure_months"],
            "revised_tenure_months": revised["actual_tenure_months"],
            "months_saved": max(0, baseline["actual_tenure_months"] - revised["actual_tenure_months"]),
            "baseline_total_interest": baseline["total_interest"],
            "revised_total_interest": revised["total_interest"],
            "interest_saved": round(baseline["total_interest"] - revised["total_interest"], 2),
            "schedule": revised["schedule"],
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/loans/affordability", tags=["Loans"])
async def check_affordability(
    payload: LoanAffordabilityRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    snapshot = compute_financial_snapshot(store, user.uid)
    profile = snapshot.get("profile_estimates") or {}
    txns = store.list_docs(user.uid, "transactions")
    fc = forecast_expenses(txns, horizon_months=1, profile_monthly_income=float(profile.get("monthly_income", 0.0)))
    pred_exp = (
        fc["forecasts"][0]["predicted_expenses"]
        if fc.get("forecasts")
        else (snapshot["monthly_expenses"] or float(profile.get("monthly_expenses", 0.0)))
    )

    income = (
        payload.monthly_income_override
        if payload.monthly_income_override is not None
        else (snapshot["monthly_income"] or float(profile.get("monthly_income", 0.0)))
    )
    expenses = payload.monthly_expenses_override if payload.monthly_expenses_override is not None else pred_exp
    existing_emi = (
        payload.existing_emi_override
        if payload.existing_emi_override is not None
        else (snapshot["upcoming_emi_total"] or float(profile.get("existing_obligations", 0.0)))
    )
    em_months = int(profile.get("preferred_emergency_months", 6))
    em_target = (expenses + existing_emi) * em_months

    return evaluate_affordability(
        proposed_emi=payload.proposed_emi,
        monthly_income=income,
        predicted_living_expenses=expenses,
        existing_emi=existing_emi,
        other_commitments=payload.other_commitments,
        liquid_assets=snapshot["liquid_funds"],
        emergency_target=em_target,
        down_payment=payload.down_payment,
        income_stability=str(
            (store.get_doc(user.uid, "financial_profile", "main") or {}).get("employment_type", "salaried")
        ),
        comfort_emi_ratio_pct=payload.comfort_emi_ratio_pct,
        caution_emi_ratio_pct=payload.caution_emi_ratio_pct,
    )


@router.get("/loans", tags=["Loans"])
async def list_saved_loans(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return store.list_docs(user.uid, "loans")


@router.post("/loans", status_code=status.HTTP_201_CREATED, tags=["Loans"])
async def save_loan_plan(
    payload: LoanSaveRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    calc = analyze_loan(
        purchase_amount=payload.purchase_amount,
        down_payment=payload.down_payment,
        annual_interest_rate=payload.annual_interest_rate,
        tenure_months=payload.tenure_months,
        processing_fee_percent=payload.processing_fee_percent,
        processing_fee_flat=payload.processing_fee_flat,
        existing_emi=payload.existing_emi,
        monthly_prepayment=payload.monthly_prepayment,
        lump_sum_prepayment=payload.lump_sum_prepayment,
        prepayment_month=payload.prepayment_month,
        prepayment_mode=payload.prepayment_mode,
    )
    loan_id = new_id("loan")
    doc = {
        "id": loan_id,
        "name": payload.name,
        "loan_type": payload.loan_type,
        "start_date": payload.start_date,
        "notes": payload.notes,
        "status": "planned",
        "monthly_emi": calc["monthly_emi"],
        "total_interest": calc["total_interest"],
        "total_repayment": calc["total_repayment"],
        "loan_principal": calc["loan_principal"],
        "annual_interest_rate": payload.annual_interest_rate,
        "tenure_months": payload.tenure_months,
        "purchase_amount": payload.purchase_amount,
        "down_payment": payload.down_payment,
        "data_source": "manual",
    }
    return store.set_doc(user.uid, "loans", loan_id, doc)


@router.delete("/loans/{loan_id}", response_model=MessageResponse, tags=["Loans"])
async def delete_saved_loan(
    loan_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    if not store.delete_doc(user.uid, "loans", loan_id):
        raise HTTPException(status_code=404, detail="Loan plan not found.")
    return MessageResponse(message="Loan plan deleted.")


# --- Investments Calculators ---
@router.post("/investments/fd", tags=["Investments"])
async def fd_calculator(
    payload: FDRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    return calculate_fd(**payload.model_dump())


@router.post("/investments/rd", tags=["Investments"])
async def rd_calculator(
    payload: RDRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    return calculate_rd(**payload.model_dump())


@router.post("/investments/sip", tags=["Investments"])
async def sip_calculator(
    payload: SIPRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    return calculate_sip(**payload.model_dump())


@router.post("/investments/swp", tags=["Investments"])
async def swp_calculator(
    payload: SWPRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    return calculate_swp(**payload.model_dump())


@router.post("/investments/lumpsum", tags=["Investments"])
async def lumpsum_calculator(
    payload: LumpSumRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    return calculate_lumpsum(**payload.model_dump())


# --- Financial Goals & Emergency Fund ---
def _enrich_goal(doc: dict) -> dict:
    try:
        tdate = parse_date_flexible(doc["target_date"])
        months_rem = max(0, (tdate.year - date.today().year) * 12 + (tdate.month - date.today().month))
    except Exception:
        months_rem = 0
    metrics = calculate_goal_metrics(
        target_amount=float(doc["target_amount"]),
        existing_savings=float(doc.get("existing_savings", 0.0)),
        months_remaining=months_rem,
        expected_inflation=float(doc.get("expected_inflation", 6.0)),
        expected_return=float(doc.get("expected_return", 8.0)),
    )
    return {**doc, **metrics}


@router.get("/goals", tags=["Goals"])
async def list_goals(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return [_enrich_goal(g) for g in store.list_docs(user.uid, "financial_goals")]


@router.post("/goals", status_code=status.HTTP_201_CREATED, tags=["Goals"])
async def create_goal(
    payload: GoalCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    try:
        iso_target = parse_date_flexible(payload.target_date).isoformat()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    goal_id = new_id("goal")
    doc = {**payload.model_dump(), "id": goal_id, "target_date": iso_target, "data_source": "manual"}
    saved = store.set_doc(user.uid, "financial_goals", goal_id, doc)
    return _enrich_goal(saved)


@router.patch("/goals/{goal_id}", tags=["Goals"])
async def update_goal(
    goal_id: str,
    payload: GoalUpdate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    doc = store.get_doc(user.uid, "financial_goals", goal_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Goal not found.")
    updates = payload.model_dump(exclude_unset=True)
    if "target_date" in updates and updates["target_date"]:
        updates["target_date"] = parse_date_flexible(updates["target_date"]).isoformat()
    doc.update(updates)
    return _enrich_goal(store.set_doc(user.uid, "financial_goals", goal_id, doc))


@router.delete("/goals/{goal_id}", response_model=MessageResponse, tags=["Goals"])
async def delete_goal(
    goal_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    if not store.delete_doc(user.uid, "financial_goals", goal_id):
        raise HTTPException(status_code=404, detail="Goal not found.")
    return MessageResponse(message="Goal deleted.")


@router.get("/goals/emergency-fund", tags=["Goals"])
async def emergency_fund_plan(
    coverage_months: int | None = Query(default=None, ge=1, le=24),
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    snapshot = compute_financial_snapshot(store, user.uid)
    profile = snapshot.get("profile_estimates") or {}
    months = coverage_months or int(profile.get("preferred_emergency_months", 6))
    essential = snapshot["essential_expenses"] or float(profile.get("monthly_expenses", 0.0))
    obligations = snapshot["upcoming_emi_total"] or float(profile.get("existing_obligations", 0.0))
    return calculate_emergency_fund(
        essential_monthly_expenses=essential,
        monthly_obligations=obligations,
        coverage_months=months,
        current_liquid_savings=snapshot["liquid_funds"],
    )


# --- Optimisation Engine (Core Module 16) ---
@router.post("/optimisation", tags=["Optimisation"])
async def run_optimisation(
    payload: OptimisationRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    snapshot = compute_financial_snapshot(store, user.uid)
    profile = snapshot.get("profile_estimates") or {}

    available_cap = (
        payload.available_capital if payload.available_capital is not None else snapshot["liquid_funds"]
    )
    monthly_inc = (
        payload.monthly_income
        if payload.monthly_income is not None
        else (snapshot["monthly_income"] or float(profile.get("monthly_income", 0.0)))
    )
    monthly_exp = (
        payload.monthly_expenses
        if payload.monthly_expenses is not None
        else (snapshot["monthly_expenses"] or float(profile.get("monthly_expenses", 0.0)))
    )
    existing_emi = (
        payload.existing_emi
        if payload.existing_emi is not None
        else (snapshot["upcoming_emi_total"] or float(profile.get("existing_obligations", 0.0)))
    )
    em_months = int(profile.get("preferred_emergency_months", 6))
    em_required = (
        payload.emergency_reserve_required
        if payload.emergency_reserve_required is not None
        else (monthly_exp + existing_emi) * em_months
    )

    result = optimise_loan_investment_strategies(
        purchase_name=payload.purchase_name,
        purchase_cost=payload.purchase_cost,
        available_capital=available_cap,
        monthly_income=monthly_inc,
        monthly_expenses=monthly_exp,
        existing_emi=existing_emi,
        emergency_reserve_required=em_required,
        min_liquid_reserve=payload.min_liquid_reserve,
        max_acceptable_emi=payload.max_acceptable_emi,
        loan_annual_interest_rate=payload.loan_annual_interest_rate,
        loan_tenure_months=payload.loan_tenure_months,
        fd_annual_rate=payload.fd_annual_rate,
        sip_expected_return=payload.sip_expected_return,
        swp_expected_return=payload.swp_expected_return,
        tax_slab_percent=payload.tax_slab_percent,
        horizon_months=payload.horizon_months,
        asset_depreciation_annual_pct=payload.asset_depreciation_annual_pct,
        monthly_prepayment_budget=payload.monthly_prepayment_budget,
        preference=payload.preference,
    )
    if payload.save_scenario:
        sid = new_id("scn")
        saved = store.set_doc(user.uid, "financial_scenarios", sid, {**result, "id": sid})
        return saved
    return result


@router.get("/optimisation/scenarios", tags=["Optimisation"])
async def list_scenarios(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return store.list_docs(user.uid, "financial_scenarios")


# --- Stress Testing (Module 17) ---
@router.post("/stress-test", tags=["Stress Testing"])
async def execute_stress_test(
    payload: StressTestRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    snapshot = compute_financial_snapshot(store, user.uid)
    profile = snapshot.get("profile_estimates") or {}

    income = (
        payload.monthly_income_override
        if payload.monthly_income_override is not None
        else (snapshot["monthly_income"] or float(profile.get("monthly_income", 0.0)))
    )
    expenses = (
        payload.monthly_expenses_override
        if payload.monthly_expenses_override is not None
        else (snapshot["monthly_expenses"] or float(profile.get("monthly_expenses", 0.0)))
    )
    emi = (
        payload.monthly_emi_override
        if payload.monthly_emi_override is not None
        else (snapshot["upcoming_emi_total"] or float(profile.get("existing_obligations", 0.0)))
    )
    em_fund = payload.emergency_fund_override if payload.emergency_fund_override is not None else snapshot["liquid_funds"]
    inv = (
        payload.investment_corpus_override
        if payload.investment_corpus_override is not None
        else snapshot["total_investments"]
    )

    result = run_stress_test(
        name=payload.name,
        duration_months=payload.duration_months,
        monthly_income=income,
        monthly_expenses=expenses,
        monthly_emi=emi,
        emergency_fund=em_fund,
        investment_corpus=inv,
        salary_reduction_percent=payload.salary_reduction_percent,
        job_loss_months=payload.job_loss_months,
        expense_increase_percent=payload.expense_increase_percent,
        inflation_increase_percent=payload.inflation_increase_percent,
        medical_emergency_amount=payload.medical_emergency_amount,
        medical_emergency_month=payload.medical_emergency_month,
        market_loss_percent=payload.market_loss_percent,
        floating_rate_increase_pct=payload.floating_rate_increase_pct,
        fd_premature_withdrawal_amount=payload.fd_premature_withdrawal_amount,
        fd_penalty_percent=payload.fd_penalty_percent,
        swp_monthly_withdrawal=payload.swp_monthly_withdrawal,
        swp_initial_corpus=payload.swp_initial_corpus,
        swp_expected_return=payload.swp_expected_return,
        loan_principal=payload.loan_principal_override or 0.0,
        loan_rate=payload.loan_rate_override or 0.0,
        loan_tenure_months=payload.loan_tenure_override or 0,
    )
    if payload.save_result:
        tid = new_id("str")
        return store.set_doc(user.uid, "stress_tests", tid, {**result, "id": tid})
    return result


@router.get("/stress-test/history", tags=["Stress Testing"])
async def list_stress_tests(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return store.list_docs(user.uid, "stress_tests")


# --- AI Financial Assistant (Module 18) ---
@router.get("/assistant/diagnostics", tags=["AI Assistant"])
async def assistant_diagnostics(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
):
    """Safely probe live server -> Gemini connectivity (never exposes API keys)."""
    return check_gemini_connectivity(settings)


@router.post("/assistant/message", tags=["AI Assistant"])
async def assistant_message(
    payload: AssistantMessageRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
):
    # Skip `settings` read when the user already explicitly toggled consent for this message.
    if payload.consent_confirmed or not payload.include_financial_context:
        consent = bool(payload.consent_confirmed)
    else:
        user_settings = store.get_doc(user.uid, "settings", "main") or {}
        consent = bool(user_settings.get("ai_data_consent"))

    wants_ctx = payload.include_financial_context and consent and needs_financial_context(payload.message)
    snapshot: dict = {}
    accounts = assets = liabilities = transactions = goals = custom_events = reviewed_events = None
    saved_budget = profile_doc = None

    if wants_ctx:
        needed_cols, need_budget = classify_assistant_collections(payload.message)
        cols, profile_doc = fetch_user_collections_parallel(
            store, user.uid, needed_cols, include_profile=True
        )
        accounts = cols.get("financial_accounts")
        assets = cols.get("assets")
        liabilities = cols.get("liabilities")
        transactions = cols.get("transactions")
        goals = cols.get("financial_goals")
        custom_events = cols.get("calendar_events")
        reviewed_events = cols.get("calendar_reviews")
        if need_budget:
            saved_budget = store.get_doc(user.uid, "budgets", "current")
        # Reuse preloaded collections so zero Firestore collections are read twice.
        snapshot = compute_financial_snapshot(
            store, user.uid, preloaded=cols, preloaded_profile=profile_doc
        )

    conv_id = payload.conversation_id or new_id("conv")
    existing = (
        (store.get_doc(user.uid, "ai_conversations", conv_id) or {"id": conv_id, "messages": []})
        if payload.conversation_id
        else {"id": conv_id, "messages": []}
    )
    history = list(existing.get("messages") or [])

    reply_data = generate_assistant_reply(
        settings=settings,
        question=payload.message,
        snapshot=snapshot,
        include_context=wants_ctx,
        consent_confirmed=consent,
        conversation_history=history,
        accounts=accounts,
        assets=assets,
        liabilities=liabilities,
        transactions=transactions,
        goals=goals,
        saved_budget=saved_budget,
        custom_events=custom_events,
        reviewed_events=reviewed_events,
        profile=profile_doc,
    )
    existing["messages"].append({"role": "user", "text": payload.message, "timestamp": utc_now_iso()})
    existing["messages"].append({
        "role": "assistant",
        "text": reply_data["reply"],
        "mode": reply_data["mode"],
        "warning": reply_data.get("warning"),
        "timestamp": utc_now_iso(),
    })
    store.set_doc(user.uid, "ai_conversations", conv_id, existing)
    return {"conversation_id": conv_id, **reply_data}


@router.get("/assistant/conversations", tags=["AI Assistant"])
async def list_conversations(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return store.list_docs(user.uid, "ai_conversations")


@router.delete("/assistant/conversations/{conversation_id}", response_model=MessageResponse, tags=["AI Assistant"])
async def delete_conversation(
    conversation_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    if not store.delete_doc(user.uid, "ai_conversations", conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return MessageResponse(message="Conversation deleted.")


# --- Integrated Indian Financial Planning Extensions ---
@router.get("/india-rules/metadata", tags=["System"])
async def india_rules_metadata():
    return get_rules_metadata()


@router.post("/investments/step-up-sip", tags=["Investments"])
async def step_up_sip_calculator(
    payload: StepUpSIPRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return calculate_step_up_sip(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/investments/stp", tags=["Investments"])
async def stp_calculator(
    payload: STPRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return calculate_stp(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/investments/fd-ladder", tags=["Investments"])
async def fd_ladder_calculator(
    payload: FDLadderRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return calculate_fd_ladder(
            total_amount=payload.total_amount,
            rungs=[r.model_dump() for r in payload.rungs],
            compounding=payload.compounding,
            tax_slab_percent=payload.tax_slab_percent,
            reinvest_rate_pct=payload.reinvest_rate_pct,
            horizon_months=payload.horizon_months,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/investments/bond", tags=["Investments"])
async def bond_calculator(
    payload: BondRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return calculate_bond(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/investments/govt-scheme", tags=["Investments"])
async def govt_scheme_calculator(
    payload: GovtSchemeRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return calculate_govt_scheme(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/accounts/dicgc-exposure", tags=["Accounts"])
async def dicgc_exposure(
    payload: DicgcRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    accounts = store.list_docs(user.uid, "financial_accounts")
    assets = store.list_docs(user.uid, "assets")
    return analyze_dicgc_exposure(
        accounts=accounts,
        assets=assets,
        accrued_interest_by_bank=payload.accrued_interest_by_bank,
        limit_override=payload.limit_override,
    )


@router.post("/accounts/auto-sweep", tags=["Accounts"])
async def auto_sweep_simulation(
    payload: AutoSweepRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return simulate_auto_sweep(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/loans/compare-flat-reducing", tags=["Loans"])
async def flat_vs_reducing(
    payload: FlatVsReducingRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    return compare_flat_vs_reducing(**payload.model_dump())


@router.post("/liabilities/credit-card-payoff", tags=["Loans"])
async def credit_card_payoff(
    payload: CreditCardPayoffRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return analyze_credit_card_payoff(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/goals/retirement", tags=["Goals"])
async def retirement_planner(
    payload: RetirementPlanRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return calculate_retirement_plan(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/goals/child-plan", tags=["Goals"])
async def child_goal_planner(
    payload: ChildGoalPlanRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        return calculate_child_goal_plan(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
