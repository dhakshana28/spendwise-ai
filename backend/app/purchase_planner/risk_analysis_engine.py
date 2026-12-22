"""Strategy-integrated Risk, Stress-Testing & Reproducible Monte Carlo Engine.

Runs deterministic stress shocks (job loss, salary cut, medical shock, inflation surge,
floating-rate hike, FD renewal drop, equity drawdown, early SWP sequence risk,
collateral drop, property delay) plus bounded seeded Monte Carlo (Render 512 MB safe).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np

from app.purchase_planner.cashflow_simulator import AllocationPlan, SimulationInputs, simulate_plan


def run_strategy_stress_suite(
    inp: SimulationInputs,
    plan: AllocationPlan,
    custom_shock: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate a strategy across conservative, base, optimistic & specific stress shocks."""
    base = simulate_plan(inp, plan, include_monthly=False)

    scenarios: list[tuple[str, SimulationInputs]] = [
        ("Conservative (-4% eq, -1% FD, +1.5% infl)", replace(
            inp,
            equity_annual_return_pct=max(-10.0, inp.equity_annual_return_pct - 4.0),
            swp_annual_return_pct=max(-10.0, inp.swp_annual_return_pct - 4.0),
            fd_annual_rate_pct=max(0.0, inp.fd_annual_rate_pct - 1.0),
            inflation_annual_pct=inp.inflation_annual_pct + 1.5,
        )),
        ("Optimistic (+3% eq, +0.5% FD)", replace(
            inp,
            equity_annual_return_pct=inp.equity_annual_return_pct + 3.0,
            swp_annual_return_pct=inp.swp_annual_return_pct + 3.0,
            fd_annual_rate_pct=inp.fd_annual_rate_pct + 0.5,
        )),
        ("Job Loss (4 months) + Medical ₹1.5L", replace(
            inp,
            job_loss_months=4,
            medical_shock_amount=150_000.0,
            medical_shock_month=min(6, inp.horizon_months),
        )),
        ("Rate Hike (+2%) + Salary Cut (-20%)", replace(
            inp,
            floating_rate_hike_pct=2.0,
            salary_reduction_pct=20.0,
        )),
        ("Market Crash (-25%) + Early SWP Risk (-5%)", replace(
            inp,
            market_shock_pct=25.0,
            early_swp_return_override_pct=-5.0,
            fd_renewal_rate_pct=max(0.0, inp.fd_annual_rate_pct - 1.5),
            collateral_drop_pct=15.0,
        )),
    ]

    if custom_shock:
        scenarios.append((
            str(custom_shock.get("name", "Custom Stress Scenario")),
            replace(
                inp,
                salary_reduction_pct=float(custom_shock.get("salary_reduction_pct", 0.0)),
                job_loss_months=int(custom_shock.get("job_loss_months", 0)),
                expense_shock_pct=float(custom_shock.get("expense_shock_pct", 0.0)),
                medical_shock_amount=float(custom_shock.get("medical_shock_amount", 0.0)),
                medical_shock_month=int(custom_shock.get("medical_shock_month", 6)),
                floating_rate_hike_pct=float(custom_shock.get("floating_rate_hike_pct", 0.0)),
                market_shock_pct=float(custom_shock.get("market_shock_pct", 0.0)),
                fd_renewal_rate_pct=(
                    float(custom_shock["fd_renewal_rate_pct"])
                    if custom_shock.get("fd_renewal_rate_pct") is not None
                    else inp.fd_renewal_rate_pct
                ),
                early_swp_return_override_pct=(
                    float(custom_shock["early_swp_return_override_pct"])
                    if custom_shock.get("early_swp_return_override_pct") is not None
                    else inp.early_swp_return_override_pct
                ),
                property_delay_months=int(custom_shock.get("property_delay_months", 0)),
                collateral_drop_pct=float(custom_shock.get("collateral_drop_pct", 0.0)),
            ),
        ))

    results = []
    survives_all = True
    for label, s_inp in scenarios:
        res = simulate_plan(s_inp, plan, include_monthly=False)
        out = res["outcomes"]
        survived = out["total_cashflow_shortfall"] <= 1.0
        if not survived:
            survives_all = False
        results.append({
            "scenario": label,
            "survived": survived,
            "final_net_worth": out["final_post_tax_net_worth"],
            "net_worth_delta_vs_base": round(out["final_post_tax_net_worth"] - base["outcomes"]["final_post_tax_net_worth"], 2),
            "min_liquid_balance": out["min_liquid_balance"],
            "shortfall": out["total_cashflow_shortfall"],
            "negative_cashflow_months": out["negative_cashflow_months"],
            "survival_months": out["emergency_survival_months"],
            "swp_depletion_month": res["investment_summary"]["swp_depletion_month"],
        })

    return {
        "strategy_key": plan.strategy_key,
        "strategy_label": plan.strategy_label,
        "base_net_worth": base["outcomes"]["final_post_tax_net_worth"],
        "survives_all_stress_scenarios": survives_all,
        "scenarios": results,
    }


def run_seeded_monte_carlo(
    inp: SimulationInputs,
    plan: AllocationPlan,
    *,
    num_samples: int = 80,
    annual_volatility_pct: float = 14.0,
    seed: int = 2026,
) -> dict[str, Any]:
    """Bounded, reproducible Monte Carlo equity return simulation (Render 512 MB RAM safe)."""
    n = max(20, min(150, int(num_samples)))
    horizon = max(1, min(360, int(inp.horizon_months)))
    rng = np.random.default_rng(seed)

    # Convert annual arithmetic return & volatility to monthly Gaussian draws
    mu_m = (inp.equity_annual_return_pct / 100.0) / 12.0
    sigma_m = (max(0.0, annual_volatility_pct) / 100.0) / np.sqrt(12.0)

    end_nws: list[float] = []
    shortfall_count = 0
    for _ in range(n):
        draws = rng.normal(loc=mu_m, scale=sigma_m, size=horizon)
        draws = np.clip(draws, -0.45, 0.45).tolist()
        res = simulate_plan(replace(inp, monthly_return_path_override=draws), plan, include_monthly=False)
        end_nws.append(float(res["outcomes"]["final_post_tax_net_worth"]))
        if res["outcomes"]["total_cashflow_shortfall"] > 1.0:
            shortfall_count += 1

    arr = np.array(end_nws, dtype=float)
    return {
        "num_samples": n,
        "seed": seed,
        "assumed_annual_volatility_pct": annual_volatility_pct,
        "p10_net_worth": round(float(np.percentile(arr, 10)), 2),
        "p50_median_net_worth": round(float(np.percentile(arr, 50)), 2),
        "p90_net_worth": round(float(np.percentile(arr, 90)), 2),
        "mean_net_worth": round(float(np.mean(arr)), 2),
        "shortfall_rate_pct": round(shortfall_count / n * 100.0, 2),
        "disclaimer": (
            "Simulated percentiles use seeded Gaussian return assumptions strictly for educational "
            "sensitivity analysis — NOT empirically validated guarantees."
        ),
    }
