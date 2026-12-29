"""Intelligent financial planning engines (Modules 12–15):
12. AI Safe-to-Spend Engine
13. Intelligent Budget Planner
14. Predictive Financial Calendar
15. Portfolio Risk Analysis

Strict accuracy & honesty rules:
- Uses ONLY authoritative user records (zero fabricated balances or market prices).
- Excludes locked investments, overdrafts, credit limits, and unconfirmed future income from liquid cash.
- Avoids double-counting EMIs/recurring bills already recorded or forecasted.
- Never auto-creates real transactions from predicted calendar events.
- Never auto-overwrites user-saved budgets without explicit confirmation.
- Explicitly labels rule-based assessments vs ML forecasts vs mathematical calculations.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

import numpy as np

from app.financial_engine.india_planning import analyze_dicgc_exposure
from app.ml_engine.analytics_and_forecast import forecast_expenses
from app.utils.dates import month_key, parse_date_flexible
from app.utils.money import paise_to_float, round_inr


def _safe_date(year: int, month: int, day: int) -> date:
    """Clamp day safely to valid month-end / leap-year calendar date."""
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, max(1, min(day, last_day)))


def _next_payday(today: date, salary_day: int) -> date:
    cand = _safe_date(today.year, today.month, salary_day)
    if cand > today:
        return cand
    ny = today.year + (1 if today.month == 12 else 0)
    nm = 1 if today.month == 12 else today.month + 1
    return _safe_date(ny, nm, salary_day)


def _active_liquid_balance(accounts: list[dict[str, Any]]) -> float:
    """Sum active bank & cash wallet balances only (excluding negative overdraft drawdowns)."""
    total_paise = 0
    for a in accounts:
        if a.get("status", "active") != "active":
            continue
        bal_p = int(a.get("current_balance_paise", round(float(a.get("current_balance", 0.0)) * 100)))
        if bal_p > 0:
            total_paise += bal_p
    return paise_to_float(total_paise)


def _category_spending_by_month(
    transactions: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, float]], dict[str, float]]:
    """Aggregate actual non-transfer expenses by (month -> category -> amount) and current month."""
    by_month: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for t in transactions:
        if t.get("transaction_type") != "expense":
            continue
        mk = month_key(t["transaction_date"])
        cat = str(t.get("category") or "Other expenses")
        amt = paise_to_float(int(t.get("amount_paise", round(float(t.get("amount", 0.0)) * 100))))
        by_month[mk][cat] += amt
    latest_mk = max(by_month.keys()) if by_month else ""
    latest_map = dict(by_month.get(latest_mk, {}))
    return {k: dict(v) for k, v in by_month.items()}, latest_map


def _enrich_goal_monthly(goals: list[dict[str, Any]], ref_today: date) -> list[dict[str, Any]]:
    """Populate `required_monthly_contribution` from raw `financial_goals` docs when absent."""
    from app.financial_engine.investments import calculate_goal_metrics

    enriched: list[dict[str, Any]] = []
    for g in goals:
        if g.get("required_monthly_contribution") is not None or g.get("monthly_target") is not None:
            enriched.append(g)
            continue
        target_amt = float(g.get("target_amount") or 0.0)
        td_raw = g.get("target_date")
        if target_amt <= 0 or not td_raw:
            enriched.append(g)
            continue
        try:
            tdate = parse_date_flexible(str(td_raw))
            months_rem = max(0, (tdate.year - ref_today.year) * 12 + (tdate.month - ref_today.month))
            metrics = calculate_goal_metrics(
                target_amount=target_amt,
                existing_savings=float(g.get("existing_savings") or 0.0),
                months_remaining=months_rem,
                expected_inflation=float(g.get("expected_inflation") or 6.0),
                expected_return=float(g.get("expected_return") or 8.0),
            )
            enriched.append({**g, **metrics})
        except Exception:
            enriched.append(g)
    return enriched


_BUDGET_EXCLUDED_NON_ESSENTIAL = {
    "loan repayments",
    "emi",
    "loan emi",
    "savings & investments",
    "investments",
    "savings",
    "shopping",
    "entertainment",
    "dining",
    "travel",
}


def compute_budget_essential_total(saved_budget: dict[str, Any] | None) -> float:
    """Sum essential living category limits from saved budget, strictly excluding EMIs & savings."""
    if not saved_budget or not saved_budget.get("categories"):
        return 0.0
    total = 0.0
    for item in saved_budget.get("categories", []):
        cat = str(item.get("category") or "").strip().lower()
        if not cat or cat in _BUDGET_EXCLUDED_NON_ESSENTIAL:
            continue
        total += max(0.0, float(item.get("limit") or 0.0))
    return float(round_inr(total))


def _is_loan_expense_txn(txn: dict[str, Any]) -> bool:
    """Detect EMI/loan payments mistakenly logged as generic `expense` to avoid double-counting."""
    cat = str(txn.get("category") or "").strip().lower()
    return cat in {"loan repayments", "emi", "loan emi"}


# ==============================================================================
# MODULE 12: AI SAFE-TO-SPEND ENGINE
# ==============================================================================
def compute_safe_to_spend(
    *,
    accounts: list[dict[str, Any]],
    transactions: list[dict[str, Any]],
    liabilities: list[dict[str, Any]],
    goals: list[dict[str, Any]],
    profile: dict[str, Any] | None = None,
    saved_budget: dict[str, Any] | None = None,
    today: date | None = None,
    salary_day_of_month: int = 1,
    unexpected_expense: float = 0.0,
    new_purchase: float = 0.0,
    additional_emi: float = 0.0,
    income_reduction_pct: float = 0.0,
    extra_investment_monthly: float = 0.0,
    delayed_salary_days: int = 0,
) -> dict[str, Any]:
    """Estimate safe discretionary spending capacity without double-counting commitments."""
    ref_today = today or date.today()
    prof = profile or {}
    goals = _enrich_goal_monthly(goals, ref_today)

    # 1. Real available liquid cash (excludes locked assets, credit card limits, overdrafts)
    available_liquid = _active_liquid_balance(accounts)
    days_in_month = calendar.monthrange(ref_today.year, ref_today.month)[1]
    remaining_days_month = max(1, days_in_month - ref_today.day + 1)

    next_pay = _next_payday(ref_today, salary_day_of_month) + timedelta(days=max(0, delayed_salary_days))
    days_to_payday = max(1, (next_pay - ref_today).days)

    cur_mk = month_key(ref_today)
    cur_txns = [t for t in transactions if month_key(t["transaction_date"]) == cur_mk]

    recorded_income_cur = paise_to_float(
        sum(int(t.get("amount_paise", 0)) for t in cur_txns if t.get("transaction_type") in {"income", "refund"})
    )
    recorded_essential_cur = paise_to_float(
        sum(
            int(t.get("amount_paise", 0))
            for t in cur_txns
            if t.get("transaction_type") == "expense"
            and t.get("is_essential", True)
            and not _is_loan_expense_txn(t)
        )
    )
    recorded_disc_cur = paise_to_float(
        sum(
            int(t.get("amount_paise", 0))
            for t in cur_txns
            if t.get("transaction_type") == "expense"
            and not t.get("is_essential", True)
            and not _is_loan_expense_txn(t)
        )
    )
    recorded_loan_paid_cur = paise_to_float(
        sum(
            int(t.get("amount_paise", 0))
            for t in cur_txns
            if t.get("transaction_type") in {"loan_principal", "loan_interest"}
            or (t.get("transaction_type") == "expense" and _is_loan_expense_txn(t))
        )
    )
    recorded_inv_paid_cur = paise_to_float(
        sum(
            int(t.get("amount_paise", 0))
            for t in cur_txns
            if t.get("transaction_type") == "investment_contribution"
        )
    )

    prof_income = float(prof.get("monthly_take_home_salary", 0.0)) + float(prof.get("additional_monthly_income", 0.0))
    prof_expenses = float(prof.get("monthly_living_expenses_estimate", 0.0))
    prof_emi = float(prof.get("existing_obligations_estimate", 0.0))
    em_months = int(prof.get("preferred_emergency_months", 6))

    # Integrate existing ML expense forecasting pipeline
    fc = forecast_expenses(transactions, horizon_months=1, profile_monthly_income=prof_income)
    fc_total_exp = (
        float(fc["forecasts"][0]["predicted_expenses"])
        if fc.get("status") == "ok" and fc.get("forecasts")
        else None
    )

    # Known EMI commitments (avoid double counting already-paid EMIs this month!)
    total_emi_due = sum(
        paise_to_float(int(item.get("monthly_emi_paise", round(float(item.get("monthly_emi", 0.0)) * 100))))
        for item in liabilities
    ) or prof_emi
    remaining_emi_due = max(0.0, total_emi_due - recorded_loan_paid_cur)

    # Planned monthly goal contributions (unpaid portion this month)
    planned_goal_monthly = sum(
        float(g.get("required_monthly_contribution") or g.get("monthly_target") or 0.0)
        for g in goals
    )
    remaining_inv_planned = max(0.0, planned_goal_monthly + extra_investment_monthly - recorded_inv_paid_cur)

    # Forecasted essential living expenses still remaining this month
    base_monthly_exp = fc_total_exp if fc_total_exp is not None else (
        max(prof_expenses, recorded_essential_cur + recorded_disc_cur)
    )
    # Estimate essential share using actual recorded split when present, else 70% conservative rule
    cur_total_exp = recorded_essential_cur + recorded_disc_cur
    if cur_total_exp > 0:
        ess_share = max(0.4, min(0.95, recorded_essential_cur / cur_total_exp))
    else:
        ess_share = 0.70
    projected_essential_monthly = base_monthly_exp * ess_share
    budget_essential_floor = compute_budget_essential_total(saved_budget)
    if budget_essential_floor > projected_essential_monthly:
        projected_essential_monthly = budget_essential_floor
        ess_basis = "saved_budget_floor"
    else:
        ess_basis = "ml_forecast" if fc_total_exp is not None else "estimated"
    remaining_essential_est = max(0.0, projected_essential_monthly - recorded_essential_cur)

    # Emergency buffer protection target
    monthly_burn = max(projected_essential_monthly, prof_expenses) + total_emi_due
    emergency_target = monthly_burn * em_months
    # Protect emergency floor capped at available cash when cash < target (clearly discloses shortfall)
    protected_emergency = min(available_liquid, emergency_target)
    emergency_shortfall = max(0.0, emergency_target - available_liquid)

    # Confirmed / simulated outflows from current liquid pool
    total_reserved_from_cash = (
        remaining_emi_due
        + additional_emi
        + remaining_essential_est
        + remaining_inv_planned
        + unexpected_expense
        + new_purchase
        + protected_emergency
    )
    liquid_after_reserves = available_liquid - total_reserved_from_cash

    # Monthly cash-flow view (adjusted for simulated income cut; NEVER adds unconfirmed future income to cash today!)
    eff_monthly_income = (recorded_income_cur if recorded_income_cur > 0 else prof_income) * (
        1.0 - max(0.0, min(100.0, income_reduction_pct)) / 100.0
    )
    projected_monthly_surplus = (
        eff_monthly_income
        - projected_essential_monthly
        - total_emi_due
        - additional_emi
        - planned_goal_monthly
        - extra_investment_monthly
        - unexpected_expense
        - new_purchase
    )

    # Conservative safe-to-spend uses available liquidity after reserves (never overdrafts!)
    usable_pool = max(0.0, liquid_after_reserves)
    shortfall = max(0.0, -liquid_after_reserves) if available_liquid > 0 or total_reserved_from_cash > 0 else 0.0

    # If emergency reserve consumes entire cash balance, also report non-emergency operational surplus
    operational_pool = available_liquid - (
        remaining_emi_due
        + additional_emi
        + remaining_essential_est
        + remaining_inv_planned
        + unexpected_expense
        + new_purchase
    )
    if usable_pool <= 0 and operational_pool > 0 and emergency_shortfall >= 0:
        effective_note = (
            "Your cash covers immediate bills/EMIs, but discretionary spending is ₹0 because your "
            f"emergency fund target ({em_months} months: ₹{emergency_target:,.0f}) is not yet fully funded."
        )
    elif shortfall > 0:
        effective_note = (
            f"Projected commitments and reserves exceed available cash by ₹{shortfall:,.0f}. "
            "Safe discretionary spending is ₹0 until cash flow improves."
        )
    elif available_liquid <= 0:
        effective_note = "No positive liquid bank/cash balance recorded. Add accounts to compute Safe-to-Spend."
    else:
        effective_note = (
            f"You have ₹{usable_pool:,.0f} available above confirmed bills, estimated essentials, "
            "planned savings, and your protected emergency reserve."
        )

    safe_today = round_inr(usable_pool / remaining_days_month)
    safe_weekly = round_inr(min(usable_pool, (usable_pool / remaining_days_month) * 7.0))
    safe_monthly = round_inr(usable_pool)
    safe_until_payday = round_inr(min(usable_pool, (usable_pool / max(remaining_days_month, days_to_payday)) * days_to_payday))

    return {
        "as_of_date": ref_today.isoformat(),
        "next_payday_date": next_pay.isoformat(),
        "days_to_payday": days_to_payday,
        "remaining_days_in_month": remaining_days_month,
        "available_liquid_cash": float(round_inr(available_liquid)),
        "safe_to_spend_today": float(safe_today),
        "remaining_weekly_capacity": float(safe_weekly),
        "remaining_monthly_capacity": float(safe_monthly),
        "until_next_payday_capacity": float(safe_until_payday),
        "projected_monthly_surplus": float(round_inr(projected_monthly_surplus)),
        "projected_shortfall": float(round_inr(shortfall)),
        "emergency_target": float(round_inr(emergency_target)),
        "emergency_shortfall": float(round_inr(emergency_shortfall)),
        "summary_message": effective_note,
        "reserved_breakdown": [
            {
                "label": "Remaining Loan EMIs & Cards",
                "amount": float(round_inr(remaining_emi_due + additional_emi)),
                "basis": "confirmed" if total_emi_due > 0 and additional_emi == 0 else "confirmed_plus_assumed",
            },
            {
                "label": "Remaining Essential Living Expenses",
                "amount": float(round_inr(remaining_essential_est)),
                "basis": ess_basis,
            },
            {
                "label": "Planned Savings & Investments (Goals/Extra)",
                "amount": float(round_inr(remaining_inv_planned)),
                "basis": "planned_or_assumed",
            },
            {
                "label": "Protected Emergency Reserve",
                "amount": float(round_inr(protected_emergency)),
                "basis": "policy_reserve",
            },
            {
                "label": "Simulated Unexpected / New Purchase",
                "amount": float(round_inr(unexpected_expense + new_purchase)),
                "basis": "user_assumption",
            },
        ],
        "ml_forecast_info": {
            "status": fc.get("status"),
            "selected_model": fc.get("selected_model"),
            "months_of_history": fc.get("months_of_history", 0),
            "predicted_monthly_expenses": fc_total_exp,
        },
        "disclaimer": (
            "Safe-to-Spend is a planning estimate, not a guaranteed cash balance. "
            "Excludes locked investments, credit limits, and unconfirmed future income."
        ),
    }


# ==============================================================================
# MODULE 13: INTELLIGENT BUDGET PLANNER
# ==============================================================================
DEFAULT_BUDGET_CATEGORIES = [
    "Rent",
    "Food",
    "Transport",
    "Electricity",
    "Education",
    "Healthcare",
    "Shopping",
    "Entertainment",
    "Insurance",
    "Subscriptions",
    "Loan repayments",
    "Savings & investments",
]


def generate_budget_proposal(
    *,
    transactions: list[dict[str, Any]],
    liabilities: list[dict[str, Any]],
    goals: list[dict[str, Any]],
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a personalized dynamic monthly budget proposal (NEVER auto-saves)."""
    prof = profile or {}
    goals = _enrich_goal_monthly(goals, date.today())
    by_month, latest_map = _category_spending_by_month(transactions)
    n_months = len(by_month)

    prof_income = float(prof.get("monthly_take_home_salary", 0.0)) + float(prof.get("additional_monthly_income", 0.0))
    fc = forecast_expenses(transactions, horizon_months=1, profile_monthly_income=prof_income)
    eff_income = float(fc.get("expected_monthly_income") or prof_income)
    fc_total = (
        float(fc["forecasts"][0]["predicted_expenses"])
        if fc.get("status") == "ok" and fc.get("forecasts")
        else None
    )

    total_emi = sum(
        paise_to_float(int(item.get("monthly_emi_paise", round(float(item.get("monthly_emi", 0.0)) * 100))))
        for item in liabilities
    ) or float(prof.get("existing_obligations_estimate", 0.0))
    goal_savings = sum(float(g.get("required_monthly_contribution") or 0.0) for g in goals)

    # Dynamic category averages from actual user history (zero forced 50/30/20!)
    cat_avgs: dict[str, float] = {}
    all_cats = set(DEFAULT_BUDGET_CATEGORIES)
    for m_data in by_month.values():
        all_cats.update(m_data.keys())

    for cat in sorted(all_cats):
        if cat == "Loan repayments":
            cat_avgs[cat] = float(round_inr(total_emi))
        elif cat == "Savings & investments":
            if goal_savings > 0:
                cat_avgs[cat] = float(round_inr(goal_savings))
            elif eff_income > 0 and fc_total is not None:
                cat_avgs[cat] = float(round_inr(max(0.0, eff_income - fc_total - total_emi)))
            else:
                cat_avgs[cat] = 0.0
        else:
            vals = [m_data.get(cat, 0.0) for m_data in by_month.values()]
            if vals and sum(vals) > 0:
                cat_avgs[cat] = float(round_inr(float(np.mean(vals))))
            elif n_months == 0 and cat == "Food" and float(prof.get("monthly_living_expenses_estimate", 0.0)) > 0:
                cat_avgs[cat] = float(round_inr(float(prof["monthly_living_expenses_estimate"]) * 0.35))
            elif n_months == 0 and cat == "Rent" and float(prof.get("monthly_living_expenses_estimate", 0.0)) > 0:
                cat_avgs[cat] = float(round_inr(float(prof["monthly_living_expenses_estimate"]) * 0.40))
            elif n_months == 0 and cat == "Electricity" and float(prof.get("monthly_living_expenses_estimate", 0.0)) > 0:
                cat_avgs[cat] = float(round_inr(float(prof["monthly_living_expenses_estimate"]) * 0.15))
            elif n_months == 0 and cat == "Transport" and float(prof.get("monthly_living_expenses_estimate", 0.0)) > 0:
                cat_avgs[cat] = float(round_inr(float(prof["monthly_living_expenses_estimate"]) * 0.10))
            else:
                cat_avgs[cat] = 0.0

    # Keep active/non-zero categories plus core defaults so UI stays crisp
    categories = [
        {
            "category": cat,
            "proposed_limit": amt,
            "basis": (
                "confirmed_emi"
                if cat == "Loan repayments" and total_emi > 0
                else (
                    "goal_target"
                    if cat == "Savings & investments" and goal_savings > 0
                    else (
                        "historical_average"
                        if n_months > 0 and sum(m.get(cat, 0.0) for m in by_month.values()) > 0
                        else "profile_or_manual_estimate"
                    )
                )
            ),
            "last_month_spent": float(round_inr(latest_map.get(cat, 0.0))),
        }
        for cat, amt in cat_avgs.items()
        if amt > 0 or cat in {"Rent", "Food", "Transport", "Electricity", "Shopping", "Loan repayments", "Savings & investments"}
    ]

    total_proposed = float(round_inr(sum(c["proposed_limit"] for c in categories)))
    projected_surplus = float(round_inr(eff_income - total_proposed))

    return {
        "has_sufficient_history": n_months >= 3,
        "months_of_history": n_months,
        "monthly_income_basis": float(round_inr(eff_income)),
        "ml_predicted_total_expenses": fc_total,
        "ml_selected_model": fc.get("selected_model"),
        "total_proposed_budget": total_proposed,
        "projected_surplus": projected_surplus,
        "categories": categories,
        "note": (
            "Proposed dynamically from your recorded history, EMIs, goals & ML forecast. "
            "Review and edit limits before saving — saved budgets are never overwritten automatically."
            if n_months > 0
            else "Insufficient transaction history yet; seeded from your profile estimates. Edit freely before saving."
        ),
    }


def evaluate_budget_plan(
    *,
    saved_budget: dict[str, Any] | None,
    transactions: list[dict[str, Any]],
    liabilities: list[dict[str, Any]],
    goals: list[dict[str, Any]],
    profile: dict[str, Any] | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Compare actual current-month spending against user-saved budget limits."""
    ref_today = today or date.today()
    cur_mk = month_key(ref_today)
    days_in_month = calendar.monthrange(ref_today.year, ref_today.month)[1]
    elapsed = max(1, ref_today.day)

    if not saved_budget or not saved_budget.get("categories"):
        proposal = generate_budget_proposal(
            transactions=transactions,
            liabilities=liabilities,
            goals=goals,
            profile=profile,
        )
        return {
            "has_saved_budget": False,
            "month": cur_mk,
            "proposal": proposal,
            "categories": [],
            "alerts": [],
            "total_budget": 0.0,
            "total_spent": 0.0,
            "remaining_budget": 0.0,
            "estimated_month_end_spend": 0.0,
            "projected_savings_or_shortfall": 0.0,
        }

    prof = profile or {}
    prof_income = float(prof.get("monthly_take_home_salary", 0.0)) + float(prof.get("additional_monthly_income", 0.0))
    fc = forecast_expenses(transactions, horizon_months=1, profile_monthly_income=prof_income)
    eff_income = float(fc.get("expected_monthly_income") or prof_income)

    # Current month actuals by category
    spent_map: dict[str, float] = defaultdict(float)
    for t in transactions:
        if month_key(t["transaction_date"]) != cur_mk:
            continue
        amt = paise_to_float(int(t.get("amount_paise", round(float(t.get("amount", 0.0)) * 100))))
        ttype = t.get("transaction_type")
        if ttype == "expense":
            spent_map[str(t.get("category") or "Other expenses")] += amt
        elif ttype in {"loan_principal", "loan_interest"}:
            spent_map["Loan repayments"] += amt
        elif ttype == "investment_contribution":
            spent_map["Savings & investments"] += amt

    rows: list[dict[str, Any]] = []
    alerts: list[dict[str, str]] = []
    total_budget = 0.0
    total_spent = 0.0
    total_est_end = 0.0

    for item in saved_budget.get("categories", []):
        cat = str(item.get("category") or "").strip()
        limit = float(item.get("limit") or 0.0)
        if not cat or limit < 0:
            continue
        spent = float(round_inr(spent_map.get(cat, 0.0)))
        rem = float(round_inr(limit - spent))
        util = round((spent / limit * 100.0), 1) if limit > 0 else (100.0 if spent > 0 else 0.0)
        est_end = float(round_inr((spent / elapsed) * days_in_month)) if cat not in {"Loan repayments", "Savings & investments"} else max(spent, limit)

        status = "on_track"
        if spent > limit and limit >= 0:
            status = "exceeded"
            alerts.append({
                "severity": "critical",
                "category": cat,
                "message": f"{cat} budget exceeded (₹{spent:,.0f} spent vs ₹{limit:,.0f} limit).",
            })
        elif util >= 80.0 and limit > 0:
            status = "approaching"
            alerts.append({
                "severity": "warning",
                "category": cat,
                "message": f"{cat} budget is at {util:.0f}% (₹{rem:,.0f} remaining).",
            })
        elif est_end > limit and limit > 0 and spent > 0:
            alerts.append({
                "severity": "warning",
                "category": cat,
                "message": f"At current pace, {cat} may reach ₹{est_end:,.0f} (above ₹{limit:,.0f} limit).",
            })

        total_budget += limit
        total_spent += spent
        total_est_end += est_end
        rows.append({
            "category": cat,
            "limit": float(round_inr(limit)),
            "spent": spent,
            "remaining": rem,
            "utilization_pct": util,
            "estimated_month_end_spend": est_end,
            "status": status,
        })

    proj_surplus = float(round_inr(eff_income - total_est_end))
    if eff_income > 0 and total_est_end > eff_income:
        alerts.append({
            "severity": "critical",
            "category": "Overall",
            "message": f"Estimated month-end spending (₹{total_est_end:,.0f}) exceeds expected income (₹{eff_income:,.0f}).",
        })

    return {
        "has_saved_budget": True,
        "month": cur_mk,
        "monthly_income_basis": float(round_inr(eff_income)),
        "total_budget": float(round_inr(total_budget)),
        "total_spent": float(round_inr(total_spent)),
        "remaining_budget": float(round_inr(total_budget - total_spent)),
        "estimated_month_end_spend": float(round_inr(total_est_end)),
        "projected_savings_or_shortfall": proj_surplus,
        "ml_selected_model": fc.get("selected_model"),
        "categories": rows,
        "alerts": alerts,
    }


# ==============================================================================
# MODULE 14: PREDICTIVE FINANCIAL CALENDAR
# ==============================================================================
def build_financial_calendar(
    *,
    month_str: str,
    accounts: list[dict[str, Any]],
    transactions: list[dict[str, Any]],
    liabilities: list[dict[str, Any]],
    assets: list[dict[str, Any]],
    goals: list[dict[str, Any]],
    custom_events: list[dict[str, Any]],
    reviewed_events: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build monthly financial calendar combining confirmed, inferred & estimated events."""
    parts = month_str.split("-")
    year, month = int(parts[0]), int(parts[1])
    days_in_month = calendar.monthrange(year, month)[1]

    reviewed_map = {str(r.get("event_key")): r for r in reviewed_events}
    events: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    def _add(ev: dict[str, Any]) -> None:
        key = str(ev["event_key"])
        if key in seen_keys:
            return
        rev = reviewed_map.get(key)
        if rev and rev.get("status") == "dismissed":
            return
        if rev and rev.get("status") == "confirmed":
            ev["event_type"] = "confirmed"
            ev["review_status"] = "confirmed"
            if rev.get("override_day"):
                ev["event_date"] = _safe_date(year, month, int(rev["override_day"])).isoformat()
        seen_keys.add(key)
        events.append(ev)

    # 1. User-confirmed custom events (salary, bills, payouts)
    for ce in custom_events:
        day_num = int(ce.get("day_of_month") or 1)
        recur = bool(ce.get("is_recurring", True))
        ev_date_raw = ce.get("event_date")
        if not recur and ev_date_raw:
            if not str(ev_date_raw).startswith(month_str):
                continue
            ev_date_str = str(ev_date_raw)
        else:
            ev_date_str = _safe_date(year, month, day_num).isoformat()
        _add({
            "event_key": f"custom_{ce['id']}_{month_str}",
            "id": ce["id"],
            "title": str(ce.get("title") or "Scheduled Event"),
            "direction": str(ce.get("direction") or "outflow"),
            "amount": float(round_inr(float(ce.get("amount") or 0.0))),
            "event_date": ev_date_str,
            "event_type": "confirmed",
            "category": str(ce.get("category") or "Other"),
            "source": "user_confirmed",
            "confidence": 1.0,
        })

    # 2. Loan EMIs & credit card liabilities
    for liab in liabilities:
        emi = paise_to_float(int(liab.get("monthly_emi_paise", round(float(liab.get("monthly_emi", 0.0)) * 100))))
        if emi <= 0:
            continue
        due_day = int(liab.get("due_day_of_month") or 5)
        ev_date = _safe_date(year, month, due_day).isoformat()
        _add({
            "event_key": f"liab_{liab['id']}_{month_str}",
            "title": f"{liab.get('name', 'Loan')} EMI / Due",
            "direction": "outflow",
            "amount": emi,
            "event_date": ev_date,
            "event_type": "confirmed",
            "category": "Loan repayments",
            "source": "saved_liability",
            "confidence": 1.0,
        })

    # 3. Asset maturities (FD/RD/Bonds/Schemes maturing in this month)
    for asset in assets:
        mat = asset.get("maturity_date")
        if mat and str(mat).startswith(month_str):
            val = paise_to_float(int(asset.get("current_value_paise", round(float(asset.get("current_value", 0.0)) * 100))))
            _add({
                "event_key": f"asset_mat_{asset['id']}_{month_str}",
                "title": f"{asset.get('name', 'Investment')} Maturity",
                "direction": "inflow",
                "amount": val,
                "event_date": str(mat),
                "event_type": "confirmed",
                "category": "Investment maturity",
                "source": "saved_asset",
                "confidence": 0.95,
            })

    # 4. Goal deadlines occurring in this month
    for g in goals:
        td = g.get("target_date")
        if td and str(td).startswith(month_str):
            _add({
                "event_key": f"goal_{g['id']}_{month_str}",
                "title": f"Goal Deadline: {g.get('name', 'Goal')}",
                "direction": "milestone",
                "amount": float(round_inr(float(g.get("target_amount") or 0.0))),
                "event_date": str(td),
                "event_type": "confirmed",
                "category": "Goal",
                "source": "saved_goal",
                "confidence": 1.0,
            })

    # 5. Inferred recurring events from historical transactions (>= 2 distinct months)
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in transactions:
        if t.get("transaction_type") not in {"expense", "income"}:
            continue
        norm = " ".join(str(t.get("description", "")).lower().strip().split())[:32]
        if norm:
            groups[norm].append(t)

    for norm, grp in groups.items():
        distinct_months = {month_key(g["transaction_date"]) for g in grp}
        if len(distinct_months) < 2 and not any(g.get("is_recurring") for g in grp):
            continue
        amts = [paise_to_float(int(g.get("amount_paise", round(float(g.get("amount", 0.0)) * 100)))) for g in grp]
        days = [parse_date_flexible(g["transaction_date"]).day for g in grp]
        med_day = int(round(float(np.median(days))))
        med_amt = float(round_inr(float(np.median(amts))))
        ttype = grp[0].get("transaction_type", "expense")
        # Confidence based on repetition count and amount stability
        cv = (float(np.std(amts)) / med_amt) if (len(amts) > 1 and med_amt > 0) else 0.0
        conf = round(max(0.45, min(0.92, 0.55 + 0.08 * len(distinct_months) - 0.3 * cv)), 2)
        _add({
            "event_key": f"inf_{norm.replace(' ', '_')}_{month_str}",
            "title": str(grp[0].get("description") or norm),
            "direction": "inflow" if ttype == "income" else "outflow",
            "amount": med_amt,
            "event_date": _safe_date(year, month, med_day).isoformat(),
            "event_type": "inferred_recurring",
            "category": str(grp[0].get("category") or "Other"),
            "source": f"history_{len(distinct_months)}mo_pattern",
            "confidence": conf,
        })

    events.sort(key=lambda e: e["event_date"])

    # Daily projected cash-flow timeline starting from current liquid balance
    running_bal = _active_liquid_balance(accounts)
    events_by_day: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for ev in events:
        d_idx = int(str(ev["event_date"]).split("-")[2])
        events_by_day[d_idx].append(ev)

    daily_projection: list[dict[str, Any]] = []
    shortfall_dates: list[str] = []
    for d in range(1, days_in_month + 1):
        d_str = date(year, month, d).isoformat()
        inflow = sum(e["amount"] for e in events_by_day[d] if e["direction"] == "inflow")
        outflow = sum(e["amount"] for e in events_by_day[d] if e["direction"] == "outflow")
        running_bal += inflow - outflow
        is_short = running_bal < -0.01
        if is_short:
            shortfall_dates.append(d_str)
        daily_projection.append({
            "day": d,
            "date": d_str,
            "inflow": float(round_inr(inflow)),
            "outflow": float(round_inr(outflow)),
            "projected_balance": float(round_inr(running_bal)),
            "is_shortfall": is_short,
        })

    return {
        "month": month_str,
        "starting_liquid_balance": float(round_inr(_active_liquid_balance(accounts))),
        "events": events,
        "total_inflows": float(round_inr(sum(e["amount"] for e in events if e["direction"] == "inflow"))),
        "total_outflows": float(round_inr(sum(e["amount"] for e in events if e["direction"] == "outflow"))),
        "shortfall_dates": shortfall_dates,
        "daily_projection": daily_projection,
        "disclaimer": (
            "Inferred recurring events never auto-create actual transactions. Confirm, edit, or dismiss predictions anytime."
        ),
    }


# ==============================================================================
# MODULE 15: PORTFOLIO RISK ANALYSIS
# ==============================================================================
ASSET_RISK_CLASS = {
    "fixed_deposit": ("debt_fixed", "Low-Moderate", "Interest-rate & bank concentration risk; TDS/tax slab applies."),
    "recurring_deposit": ("debt_fixed", "Low-Moderate", "Taxable interest at slab; premature withdrawal penalty may apply."),
    "mutual_fund": ("market_linked", "Moderate-High", "NAV fluctuates daily with equity/debt markets; returns not guaranteed."),
    "stocks": ("equity", "High", "Subject to market volatility, company risk, and drawdown risk."),
    "ppf": ("govt_long_term", "Low", "Long 15-year lock-in limits liquidity; rates reviewed quarterly by Govt of India."),
    "gold": ("commodity", "Moderate", "Price fluctuates with global markets & currency; no regular interest income."),
    "property": ("real_estate", "Moderate", "Highly illiquid with transaction/stamp-duty costs and local market risk."),
    "bonds": ("debt_fixed", "Moderate", "Credit risk (even high ratings are not guarantees), rate risk & liquidity risk."),
    "other": ("other", "Moderate", "Risk profile depends on underlying instrument terms."),
}


def analyze_portfolio_risk(
    *,
    assets: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
    equity_shock_pct: float = 0.0,
    bond_shock_pct: float = 0.0,
    rate_hike_pct: float = 0.0,
    inflation_pct: float = 6.0,
    unexpected_withdrawal: float = 0.0,
    contribution_cut_pct: float = 0.0,
) -> dict[str, Any]:
    """Transparent rule-based portfolio risk, concentration, liquidity & shock analysis."""
    # Deduplicate by asset id (and skip bank-linked duplicates if linked_account_id exists)
    seen_ids: set[str] = set()
    clean_assets: list[dict[str, Any]] = []
    for a in assets:
        aid = str(a.get("id") or "")
        if aid and aid in seen_ids:
            continue
        if a.get("linked_account_id"):
            continue
        if aid:
            seen_ids.add(aid)
        clean_assets.append(a)

    # Include eligible bank deposits inside DICGC reuse (never double-counted inside asset value)
    dicgc = analyze_dicgc_exposure(accounts=accounts, assets=clean_assets)

    total_val = 0.0
    total_cost = 0.0
    liquid_val = 0.0
    locked_val = 0.0
    by_class: dict[str, float] = defaultdict(float)
    by_category: dict[str, float] = defaultdict(float)
    holdings: list[dict[str, Any]] = []

    stressed_total = 0.0
    for a in clean_assets:
        val = paise_to_float(int(a.get("current_value_paise", round(float(a.get("current_value", 0.0)) * 100))))
        cost = paise_to_float(int(a.get("purchase_value_paise", round(float(a.get("purchase_value", val)) * 100))))
        cat = str(a.get("category") or "other")
        r_group, r_level, r_note = ASSET_RISK_CLASS.get(cat, ASSET_RISK_CLASS["other"])
        is_liq = bool(a.get("is_liquid", False)) and not bool(a.get("has_lock_in", False))

        total_val += val
        total_cost += cost
        if is_liq:
            liquid_val += val
        else:
            locked_val += val
        by_class[r_group] += val
        by_category[cat] += val

        # Transparent deterministic stress shock (no fabricated historical beta/correlation!)
        if r_group in {"equity", "market_linked"}:
            s_val = max(0.0, val * (1.0 + equity_shock_pct / 100.0))
        elif r_group == "debt_fixed" and cat == "bonds":
            # Bond price drops approximately -duration * rate_hike (assume modest 3-yr illustrative duration)
            s_val = max(0.0, val * (1.0 + bond_shock_pct / 100.0 - 0.03 * rate_hike_pct))
        elif r_group == "commodity":
            s_val = max(0.0, val * (1.0 + (equity_shock_pct * 0.25) / 100.0))
        else:
            s_val = val
        stressed_total += s_val

        holdings.append({
            "id": a.get("id"),
            "name": str(a.get("name") or cat),
            "category": cat,
            "risk_group": r_group,
            "risk_level": r_level,
            "current_value": float(round_inr(val)),
            "cost_basis": float(round_inr(cost)),
            "gain_loss": float(round_inr(val - cost)),
            "is_liquid": is_liq,
            "risk_note": r_note,
        })

    stressed_after_wd = max(0.0, stressed_total - max(0.0, unexpected_withdrawal))
    real_stressed_1y = stressed_after_wd / (1.0 + max(0.0, inflation_pct) / 100.0)

    allocation = [
        {
            "category": cat,
            "value": float(round_inr(val)),
            "percentage": round((val / total_val * 100.0), 2) if total_val > 0 else 0.0,
        }
        for cat, val in sorted(by_category.items(), key=lambda x: x[1], reverse=True)
    ]

    # Herfindahl-Hirschman Index (HHI) across asset categories (0..10000; > 4000 indicates high concentration)
    hhi = round(sum((item["percentage"]) ** 2 for item in allocation), 1) if total_val > 0 else 0.0

    risk_flags: list[dict[str, str]] = []
    if total_val <= 0:
        overall = "No Portfolio Data"
    else:
        max_alloc = allocation[0] if allocation else None
        if max_alloc and max_alloc["percentage"] >= 60.0:
            risk_flags.append({
                "severity": "warning",
                "title": "High Asset-Class Concentration",
                "detail": f"{max_alloc['percentage']:.1f}% of your portfolio sits in {max_alloc['category']}.",
            })
        for h in holdings:
            if total_val > 0 and (h["current_value"] / total_val * 100.0) >= 35.0:
                risk_flags.append({
                    "severity": "warning",
                    "title": "Single-Instrument Concentration",
                    "detail": f"'{h['name']}' represents {(h['current_value'] / total_val * 100.0):.1f}% of your investments.",
                })
        liq_pct = (liquid_val / total_val * 100.0) if total_val > 0 else 0.0
        if liq_pct < 20.0:
            risk_flags.append({
                "severity": "warning",
                "title": "Low Portfolio Liquidity",
                "detail": f"Only {liq_pct:.1f}% of saved investments are liquid without lock-in restrictions.",
            })
        if dicgc.get("total_uninsured_excess", 0.0) > 0:
            risk_flags.append({
                "severity": "warning",
                "title": "Bank Deposits Above ₹5L DICGC Limit",
                "detail": f"₹{dicgc['total_uninsured_excess']:,.0f} across eligible bank deposits exceeds the ₹5L per-bank DICGC cover.",
            })

        overall = "High Concentration" if hhi >= 5000 else ("Moderate Risk" if risk_flags else "Balanced / Lower Concentration")

    return {
        "has_portfolio": total_val > 0,
        "total_portfolio_value": float(round_inr(total_val)),
        "total_cost_basis": float(round_inr(total_cost)),
        "total_gain_loss": float(round_inr(total_val - total_cost)),
        "liquid_value": float(round_inr(liquid_val)),
        "locked_value": float(round_inr(locked_val)),
        "liquidity_ratio_pct": round((liquid_val / total_val * 100.0), 1) if total_val > 0 else 0.0,
        "hhi_concentration_index": hhi,
        "overall_risk_label": overall,
        "allocation": allocation,
        "holdings": holdings,
        "risk_flags": risk_flags,
        "dicgc_bank_deposit_note": {
            "total_eligible_deposits": dicgc.get("total_eligible_deposits", 0.0),
            "total_uninsured_excess": dicgc.get("total_uninsured_excess", 0.0),
        },
        "stress_simulation": {
            "equity_shock_pct": equity_shock_pct,
            "bond_shock_pct": bond_shock_pct,
            "rate_hike_pct": rate_hike_pct,
            "inflation_pct": inflation_pct,
            "unexpected_withdrawal": unexpected_withdrawal,
            "contribution_cut_pct": contribution_cut_pct,
            "stressed_portfolio_value": float(round_inr(stressed_after_wd)),
            "estimated_impact": float(round_inr(stressed_after_wd - total_val)),
            "inflation_adjusted_1y_value": float(round_inr(real_stressed_1y)),
        },
        "historical_market_metrics_available": False,
        "methodology_note": (
            "Rule-based risk & concentration assessment using your actual saved assets. "
            "Historical volatility, correlation, and drawdown are NOT fabricated because live historical price feeds are not connected."
        ),
        "disclaimer": (
            "Hypothetical risk scenarios and diversification notes are educational only — not investment advice or buy/sell recommendations."
        ),
    }
