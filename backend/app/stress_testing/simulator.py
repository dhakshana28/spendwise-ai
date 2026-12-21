"""Month-by-month financial stress testing simulation engine (Module 17)."""

from __future__ import annotations

from typing import Any

from app.financial_engine.loans import calculate_emi
from app.utils.money import round_inr


def run_stress_test(
    name: str,
    duration_months: int,
    monthly_income: float,
    monthly_expenses: float,
    monthly_emi: float,
    emergency_fund: float,
    investment_corpus: float,
    salary_reduction_percent: float = 0.0,
    job_loss_months: int = 0,
    expense_increase_percent: float = 0.0,
    inflation_increase_percent: float = 0.0,
    medical_emergency_amount: float = 0.0,
    medical_emergency_month: int = 1,
    market_loss_percent: float = 0.0,
    floating_rate_increase_pct: float = 0.0,
    fd_premature_withdrawal_amount: float = 0.0,
    fd_penalty_percent: float = 1.0,
    swp_monthly_withdrawal: float = 0.0,
    swp_initial_corpus: float = 0.0,
    swp_expected_return: float = 7.0,
    loan_principal: float = 0.0,
    loan_rate: float = 0.0,
    loan_tenure_months: int = 0,
) -> dict[str, Any]:
    """Compare baseline cash flow vs stressed month-by-month simulation."""
    # Recompute floating-rate EMI impact if loan details exist
    stressed_emi = monthly_emi
    emi_increase = 0.0
    if floating_rate_increase_pct > 0 and loan_principal > 0 and loan_tenure_months > 0:
        old_emi = float(calculate_emi(loan_principal, loan_rate, loan_tenure_months))
        new_emi = float(calculate_emi(loan_principal, loan_rate + floating_rate_increase_pct, loan_tenure_months))
        emi_increase = max(0.0, new_emi - old_emi)
        stressed_emi = monthly_emi + emi_increase

    # Baseline simulation
    base_cash = emergency_fund
    base_surplus = monthly_income - monthly_expenses - monthly_emi
    base_series: list[dict[str, Any]] = []
    for m in range(1, duration_months + 1):
        base_cash += base_surplus
        base_series.append({
            "month": m,
            "surplus": float(round_inr(base_surplus)),
            "emergency_fund": float(round_inr(max(0.0, base_cash))),
        })

    # Stressed simulation
    fd_penalty_cost = fd_premature_withdrawal_amount * (fd_penalty_percent / 100.0)
    net_fd_cash_in = max(0.0, fd_premature_withdrawal_amount - fd_penalty_cost)

    stressed_cash = emergency_fund + net_fd_cash_in
    stressed_inv = max(0.0, investment_corpus * (1.0 - market_loss_percent / 100.0))
    swp_bal = max(0.0, swp_initial_corpus * (1.0 - market_loss_percent / 100.0))
    swp_rate_m = (1.0 + swp_expected_return / 100.0) ** (1.0 / 12.0) - 1.0 if swp_expected_return != 0 else 0.0
    swp_depletion_month: int | None = None

    depletion_month: int | None = None
    total_shortage = 0.0
    min_surplus = float("inf")
    stressed_series: list[dict[str, Any]] = []
    monthly_inf_factor = (1.0 + inflation_increase_percent / 100.0) ** (1.0 / 12.0) - 1.0

    for m in range(1, duration_months + 1):
        if m <= job_loss_months:
            inc = 0.0
        else:
            inc = monthly_income * (1.0 - salary_reduction_percent / 100.0)

        exp = monthly_expenses * (1.0 + expense_increase_percent / 100.0) * ((1.0 + monthly_inf_factor) ** (m - 1))
        extra_shock = medical_emergency_amount if m == medical_emergency_month else 0.0

        # SWP withdrawal support if configured
        swp_received = 0.0
        if swp_monthly_withdrawal > 0:
            swp_bal *= 1.0 + swp_rate_m
            if swp_bal >= swp_monthly_withdrawal:
                swp_received = swp_monthly_withdrawal
                swp_bal -= swp_monthly_withdrawal
            else:
                swp_received = max(0.0, swp_bal)
                swp_bal = 0.0
                if swp_depletion_month is None:
                    swp_depletion_month = m

        surplus = (inc + swp_received) - exp - stressed_emi - extra_shock
        min_surplus = min(min_surplus, surplus)
        stressed_cash += surplus

        shortage_this_month = 0.0
        if stressed_cash < 0:
            shortage_this_month = abs(stressed_cash)
            total_shortage += shortage_this_month
            stressed_cash = 0.0
            if depletion_month is None:
                depletion_month = m

        stressed_series.append({
            "month": m,
            "income": float(round_inr(inc + swp_received)),
            "expenses": float(round_inr(exp + extra_shock)),
            "emi": float(round_inr(stressed_emi)),
            "surplus": float(round_inr(surplus)),
            "emergency_fund": float(round_inr(stressed_cash)),
            "shortage": float(round_inr(shortage_this_month)),
            "swp_remaining": float(round_inr(swp_bal)),
        })

    if depletion_month is None:
        survival_months = duration_months
        risk_status = "Resilient" if min_surplus >= 0 else "Absorbed via Reserves"
        sustainable = True
    else:
        survival_months = max(0, depletion_month - 1)
        risk_status = "Unsustainable"
        sustainable = False

    avg_stressed_emi_ratio = (
        (stressed_emi / monthly_income * 100.0) if monthly_income > 0 else None
    )
    return {
        "name": name,
        "duration_months": duration_months,
        "sustainable": sustainable,
        "risk_status": risk_status,
        "financial_survival_months": survival_months,
        "emergency_fund_depletion_month": depletion_month,
        "swp_depletion_month": swp_depletion_month,
        "total_cash_flow_shortage": float(round_inr(total_shortage)),
        "emi_increase_due_to_rate_hike": float(round_inr(emi_increase)),
        "fd_premature_penalty_cost": float(round_inr(fd_penalty_cost)),
        "revised_investment_corpus": float(round_inr(stressed_inv)),
        "ending_emergency_fund_baseline": base_series[-1]["emergency_fund"] if base_series else 0.0,
        "ending_emergency_fund_stressed": stressed_series[-1]["emergency_fund"] if stressed_series else 0.0,
        "baseline_monthly_surplus": float(round_inr(base_surplus)),
        "worst_stressed_monthly_surplus": float(round_inr(min_surplus if min_surplus != float("inf") else 0.0)),
        "revised_emi_to_income_pct": round(avg_stressed_emi_ratio, 2) if avg_stressed_emi_ratio is not None else None,
        "baseline_series": base_series,
        "stressed_series": stressed_series,
        "shocks_applied": {
            "salary_reduction_percent": salary_reduction_percent,
            "job_loss_months": job_loss_months,
            "expense_increase_percent": expense_increase_percent,
            "inflation_increase_percent": inflation_increase_percent,
            "medical_emergency_amount": medical_emergency_amount,
            "medical_emergency_month": medical_emergency_month,
            "market_loss_percent": market_loss_percent,
            "floating_rate_increase_pct": floating_rate_increase_pct,
            "fd_premature_withdrawal_amount": fd_premature_withdrawal_amount,
            "fd_penalty_percent": fd_penalty_percent,
        },
        "disclaimer": (
            "Stress tests are deterministic scenario simulations based on user-supplied shocks, "
            "not predictions of future economic events."
        ),
    }
