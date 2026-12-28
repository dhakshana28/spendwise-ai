"""Constrained Multi-Objective Capital Allocation Optimiser (Strategies A–L + Pareto Frontier).

Generates all 12 dynamic strategy templates strictly from actual user financial data,
plus bounded grid-search candidates (safe for Render Free 512 MB RAM).
Enforces identical initial resources, monthly budget, horizon & surplus reinvestment policy.
Never claims one strategy is universally optimal or borrows-to-invest is always profitable.
"""

from __future__ import annotations

import time
from typing import Any

from app.purchase_planner.break_even_engine import solve_break_even_return
from app.purchase_planner.cashflow_simulator import (
    ENGINE_VERSION,
    AllocationPlan,
    SimulationInputs,
    simulate_plan,
)
from app.purchase_planner.risk_analysis_engine import run_strategy_stress_suite
from app.purchase_planner.tax_estimation_engine import tax_metadata

DEFAULT_PRIORITY_WEIGHTS: dict[str, float] = {
    "net_worth": 0.28,
    "borrowing_cost": 0.16,
    "affordability": 0.14,
    "emergency_protection": 0.14,
    "liquidity": 0.10,
    "risk": 0.08,
    "stress_resilience": 0.06,
    "loan_closure": 0.04,
}

_RISK_SCORE = {"Very Low": 1.0, "Low": 0.85, "Moderate": 0.6, "Moderate-High": 0.4, "High": 0.2}


def _estimate_fees(inp: SimulationInputs, loan_principal: float) -> float:
    if loan_principal <= 0:
        return 0.0
    return loan_principal * (max(0.0, inp.processing_fee_percent) / 100.0) + max(0.0, inp.processing_fee_flat) + max(0.0, inp.documentation_charges)


def generate_strategy_templates(
    inp: SimulationInputs,
    *,
    custom_allocation: dict[str, float] | None = None,
    min_dp_pct: float = 0.0,
    max_dp_pct: float = 100.0,
) -> list[AllocationPlan]:
    """Build Strategies A–L dynamically from user capital, cost, income & reserves."""
    total_cost = max(0.0, inp.purchase_price + inp.additional_purchase_costs)
    avail = max(0.0, inp.available_capital)
    em_req = max(0.0, inp.emergency_reserve_required)
    safe_deployable = max(0.0, avail - em_req)
    monthly_free = max(0.0, inp.monthly_income - inp.essential_expenses - inp.discretionary_expenses - inp.existing_emi)

    min_dp = total_cost * max(0.0, min(100.0, min_dp_pct)) / 100.0
    max_dp = total_cost * max(0.0, min(100.0, max_dp_pct)) / 100.0

    # Strategy A: Full cash purchase (uses available up to total_cost, even if it touches emergency -> shows honest violation!)
    dp_a = min(total_cost, avail)
    em_a = max(0.0, min(em_req, avail - dp_a))

    # Strategy B: Min feasible DP + FD interest payout supporting EMI
    dp_b = max(min_dp, min(total_cost * 0.20, max_dp))
    fees_b = _estimate_fees(inp, max(0.0, total_cost - dp_b))
    rem_b = max(0.0, avail - em_req - dp_b - fees_b)
    dp_b_eff = dp_b if dp_b + fees_b <= avail else max(0.0, avail - fees_b)

    # Strategy C: Partial DP + SWP supporting EMI
    dp_c = max(min_dp, min(total_cost * 0.25, max_dp, max(0.0, avail - em_req) * 0.45))
    fees_c = _estimate_fees(inp, max(0.0, total_cost - dp_c))
    rem_c = max(0.0, avail - em_req - dp_c - fees_c)

    # Strategy D: Higher down payment (up to 70% of cost or 95% of safe deployable after fees & reserve)
    est_min_fee = _estimate_fees(inp, max(0.0, total_cost - safe_deployable))
    dp_d = max(min_dp, min(total_cost * 0.70, max_dp, max(0.0, safe_deployable - est_min_fee) * 0.96))
    fees_d = _estimate_fees(inp, max(0.0, total_cost - dp_d))
    rem_d = max(0.0, avail - em_req - dp_d - fees_d)

    # Strategy E: Diversified (DP + FD + Lump Sum MF + Emergency Reserve)
    dp_e = max(min_dp, min(total_cost * 0.30, max_dp, safe_deployable * 0.45))
    fees_e = _estimate_fees(inp, max(0.0, total_cost - dp_e))
    rem_e = max(0.0, avail - em_req - dp_e - fees_e)

    # Strategy F: Emergency Reserve Focused (protect 1.25x emergency reserve)
    em_f = min(avail, em_req * 1.25 if em_req > 0 else avail * 0.30)
    dp_f = max(min_dp, min(total_cost * 0.35, max_dp, max(0.0, avail - em_f)))
    fees_f = _estimate_fees(inp, max(0.0, total_cost - dp_f))
    rem_f = max(0.0, avail - em_f - dp_f - fees_f)

    # Strategy G: Equal monthly extra split — SIP vs Loan Prepayment comparison
    dp_g = max(min_dp, min(total_cost * 0.30, max_dp, safe_deployable * 0.60))
    extra_budget = round(min(monthly_free * 0.25, 20_000.0), 0)

    # Strategy H: Max projected post-tax net worth (higher MF exposure while protecting emergency reserve)
    dp_h = max(min_dp, min(total_cost * 0.20, max_dp, safe_deployable * 0.35))
    fees_h = _estimate_fees(inp, max(0.0, total_cost - dp_h))
    rem_h = max(0.0, avail - em_req - dp_h - fees_h)

    # Strategy I: Early loan closure using FD maturity proceeds (at month 36/60)
    dp_i = max(min_dp, min(total_cost * 0.25, max_dp, safe_deployable * 0.40))
    fees_i = _estimate_fees(inp, max(0.0, total_cost - dp_i))
    rem_i = max(0.0, avail - em_req - dp_i - fees_i)

    # Strategy J: FD Laddering (staggered FD + partial DP)
    dp_j = max(min_dp, min(total_cost * 0.30, max_dp, safe_deployable * 0.50))
    fees_j = _estimate_fees(inp, max(0.0, total_cost - dp_j))
    rem_j = max(0.0, avail - em_req - dp_j - fees_j)

    # Strategy K: Delayed purchase (wait 12 months saving monthly surplus first)
    delay_k = min(12, max(0, inp.horizon_months // 4))
    dp_k = min(total_cost, max(min_dp, safe_deployable * 0.70 + monthly_free * delay_k * 0.5))

    plans: list[AllocationPlan] = [
        AllocationPlan(
            strategy_key="A_full_cash",
            strategy_label="A. Full Cash Purchase",
            description="Avoids loan interest completely by paying maximum available cash upfront.",
            down_payment=dp_a,
            emergency_reserve=em_a,
            risk_level="Very Low",
        ),
        AllocationPlan(
            strategy_key="B_loan_fd_payout",
            strategy_label="B. Loan + FD Payout Support",
            description="Minimum feasible down payment with remaining eligible capital in payout FD supporting EMI.",
            down_payment=dp_b_eff,
            emergency_reserve=min(em_req, max(0.0, avail - dp_b_eff - fees_b)),
            fd_initial=rem_b,
            fd_mode="monthly_payout",
            risk_level="Low",
        ),
        AllocationPlan(
            strategy_key="C_loan_swp",
            strategy_label="C. Loan + SWP EMI Support",
            description="Partial down payment with SWP corpus offsetting monthly EMI (monitors depletion risk).",
            down_payment=dp_c,
            emergency_reserve=min(em_req, max(0.0, avail - dp_c - fees_c)),
            swp_initial=rem_c,
            swp_auto_match_emi=True,
            risk_level="Moderate-High",
        ),
        AllocationPlan(
            strategy_key="D_high_down_payment",
            strategy_label="D. Higher Down Payment",
            description="Allocates larger share of eligible funds to down payment to minimise loan interest.",
            down_payment=dp_d,
            emergency_reserve=min(em_req, max(0.0, avail - dp_d - fees_d)),
            fd_initial=rem_d * 0.5,
            fd_mode="cumulative",
            risk_level="Low",
        ),
        AllocationPlan(
            strategy_key="E_diversified",
            strategy_label="E. Diversified (FD + MF + Reserve)",
            description="Balances down payment, FD stability, equity mutual fund growth, and emergency buffer.",
            down_payment=dp_e,
            emergency_reserve=min(em_req, max(0.0, avail - dp_e - fees_e)),
            fd_initial=rem_e * 0.5,
            fd_mode="cumulative",
            lump_sum_initial=rem_e * 0.5,
            risk_level="Moderate",
        ),
        AllocationPlan(
            strategy_key="F_emergency_focused",
            strategy_label="F. Emergency Reserve Focused",
            description="Prioritises 1.25× emergency buffer before committing cash to down payment or investments.",
            down_payment=dp_f,
            emergency_reserve=em_f,
            fd_initial=rem_f,
            fd_mode="cumulative",
            risk_level="Very Low",
        ),
        AllocationPlan(
            strategy_key="G1_monthly_sip",
            strategy_label="G. Monthly SIP (vs Prepayment)",
            description="Directs spare monthly cash into disciplined SIP rather than extra loan prepayment.",
            down_payment=dp_g,
            emergency_reserve=min(em_req, max(0.0, avail - dp_g - _estimate_fees(inp, max(0.0, total_cost - dp_g)))),
            sip_monthly=extra_budget,
            risk_level="Moderate",
        ),
        AllocationPlan(
            strategy_key="G2_monthly_prepay",
            strategy_label="G (Alt). Monthly Loan Prepayment",
            description="Uses the exact same monthly amount as SIP to reduce loan principal and interest early.",
            down_payment=dp_g,
            emergency_reserve=min(em_req, max(0.0, avail - dp_g - _estimate_fees(inp, max(0.0, total_cost - dp_g)))),
            loan_prepay_monthly=extra_budget,
            risk_level="Very Low",
        ),
        AllocationPlan(
            strategy_key="H_max_wealth",
            strategy_label="H. Growth-Focused Wealth",
            description="Keeps emergency reserve intact and allocates maximum safe excess to equity lump sum.",
            down_payment=dp_h,
            emergency_reserve=min(em_req, max(0.0, avail - dp_h - fees_h)),
            lump_sum_initial=rem_h,
            risk_level="High",
        ),
        AllocationPlan(
            strategy_key="I_early_closure",
            strategy_label="I. Early Closure via FD Maturity",
            description="Accumulates surplus in cumulative FD and closes remaining loan balance at year 3/5 milestone.",
            down_payment=dp_i,
            emergency_reserve=min(em_req, max(0.0, avail - dp_i - fees_i)),
            fd_initial=rem_i,
            fd_mode="cumulative",
            close_loan_with_maturity=True,
            risk_level="Low",
        ),
        AllocationPlan(
            strategy_key="J_fd_ladder",
            strategy_label="J. FD Laddering + Liquidity",
            description="Splits fixed-income allocation across staggered maturity mindset with balanced liquidity.",
            down_payment=dp_j,
            emergency_reserve=min(em_req, max(0.0, avail - dp_j - fees_j)),
            fd_initial=rem_j * 0.70,
            fd_mode="cumulative",
            fd_ladder=True,
            risk_level="Low",
        ),
        AllocationPlan(
            strategy_key="G3_step_up_sip",
            strategy_label="G (Step-up). 10% Annual Step-up SIP",
            description="Directs spare monthly cash into an equity SIP increasing 10% each year (compares vs flat SIP & prepayment).",
            down_payment=dp_g,
            emergency_reserve=min(em_req, max(0.0, avail - dp_g - _estimate_fees(inp, max(0.0, total_cost - dp_g)))),
            sip_monthly=extra_budget,
            sip_step_up_annual_pct=10.0,
            risk_level="Moderate-High",
        ),
        AllocationPlan(
            strategy_key="M_loan_stp",
            strategy_label="M. Loan + Gradual STP to Equity",
            description="Parks remaining deployable funds in a lower-risk source pool and moves them gradually into equity via STP.",
            down_payment=dp_e,
            emergency_reserve=min(em_req, max(0.0, avail - dp_e - fees_e)),
            sip_funding_pool=rem_e * 0.85,
            sip_monthly=round(min(rem_e * 0.85 / 12.0, 50_000.0), 0) if rem_e > 0 else 0.0,
            fd_initial=rem_e * 0.15,
            fd_mode="cumulative",
            risk_level="Moderate",
        ),
    ]

    if delay_k > 0:
        plans.append(AllocationPlan(
            strategy_key="K_delayed_purchase",
            strategy_label=f"K. Delayed Purchase (+{delay_k}m)",
            description=f"Waits {delay_k} months saving monthly surplus before buying to reduce borrowing pressure.",
            down_payment=dp_k,
            emergency_reserve=min(em_req, avail),
            delayed_purchase_month=delay_k,
            risk_level="Low",
        ))

    if custom_allocation:
        c_dp = max(0.0, float(custom_allocation.get("down_payment", dp_e)))
        c_em = max(0.0, float(custom_allocation.get("emergency_reserve", em_req)))
        c_fd = max(0.0, float(custom_allocation.get("fd_initial", 0.0)))
        c_ls = max(0.0, float(custom_allocation.get("lump_sum_initial", 0.0)))
        c_swp = max(0.0, float(custom_allocation.get("swp_initial", 0.0)))
        plans.append(AllocationPlan(
            strategy_key="L_custom",
            strategy_label="L. Custom User Allocation",
            description="User-defined capital allocation across down payment, reserves, FD, MF, and SWP.",
            down_payment=c_dp,
            emergency_reserve=c_em,
            fd_initial=c_fd,
            fd_mode=str(custom_allocation.get("fd_mode", "cumulative")),
            lump_sum_initial=c_ls,
            swp_initial=c_swp,
            swp_auto_match_emi=bool(custom_allocation.get("swp_auto_match_emi", c_swp > 0)),
            sip_monthly=max(0.0, float(custom_allocation.get("sip_monthly", 0.0))),
            rd_monthly=max(0.0, float(custom_allocation.get("rd_monthly", 0.0))),
            loan_prepay_monthly=max(0.0, float(custom_allocation.get("loan_prepay_monthly", 0.0))),
            risk_level="Moderate",
        ))

    return plans


def _compute_pareto_flags(results: list[dict[str, Any]]) -> None:
    """Flag Pareto-efficient feasible strategies across (higher NW, lower borrowing cost, higher survival)."""
    feasible = [r for r in results if r["feasible"]]
    for r in results:
        r["is_pareto_efficient"] = False
    for a in feasible:
        a_nw = a["outcomes"]["final_post_tax_net_worth"]
        a_cost = a["loan_summary"]["total_borrowing_cost"]
        a_surv = a["outcomes"]["emergency_survival_months"]
        dominated = False
        for b in feasible:
            if b["strategy_key"] == a["strategy_key"]:
                continue
            b_nw = b["outcomes"]["final_post_tax_net_worth"]
            b_cost = b["loan_summary"]["total_borrowing_cost"]
            b_surv = b["outcomes"]["emergency_survival_months"]
            if (b_nw >= a_nw and b_cost <= a_cost and b_surv >= a_surv) and (
                b_nw > a_nw or b_cost < a_cost or b_surv > a_surv
            ):
                dominated = True
                break
        if not dominated:
            a["is_pareto_efficient"] = True


def _norm(val: float, lo: float, hi: float, invert: bool = False) -> float:
    if hi - lo <= 1e-6:
        return 0.5
    score = max(0.0, min(1.0, (val - lo) / (hi - lo)))
    return 1.0 - score if invert else score


def _run_coarse_to_fine_search(
    inp: SimulationInputs,
    *,
    min_dp_pct: float = 0.0,
    max_dp_pct: float = 100.0,
    priority_weights: dict[str, float],
    max_evals: int = 240,
) -> tuple[AllocationPlan | None, dict[str, Any]]:
    """Bounded two-stage (coarse-to-fine) grid search over capital allocations.

    Memory-safe for Render Free (512 MB): evaluates candidate dicts in streaming
    fashion, retaining only top feasible plans — never storing 360-month arrays.
    """
    total_cost = max(0.0, inp.purchase_price + inp.additional_purchase_costs)
    avail = max(0.0, inp.available_capital)
    em_req = max(0.0, inp.emergency_reserve_required)
    safe_pool = max(0.0, avail - em_req)
    monthly_free = max(
        0.0,
        inp.monthly_income - inp.essential_expenses - inp.discretionary_expenses - inp.existing_emi,
    )

    if total_cost <= 0 or avail <= 0:
        return None, {
            "combinations_evaluated": 0,
            "feasible_combinations": 0,
            "coarse_count": 0,
            "fine_count": 0,
            "memory_mode": "bounded_streaming",
        }

    # Precompute coarse ranges (bounded to stay fast even on 30-year 360m horizons)
    dp_lo = max(0.0, min(100.0, min_dp_pct))
    dp_hi = max(dp_lo, min(100.0, max_dp_pct))
    dp_steps = [dp_lo + (dp_hi - dp_lo) * i / 6.0 for i in range(7)]  # 7 DP ratios
    # Split of remaining safe deployable capital: (fd_share, equity_share, swp_share)
    alloc_splits = [
        (0.0, 0.0, 0.0),      # keep cash
        (1.0, 0.0, 0.0),      # 100% FD
        (0.0, 1.0, 0.0),      # 100% Equity MF
        (0.5, 0.5, 0.0),      # 50/50 FD + MF
        (0.7, 0.3, 0.0),      # conservative 70/30
        (0.3, 0.7, 0.0),      # growth 30/70
        (0.0, 0.0, 0.8),      # SWP EMI support
        (0.3, 0.3, 0.4),      # hybrid FD + MF + SWP
    ]
    monthly_splits = [
        (0.0, 0.0),                                   # keep surplus per policy
        (round(min(monthly_free * 0.25, 25_000.0), 0), 0.0),  # SIP focus
        (0.0, round(min(monthly_free * 0.25, 25_000.0), 0)),  # prepay focus
    ]

    def _eval_point(
        dp_pct: float, fd_s: float, eq_s: float, swp_s: float, sip_m: float, prepay_m: float, key: str
    ) -> tuple[bool, float, AllocationPlan]:
        dp_val = min(total_cost * dp_pct / 100.0, avail)
        fees = _estimate_fees(inp, max(0.0, total_cost - dp_val))
        em_val = min(em_req, max(0.0, avail - dp_val - fees))
        rem = max(0.0, avail - em_val - dp_val - fees)
        # Normalise split so sum never exceeds 1.0 (strict conservation)
        s_tot = fd_s + eq_s + swp_s
        if s_tot > 1.0:
            fd_s, eq_s, swp_s = fd_s / s_tot, eq_s / s_tot, swp_s / s_tot
        plan = AllocationPlan(
            strategy_key=key,
            strategy_label="M. Optimised Allocation (Grid Search)",
            description=(
                f"Coarse-to-fine search optimum: {dp_pct:.0f}% DP, "
                f"{fd_s * 100:.0f}% FD / {eq_s * 100:.0f}% Equity / {swp_s * 100:.0f}% SWP of surplus capital."
            ),
            down_payment=round(dp_val, 2),
            emergency_reserve=round(em_val, 2),
            fd_initial=round(rem * fd_s, 2),
            fd_mode="cumulative",
            lump_sum_initial=round(rem * eq_s, 2),
            swp_initial=round(rem * swp_s, 2),
            swp_auto_match_emi=swp_s > 0,
            sip_monthly=sip_m,
            loan_prepay_monthly=prepay_m,
            risk_level="Moderate" if eq_s <= 0.5 else "Moderate-High",
        )
        res = simulate_plan(inp, plan, include_monthly=False)
        nw = float(res["outcomes"]["final_post_tax_net_worth"])
        cost = float(res["loan_summary"]["total_borrowing_cost"])
        liq = float(res["outcomes"]["ending_liquid_cash"])
        surv = float(res["outcomes"]["emergency_survival_months"])
        emi = float(res["loan_summary"]["monthly_emi"])
        # Quick normalized proxy score scaled to user inputs (avoids retaining full grid)
        proxy = (
            priority_weights["net_worth"] * (nw / max(1.0, total_cost + avail))
            - priority_weights["borrowing_cost"] * (cost / max(1.0, total_cost))
            - priority_weights["affordability"] * (emi / max(1.0, inp.monthly_income or total_cost))
            + priority_weights["liquidity"] * (liq / max(1.0, total_cost + avail))
            + priority_weights["emergency_protection"] * min(1.0, surv / 12.0)
        )
        return bool(res["feasible"]), proxy, plan

    # Stage 1: Coarse grid (up to 7 * 8 * 3 = 168 candidates)
    coarse_budget = min(168, max(24, int(max_evals * 0.7)))
    seen_sigs: set[tuple[int, int, int, int, int, int]] = set()
    top_seeds: list[tuple[bool, float, tuple[float, float, float, float, float, float], AllocationPlan]] = []
    coarse_count = 0
    feasible_count = 0

    for dp_pct in dp_steps:
        for fd_s, eq_s, swp_s in alloc_splits:
            for sip_m, prepay_m in monthly_splits:
                if coarse_count >= coarse_budget:
                    break
                sig = (round(dp_pct), round(fd_s * 100), round(eq_s * 100), round(swp_s * 100), round(sip_m), round(prepay_m))
                if sig in seen_sigs:
                    continue
                seen_sigs.add(sig)
                feas, score, plan = _eval_point(dp_pct, fd_s, eq_s, swp_s, sip_m, prepay_m, f"grid_c_{coarse_count}")
                coarse_count += 1
                if feas:
                    feasible_count += 1
                if len(top_seeds) < 6 or (feas, score) > (top_seeds[-1][0], top_seeds[-1][1]):
                    top_seeds.append((feas, score, (dp_pct, fd_s, eq_s, swp_s, sip_m, prepay_m), plan))
                    top_seeds.sort(key=lambda x: (x[0], x[1]), reverse=True)
                    if len(top_seeds) > 6:
                        top_seeds.pop()

    # Stage 2: Fine refinement around top 3 coarse seeds (bounded to remaining budget)
    fine_budget = max(0, max_evals - coarse_count)
    fine_count = 0
    best_entry = top_seeds[0] if top_seeds else None

    for _, _, seed_params, _ in top_seeds[:3]:
        s_dp, s_fd, s_eq, s_swp, s_sip, s_pre = seed_params
        for d_dp in (-8.0, -4.0, 4.0, 8.0):
            for d_split in (-0.15, 0.0, 0.15):
                if fine_count >= fine_budget:
                    break
                n_dp = max(dp_lo, min(dp_hi, s_dp + d_dp))
                n_fd = max(0.0, min(1.0, s_fd + d_split))
                n_eq = max(0.0, min(1.0, s_eq - d_split))
                n_swp = s_swp
                sig = (round(n_dp), round(n_fd * 100), round(n_eq * 100), round(n_swp * 100), round(s_sip), round(s_pre))
                if sig in seen_sigs:
                    continue
                seen_sigs.add(sig)
                feas, score, plan = _eval_point(n_dp, n_fd, n_eq, n_swp, s_sip, s_pre, f"grid_f_{fine_count}")
                fine_count += 1
                if feas:
                    feasible_count += 1
                if best_entry is None or (feas, score) > (best_entry[0], best_entry[1]):
                    best_entry = (feas, score, (n_dp, n_fd, n_eq, n_swp, s_sip, s_pre), plan)

    stats = {
        "combinations_evaluated": coarse_count + fine_count,
        "feasible_combinations": feasible_count,
        "coarse_count": coarse_count,
        "fine_count": fine_count,
        "safe_deployable_pool": round(safe_pool, 2),
        "memory_mode": "bounded_streaming",
    }
    if best_entry is None:
        return None, stats
    win_plan = best_entry[3]
    win_plan.strategy_key = "M_grid_optimal"
    return win_plan, stats


def optimise_capital_allocation(
    inp: SimulationInputs,
    *,
    priority_weights: dict[str, float] | None = None,
    custom_allocation: dict[str, float] | None = None,
    min_dp_pct: float = 0.0,
    max_dp_pct: float = 100.0,
    include_stress: bool = True,
    include_break_even: bool = True,
    enable_grid_search: bool = True,
    max_grid_evals: int = 240,
) -> dict[str, Any]:
    """Run full constrained simulation, coarse-to-fine grid search, stress scoring, break-even & Pareto ranking."""
    t0 = time.perf_counter()
    weights = dict(DEFAULT_PRIORITY_WEIGHTS)
    if priority_weights:
        for k, v in priority_weights.items():
            if k in weights and v >= 0:
                weights[k] = float(v)
    w_sum = sum(weights.values()) or 1.0
    weights = {k: v / w_sum for k, v in weights.items()}

    plans = generate_strategy_templates(
        inp,
        custom_allocation=custom_allocation,
        min_dp_pct=min_dp_pct,
        max_dp_pct=max_dp_pct,
    )
    baseline_plan = plans[0]  # A. Full Cash Purchase

    search_stats: dict[str, Any] = {"combinations_evaluated": 0, "feasible_combinations": 0, "coarse_count": 0, "fine_count": 0, "memory_mode": "templates_only"}
    if enable_grid_search:
        # Bound evaluation budget automatically on long 30-year simulations to stay snappy on Render Free
        eff_budget = min(max_grid_evals, 110 if inp.horizon_months >= 240 else max_grid_evals)
        best_grid_plan, search_stats = _run_coarse_to_fine_search(
            inp,
            min_dp_pct=min_dp_pct,
            max_dp_pct=max_dp_pct,
            priority_weights=weights,
            max_evals=eff_budget,
        )
        if best_grid_plan is not None:
            plans.append(best_grid_plan)

    strategies: list[dict[str, Any]] = []
    for plan in plans:
        res = simulate_plan(inp, plan, include_monthly=False)
        if include_stress:
            st = run_strategy_stress_suite(inp, plan)
            res["stress_summary"] = {
                "survives_all": st["survives_all_stress_scenarios"],
                "worst_net_worth": min(s["final_net_worth"] for s in st["scenarios"]),
                "worst_shortfall": max(s["shortfall"] for s in st["scenarios"]),
                "scenarios_survived": sum(1 for s in st["scenarios"] if s["survived"]),
                "total_scenarios": len(st["scenarios"]),
            }
        else:
            res["stress_summary"] = None

        if include_break_even and plan.strategy_key != baseline_plan.strategy_key and res["loan_summary"]["monthly_emi"] > 0:
            res["break_even"] = solve_break_even_return(inp, plan, baseline_plan)
        else:
            res["break_even"] = None
        strategies.append(res)

    _compute_pareto_flags(strategies)

    # Multi-objective weighted scoring
    nws = [s["outcomes"]["final_post_tax_net_worth"] for s in strategies]
    costs = [s["loan_summary"]["total_borrowing_cost"] for s in strategies]
    emis = [s["loan_summary"]["monthly_emi"] for s in strategies]
    liqs = [s["outcomes"]["ending_liquid_cash"] for s in strategies]
    closures = [s["loan_summary"]["loan_closure_month"] for s in strategies]

    for s in strategies:
        stress_ratio = (
            s["stress_summary"]["scenarios_survived"] / max(1, s["stress_summary"]["total_scenarios"])
            if s["stress_summary"]
            else 0.5
        )
        raw_score = (
            weights["net_worth"] * _norm(s["outcomes"]["final_post_tax_net_worth"], min(nws), max(nws))
            + weights["borrowing_cost"] * _norm(s["loan_summary"]["total_borrowing_cost"], min(costs), max(costs), invert=True)
            + weights["affordability"] * _norm(s["loan_summary"]["monthly_emi"], min(emis), max(emis), invert=True)
            + weights["emergency_protection"] * _norm(s["allocation"]["emergency_reserve"], 0.0, max(1.0, inp.emergency_reserve_required))
            + weights["liquidity"] * _norm(s["outcomes"]["ending_liquid_cash"], min(liqs), max(liqs))
            + weights["risk"] * _RISK_SCORE.get(s["risk_level"], 0.5)
            + weights["stress_resilience"] * stress_ratio
            + weights["loan_closure"] * _norm(s["loan_summary"]["loan_closure_month"], min(closures), max(closures), invert=True)
        )
        # Penalize infeasible strategies transparently while keeping them visible for learning
        if not s["feasible"]:
            raw_score *= 0.35
        s["weighted_score"] = round(raw_score * 100.0, 1)

    strategies.sort(key=lambda s: (s["feasible"], s["weighted_score"]), reverse=True)
    feasible = [s for s in strategies if s["feasible"]]

    badges: dict[str, str | None] = {}
    if feasible:
        badges["balanced"] = feasible[0]["strategy_key"]
        badges["highest_net_worth"] = max(feasible, key=lambda s: s["outcomes"]["final_post_tax_net_worth"])["strategy_key"]
        badges["lowest_borrowing_cost"] = min(feasible, key=lambda s: s["loan_summary"]["total_borrowing_cost"])["strategy_key"]
        badges["lowest_emi"] = min(feasible, key=lambda s: s["loan_summary"]["monthly_emi"])["strategy_key"]
        badges["max_liquidity"] = max(feasible, key=lambda s: s["outcomes"]["ending_liquid_cash"])["strategy_key"]
        badges["most_resilient"] = max(
            feasible,
            key=lambda s: (
                s["stress_summary"]["scenarios_survived"] if s["stress_summary"] else 0,
                s["outcomes"]["emergency_survival_months"],
            ),
        )["strategy_key"]

    suggestions: list[str] = []
    if not feasible:
        suggestions.append("No strategy meets all income, emergency reserve, and liquidity constraints right now.")
        suggestions.append("Consider reducing the purchase budget by 15%–25%, extending loan tenure, or delaying the purchase while building savings.")
        if inp.emergency_reserve_required > inp.available_capital:
            suggestions.append("Your available capital is currently below your target emergency reserve — prioritise building cash reserves before taking new debt.")

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "engine_version": ENGINE_VERSION,
        "tax_metadata": tax_metadata(),
        "purchase_purpose": inp.purchase_purpose,
        "total_purchase_cost": round(inp.purchase_price + inp.additional_purchase_costs, 2),
        "available_capital": round(inp.available_capital, 2),
        "horizon_months": inp.horizon_months,
        "surplus_policy": inp.surplus_policy,
        "priority_weights": {k: round(v, 3) for k, v in weights.items()},
        "feasible_count": len(feasible),
        "total_strategies": len(strategies),
        "search_stats": search_stats,
        "best_by_criterion": badges,
        "pareto_strategies": [s["strategy_key"] for s in strategies if s["is_pareto_efficient"]],
        "suggestions_if_infeasible": suggestions,
        "computation_ms": elapsed_ms,
        "strategies": strategies,
        "disclaimer": (
            "All strategies are evaluated using identical starting capital, monthly budget, horizon, and surplus policy. "
            "Projections include estimated Indian taxes & fees and are NOT guaranteed returns or bank loan approvals."
        ),
    }
