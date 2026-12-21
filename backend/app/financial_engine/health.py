"""Explainable personal financial health scoring engine (0–100).

Note: This is a personal financial planning indicator, NOT an official credit
score or bank lending decision.
"""

from __future__ import annotations

from typing import Any

from app.utils.money import round_inr


def assess_financial_health(
    total_assets: float,
    total_liabilities: float,
    liquid_funds: float,
    monthly_income: float,
    monthly_expenses: float,
    monthly_emi: float,
    preferred_emergency_months: int = 6,
    expense_growth_pct: float | None = None,
) -> dict[str, Any]:
    net_worth = total_assets - total_liabilities
    monthly_surplus = monthly_income - monthly_expenses - monthly_emi
    essential_burn = monthly_expenses + monthly_emi
    emergency_months = (liquid_funds / essential_burn) if essential_burn > 0 else None
    savings_ratio = (monthly_surplus / monthly_income * 100.0) if monthly_income > 0 else None
    dti_ratio = (monthly_emi / monthly_income * 100.0) if monthly_income > 0 else None
    obligation_ratio = ((monthly_emi + monthly_expenses) / monthly_income * 100.0) if monthly_income > 0 else None

    # Weighted 100-point rubric: clearly documented & explainable
    factors: list[dict[str, Any]] = []
    if monthly_income <= 0 and total_assets <= 0 and total_liabilities <= 0:
        return {
            "score": None,
            "rating": "Insufficient data",
            "total_assets": float(round_inr(total_assets)),
            "total_liabilities": float(round_inr(total_liabilities)),
            "net_worth": float(round_inr(net_worth)),
            "liquid_savings": float(round_inr(liquid_funds)),
            "monthly_income": float(round_inr(monthly_income)),
            "monthly_expenses": float(round_inr(monthly_expenses)),
            "monthly_emi": float(round_inr(monthly_emi)),
            "monthly_surplus": float(round_inr(monthly_surplus)),
            "savings_ratio_pct": None,
            "debt_to_income_pct": None,
            "emergency_fund_months": None,
            "expense_growth_pct": expense_growth_pct,
            "financial_obligation_ratio_pct": None,
            "factors": [],
            "disclaimer": (
                "Add income, accounts, or transactions to compute your personal financial health score. "
                "This indicator is not an official credit score."
            ),
        }

    # 1. Savings Rate (25 pts)
    if savings_ratio is None:
        s_pts = 0.0
        s_note = "Monthly income not recorded yet."
    elif savings_ratio >= 30:
        s_pts = 25.0
        s_note = f"Strong savings ratio ({savings_ratio:.1f}% >= 30%)."
    elif savings_ratio >= 20:
        s_pts = 20.0
        s_note = f"Healthy savings ratio ({savings_ratio:.1f}%)."
    elif savings_ratio >= 10:
        s_pts = 13.0
        s_note = f"Moderate savings ratio ({savings_ratio:.1f}%). Target 20%+."
    elif savings_ratio >= 0:
        s_pts = 6.0
        s_note = f"Thin monthly surplus ({savings_ratio:.1f}%)."
    else:
        s_pts = 0.0
        s_note = f"Deficit cash flow ({savings_ratio:.1f}%)."
    factors.append({"name": "Savings Ratio", "score": s_pts, "max_score": 25, "explanation": s_note})

    # 2. Emergency Fund Coverage (25 pts)
    if emergency_months is None:
        e_pts = 12.5 if liquid_funds > 0 else 0.0
        e_note = "No monthly expenses recorded to measure runway."
    else:
        ratio = emergency_months / max(1, preferred_emergency_months)
        e_pts = round(min(25.0, ratio * 25.0), 1)
        e_note = f"{emergency_months:.1f} months covered vs {preferred_emergency_months}-month target."
    factors.append({"name": "Emergency Fund Coverage", "score": e_pts, "max_score": 25, "explanation": e_note})

    # 3. Debt-to-Income Ratio (25 pts)
    if dti_ratio is None:
        d_pts = 12.5 if monthly_emi == 0 else 0.0
        d_note = "No income recorded to calculate debt-to-income ratio."
    elif dti_ratio <= 15:
        d_pts = 25.0
        d_note = f"Low EMI burden ({dti_ratio:.1f}% of income)."
    elif dti_ratio <= 30:
        d_pts = 20.0
        d_note = f"Manageable EMI burden ({dti_ratio:.1f}% of income)."
    elif dti_ratio <= 40:
        d_pts = 13.0
        d_note = f"Elevated EMI burden ({dti_ratio:.1f}% of income)."
    elif dti_ratio <= 50:
        d_pts = 6.0
        d_note = f"High EMI pressure ({dti_ratio:.1f}% of income)."
    else:
        d_pts = 0.0
        d_note = f"Severe EMI pressure ({dti_ratio:.1f}% of income)."
    factors.append({"name": "Debt-to-Income Ratio", "score": d_pts, "max_score": 25, "explanation": d_note})

    # 4. Net Worth & Solvency (15 pts)
    if total_assets == 0 and total_liabilities == 0:
        n_pts = 0.0
        n_note = "No assets or liabilities recorded."
    elif net_worth > 0 and total_liabilities == 0:
        n_pts = 15.0
        n_note = "Debt-free positive net worth."
    elif net_worth > 0:
        debt_to_asset = total_liabilities / total_assets
        n_pts = round(max(4.0, 15.0 * (1.0 - min(1.0, debt_to_asset))), 1)
        n_note = f"Assets cover liabilities ({(1 - debt_to_asset)*100:.1f}% equity share)."
    else:
        n_pts = 2.0
        n_note = "Liabilities currently exceed recorded assets."
    factors.append({"name": "Net Worth & Solvency", "score": n_pts, "max_score": 15, "explanation": n_note})

    # 5. Expense Stability (10 pts)
    if expense_growth_pct is None:
        g_pts = 5.0
        g_note = "Insufficient monthly history to measure spending trend."
    elif expense_growth_pct <= 0:
        g_pts = 10.0
        g_note = f"Expenses stable or reduced ({expense_growth_pct:.1f}% MoM)."
    elif expense_growth_pct <= 10:
        g_pts = 7.0
        g_note = f"Mild expense increase ({expense_growth_pct:.1f}% MoM)."
    elif expense_growth_pct <= 25:
        g_pts = 4.0
        g_note = f"Noticeable expense increase ({expense_growth_pct:.1f}% MoM)."
    else:
        g_pts = 1.0
        g_note = f"Sharp expense jump ({expense_growth_pct:.1f}% MoM)."
    factors.append({"name": "Expense Growth Stability", "score": g_pts, "max_score": 10, "explanation": g_note})

    total_score = round(sum(f["score"] for f in factors))
    total_score = max(0, min(100, total_score))
    if total_score >= 80:
        rating = "Excellent"
    elif total_score >= 65:
        rating = "Good"
    elif total_score >= 45:
        rating = "Fair"
    else:
        rating = "Needs Attention"

    return {
        "score": total_score,
        "rating": rating,
        "total_assets": float(round_inr(total_assets)),
        "total_liabilities": float(round_inr(total_liabilities)),
        "net_worth": float(round_inr(net_worth)),
        "liquid_savings": float(round_inr(liquid_funds)),
        "monthly_income": float(round_inr(monthly_income)),
        "monthly_expenses": float(round_inr(monthly_expenses)),
        "monthly_emi": float(round_inr(monthly_emi)),
        "monthly_surplus": float(round_inr(monthly_surplus)),
        "savings_ratio_pct": round(savings_ratio, 2) if savings_ratio is not None else None,
        "debt_to_income_pct": round(dti_ratio, 2) if dti_ratio is not None else None,
        "emergency_fund_months": round(emergency_months, 2) if emergency_months is not None else None,
        "expense_growth_pct": round(expense_growth_pct, 2) if expense_growth_pct is not None else None,
        "financial_obligation_ratio_pct": round(obligation_ratio, 2) if obligation_ratio is not None else None,
        "factors": factors,
        "disclaimer": (
            "Personal financial planning indicator computed from documented rules. "
            "Not an official credit score or bank lending decision."
        ),
    }
