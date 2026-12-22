"""Bounded numerical Break-Even Investment Return solver.

Uses the complete month-by-month cash-flow simulation (including taxes, fees,
reinvestment policy, and loan APR) to solve for the exact gross annual investment
return required for a financed strategy to match or beat a baseline (typically
full-cash purchase or highest-down-payment feasible strategy).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from app.purchase_planner.cashflow_simulator import AllocationPlan, SimulationInputs, simulate_plan


def solve_break_even_return(
    inp: SimulationInputs,
    financed_plan: AllocationPlan,
    baseline_plan: AllocationPlan,
    *,
    low_pct: float = 0.0,
    high_pct: float = 30.0,
    tolerance_inr: float = 50.0,
    max_iterations: int = 28,
) -> dict[str, Any]:
    """Bisection solver finding gross annual return (%) where financed NW == baseline NW."""
    if financed_plan.loan_principal_override if hasattr(financed_plan, "loan_principal_override") else False:
        pass

    base_res = simulate_plan(inp, baseline_plan, include_monthly=False)
    base_nw = float(base_res["outcomes"]["final_post_tax_net_worth"])

    def diff_at(rate_pct: float) -> tuple[float, float]:
        trial_inp = replace(
            inp,
            equity_annual_return_pct=rate_pct,
            swp_annual_return_pct=rate_pct,
            fd_annual_rate_pct=rate_pct,
            fd_renewal_rate_pct=rate_pct,
        )
        fin_nw = float(simulate_plan(trial_inp, financed_plan, include_monthly=False)["outcomes"]["final_post_tax_net_worth"])
        # Re-evaluate baseline at the SAME trial rate so surplus reinvestment is always apples-to-apples!
        trial_base_nw = float(simulate_plan(trial_inp, baseline_plan, include_monthly=False)["outcomes"]["final_post_tax_net_worth"])
        return fin_nw - trial_base_nw, fin_nw

    lo, hi = float(low_pct), float(high_pct)
    d_lo, nw_lo = diff_at(lo)
    d_hi, nw_hi = diff_at(hi)

    cur_res = simulate_plan(inp, financed_plan, include_monthly=False)
    cur_nw = float(cur_res["outcomes"]["final_post_tax_net_worth"])
    incremental = cur_nw - base_nw

    if d_lo >= 0:
        return {
            "break_even_annual_return_pct": round(lo, 2),
            "solvable": True,
            "status": "outperforms_even_at_zero_return",
            "baseline_strategy": baseline_plan.strategy_label,
            "financed_strategy": financed_plan.strategy_label,
            "baseline_net_worth": round(base_nw, 2),
            "current_financed_net_worth": round(cur_nw, 2),
            "incremental_wealth_benefit": round(incremental, 2),
            "note": "Financed strategy matches or exceeds baseline even at 0% gross investment return under current assumptions.",
        }

    if d_hi < 0:
        return {
            "break_even_annual_return_pct": None,
            "solvable": False,
            "status": "above_search_ceiling",
            "baseline_strategy": baseline_plan.strategy_label,
            "financed_strategy": financed_plan.strategy_label,
            "baseline_net_worth": round(base_nw, 2),
            "current_financed_net_worth": round(cur_nw, 2),
            "incremental_wealth_benefit": round(incremental, 2),
            "note": (
                f"Even at {high_pct:.1f}% gross annual return, this financed strategy trails {baseline_plan.strategy_label} "
                f"(gap: ₹{abs(d_hi):,.0f}). Paying cash or a higher down payment may be stronger."
            ),
        }

    mid = (lo + hi) / 2.0
    for _ in range(max_iterations):
        mid = (lo + hi) / 2.0
        d_mid, _ = diff_at(mid)
        if abs(d_mid) <= tolerance_inr or (hi - lo) < 0.01:
            break
        if d_mid < 0:
            lo = mid
        else:
            hi = mid

    return {
        "break_even_annual_return_pct": round(mid, 2),
        "solvable": True,
        "status": "solved",
        "baseline_strategy": baseline_plan.strategy_label,
        "financed_strategy": financed_plan.strategy_label,
        "baseline_net_worth": round(base_nw, 2),
        "current_financed_net_worth": round(cur_nw, 2),
        "incremental_wealth_benefit": round(incremental, 2),
        "note": (
            f"Investments must earn ~{mid:.2f}% gross p.a. (before taxes & fees) for "
            f"{financed_plan.strategy_label} to match {baseline_plan.strategy_label} over {inp.horizon_months} months. "
            "Assumed market returns are NOT guaranteed."
        ),
    }
