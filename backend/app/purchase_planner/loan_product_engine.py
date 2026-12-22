"""Universal Loan Product Engine supporting 11 Indian loan types & 8 repayment structures.

Computes exact monthly cash flows, RBI KFS-aligned effective APR (via bounded bisection),
flat-rate effective cost disclosure, moratorium/interest capitalisation, staged disbursements,
LTV advisory checks (home & tiered 2025 gold loans), and prepayment/foreclosure penalties.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.financial_engine.loans import calculate_emi
from app.utils.money import round_inr

LOAN_PRODUCT_CATALOG: dict[str, dict[str, Any]] = {
    "home_loan": {
        "label": "Home Loan",
        "typical_rate_range_pct": "Indicative user input (no hardcoded live rate)",
        "default_tenure_months": 240,
        "max_tenure_months": 360,
        "supported_structures": ["reducing_monthly", "reducing_daily", "moratorium_capitalized", "moratorium_interest_only", "staged_disbursement"],
        "floating_prepay_penalty_zero_individual": True,
        "ltv_rule": "rbi_home_tiered",
        "tax_section": "24(b) (Old Regime only)",
    },
    "car_loan": {
        "label": "Car Loan",
        "typical_rate_range_pct": "User-supplied lender quote",
        "default_tenure_months": 60,
        "max_tenure_months": 84,
        "supported_structures": ["reducing_monthly", "flat_rate", "balloon"],
        "floating_prepay_penalty_zero_individual": True,
        "ltv_rule": "user_supplied",
        "tax_section": None,
    },
    "two_wheeler_loan": {
        "label": "Two-Wheeler Loan",
        "typical_rate_range_pct": "User-supplied lender quote",
        "default_tenure_months": 36,
        "max_tenure_months": 60,
        "supported_structures": ["reducing_monthly", "flat_rate"],
        "floating_prepay_penalty_zero_individual": True,
        "ltv_rule": "user_supplied",
        "tax_section": None,
    },
    "personal_loan": {
        "label": "Personal Loan",
        "typical_rate_range_pct": "User-supplied lender quote",
        "default_tenure_months": 36,
        "max_tenure_months": 84,
        "supported_structures": ["reducing_monthly", "flat_rate"],
        "floating_prepay_penalty_zero_individual": True,
        "ltv_rule": "unsecured",
        "tax_section": None,
    },
    "education_loan": {
        "label": "Education Loan",
        "typical_rate_range_pct": "User-supplied lender quote",
        "default_tenure_months": 120,
        "max_tenure_months": 180,
        "supported_structures": ["reducing_monthly", "moratorium_capitalized", "moratorium_interest_only", "staged_disbursement"],
        "floating_prepay_penalty_zero_individual": True,
        "ltv_rule": "user_supplied",
        "tax_section": "80E (Old Regime, max 8 yrs)",
    },
    "business_loan": {
        "label": "Business Term Loan",
        "typical_rate_range_pct": "User-supplied lender quote",
        "default_tenure_months": 60,
        "max_tenure_months": 120,
        "supported_structures": ["reducing_monthly", "reducing_daily", "interest_only", "balloon"],
        "floating_prepay_penalty_zero_individual": False,
        "ltv_rule": "user_supplied",
        "tax_section": "Business expense (consult CA)",
    },
    "gold_loan": {
        "label": "Gold Loan",
        "typical_rate_range_pct": "User-supplied lender quote",
        "default_tenure_months": 12,
        "max_tenure_months": 36,
        "supported_structures": ["interest_only", "bullet", "reducing_monthly"],
        "floating_prepay_penalty_zero_individual": False,
        "ltv_rule": "rbi_gold_tiered_2025",
        "tax_section": None,
    },
    "lap": {
        "label": "Loan Against Property (LAP)",
        "typical_rate_range_pct": "User-supplied lender quote",
        "default_tenure_months": 120,
        "max_tenure_months": 180,
        "supported_structures": ["reducing_monthly", "reducing_daily", "interest_only"],
        "floating_prepay_penalty_zero_individual": True,
        "ltv_rule": "user_supplied",
        "tax_section": None,
    },
    "loan_against_fd": {
        "label": "Loan Against FD",
        "typical_rate_range_pct": "User-supplied spread above FD rate",
        "default_tenure_months": 24,
        "max_tenure_months": 60,
        "supported_structures": ["interest_only", "bullet", "reducing_monthly"],
        "floating_prepay_penalty_zero_individual": True,
        "ltv_rule": "user_supplied",
        "tax_section": None,
    },
    "consumer_durable": {
        "label": "Consumer Durable Loan",
        "typical_rate_range_pct": "User-supplied (often 0% or flat quote)",
        "default_tenure_months": 12,
        "max_tenure_months": 36,
        "supported_structures": ["reducing_monthly", "flat_rate"],
        "floating_prepay_penalty_zero_individual": True,
        "ltv_rule": "user_supplied",
        "tax_section": None,
    },
    "custom": {
        "label": "Custom Loan",
        "typical_rate_range_pct": "User-supplied lender quote",
        "default_tenure_months": 60,
        "max_tenure_months": 360,
        "supported_structures": [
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
        "floating_prepay_penalty_zero_individual": False,
        "ltv_rule": "user_supplied",
        "tax_section": None,
    },
}

_DAYS_IN_MONTH = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def check_ltv_advisory(loan_type: str, loan_amount: float, collateral_value: float) -> dict[str, Any]:
    """Check regulatory LTV ceilings where RBI rules apply (advisory only, not bank approval)."""
    if loan_amount <= 0:
        return {"ltv_pct": 0.0, "max_ltv_pct": None, "compliant": True, "note": "No loan required."}
    if collateral_value <= 0:
        if loan_type in {"home_loan", "gold_loan", "lap", "loan_against_fd"}:
            return {"ltv_pct": None, "max_ltv_pct": None, "compliant": True, "note": "Collateral value not provided; LTV check skipped."}
        return {"ltv_pct": None, "max_ltv_pct": None, "compliant": True, "note": "Unsecured or custom loan."}

    ltv = round(loan_amount / collateral_value * 100.0, 2)
    max_ltv: float | None = None
    rule_ref = None
    if loan_type == "home_loan":
        rule_ref = "RBI Housing Finance Master Direction"
        if loan_amount <= 3_000_000:
            max_ltv = 90.0
        elif loan_amount <= 7_500_000:
            max_ltv = 80.0
        else:
            max_ltv = 75.0
    elif loan_type == "gold_loan":
        rule_ref = "RBI Lending Against Gold & Silver Collateral Directions (2025)"
        if loan_amount <= 250_000:
            max_ltv = 85.0
        elif loan_amount <= 500_000:
            max_ltv = 80.0
        else:
            max_ltv = 75.0

    if max_ltv is None:
        return {"ltv_pct": ltv, "max_ltv_pct": None, "compliant": True, "note": f"Computed LTV is {ltv:.2f}% (lender-specific cap applies)."}
    compliant = ltv <= max_ltv + 0.01
    return {
        "ltv_pct": ltv,
        "max_ltv_pct": max_ltv,
        "compliant": compliant,
        "rule_reference": rule_ref,
        "note": (
            f"LTV {ltv:.2f}% is within advisory cap {max_ltv:.0f}% ({rule_ref})."
            if compliant
            else f"LTV {ltv:.2f}% exceeds advisory cap {max_ltv:.0f}% ({rule_ref}). Increase down payment or collateral."
        ),
    }


def compute_effective_apr(net_disbursed_by_month: dict[int, float], outflows_by_month: dict[int, float]) -> float:
    """Bounded bisection IRR -> annualized APR (%) aligned with RBI KFS cash-flow methodology."""
    max_m = max(
        max(net_disbursed_by_month.keys(), default=0),
        max(outflows_by_month.keys(), default=0),
    )
    if max_m <= 0:
        return 0.0
    net_flows = [net_disbursed_by_month.get(m, 0.0) - outflows_by_month.get(m, 0.0) for m in range(max_m + 1)]
    if sum(f for f in net_flows if f > 0) <= 0 or sum(f for f in net_flows if f < 0) >= 0:
        return 0.0

    def npv(monthly_r: float) -> float:
        denom = 1.0
        total = 0.0
        step = 1.0 + monthly_r
        for cf in net_flows:
            total += cf / denom
            denom *= step
        return total

    lo, hi = 0.0, 0.25  # 0% to ~300% nominal APR monthly
    # For a loan (+disbursed at t=0, -payments at t>0), NPV starts negative at r=0 and rises toward 0 as r -> IRR.
    if npv(lo) >= 0:
        return 0.0
    if npv(hi) < 0:
        return round(hi * 1200.0, 2)
    for _ in range(70):
        mid = (lo + hi) / 2.0
        if npv(mid) < 0:
            lo = mid
        else:
            hi = mid
    monthly_irr = (lo + hi) / 2.0
    return round(monthly_irr * 1200.0, 2)


@dataclass
class LoanSpec:
    loan_type: str = "car_loan"
    principal: float = 0.0
    annual_rate_pct: float = 0.0
    tenure_months: int = 60
    repayment_structure: str = "reducing_monthly"
    rate_type: str = "floating"  # "fixed" or "floating"
    processing_fee_percent: float = 0.0
    processing_fee_flat: float = 0.0
    documentation_charges: float = 0.0
    prepayment_penalty_percent: float = 0.0
    moratorium_months: int = 0
    balloon_percent: float = 0.0
    staged_disbursements: list[dict[str, float]] | None = None  # [{"month": 0, "amount": ...}]
    monthly_prepayment: float = 0.0
    lump_sum_prepayment: float = 0.0
    lump_sum_month: int = 12
    collateral_value: float = 0.0


def build_universal_loan_schedule(spec: LoanSpec) -> dict[str, Any]:
    """Generate complete month-by-month loan schedule across all supported repayment structures."""
    p = max(0.0, float(spec.principal))
    if p <= 0 or spec.tenure_months <= 0:
        return {
            "loan_type": spec.loan_type,
            "repayment_structure": spec.repayment_structure,
            "principal": 0.0,
            "annual_rate_pct": spec.annual_rate_pct,
            "effective_apr_pct": 0.0,
            "upfront_fees": 0.0,
            "monthly_emi": 0.0,
            "total_interest": 0.0,
            "total_prepayment": 0.0,
            "total_prepay_penalty": 0.0,
            "total_repayment": 0.0,
            "closure_month": 0,
            "ltv_check": check_ltv_advisory(spec.loan_type, 0.0, spec.collateral_value),
            "schedule": [],
        }

    upfront_fees = round(p * (max(0.0, spec.processing_fee_percent) / 100.0) + max(0.0, spec.processing_fee_flat) + max(0.0, spec.documentation_charges), 2)
    r_annual = max(0.0, float(spec.annual_rate_pct)) / 100.0
    r_month = r_annual / 12.0
    struct = spec.repayment_structure
    moratorium = max(0, min(spec.moratorium_months, spec.tenure_months - 1)) if struct.startswith("moratorium") or struct == "staged_disbursement" else 0

    # Zero penalty on individual floating-rate non-business loans per RBI policy
    cat = LOAN_PRODUCT_CATALOG.get(spec.loan_type, LOAN_PRODUCT_CATALOG["custom"])
    eff_prepay_penalty_pct = (
        0.0
        if (spec.rate_type == "floating" and cat["floating_prepay_penalty_zero_individual"])
        else max(0.0, spec.prepayment_penalty_percent)
    )

    # Staged disbursement mapping (month 0-indexed relative to start)
    disb_map: dict[int, float] = {}
    if spec.staged_disbursements and struct == "staged_disbursement":
        for d in spec.staged_disbursements:
            dm = max(0, int(d.get("month", 0)))
            da = max(0.0, float(d.get("amount", 0.0)))
            if da > 0:
                disb_map[dm] = disb_map.get(dm, 0.0) + da
        if not disb_map:
            disb_map[0] = p
    else:
        disb_map[0] = p

    net_disbursed_cf: dict[int, float] = {m: amt for m, amt in disb_map.items()}
    net_disbursed_cf[0] = net_disbursed_cf.get(0, 0.0) - upfront_fees
    outflows_cf: dict[int, float] = {}

    balance = disb_map.get(0, 0.0)
    schedule: list[dict[str, Any]] = []
    total_interest = 0.0
    total_principal = 0.0
    total_prepaid = 0.0
    total_penalty = 0.0
    headline_emi = 0.0

    # Pre-compute flat-rate monthly figures if selected
    flat_monthly_interest = (p * r_annual / 12.0) if struct == "flat_rate" else 0.0
    flat_monthly_principal = (p / spec.tenure_months) if struct == "flat_rate" else 0.0
    balloon_amt = (p * max(0.0, min(80.0, spec.balloon_percent)) / 100.0) if struct == "balloon" else 0.0

    repay_months_after_mora = max(1, spec.tenure_months - moratorium)
    emi_after_mora: float | None = None

    def _standard_emi(bal: float, rem_n: int) -> float:
        if bal <= 0 or rem_n <= 0:
            return 0.0
        return float(calculate_emi(bal, spec.annual_rate_pct, rem_n))

    for m in range(1, spec.tenure_months + 1):
        # Add any staged disbursement arriving at start of month m
        if m in disb_map and m > 0:
            balance += disb_map[m]

        if balance <= 0.005 and not any(dm > m for dm in disb_map):
            break

        opening = balance
        if struct == "reducing_daily":
            days = _DAYS_IN_MONTH[(m - 1) % 12]
            interest = opening * (r_annual / 365.0) * days
        elif struct == "flat_rate":
            interest = flat_monthly_interest
        else:
            interest = opening * r_month

        principal_part = 0.0
        prepay_part = 0.0
        penalty_part = 0.0
        emi_paid = 0.0

        if m <= moratorium:
            # Moratorium / pre-EMI stage
            if struct == "moratorium_capitalized":
                balance += interest
                emi_paid = 0.0
            else:
                # moratorium_interest_only or staged_disbursement pre-EMI
                emi_paid = interest
        elif struct == "bullet":
            if m == spec.tenure_months:
                principal_part = balance
                emi_paid = balance + interest
                balance = 0.0
            else:
                balance += interest  # compound deferred interest on bullet loans
                emi_paid = 0.0
        elif struct == "interest_only":
            if m == spec.tenure_months:
                principal_part = balance
                emi_paid = balance + interest
                balance = 0.0
            else:
                emi_paid = interest
        elif struct == "flat_rate":
            principal_part = balance if m == spec.tenure_months else min(balance, flat_monthly_principal)
            balance -= principal_part
            emi_paid = principal_part + interest
        elif struct == "balloon":
            if emi_after_mora is None:
                amort_target = max(0.0, balance - balloon_amt)
                emi_after_mora = _standard_emi(amort_target, repay_months_after_mora) + (balloon_amt * r_month)
            if m == spec.tenure_months:
                principal_part = balance
                emi_paid = balance + interest
                balance = 0.0
            else:
                principal_part = max(0.0, min(balance, emi_after_mora - interest))
                balance -= principal_part
                emi_paid = principal_part + interest
        else:
            # Standard monthly / daily reducing-balance EMI (also post-moratorium!)
            if emi_after_mora is None:
                emi_after_mora = _standard_emi(balance, repay_months_after_mora)
            rem_n = max(1, spec.tenure_months - m + 1)
            sched_p = max(0.0, emi_after_mora - interest)
            if sched_p >= balance or (rem_n == 1 and balance <= emi_after_mora * 1.05):
                principal_part = balance
                emi_paid = principal_part + interest
                balance = 0.0
            else:
                principal_part = sched_p
                balance -= principal_part
                emi_paid = principal_part + interest

        # Apply optional prepayments after regular instalment
        if m > moratorium and balance > 0:
            extra = 0.0
            if spec.monthly_prepayment > 0:
                extra += min(spec.monthly_prepayment, balance)
            if spec.lump_sum_prepayment > 0 and m == spec.lump_sum_month:
                extra += min(spec.lump_sum_prepayment, max(0.0, balance - extra))
            if extra > 0:
                prepay_part = min(extra, balance)
                balance -= prepay_part
                penalty_part = prepay_part * (eff_prepay_penalty_pct / 100.0)

        if headline_emi == 0.0 and m > moratorium and emi_paid > 0:
            headline_emi = emi_paid

        total_out = emi_paid + prepay_part + penalty_part
        outflows_cf[m] = total_out
        total_interest += interest
        total_principal += principal_part + prepay_part
        total_prepaid += prepay_part
        total_penalty += penalty_part

        schedule.append({
            "month": m,
            "opening_balance": float(round_inr(opening)),
            "emi_paid": float(round_inr(emi_paid)),
            "principal_component": float(round_inr(principal_part)),
            "interest_component": float(round_inr(interest)),
            "prepayment": float(round_inr(prepay_part)),
            "prepay_penalty": float(round_inr(penalty_part)),
            "total_payment": float(round_inr(total_out)),
            "closing_balance": float(round_inr(max(0.0, balance))),
        })

    apr = compute_effective_apr(net_disbursed_cf, outflows_cf)
    return {
        "loan_type": spec.loan_type,
        "repayment_structure": struct,
        "rate_type": spec.rate_type,
        "principal": float(round_inr(p)),
        "annual_rate_pct": float(spec.annual_rate_pct),
        "effective_apr_pct": apr,
        "upfront_fees": upfront_fees,
        "monthly_emi": float(round_inr(headline_emi)),
        "total_interest": float(round_inr(total_interest)),
        "total_prepayment": float(round_inr(total_prepaid)),
        "total_prepay_penalty": float(round_inr(total_penalty)),
        "total_repayment": float(round_inr(total_principal + total_interest + total_penalty + upfront_fees)),
        "closure_month": len(schedule),
        "ltv_check": check_ltv_advisory(spec.loan_type, p, spec.collateral_value),
        "disclaimer": (
            "APR aggregates nominal interest plus upfront fees using RBI KFS cash-flow methodology. "
            "Affordability or LTV checks do NOT constitute bank loan approval."
        ),
        "schedule": schedule,
    }
