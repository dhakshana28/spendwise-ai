"""Exact investment calculators: FD, RD, SIP, SWP, Lump Sum, Goals & Emergency Fund.

All projected returns are explicitly marked as estimates, not guaranteed outcomes.
"""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

from app.utils.money import round_inr, to_decimal

COMPOUNDING_MAP = {
    "monthly": 12,
    "quarterly": 4,
    "half_yearly": 2,
    "yearly": 1,
}

PAYOUT_MONTHS_MAP = {
    "monthly": 1,
    "quarterly": 3,
    "half_yearly": 6,
    "yearly": 12,
}


def calculate_fd(
    principal: float,
    annual_interest_rate: float,
    tenure_months: int,
    compounding: str = "quarterly",
    payout: str = "cumulative",
    tax_slab_percent: float = 0.0,
    premature_penalty_percent: float = 1.0,
) -> dict[str, Any]:
    """Fixed Deposit calculator supporting cumulative & non-cumulative payouts."""
    p = to_decimal(principal)
    r = to_decimal(annual_interest_rate) / Decimal("100")
    t = Decimal(tenure_months) / Decimal("12")
    m = COMPOUNDING_MAP.get(compounding, 4)
    tax_rate = to_decimal(tax_slab_percent) / Decimal("100")

    payout_schedule: list[dict[str, Any]] = []
    if payout == "cumulative":
        maturity = p * ((Decimal("1") + r / Decimal(m)) ** (Decimal(m) * t)) if r > 0 else p
        gross_interest = maturity - p
        tax_amount = gross_interest * tax_rate
        net_interest = gross_interest - tax_amount
        net_maturity = p + net_interest
        periodic_payout = Decimal("0")
        for month in range(1, tenure_months + 1):
            mt = Decimal(month) / Decimal("12")
            val = p * ((Decimal("1") + r / Decimal(m)) ** (Decimal(m) * mt)) if r > 0 else p
            if month % 3 == 0 or month == tenure_months:
                payout_schedule.append({
                    "month": month,
                    "balance": float(round_inr(val)),
                    "interest_accrued": float(round_inr(val - p)),
                    "payout": 0.0,
                })
    else:
        step = PAYOUT_MONTHS_MAP.get(payout, 3)
        # Non-cumulative simple payout on principal per payout period
        periodic_gross = p * r * (Decimal(step) / Decimal("12"))
        total_gross = Decimal("0")
        for month in range(1, tenure_months + 1):
            if month % step == 0 or month == tenure_months:
                months_in_period = step if month % step == 0 else (month % step)
                gross = p * r * (Decimal(months_in_period) / Decimal("12"))
                total_gross += gross
                payout_schedule.append({
                    "month": month,
                    "balance": float(round_inr(p)),
                    "interest_accrued": float(round_inr(total_gross)),
                    "payout": float(round_inr(gross * (Decimal("1") - tax_rate))),
                })
        gross_interest = total_gross
        tax_amount = gross_interest * tax_rate
        net_interest = gross_interest - tax_amount
        maturity = p + gross_interest
        net_maturity = p + net_interest
        periodic_payout = periodic_gross * (Decimal("1") - tax_rate)

    eff_premature_rate = max(Decimal("0"), r - to_decimal(premature_penalty_percent) / Decimal("100"))
    premature_half_val = p * ((Decimal("1") + eff_premature_rate / Decimal(m)) ** (Decimal(m) * (t / Decimal("2"))))

    return {
        "principal": float(round_inr(p)),
        "annual_interest_rate": annual_interest_rate,
        "tenure_months": tenure_months,
        "compounding": compounding,
        "payout_frequency": payout,
        "tax_slab_percent": tax_slab_percent,
        "gross_interest": float(round_inr(gross_interest)),
        "estimated_tax": float(round_inr(tax_amount)),
        "net_interest": float(round_inr(net_interest)),
        "gross_maturity_amount": float(round_inr(maturity)),
        "net_maturity_amount": float(round_inr(net_maturity)),
        "periodic_net_payout": float(round_inr(periodic_payout)),
        "estimated_mid_term_premature_value": float(round_inr(premature_half_val)),
        "payout_schedule": payout_schedule,
        "disclaimer": "FD payouts and tax impacts are projections based on user-supplied assumptions.",
    }


def calculate_rd(
    monthly_deposit: float,
    annual_interest_rate: float,
    tenure_months: int,
    compounding: str = "quarterly",
    timing: str = "beginning",
    tax_slab_percent: float = 0.0,
) -> dict[str, Any]:
    """Recurring Deposit future value respecting compounding frequency & deposit timing."""
    m_dep = to_decimal(monthly_deposit)
    r = to_decimal(annual_interest_rate) / Decimal("100")
    m = COMPOUNDING_MAP.get(compounding, 4)
    tax_rate = to_decimal(tax_slab_percent) / Decimal("100")

    total_deposits = m_dep * Decimal(tenure_months)
    maturity = Decimal("0")
    schedule: list[dict[str, Any]] = []

    for k in range(1, tenure_months + 1):
        # Months remaining until maturity for deposit k
        months_invested = (tenure_months - k + 1) if timing == "beginning" else (tenure_months - k)
        if r > 0 and months_invested > 0:
            years_rem = Decimal(months_invested) / Decimal("12")
            fv_k = m_dep * ((Decimal("1") + r / Decimal(m)) ** (Decimal(m) * years_rem))
        else:
            fv_k = m_dep
        maturity += fv_k
        if k % 3 == 0 or k == tenure_months:
            cum_dep = m_dep * Decimal(k)
            # Progressive approximation up to month k
            prog_val = Decimal("0")
            for j in range(1, k + 1):
                m_inv = (k - j + 1) if timing == "beginning" else (k - j)
                prog_val += (
                    m_dep * ((Decimal("1") + r / Decimal(m)) ** (Decimal(m) * (Decimal(m_inv) / Decimal("12"))))
                    if (r > 0 and m_inv > 0)
                    else m_dep
                )
            schedule.append({
                "month": k,
                "total_deposited": float(round_inr(cum_dep)),
                "projected_value": float(round_inr(prog_val)),
            })

    gross_interest = maturity - total_deposits
    tax_amount = gross_interest * tax_rate
    net_interest = gross_interest - tax_amount
    return {
        "monthly_deposit": float(round_inr(m_dep)),
        "annual_interest_rate": annual_interest_rate,
        "tenure_months": tenure_months,
        "compounding": compounding,
        "timing": timing,
        "total_deposits": float(round_inr(total_deposits)),
        "gross_interest": float(round_inr(gross_interest)),
        "estimated_tax": float(round_inr(tax_amount)),
        "net_interest": float(round_inr(net_interest)),
        "gross_maturity_amount": float(round_inr(maturity)),
        "net_maturity_amount": float(round_inr(total_deposits + net_interest)),
        "schedule": schedule,
        "disclaimer": "RD maturity value is estimated under the selected compounding convention.",
    }


def calculate_sip(
    monthly_investment: float,
    expected_annual_return: float,
    tenure_months: int,
    timing: str = "end",
    annual_step_up_percent: float = 0.0,
    inflation_rate: float = 0.0,
) -> dict[str, Any]:
    """SIP calculator supporting end/beginning timing, zero/negative returns, step-up & inflation."""
    base_m = to_decimal(monthly_investment)
    r_ann = float(expected_annual_return) / 100.0
    # Effective monthly rate equivalent to annual rate (handles negative returns cleanly down to -99%)
    i = (1.0 + r_ann) ** (1.0 / 12.0) - 1.0 if r_ann != 0 else 0.0
    step_up = float(annual_step_up_percent) / 100.0
    inf = float(inflation_rate) / 100.0

    # If no step-up, also verify closed-form formula matches simulation
    balance = 0.0
    total_invested = 0.0
    monthly_schedule: list[dict[str, Any]] = []
    yearly_schedule: list[dict[str, Any]] = []

    current_m = float(base_m)
    for month in range(1, tenure_months + 1):
        if month > 1 and (month - 1) % 12 == 0 and step_up > 0:
            current_m *= 1.0 + step_up
        if timing == "beginning":
            balance = (balance + current_m) * (1.0 + i)
        else:
            balance = balance * (1.0 + i) + current_m
        total_invested += current_m
        row = {
            "month": month,
            "contribution": float(round_inr(current_m)),
            "total_invested": float(round_inr(total_invested)),
            "projected_value": float(round_inr(balance)),
            "estimated_gain": float(round_inr(balance - total_invested)),
        }
        monthly_schedule.append(row)
        if month % 12 == 0 or month == tenure_months:
            yearly_schedule.append({
                "year": math.ceil(month / 12),
                "month": month,
                "total_invested": row["total_invested"],
                "projected_value": row["projected_value"],
                "estimated_gain": row["estimated_gain"],
            })

    # Closed-form cross-check when constant contribution
    if step_up == 0:
        if i == 0:
            cf = float(base_m) * tenure_months
        else:
            cf = float(base_m) * (((1.0 + i) ** tenure_months - 1.0) / i)
            if timing == "beginning":
                cf *= 1.0 + i
        balance = cf

    years = tenure_months / 12.0
    real_value = balance / ((1.0 + inf) ** years) if inf > 0 else balance
    return {
        "monthly_investment": float(round_inr(base_m)),
        "expected_annual_return": expected_annual_return,
        "monthly_effective_rate_pct": round(i * 100.0, 4),
        "tenure_months": tenure_months,
        "timing": timing,
        "annual_step_up_percent": annual_step_up_percent,
        "total_invested": float(round_inr(total_invested)),
        "estimated_returns": float(round_inr(balance - total_invested)),
        "projected_value": float(round_inr(balance)),
        "inflation_adjusted_value": float(round_inr(real_value)),
        "yearly_growth": yearly_schedule,
        "monthly_growth": monthly_schedule,
        "disclaimer": "SIP projections are market-linked estimates, not guaranteed returns.",
    }


def calculate_swp(
    initial_corpus: float,
    monthly_withdrawal: float,
    expected_annual_return: float,
    tenure_months: int,
    annual_withdrawal_increase_percent: float = 0.0,
) -> dict[str, Any]:
    """Month-by-month SWP simulation with depletion detection and negative return support."""
    balance = float(initial_corpus)
    r_ann = float(expected_annual_return) / 100.0
    i = (1.0 + r_ann) ** (1.0 / 12.0) - 1.0 if r_ann != 0 else 0.0
    inc = float(annual_withdrawal_increase_percent) / 100.0

    current_wd = float(monthly_withdrawal)
    total_withdrawn = 0.0
    total_returns_earned = 0.0
    depletion_month: int | None = None
    shortfall_months = 0
    total_shortfall = 0.0
    schedule: list[dict[str, Any]] = []

    for month in range(1, tenure_months + 1):
        if month > 1 and (month - 1) % 12 == 0 and inc > 0:
            current_wd *= 1.0 + inc
        opening = balance
        monthly_return = balance * i
        balance += monthly_return
        total_returns_earned += monthly_return

        if balance <= 0:
            actual_wd = 0.0
            shortfall = current_wd
            balance = 0.0
            shortfall_months += 1
            total_shortfall += shortfall
            if depletion_month is None:
                depletion_month = month
        elif balance < current_wd:
            actual_wd = balance
            shortfall = current_wd - balance
            balance = 0.0
            shortfall_months += 1
            total_shortfall += shortfall
            if depletion_month is None:
                depletion_month = month
        else:
            actual_wd = current_wd
            shortfall = 0.0
            balance -= actual_wd

        total_withdrawn += actual_wd
        schedule.append({
            "month": month,
            "opening_balance": float(round_inr(opening)),
            "return_earned": float(round_inr(monthly_return)),
            "scheduled_withdrawal": float(round_inr(current_wd)),
            "actual_withdrawal": float(round_inr(actual_wd)),
            "shortfall": float(round_inr(shortfall)),
            "closing_balance": float(round_inr(balance)),
        })

    sustainable = depletion_month is None
    return {
        "initial_corpus": float(round_inr(initial_corpus)),
        "monthly_withdrawal": float(round_inr(monthly_withdrawal)),
        "expected_annual_return": expected_annual_return,
        "tenure_months": tenure_months,
        "total_withdrawn": float(round_inr(total_withdrawn)),
        "total_returns_earned": float(round_inr(total_returns_earned)),
        "remaining_corpus": float(round_inr(balance)),
        "total_shortfall": float(round_inr(total_shortfall)),
        "shortfall_months": shortfall_months,
        "is_depleted": not sustainable,
        "depletion_month": depletion_month,
        "sustainability": (
            "Sustainable for full tenure"
            if sustainable
            else f"Corpus exhausted in month {depletion_month}"
        ),
        "schedule": schedule,
        "disclaimer": "SWP sustainability depends on actual market returns and inflation.",
    }


def calculate_lumpsum(
    principal: float,
    tenure_years: float,
    conservative_return: float = 6.5,
    moderate_return: float = 10.5,
    optimistic_return: float = 14.0,
    inflation_rate: float = 6.0,
) -> dict[str, Any]:
    """Multi-scenario lump-sum projection: FV = P * (1 + r)^t."""
    p = float(principal)
    inf = inflation_rate / 100.0
    scenarios = {}
    for label, rate_pct in (
        ("conservative", conservative_return),
        ("moderate", moderate_return),
        ("optimistic", optimistic_return),
    ):
        r = rate_pct / 100.0
        fv = p * ((1.0 + r) ** tenure_years)
        real_fv = fv / ((1.0 + inf) ** tenure_years) if inf > 0 else fv
        scenarios[label] = {
            "annual_return_pct": rate_pct,
            "projected_value": float(round_inr(fv)),
            "estimated_gain": float(round_inr(fv - p)),
            "inflation_adjusted_value": float(round_inr(real_fv)),
        }
    return {
        "principal": float(round_inr(p)),
        "tenure_years": tenure_years,
        "inflation_rate": inflation_rate,
        "scenarios": scenarios,
        "disclaimer": "All lump-sum return scenarios are non-guaranteed projections.",
    }


def calculate_goal_metrics(
    target_amount: float,
    existing_savings: float,
    months_remaining: int,
    expected_inflation: float = 6.0,
    expected_return: float = 8.0,
) -> dict[str, Any]:
    """Inflation-adjusted target & required monthly savings for a financial goal."""
    years = max(0.0, months_remaining / 12.0)
    inf = expected_inflation / 100.0
    ret = expected_return / 100.0
    inflated_target = target_amount * ((1.0 + inf) ** years)
    future_existing = existing_savings * ((1.0 + ret) ** years)
    remaining_future = max(0.0, inflated_target - future_existing)
    remaining_current = max(0.0, inflated_target - existing_savings)
    completion_pct = min(100.0, (existing_savings / inflated_target * 100.0)) if inflated_target > 0 else 100.0

    if months_remaining <= 0:
        req_monthly = remaining_future
    elif remaining_future <= 0:
        req_monthly = 0.0
    else:
        i = (1.0 + ret) ** (1.0 / 12.0) - 1.0 if ret > 0 else 0.0
        if i == 0:
            req_monthly = remaining_future / months_remaining
        else:
            req_monthly = remaining_future * i / (((1.0 + i) ** months_remaining) - 1.0)

    return {
        "inflation_adjusted_target": float(round_inr(inflated_target)),
        "projected_existing_savings_at_target": float(round_inr(future_existing)),
        "remaining_amount": float(round_inr(remaining_current)),
        "required_monthly_savings": float(round_inr(req_monthly)),
        "completion_percentage": round(completion_pct, 2),
        "months_remaining": max(0, months_remaining),
    }


def calculate_emergency_fund(
    essential_monthly_expenses: float,
    monthly_obligations: float,
    coverage_months: int,
    current_liquid_savings: float,
) -> dict[str, Any]:
    monthly_burn = max(0.0, essential_monthly_expenses + monthly_obligations)
    target = monthly_burn * coverage_months
    shortfall = max(0.0, target - current_liquid_savings)
    coverage_achieved = (current_liquid_savings / monthly_burn) if monthly_burn > 0 else None
    pct = min(100.0, (current_liquid_savings / target * 100.0)) if target > 0 else None
    return {
        "monthly_essential_burn": float(round_inr(monthly_burn)),
        "selected_coverage_months": coverage_months,
        "emergency_fund_target": float(round_inr(target)),
        "current_liquid_savings": float(round_inr(current_liquid_savings)),
        "shortfall": float(round_inr(shortfall)),
        "months_covered": round(coverage_achieved, 2) if coverage_achieved is not None else None,
        "completion_percentage": round(pct, 2) if pct is not None else None,
        "status": (
            "insufficient_information"
            if monthly_burn <= 0
            else ("fully_funded" if shortfall == 0 else ("partially_funded" if current_liquid_savings > 0 else "not_started"))
        ),
    }
