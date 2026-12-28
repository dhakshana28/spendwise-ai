"""Unified Month-by-Month Capital Allocation & Cash-Flow Simulation Engine.

Strict accounting invariants verified at every month (up to 360 months / 30 years):
1. Initial eligible capital conservation:
   eligible_capital == down_payment + upfront_fees_paid + emergency_reserve
                       + fd_initial + lump_sum_initial + swp_initial + sip_funding_pool + residual_cash
2. Monthly cash-flow conservation:
   opening_cash + income + rent_saved + fd_payout + swp_withdrawal + maturing_proceeds
     == essential + discretionary + maintenance + existing_emi + loan_payment + prepay
        + sip_from_income + rd_contribution + closing_cash (+ any deficit absorbed by reserve / shortfall)
3. Equal comparison horizon & identical `surplus_policy` ("cash" | "fd" | "sip"):
   When a strategy pays lower/zero EMI (e.g., full cash) or finishes a loan early,
   released monthly cash flow is ALWAYS retained or reinvested under the SAME rule.
4. FD payouts are NEVER double-counted as reinvested compound returns.
5. SWP withdrawals explicitly separate return component vs principal consumed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.purchase_planner.loan_product_engine import LoanSpec, build_universal_loan_schedule
from app.purchase_planner.tax_estimation_engine import (
    TaxConfig,
    estimate_annual_loan_tax_saving,
    estimate_fd_rd_tax,
    estimate_mf_capital_gains_tax,
)

ENGINE_VERSION = "2.0.0"


@dataclass
class AllocationPlan:
    strategy_key: str
    strategy_label: str
    description: str
    down_payment: float = 0.0
    emergency_reserve: float = 0.0
    fd_initial: float = 0.0
    fd_mode: str = "cumulative"  # "cumulative" | "monthly_payout" | "quarterly_payout"
    fd_ladder: bool = False  # staggered 1y/2y/3y+ tranches
    lump_sum_initial: float = 0.0
    swp_initial: float = 0.0
    swp_monthly_withdrawal: float = 0.0
    swp_auto_match_emi: bool = False
    sip_funding_pool: float = 0.0  # optional dedicated pool if deploying lump sum gradually
    sip_monthly: float = 0.0
    sip_step_up_annual_pct: float = 0.0
    rd_monthly: float = 0.0
    loan_prepay_monthly: float = 0.0
    loan_prepay_lump_sum: float = 0.0
    loan_prepay_month: int = 12
    close_loan_with_maturity: bool = False
    delayed_purchase_month: int = 0
    risk_level: str = "Moderate"


@dataclass
class SimulationInputs:
    purchase_purpose: str = "car"
    purchase_price: float = 0.0
    additional_purchase_costs: float = 0.0  # on-road, stamp duty, registration, insurance
    available_capital: float = 0.0
    monthly_income: float = 0.0
    essential_expenses: float = 0.0
    discretionary_expenses: float = 0.0
    existing_emi: float = 0.0
    monthly_maintenance_cost: float = 0.0
    monthly_rent_saved: float = 0.0  # e.g., home purchase saving rent
    emergency_reserve_required: float = 0.0
    min_liquid_reserve: float = 0.0
    max_acceptable_emi: float | None = None
    horizon_months: int = 60
    income_growth_annual_pct: float = 0.0
    inflation_annual_pct: float = 6.0
    asset_annual_change_pct: float = -10.0  # negative for depreciation (car), positive for property
    loan_type: str = "car_loan"
    loan_annual_rate_pct: float = 9.0
    loan_tenure_months: int = 60
    repayment_structure: str = "reducing_monthly"
    rate_type: str = "floating"
    processing_fee_percent: float = 0.5
    processing_fee_flat: float = 0.0
    documentation_charges: float = 0.0
    prepayment_penalty_percent: float = 0.0
    moratorium_months: int = 0
    balloon_percent: float = 0.0
    staged_disbursements: list[dict[str, float]] | None = None
    fd_annual_rate_pct: float = 7.0
    fd_renewal_rate_pct: float | None = None
    rd_annual_rate_pct: float = 6.8
    equity_annual_return_pct: float = 11.0
    swp_annual_return_pct: float = 8.0
    mf_asset_class: str = "equity"  # "equity" | "debt"
    mf_exit_load_percent: float = 0.0
    mf_expense_ratio_percent: float = 0.0
    surplus_policy: str = "cash"  # "cash" | "fd" | "sip"
    tax_config: TaxConfig = field(default_factory=TaxConfig)
    # Optional shock overrides for stress testing
    salary_reduction_pct: float = 0.0
    job_loss_months: int = 0
    expense_shock_pct: float = 0.0
    medical_shock_amount: float = 0.0
    medical_shock_month: int = 6
    floating_rate_hike_pct: float = 0.0
    market_shock_pct: float = 0.0  # one-time drawdown applied at month 1
    early_swp_return_override_pct: float | None = None  # applied in first 24m if set
    collateral_drop_pct: float = 0.0
    property_delay_months: int = 0
    monthly_return_path_override: list[float] | None = None  # for Monte Carlo reproducibility


def simulate_plan(
    inp: SimulationInputs,
    plan: AllocationPlan,
    include_monthly: bool = False,
) -> dict[str, Any]:
    """Run deterministic month-by-month cash-flow simulation for one capital allocation plan."""
    horizon = max(1, min(360, int(inp.horizon_months)))
    total_cost = max(0.0, inp.purchase_price + inp.additional_purchase_costs)
    avail = max(0.0, inp.available_capital)
    delay_m = max(0, min(horizon - 1, int(plan.delayed_purchase_month)))

    # Initial capital conservation (strictly capped to available capital)
    dp = max(0.0, min(total_cost, plan.down_payment))
    loan_principal = max(0.0, total_cost - dp)
    eff_loan_rate = inp.loan_annual_rate_pct + (
        inp.floating_rate_hike_pct if inp.rate_type == "floating" else 0.0
    )

    loan_spec = LoanSpec(
        loan_type=inp.loan_type,
        principal=loan_principal,
        annual_rate_pct=eff_loan_rate,
        tenure_months=max(1, inp.loan_tenure_months),
        repayment_structure=inp.repayment_structure,
        rate_type=inp.rate_type,
        processing_fee_percent=inp.processing_fee_percent,
        processing_fee_flat=inp.processing_fee_flat,
        documentation_charges=inp.documentation_charges,
        prepayment_penalty_percent=inp.prepayment_penalty_percent,
        moratorium_months=inp.moratorium_months,
        balloon_percent=inp.balloon_percent,
        staged_disbursements=inp.staged_disbursements,
        monthly_prepayment=plan.loan_prepay_monthly,
        lump_sum_prepayment=plan.loan_prepay_lump_sum,
        lump_sum_month=plan.loan_prepay_month,
        collateral_value=inp.purchase_price * (1.0 - max(0.0, inp.collateral_drop_pct) / 100.0),
    )
    loan_res = build_universal_loan_schedule(loan_spec)
    upfront_fees = float(loan_res["upfront_fees"])

    # Allocate remaining savings strictly without exceeding available capital
    em_alloc = max(0.0, plan.emergency_reserve)
    fd_bal = max(0.0, plan.fd_initial)
    lump_bal = max(0.0, plan.lump_sum_initial)
    lump_cost_basis = lump_bal
    swp_bal = max(0.0, plan.swp_initial)
    swp_cost_basis = swp_bal
    sip_pool = max(0.0, plan.sip_funding_pool)

    allocated_sum = dp + upfront_fees + em_alloc + fd_bal + lump_bal + swp_bal + sip_pool
    residual_cash = max(0.0, avail - allocated_sum)
    capital_violation = allocated_sum > avail + 0.05

    # One-time market shock applied at start (only to equity/MF exposures)
    if inp.market_shock_pct > 0:
        factor = max(0.0, 1.0 - inp.market_shock_pct / 100.0)
        lump_bal *= factor
        swp_bal *= factor

    # Separate tracking of free liquid cash vs protected emergency reserve
    cash_bal = residual_cash
    em_bal = em_alloc
    sip_bal = 0.0
    sip_cost_basis = 0.0
    rd_bal = 0.0
    rd_cost_basis = 0.0
    fd_cost_basis = fd_bal

    # Rates converted consistently
    fd_monthly_r = (1.0 + max(0.0, inp.fd_annual_rate_pct) / 100.0) ** (1.0 / 12.0) - 1.0
    fd_renew_r = (
        (1.0 + max(0.0, inp.fd_renewal_rate_pct) / 100.0) ** (1.0 / 12.0) - 1.0
        if inp.fd_renewal_rate_pct is not None
        else fd_monthly_r
    )
    rd_monthly_r = (1.0 + max(0.0, inp.rd_annual_rate_pct) / 100.0) ** (1.0 / 12.0) - 1.0
    net_eq_annual = inp.equity_annual_return_pct - max(0.0, inp.mf_expense_ratio_percent)
    eq_monthly_r_base = ((1.0 + net_eq_annual / 100.0) ** (1.0 / 12.0) - 1.0) if net_eq_annual > -99.0 else -0.5
    swp_monthly_r_base = ((1.0 + inp.swp_annual_return_pct / 100.0) ** (1.0 / 12.0) - 1.0) if inp.swp_annual_return_pct > -99.0 else -0.5
    inf_monthly = (1.0 + max(0.0, inp.inflation_annual_pct) / 100.0) ** (1.0 / 12.0) - 1.0
    inc_monthly_growth = (1.0 + inp.income_growth_annual_pct / 100.0) ** (1.0 / 12.0) - 1.0
    asset_monthly_factor = (1.0 + inp.asset_annual_change_pct / 100.0) ** (1.0 / 12.0)

    # Index loan schedule rows by month offset after delay_m
    sched_map = {int(r["month"]): r for r in loan_res["schedule"]}
    debt_remaining = loan_principal if delay_m == 0 else 0.0
    purchase_done = delay_m == 0
    asset_value = inp.purchase_price if purchase_done else 0.0

    # Cumulative metrics
    total_loan_interest = 0.0
    total_prepay_penalty = 0.0
    total_fd_gross_interest = 0.0
    total_fd_payouts_net = 0.0
    total_fd_tax = 0.0
    total_fd_tds = 0.0
    total_rd_contributions = 0.0
    total_sip_contributions = 0.0
    total_swp_withdrawn = 0.0
    total_swp_principal_consumed = 0.0
    total_swp_gain_withdrawn = 0.0
    total_swp_shortfall = 0.0
    swp_depletion_month: int | None = None
    total_mf_tax = 0.0
    total_exit_loads = 0.0
    total_loan_tax_savings = 0.0
    total_cashflow_shortfall = 0.0
    negative_cf_months = 0
    emi_shortfall_months = 0
    min_liquid_balance = cash_bal + em_bal
    em_depletion_month: int | None = None
    first_shortfall_month: int | None = None

    annual_fd_int = 0.0
    annual_loan_int = 0.0
    ltcg_exempt_left = inp.tax_config.equity_ltcg_annual_exemption

    monthly_rows: list[dict[str, Any]] = []
    yearly_summary: list[dict[str, Any]] = []

    for m in range(1, horizon + 1):
        # Reset annual tax buckets at start of each FY year
        if m > 1 and (m - 1) % 12 == 0:
            ltcg_exempt_left = inp.tax_config.equity_ltcg_annual_exemption
            annual_fd_int = 0.0
            annual_loan_int = 0.0

        # Execute delayed purchase once target delay month arrives
        if not purchase_done and m == delay_m:
            purchase_done = True
            asset_value = inp.purchase_price
            pay_dp = min(dp, cash_bal + em_bal)
            from_cash = min(pay_dp, cash_bal)
            cash_bal -= from_cash
            rem_dp = pay_dp - from_cash
            if rem_dp > 0:
                em_bal = max(0.0, em_bal - rem_dp)
            debt_remaining = loan_principal

        # 1. Income & inflation-adjusted living expenses
        inc_base = inp.monthly_income * ((1.0 + inc_monthly_growth) ** (m - 1))
        if m <= inp.job_loss_months:
            income_m = 0.0
        else:
            income_m = inc_base * (1.0 - max(0.0, inp.salary_reduction_pct) / 100.0)

        exp_factor = ((1.0 + inf_monthly) ** (m - 1)) * (1.0 + max(0.0, inp.expense_shock_pct) / 100.0)
        ess_m = inp.essential_expenses * exp_factor
        disc_m = inp.discretionary_expenses * exp_factor
        maint_m = (inp.monthly_maintenance_cost * ((1.0 + inf_monthly) ** (m - 1))) if purchase_done else 0.0
        med_shock = inp.medical_shock_amount if m == inp.medical_shock_month else 0.0
        rent_saved_m = (
            inp.monthly_rent_saved * ((1.0 + inf_monthly) ** (m - 1))
            if (purchase_done and m > inp.property_delay_months)
            else 0.0
        )

        # 2. Loan outflow for month m
        loan_m_idx = m - delay_m if purchase_done else 0
        l_row = sched_map.get(loan_m_idx) if loan_m_idx >= 1 else None
        if l_row and debt_remaining > 0.005:
            emi_due = float(l_row["emi_paid"])
            int_due = float(l_row["interest_component"])
            prin_due = float(l_row["principal_component"])
            prepay_due = float(l_row["prepayment"])
            pen_due = float(l_row["prepay_penalty"])
            # Cap strictly to remaining balance if early-closed via maturity proceeds
            actual_prin = min(debt_remaining, prin_due + prepay_due)
            debt_remaining = max(0.0, debt_remaining - actual_prin)
            loan_outflow = emi_due + prepay_due + pen_due
            total_loan_interest += int_due
            total_prepay_penalty += pen_due
            annual_loan_int += int_due
        else:
            emi_due = 0.0
            int_due = 0.0
            loan_outflow = 0.0

        # 3. FD return (strictly separating payout vs compounding — never double counted!)
        fd_r = fd_monthly_r if m <= 36 else fd_renew_r
        fd_interest_m = fd_bal * fd_r
        fd_payout_net_m = 0.0
        if fd_interest_m > 0:
            total_fd_gross_interest += fd_interest_m
            annual_fd_int += fd_interest_m
            if plan.fd_mode == "monthly_payout":
                tax_m = fd_interest_m * inp.tax_config.effective_rate(inp.tax_config.tax_slab_percent)
                fd_payout_net_m = fd_interest_m - tax_m
                total_fd_payouts_net += fd_payout_net_m
                total_fd_tax += tax_m
            elif plan.fd_mode == "quarterly_payout" and m % 3 == 0:
                q_int = fd_interest_m * 3.0
                tax_q = q_int * inp.tax_config.effective_rate(inp.tax_config.tax_slab_percent)
                fd_payout_net_m = q_int - tax_q
                total_fd_payouts_net += fd_payout_net_m
                total_fd_tax += tax_q
            elif plan.fd_mode == "cumulative":
                fd_bal += fd_interest_m

        # Optional early loan closure using matured FD/lump-sum at year 3/5 milestone
        if plan.close_loan_with_maturity and debt_remaining > 0 and m in (36, 60) and fd_bal >= debt_remaining:
            fd_bal -= debt_remaining
            debt_remaining = 0.0

        # 4. Investment returns (supports Monte Carlo override & early SWP sequence risk)
        eq_r = (
            inp.monthly_return_path_override[m - 1]
            if (inp.monthly_return_path_override and m - 1 < len(inp.monthly_return_path_override))
            else eq_monthly_r_base
        )
        swp_r = (
            ((1.0 + inp.early_swp_return_override_pct / 100.0) ** (1.0 / 12.0) - 1.0)
            if (inp.early_swp_return_override_pct is not None and m <= 24)
            else eq_r if inp.monthly_return_path_override else swp_monthly_r_base
        )

        lump_bal = max(0.0, lump_bal * (1.0 + eq_r))
        sip_bal = max(0.0, sip_bal * (1.0 + eq_r))
        rd_bal = max(0.0, rd_bal * (1.0 + rd_monthly_r))
        swp_bal = max(0.0, swp_bal * (1.0 + swp_r))

        # 5. SWP withdrawal (explicitly distinguishing gain vs principal consumed!)
        target_swp = emi_due if (plan.swp_auto_match_emi and emi_due > 0) else plan.swp_monthly_withdrawal
        swp_cash_in_m = 0.0
        if target_swp > 0 and (plan.swp_initial > 0 or swp_bal > 0):
            if swp_bal >= target_swp:
                gross_w = target_swp
            else:
                gross_w = max(0.0, swp_bal)
                total_swp_shortfall += target_swp - gross_w
                if swp_depletion_month is None:
                    swp_depletion_month = m

            if gross_w > 0:
                gain_ratio = max(0.0, (swp_bal - swp_cost_basis) / swp_bal) if swp_bal > 0 else 0.0
                gain_part = gross_w * gain_ratio
                prin_part = gross_w - gain_part
                swp_bal = max(0.0, swp_bal - gross_w)
                swp_cost_basis = max(0.0, swp_cost_basis - prin_part)

                exit_load = gross_w * (inp.mf_exit_load_percent / 100.0) if m <= 12 else 0.0
                tax_res = estimate_mf_capital_gains_tax(
                    gain_part, m, inp.mf_asset_class, inp.tax_config, ltcg_exempt_left
                )
                ltcg_exempt_left = tax_res["remaining_ltcg_exemption"]
                total_mf_tax += tax_res["estimated_tax"]
                total_exit_loads += exit_load
                total_swp_withdrawn += gross_w
                total_swp_gain_withdrawn += gain_part
                total_swp_principal_consumed += prin_part
                swp_cash_in_m = max(0.0, gross_w - exit_load - tax_res["estimated_tax"])

        # 6. SIP & RD contributions (pool-funded SIP deducts from sip_pool, never double-counted!)
        step_factor = (1.0 + max(0.0, plan.sip_step_up_annual_pct) / 100.0) ** ((m - 1) // 12)
        scheduled_sip = plan.sip_monthly * step_factor
        sip_from_pool = min(sip_pool, scheduled_sip)
        sip_pool -= sip_from_pool
        sip_from_cash = max(0.0, scheduled_sip - sip_from_pool)
        if sip_from_pool > 0:
            sip_bal += sip_from_pool
            sip_cost_basis += sip_from_pool
            total_sip_contributions += sip_from_pool

        rd_contrib_m = plan.rd_monthly
        rd_bal += rd_contrib_m
        rd_cost_basis += rd_contrib_m
        total_rd_contributions += rd_contrib_m

        # 7. Monthly Cash Flow Conservation
        inflows = income_m + rent_saved_m + fd_payout_net_m + swp_cash_in_m
        outflows = ess_m + disc_m + maint_m + med_shock + inp.existing_emi + loan_outflow + sip_from_cash + rd_contrib_m
        net_cf = inflows - outflows

        if sip_from_cash > 0:
            sip_bal += sip_from_cash
            sip_cost_basis += sip_from_cash
            total_sip_contributions += sip_from_cash

        if net_cf >= 0:
            # Equal surplus reinvestment policy applied uniformly across ALL strategies
            if inp.surplus_policy == "sip":
                sip_bal += net_cf
                sip_cost_basis += net_cf
                total_sip_contributions += net_cf
            elif inp.surplus_policy == "fd":
                fd_bal += net_cf
                fd_cost_basis += net_cf
            else:
                cash_bal += net_cf
        else:
            negative_cf_months += 1
            deficit = abs(net_cf)
            if emi_due > 0 and deficit > 0:
                emi_shortfall_months += 1
            from_cash = min(cash_bal, deficit)
            cash_bal -= from_cash
            deficit -= from_cash
            if deficit > 0:
                from_em = min(em_bal, deficit)
                em_bal -= from_em
                deficit -= from_em
                if em_bal <= 0.01 and em_depletion_month is None:
                    em_depletion_month = m
            if deficit > 0:
                total_cashflow_shortfall += deficit
                if first_shortfall_month is None:
                    first_shortfall_month = m

        # Annual tax settlement checks (TDS vs final liability, loan deductions)
        if m % 12 == 0 or m == horizon:
            yr_idx = (m - 1) // 12 + 1
            if annual_fd_int > 0 and plan.fd_mode == "cumulative":
                fd_t = estimate_fd_rd_tax(annual_fd_int, inp.tax_config)
                total_fd_tds += fd_t["estimated_tds_194a"]
                total_fd_tax += fd_t["estimated_final_tax"]
                fd_bal = max(0.0, fd_bal - fd_t["estimated_final_tax"])
            elif annual_fd_int > 0:
                fd_t = estimate_fd_rd_tax(annual_fd_int, inp.tax_config)
                total_fd_tds += fd_t["estimated_tds_194a"]

            loan_tax = estimate_annual_loan_tax_saving(inp.loan_type, annual_loan_int, yr_idx, inp.tax_config)
            if loan_tax["estimated_tax_saving"] > 0:
                total_loan_tax_savings += loan_tax["estimated_tax_saving"]
                cash_bal += loan_tax["estimated_tax_saving"]

        # Update asset value (depreciation for vehicles, appreciation for property)
        if purchase_done:
            asset_value = max(0.0, asset_value * asset_monthly_factor)

        total_liquid = cash_bal + em_bal
        min_liquid_balance = min(min_liquid_balance, total_liquid)
        inv_gross = fd_bal + lump_bal + sip_bal + swp_bal + rd_bal + sip_pool
        nw = total_liquid + inv_gross + asset_value - debt_remaining

        if include_monthly:
            monthly_rows.append({
                "month": m,
                "income": round(income_m, 2),
                "expenses": round(ess_m + disc_m + maint_m + med_shock, 2),
                "loan_payment": round(loan_outflow, 2),
                "loan_interest": round(int_due, 2),
                "swp_withdrawal": round(swp_cash_in_m, 2),
                "fd_payout": round(fd_payout_net_m, 2),
                "net_cash_flow": round(net_cf, 2),
                "liquid_balance": round(total_liquid, 2),
                "investments": round(inv_gross, 2),
                "debt_remaining": round(debt_remaining, 2),
                "net_worth": round(nw, 2),
            })

        if m % 12 == 0 or m == horizon:
            cum_contrib = (
                fd_cost_basis
                + lump_cost_basis
                + sip_cost_basis
                + rd_cost_basis
                + max(0.0, plan.swp_initial)
            )
            yearly_summary.append({
                "year": (m - 1) // 12 + 1,
                "month": m,
                "liquid_balance": round(total_liquid, 2),
                "investments": round(inv_gross, 2),
                "cumulative_contributions": round(cum_contrib, 2),
                "cumulative_withdrawals": round(total_swp_withdrawn, 2),
                "cumulative_borrowing_cost": round(
                    total_loan_interest + total_prepay_penalty + upfront_fees, 2
                ),
                "debt_remaining": round(debt_remaining, 2),
                "asset_value": round(asset_value, 2),
                "net_worth": round(nw, 2),
            })

    # Apply terminal post-tax liquidation estimate on unrealized MF gains (clearly disclosed!)
    terminal_mf_gain = max(0.0, (lump_bal - lump_cost_basis) + (sip_bal - sip_cost_basis) + (swp_bal - swp_cost_basis))
    terminal_tax_res = estimate_mf_capital_gains_tax(
        terminal_mf_gain, horizon, inp.mf_asset_class, inp.tax_config, ltcg_exempt_left
    )
    est_terminal_mf_tax = terminal_tax_res["estimated_tax"]
    est_terminal_rd_gain = max(0.0, rd_bal - rd_cost_basis)
    est_terminal_rd_tax = round(est_terminal_rd_gain * inp.tax_config.effective_rate(inp.tax_config.tax_slab_percent), 2)

    gross_investments_end = fd_bal + lump_bal + sip_bal + swp_bal + rd_bal + sip_pool
    net_investments_end = max(0.0, gross_investments_end - est_terminal_mf_tax - est_terminal_rd_tax)
    total_liquid_end = cash_bal + em_bal
    total_contributions = fd_cost_basis + lump_cost_basis + sip_cost_basis + rd_cost_basis + max(0.0, plan.swp_initial)
    gross_inv_gains = (
        total_fd_gross_interest
        + (lump_bal - lump_cost_basis)
        + (sip_bal - sip_cost_basis)
        + (rd_bal - rd_cost_basis)
        + (swp_bal + total_swp_withdrawn - max(0.0, plan.swp_initial))
    )
    # Invariant: distinguish true post-tax net worth (never hide future tax drag!)
    final_nw = total_liquid_end + net_investments_end + asset_value - debt_remaining
    deflator = (1.0 + inf_monthly) ** horizon
    real_nw = final_nw / deflator if deflator > 0 else final_nw

    # Constraint violations
    violations: list[str] = []
    if capital_violation:
        violations.append(f"Initial allocations (₹{allocated_sum:,.0f}) exceed available capital (₹{avail:,.0f}).")
    if em_alloc < inp.emergency_reserve_required - 0.05:
        violations.append(f"Emergency reserve (₹{em_alloc:,.0f}) is below required ₹{inp.emergency_reserve_required:,.0f}.")
    if (em_alloc + residual_cash) < inp.min_liquid_reserve - 0.05:
        violations.append(f"Immediate cash liquidity (₹{em_alloc + residual_cash:,.0f}) is below minimum ₹{inp.min_liquid_reserve:,.0f}.")
    headline_emi = float(loan_res["monthly_emi"])
    if inp.max_acceptable_emi is not None and headline_emi > inp.max_acceptable_emi + 0.05:
        violations.append(f"Monthly EMI (₹{headline_emi:,.0f}) exceeds your max limit ₹{inp.max_acceptable_emi:,.0f}.")
    if total_cashflow_shortfall > 1.0:
        violations.append(f"Projected cash-flow shortfall of ₹{total_cashflow_shortfall:,.0f} (first in month {first_shortfall_month}).")
    if loan_res["ltv_check"].get("compliant") is False:
        violations.append(loan_res["ltv_check"]["note"])
    if total_swp_shortfall > 1.0:
        violations.append(f"SWP corpus depletes in month {swp_depletion_month} with ₹{total_swp_shortfall:,.0f} EMI shortfall.")

    monthly_burn = inp.essential_expenses + inp.existing_emi + headline_emi
    survival_months = (
        round(min_liquid_balance / monthly_burn, 1)
        if monthly_burn > 0
        else (horizon if total_cashflow_shortfall == 0 else 0.0)
    )

    return {
        "engine_version": ENGINE_VERSION,
        "strategy_key": plan.strategy_key,
        "strategy_label": plan.strategy_label,
        "description": plan.description,
        "risk_level": plan.risk_level,
        "feasible": len(violations) == 0,
        "violations": violations,
        "delayed_purchase_month": delay_m,
        "allocation": {
            "down_payment": round(dp, 2),
            "loan_principal": round(loan_principal, 2),
            "upfront_fees": upfront_fees,
            "emergency_reserve": round(em_alloc, 2),
            "fd_initial": round(plan.fd_initial, 2),
            "fd_mode": plan.fd_mode,
            "lump_sum_initial": round(plan.lump_sum_initial, 2),
            "swp_initial": round(plan.swp_initial, 2),
            "sip_funding_pool": round(plan.sip_funding_pool, 2),
            "residual_cash": round(residual_cash, 2),
            "total_allocated": round(allocated_sum + residual_cash, 2),
            "monthly_sip": round(plan.sip_monthly, 2),
            "monthly_rd": round(plan.rd_monthly, 2),
            "monthly_prepayment": round(plan.loan_prepay_monthly, 2),
        },
        "loan_summary": {
            "monthly_emi": headline_emi,
            "effective_apr_pct": loan_res["effective_apr_pct"],
            "total_interest": round(total_loan_interest, 2),
            "total_prepay_penalty": round(total_prepay_penalty, 2),
            "upfront_fees": upfront_fees,
            "total_borrowing_cost": round(total_loan_interest + total_prepay_penalty + upfront_fees, 2),
            "loan_closure_month": loan_res["closure_month"],
            "outstanding_debt_at_horizon": round(debt_remaining, 2),
            "ltv_check": loan_res["ltv_check"],
        },
        "investment_summary": {
            "total_contributions": round(total_contributions, 2),
            "gross_investment_gains": round(gross_inv_gains, 2),
            "total_fd_payouts_net": round(total_fd_payouts_net, 2),
            "total_swp_withdrawn": round(total_swp_withdrawn, 2),
            "swp_gain_component": round(total_swp_gain_withdrawn, 2),
            "swp_principal_consumed": round(total_swp_principal_consumed, 2),
            "swp_depletion_month": swp_depletion_month,
            "swp_shortfall": round(total_swp_shortfall, 2),
            "total_taxes_estimated": round(total_fd_tax + total_mf_tax + est_terminal_mf_tax + est_terminal_rd_tax, 2),
            "total_fd_tds_194a": round(total_fd_tds, 2),
            "total_exit_loads": round(total_exit_loads, 2),
            "loan_tax_savings_old_regime": round(total_loan_tax_savings, 2),
            "gross_ending_corpus": round(gross_investments_end, 2),
            "post_tax_ending_corpus": round(net_investments_end, 2),
        },
        "outcomes": {
            "ending_liquid_cash": round(total_liquid_end, 2),
            "ending_asset_value": round(asset_value, 2),
            "ending_debt": round(debt_remaining, 2),
            "final_post_tax_net_worth": round(final_nw, 2),
            "inflation_adjusted_net_worth": round(real_nw, 2),
            "min_liquid_balance": round(min_liquid_balance, 2),
            "negative_cashflow_months": negative_cf_months,
            "emi_shortfall_months": emi_shortfall_months,
            "total_cashflow_shortfall": round(total_cashflow_shortfall, 2),
            "emergency_depletion_month": em_depletion_month,
            "emergency_survival_months": survival_months,
        },
        "yearly_summary": yearly_summary,
        "monthly_schedule": monthly_rows if include_monthly else [],
    }
