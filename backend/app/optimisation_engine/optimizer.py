"""Constraint-based Loan & Investment Scenario Optimisation Engine (Core Module 16).

Compares Strategies A–F using strictly IDENTICAL:
- starting capital (eligible liquid funds)
- monthly budget (income - expenses - existing EMI)
- planning horizon (months)

Enforces non-overlapping capital allocation:
Every rupee of eligible capital is allocated to at most one bucket
(emergency_reserve + down_payment + fd_allocation + swp_corpus + residual_cash == available_capital).

Displays multiple feasible strategies with explicit constraint checks and
never declares a single strategy universally optimal for every user.
"""

from __future__ import annotations

from typing import Any

from app.financial_engine.investments import calculate_fd, calculate_sip, calculate_swp
from app.financial_engine.loans import build_amortization_schedule, calculate_emi
from app.utils.money import round_inr


def _loan_balance_at_month(schedule: list[dict[str, Any]], horizon: int) -> tuple[float, float]:
    """Return (outstanding_principal, cumulative_interest_paid) at the horizon month."""
    cum_int = 0.0
    if not schedule:
        return 0.0, 0.0
    for row in schedule:
        if row["month"] <= horizon:
            cum_int += float(row["interest_component"])
        if row["month"] == horizon:
            return float(row["closing_balance"]), cum_int
    # Horizon exceeds loan tenure -> loan fully repaid
    return 0.0, cum_int


def _build_strategy_record(
    key: str,
    label: str,
    description: str,
    *,
    purchase_cost: float,
    available_capital: float,
    emergency_reserve_required: float,
    min_liquid_reserve: float,
    max_acceptable_emi: float | None,
    monthly_income: float,
    monthly_expenses: float,
    existing_emi: float,
    horizon_months: int,
    loan_rate: float,
    tenure_months: int,
    down_payment: float,
    emergency_allocated: float,
    fd_allocated: float,
    swp_allocated: float,
    sip_monthly: float,
    prepay_monthly: float,
    fd_rate: float,
    sip_return: float,
    swp_return: float,
    tax_slab: float,
    asset_depreciation_annual_pct: float,
    risk_level: str,
) -> dict[str, Any]:
    down_payment = max(0.0, min(purchase_cost, down_payment))
    residual_cash = max(0.0, available_capital - emergency_allocated - down_payment - fd_allocated - swp_allocated)
    total_allocated = emergency_allocated + down_payment + fd_allocated + swp_allocated + residual_cash
    loan_principal = max(0.0, purchase_cost - down_payment)

    # Loan metrics
    if loan_principal > 0:
        emi = float(calculate_emi(loan_principal, loan_rate, tenure_months))
        sched_res = build_amortization_schedule(
            loan_principal, loan_rate, tenure_months, monthly_prepayment=prepay_monthly
        )
        outstanding_at_h, interest_paid_h = _loan_balance_at_month(sched_res["schedule"], horizon_months)
        total_loan_interest = float(sched_res["total_interest"])
        actual_tenure = int(sched_res["actual_tenure_months"])
    else:
        emi = 0.0
        outstanding_at_h = 0.0
        interest_paid_h = 0.0
        total_loan_interest = 0.0
        actual_tenure = 0

    # FD projection over horizon
    fd_net_value = 0.0
    fd_net_interest = 0.0
    if fd_allocated > 0:
        fd_res = calculate_fd(
            fd_allocated, fd_rate, horizon_months, compounding="quarterly", payout="cumulative", tax_slab_percent=tax_slab
        )
        fd_net_value = float(fd_res["net_maturity_amount"])
        fd_net_interest = float(fd_res["net_interest"])

    # SWP projection over horizon supporting EMI
    swp_remaining = 0.0
    swp_total_withdrawn = 0.0
    swp_depletion_month: int | None = None
    swp_shortfall = 0.0
    if swp_allocated > 0 and emi > 0:
        swp_res = calculate_swp(swp_allocated, emi, swp_return, min(horizon_months, actual_tenure or tenure_months))
        swp_remaining = float(swp_res["remaining_corpus"])
        swp_total_withdrawn = float(swp_res["total_withdrawn"])
        swp_depletion_month = swp_res["depletion_month"]
        swp_shortfall = float(swp_res["total_shortfall"])
        # Effective monthly out-of-pocket EMI is 0 while SWP covers it
        avg_out_of_pocket_emi = swp_shortfall / max(1, min(horizon_months, actual_tenure or tenure_months))
    else:
        avg_out_of_pocket_emi = emi

    # SIP projection over horizon
    sip_value = 0.0
    sip_invested = 0.0
    if sip_monthly > 0:
        sip_res = calculate_sip(sip_monthly, sip_return, horizon_months, timing="end")
        sip_value = float(sip_res["projected_value"])
        sip_invested = float(sip_res["total_invested"])

    # Monthly cash-flow check (strictly consistent monthly budget)
    monthly_budget = monthly_income - monthly_expenses - existing_emi
    effective_emi_load = avg_out_of_pocket_emi if swp_allocated > 0 else emi
    monthly_surplus = monthly_budget - effective_emi_load - sip_monthly - prepay_monthly

    # Remaining emergency/liquid cash adjusted conservatively for zero interest
    horizon_years = horizon_months / 12.0
    asset_value_at_h = purchase_cost * ((1.0 - asset_depreciation_annual_pct / 100.0) ** horizon_years)
    # Include unspent monthly surplus accumulated over horizon (only positive cash saved)
    accumulated_surplus = max(0.0, monthly_surplus) * horizon_months
    ending_liquid = emergency_allocated + residual_cash + fd_net_value + swp_remaining + accumulated_surplus
    ending_investments = fd_net_value + swp_remaining + sip_value
    ending_net_worth = (
        emergency_allocated
        + residual_cash
        + accumulated_surplus
        + fd_net_value
        + swp_remaining
        + sip_value
        + asset_value_at_h
        - outstanding_at_h
    )

    # Constraint checks
    violations: list[str] = []
    if total_allocated > available_capital + 0.05:
        violations.append(
            f"Allocated capital (₹{total_allocated:,.0f}) exceeds available capital (₹{available_capital:,.0f})."
        )
    if emergency_allocated < emergency_reserve_required - 0.05:
        violations.append(
            f"Emergency reserve (₹{emergency_allocated:,.0f}) falls short of required ₹{emergency_reserve_required:,.0f}."
        )
    if (emergency_allocated + residual_cash) < min_liquid_reserve - 0.05:
        violations.append(
            f"Immediate liquidity (₹{emergency_allocated + residual_cash:,.0f}) is below minimum ₹{min_liquid_reserve:,.0f}."
        )
    if monthly_income > 0 and monthly_surplus < -0.05:
        violations.append(f"Monthly cash flow is negative (₹{monthly_surplus:,.0f}/month).")
    if max_acceptable_emi is not None and (existing_emi + emi) > max_acceptable_emi + 0.05 and swp_allocated == 0:
        violations.append(
            f"Total EMI (₹{existing_emi + emi:,.0f}) exceeds maximum acceptable EMI (₹{max_acceptable_emi:,.0f})."
        )
    if swp_depletion_month is not None:
        violations.append(
            f"SWP corpus depletes in month {swp_depletion_month}, leaving ₹{swp_shortfall:,.0f} EMI shortfall."
        )

    feasible = len(violations) == 0
    return {
        "strategy_key": key,
        "strategy_name": label,
        "description": description,
        "feasible": feasible,
        "violations": violations,
        "risk_level": risk_level,
        "allocation": {
            "down_payment": float(round_inr(down_payment)),
            "emergency_reserve": float(round_inr(emergency_allocated)),
            "fd_allocation": float(round_inr(fd_allocated)),
            "swp_corpus": float(round_inr(swp_allocated)),
            "residual_cash": float(round_inr(residual_cash)),
            "total_allocated": float(round_inr(total_allocated)),
        },
        "loan": {
            "principal": float(round_inr(loan_principal)),
            "annual_interest_rate": loan_rate,
            "tenure_months": tenure_months,
            "actual_tenure_months": actual_tenure,
            "monthly_emi": float(round_inr(emi)),
            "total_interest_full_tenure": float(round_inr(total_loan_interest)),
            "interest_paid_in_horizon": float(round_inr(interest_paid_h)),
            "outstanding_balance_at_horizon": float(round_inr(outstanding_at_h)),
            "monthly_prepayment": float(round_inr(prepay_monthly)),
        },
        "investments": {
            "fd_net_interest_in_horizon": float(round_inr(fd_net_interest)),
            "fd_net_value_at_horizon": float(round_inr(fd_net_value)),
            "sip_monthly": float(round_inr(sip_monthly)),
            "sip_invested": float(round_inr(sip_invested)),
            "sip_projected_value": float(round_inr(sip_value)),
            "swp_total_withdrawn": float(round_inr(swp_total_withdrawn)),
            "swp_remaining_corpus": float(round_inr(swp_remaining)),
            "swp_depletion_month": swp_depletion_month,
            "swp_shortfall": float(round_inr(swp_shortfall)),
            "total_investment_value_at_horizon": float(round_inr(ending_investments)),
        },
        "cash_flow": {
            "monthly_budget": float(round_inr(monthly_budget)),
            "effective_monthly_emi_outflow": float(round_inr(effective_emi_load)),
            "monthly_surplus": float(round_inr(monthly_surplus)),
            "ending_liquid_funds": float(round_inr(ending_liquid)),
        },
        "outcome_at_horizon": {
            "horizon_months": horizon_months,
            "asset_value": float(round_inr(asset_value_at_h)),
            "projected_net_worth": float(round_inr(ending_net_worth)),
            "net_interest_cost_vs_investment_gain": float(
                round_inr(interest_paid_h - fd_net_interest - max(0.0, sip_value - sip_invested))
            ),
        },
        "explanation": (
            "Satisfies all configured capital, liquidity, and cash-flow constraints."
            if feasible
            else f"Flagged due to {len(violations)} constraint violation(s): {'; '.join(violations)}"
        ),
    }


def _score_strategy(strategy: dict[str, Any], preference: str, all_strategies: list[dict[str, Any]]) -> float:
    """Rank strategies strictly according to user-selected objective (higher is better)."""
    if not all_strategies:
        return 0.0

    def norm(val: float, key_fn, invert: bool = False) -> float:
        vals = [key_fn(s) for s in all_strategies]
        lo, hi = min(vals), max(vals)
        if hi == lo:
            return 1.0
        n = (val - lo) / (hi - lo)
        return (1.0 - n) if invert else n

    cost_s = norm(strategy["loan"]["total_interest_full_tenure"], lambda s: s["loan"]["total_interest_full_tenure"], invert=True)
    emi_s = norm(strategy["loan"]["monthly_emi"], lambda s: s["loan"]["monthly_emi"], invert=True)
    liq_s = norm(strategy["cash_flow"]["ending_liquid_funds"], lambda s: s["cash_flow"]["ending_liquid_funds"])
    nw_s = norm(strategy["outcome_at_horizon"]["projected_net_worth"], lambda s: s["outcome_at_horizon"]["projected_net_worth"])
    risk_map = {"low": 1.0, "moderate": 0.65, "high": 0.30}
    risk_s = risk_map.get(strategy["risk_level"], 0.5)

    weights = {
        "lowest_borrowing_cost": (0.60, 0.10, 0.05, 0.15, 0.10),
        "lowest_monthly_emi": (0.10, 0.60, 0.10, 0.10, 0.10),
        "maximum_liquidity": (0.05, 0.10, 0.60, 0.10, 0.15),
        "highest_net_worth": (0.10, 0.05, 0.10, 0.65, 0.10),
        "lower_risk": (0.15, 0.10, 0.25, 0.05, 0.45),
        "balanced": (0.20, 0.20, 0.20, 0.25, 0.15),
    }[preference]

    raw = weights[0] * cost_s + weights[1] * emi_s + weights[2] * liq_s + weights[3] * nw_s + weights[4] * risk_s
    # Penalize infeasible strategies so feasible ones always sort first
    return round((raw * 100.0) if strategy["feasible"] else (raw * 40.0), 2)


def optimise_loan_investment_strategies(
    purchase_name: str,
    purchase_cost: float,
    available_capital: float,
    monthly_income: float,
    monthly_expenses: float,
    existing_emi: float,
    emergency_reserve_required: float,
    min_liquid_reserve: float = 0.0,
    max_acceptable_emi: float | None = None,
    loan_annual_interest_rate: float = 9.0,
    loan_tenure_months: int = 60,
    fd_annual_rate: float = 7.0,
    sip_expected_return: float = 11.0,
    swp_expected_return: float = 8.0,
    tax_slab_percent: float = 0.0,
    horizon_months: int | None = None,
    asset_depreciation_annual_pct: float = 0.0,
    monthly_prepayment_budget: float = 0.0,
    preference: str = "balanced",
) -> dict[str, Any]:
    """Generate Strategies A–F + grid-searched feasible balanced candidate."""
    horizon = horizon_months or loan_tenure_months
    protected_reserve = max(emergency_reserve_required, min_liquid_reserve)
    investable = max(0.0, available_capital - protected_reserve)
    monthly_budget = max(0.0, monthly_income - monthly_expenses - existing_emi)
    effective_emergency = min(available_capital, protected_reserve)

    # Estimate minimum down payment (10% common guideline, capped by available)
    min_dp = min(purchase_cost, investable, round(purchase_cost * 0.10, 2))
    max_dp = min(purchase_cost, investable)
    common = dict(
        purchase_cost=purchase_cost,
        available_capital=available_capital,
        emergency_reserve_required=emergency_reserve_required,
        min_liquid_reserve=min_liquid_reserve,
        max_acceptable_emi=max_acceptable_emi,
        monthly_income=monthly_income,
        monthly_expenses=monthly_expenses,
        existing_emi=existing_emi,
        horizon_months=horizon,
        loan_rate=loan_annual_interest_rate,
        tenure_months=loan_tenure_months,
        fd_rate=fd_annual_rate,
        sip_return=sip_expected_return,
        swp_return=swp_expected_return,
        tax_slab=tax_slab_percent,
        asset_depreciation_annual_pct=asset_depreciation_annual_pct,
    )

    # Strategy A: Maximum Down Payment
    strat_a = _build_strategy_record(
        "strategy_a_max_down_payment",
        "Strategy A: Maximum Down Payment",
        "Allocates all eligible capital (after protecting emergency reserves) to minimize loan principal and interest.",
        down_payment=max_dp,
        emergency_allocated=effective_emergency,
        fd_allocated=0.0,
        swp_allocated=0.0,
        sip_monthly=0.0,
        prepay_monthly=0.0,
        risk_level="low",
        **common,
    )

    # Strategy B: Loan + FD
    fd_part = max(0.0, investable - min_dp)
    strat_b = _build_strategy_record(
        "strategy_b_loan_fd",
        "Strategy B: Loan + Fixed Deposit",
        "Uses a smaller down payment and places remaining eligible capital in a Fixed Deposit for liquidity & interest offset.",
        down_payment=min_dp,
        emergency_allocated=effective_emergency,
        fd_allocated=fd_part,
        swp_allocated=0.0,
        sip_monthly=0.0,
        prepay_monthly=0.0,
        risk_level="low",
        **common,
    )

    # Strategy C: Loan + SIP
    base_emi_c = float(calculate_emi(purchase_cost - min_dp, loan_annual_interest_rate, loan_tenure_months)) if purchase_cost > min_dp else 0.0
    free_for_sip = max(0.0, (monthly_budget - base_emi_c) * 0.60)
    if monthly_prepayment_budget > 0:
        free_for_sip = min(max(0.0, monthly_budget - base_emi_c), monthly_prepayment_budget)
    strat_c = _build_strategy_record(
        "strategy_c_loan_sip",
        "Strategy C: Loan + SIP",
        "Takes a lower down payment and invests part of the monthly surplus in a market-linked SIP alongside loan repayment.",
        down_payment=min_dp,
        emergency_allocated=effective_emergency,
        fd_allocated=max(0.0, investable - min_dp),
        swp_allocated=0.0,
        sip_monthly=round(free_for_sip, 2),
        prepay_monthly=0.0,
        risk_level="high",
        **common,
    )

    # Strategy D: Loan + SWP
    swp_corpus = max(0.0, investable - min_dp)
    strat_d = _build_strategy_record(
        "strategy_d_loan_swp",
        "Strategy D: Loan + SWP-Funded EMI",
        "Directs eligible investment capital into an SWP corpus to withdraw scheduled EMIs month by month, flagging depletion risk.",
        down_payment=min_dp,
        emergency_allocated=effective_emergency,
        fd_allocated=0.0,
        swp_allocated=swp_corpus,
        sip_monthly=0.0,
        prepay_monthly=0.0,
        risk_level="high",
        **common,
    )

    # Strategy E: Grid-Searched Balanced Allocation
    best_e: dict[str, Any] | None = None
    best_e_score = -1.0
    for dp_frac in (0.20, 0.35, 0.50, 0.65, 0.80):
        cand_dp = min(purchase_cost, investable * dp_frac)
        rem_cap = max(0.0, investable - cand_dp)
        cand_emi = float(calculate_emi(purchase_cost - cand_dp, loan_annual_interest_rate, loan_tenure_months)) if purchase_cost > cand_dp else 0.0
        avail_m = max(0.0, monthly_budget - cand_emi)
        for fd_frac in (0.30, 0.50, 0.70):
            cand_fd = rem_cap * fd_frac
            for sip_frac in (0.0, 0.25, 0.50):
                cand_sip = round(avail_m * sip_frac, 2)
                cand = _build_strategy_record(
                    "strategy_e_balanced",
                    "Strategy E: Balanced Allocation (Optimised)",
                    "Grid-searched blend of down payment, protected emergency reserve, FD liquidity, and optional monthly SIP.",
                    down_payment=cand_dp,
                    emergency_allocated=effective_emergency,
                    fd_allocated=cand_fd,
                    swp_allocated=0.0,
                    sip_monthly=cand_sip,
                    prepay_monthly=0.0,
                    risk_level="moderate",
                    **common,
                )
                # Internal heuristic favoring feasible balanced net worth + liquidity + low interest
                if cand["feasible"]:
                    sc = cand["outcome_at_horizon"]["projected_net_worth"] + 0.15 * cand["cash_flow"]["ending_liquid_funds"]
                    if sc > best_e_score:
                        best_e_score = sc
                        best_e = cand
    if best_e is None:
        mid_dp = min(purchase_cost, investable * 0.50)
        best_e = _build_strategy_record(
            "strategy_e_balanced",
            "Strategy E: Balanced Allocation",
            "Balanced split between down payment, emergency reserve, and FD liquidity (constraints flagged for review).",
            down_payment=mid_dp,
            emergency_allocated=effective_emergency,
            fd_allocated=max(0.0, investable - mid_dp) * 0.50,
            swp_allocated=0.0,
            sip_monthly=0.0,
            prepay_monthly=0.0,
            risk_level="moderate",
            **common,
        )

    # Strategy F: Loan Prepayment vs Investment
    prepay_budget = monthly_prepayment_budget
    if prepay_budget <= 0:
        prepay_budget = max(0.0, (monthly_budget - base_emi_c) * 0.60)
    strat_f = _build_strategy_record(
        "strategy_f_prepayment",
        "Strategy F: Loan Prepayment Focus",
        "Applies extra monthly surplus directly to loan principal to cut interest burden and finish the loan faster (compare vs Strategy C).",
        down_payment=min_dp,
        emergency_allocated=effective_emergency,
        fd_allocated=max(0.0, investable - min_dp),
        swp_allocated=0.0,
        sip_monthly=0.0,
        prepay_monthly=round(prepay_budget, 2),
        risk_level="low",
        **common,
    )

    strategies = [strat_a, strat_b, strat_c, strat_d, best_e, strat_f]
    for s in strategies:
        s["preference_score"] = _score_strategy(s, preference, strategies)
    strategies.sort(key=lambda s: (s["feasible"], s["preference_score"]), reverse=True)

    feasible_count = sum(1 for s in strategies if s["feasible"])
    return {
        "purchase_name": purchase_name,
        "preference": preference,
        "comparison_baseline": {
            "purchase_cost": float(round_inr(purchase_cost)),
            "available_capital": float(round_inr(available_capital)),
            "emergency_reserve_required": float(round_inr(emergency_reserve_required)),
            "min_liquid_reserve": float(round_inr(min_liquid_reserve)),
            "max_acceptable_emi": float(round_inr(max_acceptable_emi)) if max_acceptable_emi is not None else None,
            "monthly_income": float(round_inr(monthly_income)),
            "monthly_expenses": float(round_inr(monthly_expenses)),
            "existing_emi": float(round_inr(existing_emi)),
            "monthly_budget": float(round_inr(monthly_budget)),
            "horizon_months": horizon,
            "loan_rate": loan_annual_interest_rate,
            "loan_tenure_months": loan_tenure_months,
            "fd_rate": fd_annual_rate,
            "sip_expected_return": sip_expected_return,
            "swp_expected_return": swp_expected_return,
            "tax_slab_percent": tax_slab_percent,
        },
        "feasible_strategy_count": feasible_count,
        "total_strategies_evaluated": len(strategies),
        "strategies": strategies,
        "disclaimer": (
            "Multiple feasible strategies are presented to support your trade-off decision. "
            "No single strategy is universally best; investment returns and taxes are projections."
        ),
    }
