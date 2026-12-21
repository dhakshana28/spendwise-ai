"""Exact reducing-balance loan calculations, amortisation, prepayment & affordability."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.utils.money import round_inr, to_decimal


def calculate_emi(principal: Decimal | float, annual_rate_pct: Decimal | float, tenure_months: int) -> Decimal:
    """Standard reducing-balance EMI formula with exact zero-interest handling.

    EMI = P * r * (1+r)^n / ((1+r)^n - 1), where r = annual_rate / 1200.
    For r == 0: EMI = P / n.
    """
    p = to_decimal(principal)
    rate_pct = to_decimal(annual_rate_pct)
    if p <= 0:
        raise ValueError("Loan principal must be greater than zero.")
    if rate_pct < 0:
        raise ValueError("Interest rate cannot be negative.")
    if tenure_months <= 0:
        raise ValueError("Tenure months must be greater than zero.")
    if rate_pct == 0:
        return round_inr(p / Decimal(tenure_months))
    r = rate_pct / Decimal("1200")
    factor = (Decimal("1") + r) ** tenure_months
    emi = p * r * factor / (factor - Decimal("1"))
    return round_inr(emi)


def build_amortization_schedule(
    principal: Decimal | float,
    annual_rate_pct: Decimal | float,
    tenure_months: int,
    monthly_prepayment: Decimal | float = 0,
    lump_sum_prepayment: Decimal | float = 0,
    lump_sum_month: int = 12,
    prepayment_mode: str = "reduce_tenure",
) -> dict[str, Any]:
    """Generate month-by-month reducing-balance loan amortization schedule."""
    p = to_decimal(principal)
    rate_pct = to_decimal(annual_rate_pct)
    m_prepay = to_decimal(monthly_prepayment)
    lump = to_decimal(lump_sum_prepayment)
    if lump > p:
        raise ValueError("Lump-sum prepayment cannot exceed loan principal.")

    base_emi = calculate_emi(p, rate_pct, tenure_months)
    r = rate_pct / Decimal("1200")

    balance = p
    current_emi = base_emi
    total_interest = Decimal("0")
    total_principal_paid = Decimal("0")
    total_prepaid = Decimal("0")
    schedule: list[dict[str, Any]] = []

    month = 0
    max_months = tenure_months + 12
    while balance > Decimal("0.005") and month < max_months:
        month += 1
        opening = round_inr(balance)
        interest = round_inr(balance * r)
        scheduled_principal = current_emi - interest
        if scheduled_principal < 0:
            scheduled_principal = Decimal("0")

        if scheduled_principal >= balance or (month == tenure_months and balance <= current_emi * Decimal("1.02")):
            principal_part = balance
            extra_applied = Decimal("0")
            balance = Decimal("0")
        else:
            principal_part = scheduled_principal
            balance -= principal_part

            extra_applied = Decimal("0")
            if m_prepay > 0 and balance > 0:
                extra_m = min(m_prepay, balance)
                balance -= extra_m
                extra_applied += extra_m

            if lump > 0 and month == lump_sum_month and balance > 0:
                extra_l = min(lump, balance)
                balance -= extra_l
                extra_applied += extra_l
                if prepayment_mode == "reduce_emi" and balance > 0:
                    remaining_n = max(1, tenure_months - month)
                    current_emi = calculate_emi(balance, rate_pct, remaining_n)

        total_interest += interest
        total_principal_paid += principal_part + extra_applied
        total_prepaid += extra_applied

        schedule.append({
            "month": month,
            "opening_balance": float(opening),
            "emi_paid": float(round_inr(interest + principal_part)),
            "principal_component": float(round_inr(principal_part)),
            "interest_component": float(interest),
            "prepayment": float(round_inr(extra_applied)),
            "total_payment": float(round_inr(interest + principal_part + extra_applied)),
            "closing_balance": float(round_inr(max(balance, Decimal("0")))),
        })

    return {
        "monthly_emi": float(base_emi),
        "revised_emi": float(round_inr(current_emi)),
        "principal": float(round_inr(p)),
        "annual_interest_rate": float(rate_pct),
        "original_tenure_months": tenure_months,
        "actual_tenure_months": len(schedule),
        "total_interest": float(round_inr(total_interest)),
        "total_prepayment": float(round_inr(total_prepaid)),
        "total_repayment": float(round_inr(total_principal_paid + total_interest)),
        "schedule": schedule,
    }


def analyze_loan(
    purchase_amount: float,
    down_payment: float,
    annual_interest_rate: float,
    tenure_months: int,
    processing_fee_percent: float = 0.0,
    processing_fee_flat: float = 0.0,
    existing_emi: float = 0.0,
    monthly_prepayment: float = 0.0,
    lump_sum_prepayment: float = 0.0,
    prepayment_month: int = 12,
    prepayment_mode: str = "reduce_tenure",
) -> dict[str, Any]:
    if down_payment < 0 or down_payment >= purchase_amount:
        raise ValueError("Down payment must be >= 0 and less than purchase amount.")
    principal = to_decimal(purchase_amount) - to_decimal(down_payment)
    fee = round_inr(principal * to_decimal(processing_fee_percent) / Decimal("100") + to_decimal(processing_fee_flat))

    baseline = build_amortization_schedule(principal, annual_interest_rate, tenure_months)
    has_prepay = monthly_prepayment > 0 or lump_sum_prepayment > 0
    if has_prepay:
        with_prepay = build_amortization_schedule(
            principal,
            annual_interest_rate,
            tenure_months,
            monthly_prepayment=monthly_prepayment,
            lump_sum_prepayment=lump_sum_prepayment,
            lump_sum_month=prepayment_month,
            prepayment_mode=prepayment_mode,
        )
        interest_saved = round_inr(Decimal(str(baseline["total_interest"])) - Decimal(str(with_prepay["total_interest"])))
        months_saved = max(0, baseline["actual_tenure_months"] - with_prepay["actual_tenure_months"])
        active = with_prepay
    else:
        interest_saved = Decimal("0")
        months_saved = 0
        active = baseline

    return {
        "purchase_amount": float(round_inr(purchase_amount)),
        "down_payment": float(round_inr(down_payment)),
        "loan_principal": float(round_inr(principal)),
        "annual_interest_rate": annual_interest_rate,
        "tenure_months": tenure_months,
        "processing_fee": float(fee),
        "monthly_emi": baseline["monthly_emi"],
        "revised_emi": active["revised_emi"],
        "total_existing_plus_new_emi": float(round_inr(to_decimal(existing_emi) + to_decimal(active["revised_emi"]))),
        "total_interest": active["total_interest"],
        "total_repayment": active["total_repayment"],
        "total_cost_including_down_and_fee": float(
            round_inr(to_decimal(down_payment) + to_decimal(active["total_repayment"]) + fee)
        ),
        "actual_tenure_months": active["actual_tenure_months"],
        "prepayment_benefits": {
            "applied": has_prepay,
            "mode": prepayment_mode,
            "baseline_interest": baseline["total_interest"],
            "revised_interest": active["total_interest"],
            "interest_saved": float(interest_saved),
            "months_saved": months_saved,
            "revised_emi": active["revised_emi"],
        },
        "schedule": active["schedule"],
    }


def evaluate_affordability(
    proposed_emi: float,
    monthly_income: float,
    predicted_living_expenses: float,
    existing_emi: float,
    other_commitments: float = 0.0,
    liquid_assets: float = 0.0,
    emergency_target: float = 0.0,
    down_payment: float = 0.0,
    income_stability: str = "salaried",
    comfort_emi_ratio_pct: float = 35.0,
    caution_emi_ratio_pct: float = 50.0,
) -> dict[str, Any]:
    """Explainable predictive loan affordability classification.

    Note: Affordability results are personal planning indicators, NOT guaranteed loan approval.
    """
    if monthly_income <= 0:
        return {
            "classification": "insufficient_information",
            "label": "Insufficient information",
            "projected_monthly_surplus": None,
            "total_emi": float(round_inr(existing_emi + proposed_emi)),
            "emi_to_income_percent": None,
            "fixed_obligation_ratio_percent": None,
            "post_down_payment_liquid_assets": float(round_inr(liquid_assets - down_payment)),
            "emergency_fund_gap": float(round_inr(max(0.0, emergency_target - (liquid_assets - down_payment)))),
            "reasons": [
                "No monthly income has been provided in your financial profile or recorded transactions."
            ],
            "assumptions": [
                f"Comfortable EMI threshold: ≤ {comfort_emi_ratio_pct:.0f}% of monthly income.",
                f"Caution EMI threshold: ≤ {caution_emi_ratio_pct:.0f}% of monthly income.",
                "Result is an educational planning indicator, not a bank loan approval decision.",
            ],
        }

    total_emi = existing_emi + proposed_emi
    surplus = monthly_income - predicted_living_expenses - existing_emi - proposed_emi - other_commitments
    emi_ratio = (total_emi / monthly_income) * 100.0
    foir = ((total_emi + other_commitments) / monthly_income) * 100.0
    post_dp_liquid = liquid_assets - down_payment
    emergency_gap = max(0.0, emergency_target - post_dp_liquid)

    # Tighten comfortable threshold slightly for irregular income
    stability_adj = 5.0 if income_stability in {"irregular", "self_employed"} else 0.0
    eff_comfort = max(15.0, comfort_emi_ratio_pct - stability_adj)
    eff_caution = max(25.0, caution_emi_ratio_pct - stability_adj)

    reasons: list[str] = []
    if surplus < 0:
        classification = "high_financial_pressure"
        label = "High financial pressure"
        reasons.append(f"Projected monthly cash flow turns negative (₹{surplus:,.2f}).")
    elif emi_ratio > eff_caution or post_dp_liquid < 0:
        classification = "high_financial_pressure"
        label = "High financial pressure"
        if emi_ratio > eff_caution:
            reasons.append(
                f"Total EMI ({emi_ratio:.1f}% of income) exceeds the caution threshold ({eff_caution:.0f}%)."
            )
        if post_dp_liquid < 0:
            reasons.append(
                f"Down payment of ₹{down_payment:,.2f} exceeds available liquid funds (₹{liquid_assets:,.2f})."
            )
    elif emi_ratio > eff_comfort or surplus < (0.10 * monthly_income) or emergency_gap > 0:
        classification = "manageable_with_caution"
        label = "Manageable with caution"
        if emi_ratio > eff_comfort:
            reasons.append(
                f"Total EMI ({emi_ratio:.1f}% of income) sits between comfortable ({eff_comfort:.0f}%) and caution ({eff_caution:.0f}%)."
            )
        if surplus < (0.10 * monthly_income):
            reasons.append("Monthly buffer after EMI and expenses is below 10% of income.")
        if emergency_gap > 0:
            reasons.append(f"Post-down-payment reserves fall ₹{emergency_gap:,.2f} short of emergency target.")
    else:
        classification = "financially_comfortable"
        label = "Financially comfortable"
        reasons.append(
            f"Total EMI ({emi_ratio:.1f}% of income) stays within the comfortable threshold ({eff_comfort:.0f}%)."
        )
        reasons.append(f"Positive projected monthly surplus of ₹{surplus:,.2f} remains after obligations.")

    if stability_adj > 0:
        reasons.append(
            f"Thresholds tightened by {stability_adj:.0f}% to account for {income_stability.replace('_', ' ')} income."
        )

    return {
        "classification": classification,
        "label": label,
        "monthly_income": float(round_inr(monthly_income)),
        "predicted_living_expenses": float(round_inr(predicted_living_expenses)),
        "existing_emi": float(round_inr(existing_emi)),
        "proposed_emi": float(round_inr(proposed_emi)),
        "other_commitments": float(round_inr(other_commitments)),
        "total_emi": float(round_inr(total_emi)),
        "projected_monthly_surplus": float(round_inr(surplus)),
        "emi_to_income_percent": round(emi_ratio, 2),
        "fixed_obligation_ratio_percent": round(foir, 2),
        "available_liquid_assets": float(round_inr(liquid_assets)),
        "post_down_payment_liquid_assets": float(round_inr(post_dp_liquid)),
        "emergency_target": float(round_inr(emergency_target)),
        "emergency_fund_gap": float(round_inr(emergency_gap)),
        "reasons": reasons,
        "assumptions": [
            f"Comfortable EMI threshold: ≤ {eff_comfort:.0f}% of income.",
            f"Caution EMI threshold: ≤ {eff_caution:.0f}% of income.",
            "This assessment is a personal planning indicator, not guaranteed loan approval.",
        ],
    }
