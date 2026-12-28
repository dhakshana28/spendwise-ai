"""Extended deterministic Indian personal-finance planning engines.

Integrates directly into existing SpendWise AI modules (no duplicate standalone systems):
- Step-up SIP (percentage & fixed INR annual step-up + normal SIP comparison)
- STP (Systematic Transfer Plan between source & destination portfolios)
- FD Laddering (multi-rung maturity calendar + reinvestment rate)
- Bond Yield & Risk simulation (exact YTM via bisection + risk disclosures)
- Government Small Savings Schemes (versioned rules + eligibility + overrides)
- DICGC Deposit Insurance exposure (aggregated by bank name, excludes cash/MF/bonds)
- Auto-Sweep FD idle-money simulation
- Flat-rate vs Reducing-Balance / Lender Offer comparison with true APR
- Credit Card Debt payoff analyser (minimum-due trap vs fixed vs extra payment)
- Retirement Planning & Child Future / Education Goal Planning
"""

from __future__ import annotations

import math
from typing import Any

from app.config.india_financial_rules import CONFIG_VERSION, DICGC_CONFIG, GOVT_SCHEMES
from app.financial_engine.investments import calculate_fd, calculate_sip
from app.financial_engine.loans import calculate_emi
from app.utils.money import paise_to_float, round_inr


def _solve_effective_apr(principal: float, cashflows: list[tuple[int, float]]) -> float:
    """Solve annualized effective APR (%) via bisection from dated monthly cash outflows."""
    if principal <= 0 or not cashflows:
        return 0.0
    total_out = sum(cf for _, cf in cashflows)
    if total_out <= principal:
        return 0.0

    lo, hi = 0.0, 0.25  # monthly rate 0% to 25% (~1355% annualized)
    for _ in range(80):
        mid = (lo + hi) / 2.0
        npv = sum(cf / ((1.0 + mid) ** m) for m, cf in cashflows)
        if npv > principal:
            lo = mid
        else:
            hi = mid
    monthly_r = (lo + hi) / 2.0
    eff_annual = ((1.0 + monthly_r) ** 12 - 1.0) * 100.0
    return round(eff_annual, 2)


def calculate_step_up_sip(
    monthly_investment: float,
    expected_annual_return: float,
    tenure_months: int,
    annual_step_up_percent: float = 0.0,
    annual_step_up_amount: float = 0.0,
    inflation_rate: float = 0.0,
    monthly_surplus: float | None = None,
) -> dict[str, Any]:
    """Compare Step-up SIP (% OR fixed ₹ annual increase) against regular constant SIP."""
    if annual_step_up_percent > 0 and annual_step_up_amount > 0:
        raise ValueError("Choose either annual percentage step-up OR fixed rupee step-up, not both.")
    base_res = calculate_sip(
        monthly_investment=monthly_investment,
        expected_annual_return=expected_annual_return,
        tenure_months=tenure_months,
        timing="end",
        annual_step_up_percent=0.0,
        inflation_rate=inflation_rate,
    )

    r_ann = expected_annual_return / 100.0
    i = (1.0 + r_ann) ** (1.0 / 12.0) - 1.0 if r_ann != 0 else 0.0
    balance = 0.0
    total_invested = 0.0
    current_m = float(monthly_investment)
    peak_monthly = current_m
    yearly: list[dict[str, Any]] = []

    for month in range(1, tenure_months + 1):
        if month > 1 and (month - 1) % 12 == 0:
            if annual_step_up_percent > 0:
                current_m *= 1.0 + annual_step_up_percent / 100.0
            elif annual_step_up_amount > 0:
                current_m += annual_step_up_amount
        peak_monthly = max(peak_monthly, current_m)
        balance = balance * (1.0 + i) + current_m
        total_invested += current_m
        if month % 12 == 0 or month == tenure_months:
            yearly.append({
                "year": math.ceil(month / 12),
                "month": month,
                "monthly_sip": float(round_inr(current_m)),
                "total_invested": float(round_inr(total_invested)),
                "projected_value": float(round_inr(balance)),
                "estimated_gain": float(round_inr(balance - total_invested)),
            })

    years = tenure_months / 12.0
    inf = inflation_rate / 100.0
    real_val = balance / ((1.0 + inf) ** years) if inf > 0 else balance
    affordable = None
    if monthly_surplus is not None and monthly_surplus > 0:
        affordable = peak_monthly <= monthly_surplus

    return {
        "mode": "percent" if annual_step_up_percent > 0 else ("fixed_amount" if annual_step_up_amount > 0 else "flat"),
        "starting_monthly_sip": float(round_inr(monthly_investment)),
        "final_monthly_sip": float(round_inr(peak_monthly)),
        "expected_annual_return": expected_annual_return,
        "tenure_months": tenure_months,
        "step_up_total_invested": float(round_inr(total_invested)),
        "step_up_estimated_gains": float(round_inr(balance - total_invested)),
        "step_up_projected_value": float(round_inr(balance)),
        "step_up_inflation_adjusted_value": float(round_inr(real_val)),
        "normal_sip_total_invested": base_res["total_invested"],
        "normal_sip_estimated_gains": base_res["estimated_returns"],
        "normal_sip_projected_value": base_res["projected_value"],
        "extra_wealth_vs_normal_sip": float(round_inr(balance - base_res["projected_value"])),
        "extra_contribution_vs_normal_sip": float(round_inr(total_invested - base_res["total_invested"])),
        "affordable_at_peak": affordable,
        "yearly_comparison": yearly,
        "disclaimer": "Step-up SIP projections are market-linked estimates, not guaranteed returns.",
    }


def calculate_stp(
    source_initial_corpus: float,
    transfer_amount: float,
    source_annual_return: float,
    destination_annual_return: float,
    tenure_months: int,
    frequency: str = "monthly",
    exit_load_percent: float = 0.0,
    estimated_tax_rate_on_gain_pct: float = 0.0,
) -> dict[str, Any]:
    """Systematic Transfer Plan moving capital from source fund to destination fund.

    Transferred funds are NEVER counted as fresh income or new external contributions.
    """
    step = 3 if frequency == "quarterly" else 1
    r_src = (1.0 + source_annual_return / 100.0) ** (1.0 / 12.0) - 1.0 if source_annual_return != 0 else 0.0
    r_dst = (1.0 + destination_annual_return / 100.0) ** (1.0 / 12.0) - 1.0 if destination_annual_return != 0 else 0.0

    src_bal = float(source_initial_corpus)
    src_cost = float(source_initial_corpus)
    dst_bal = 0.0
    total_transferred = 0.0
    total_exit_load = 0.0
    total_tax = 0.0
    exhausted_month: int | None = None
    schedule: list[dict[str, Any]] = []

    for month in range(1, tenure_months + 1):
        src_bal = max(0.0, src_bal * (1.0 + r_src))
        dst_bal = max(0.0, dst_bal * (1.0 + r_dst))
        moved = 0.0
        load = 0.0
        tax = 0.0
        if (month - 1) % step == 0 and src_bal > 0:
            gross_move = min(transfer_amount, src_bal)
            if gross_move < transfer_amount and exhausted_month is None:
                exhausted_month = month
            gain_ratio = max(0.0, (src_bal - src_cost) / src_bal) if src_bal > 0 else 0.0
            gain_part = gross_move * gain_ratio
            cost_part = gross_move - gain_part
            load = gross_move * (exit_load_percent / 100.0)
            tax = gain_part * (estimated_tax_rate_on_gain_pct / 100.0)
            net_move = max(0.0, gross_move - load - tax)
            src_bal -= gross_move
            src_cost = max(0.0, src_cost - cost_part)
            dst_bal += net_move
            moved = net_move
            total_transferred += net_move
            total_exit_load += load
            total_tax += tax
            if src_bal <= 0.01 and exhausted_month is None:
                exhausted_month = month

        if month % 3 == 0 or month == tenure_months or month == 1:
            schedule.append({
                "month": month,
                "source_balance": float(round_inr(src_bal)),
                "destination_balance": float(round_inr(dst_bal)),
                "transferred_this_month": float(round_inr(moved)),
                "combined_value": float(round_inr(src_bal + dst_bal)),
            })

    combined = src_bal + dst_bal
    return {
        "source_initial_corpus": float(round_inr(source_initial_corpus)),
        "transfer_amount": float(round_inr(transfer_amount)),
        "frequency": frequency,
        "tenure_months": tenure_months,
        "total_net_transferred": float(round_inr(total_transferred)),
        "total_exit_loads": float(round_inr(total_exit_load)),
        "total_estimated_tax_on_transfers": float(round_inr(total_tax)),
        "ending_source_balance": float(round_inr(src_bal)),
        "ending_destination_balance": float(round_inr(dst_bal)),
        "combined_ending_value": float(round_inr(combined)),
        "net_investment_gain": float(round_inr(combined - source_initial_corpus)),
        "source_exhausted_month": exhausted_month,
        "income_note": "STP transfers move existing money between funds — they are NOT fresh income.",
        "schedule": schedule,
        "disclaimer": "STP projections are market-linked estimates; actual exit loads and tax rules vary by fund & holding period.",
    }


def calculate_fd_ladder(
    total_amount: float,
    rungs: list[dict[str, float]],
    compounding: str = "quarterly",
    tax_slab_percent: float = 0.0,
    reinvest_rate_pct: float | None = None,
    horizon_months: int | None = None,
) -> dict[str, Any]:
    """Build an FD ladder maturity calendar across multiple tenures with optional reinvestment."""
    if not rungs:
        raise ValueError("Provide at least one FD ladder rung.")
    total_weight = sum(float(r.get("amount", 0.0)) for r in rungs)
    if total_weight <= 0:
        raise ValueError("Total FD ladder allocation must exceed ₹0.")
    if total_weight > total_amount + 0.01:
        raise ValueError(
            f"Sum of ladder rungs (₹{total_weight:,.0f}) exceeds available amount (₹{total_amount:,.0f})."
        )

    max_tenure = max(int(r["tenure_months"]) for r in rungs)
    eff_horizon = max(max_tenure, horizon_months or max_tenure)
    calendar: list[dict[str, Any]] = []
    tot_gross_int = 0.0
    tot_net_mat = 0.0

    for idx, rung in enumerate(rungs, start=1):
        amt = float(rung["amount"])
        rate = float(rung["annual_interest_rate"])
        ten = int(rung["tenure_months"])
        base_fd = calculate_fd(
            principal=amt,
            annual_interest_rate=rate,
            tenure_months=ten,
            compounding=compounding,
            payout="cumulative",
            tax_slab_percent=tax_slab_percent,
        )
        reinvest_months = max(0, eff_horizon - ten)
        reinvest_net = base_fd["net_maturity_amount"]
        reinvest_gain = 0.0
        if reinvest_months > 0 and reinvest_rate_pct is not None and reinvest_rate_pct > 0:
            re_fd = calculate_fd(
                principal=base_fd["net_maturity_amount"],
                annual_interest_rate=reinvest_rate_pct,
                tenure_months=reinvest_months,
                compounding=compounding,
                payout="cumulative",
                tax_slab_percent=tax_slab_percent,
            )
            reinvest_net = re_fd["net_maturity_amount"]
            reinvest_gain = re_fd["net_interest"]

        tot_gross_int += base_fd["gross_interest"]
        tot_net_mat += reinvest_net
        calendar.append({
            "rung": idx,
            "principal": float(round_inr(amt)),
            "tenure_months": ten,
            "annual_interest_rate": rate,
            "gross_interest": base_fd["gross_interest"],
            "net_maturity_at_rung_end": base_fd["net_maturity_amount"],
            "reinvested_months": reinvest_months,
            "reinvestment_rate_pct": reinvest_rate_pct if reinvest_months > 0 else None,
            "reinvestment_net_gain": float(round_inr(reinvest_gain)),
            "ending_value_at_horizon": float(round_inr(reinvest_net)),
        })

    unallocated = max(0.0, total_amount - total_weight)
    return {
        "total_amount": float(round_inr(total_amount)),
        "allocated_amount": float(round_inr(total_weight)),
        "unallocated_cash": float(round_inr(unallocated)),
        "horizon_months": eff_horizon,
        "total_initial_gross_interest": float(round_inr(tot_gross_int)),
        "total_ending_post_tax_value": float(round_inr(tot_net_mat + unallocated)),
        "maturity_calendar": sorted(calendar, key=lambda x: x["tenure_months"]),
        "disclaimer": "Reinvestment rates are assumed estimates; actual renewal rates depend on prevailing bank offers.",
    }


def calculate_bond(
    face_value: float,
    purchase_price: float,
    coupon_rate_pct: float,
    years_to_maturity: float,
    payout_frequency: str = "yearly",
    tax_slab_percent: float = 0.0,
    credit_rating: str = "AAA",
) -> dict[str, Any]:
    """Simulate a fixed-income bond with exact Yield to Maturity (YTM) via bisection."""
    if purchase_price <= 0 or face_value <= 0 or years_to_maturity <= 0:
        raise ValueError("Face value, purchase price, and years to maturity must exceed zero.")
    freq = 2 if payout_frequency == "half_yearly" else (4 if payout_frequency == "quarterly" else 1)
    n_periods = max(1, round(years_to_maturity * freq))
    annual_coupon = face_value * (coupon_rate_pct / 100.0)
    period_coupon = annual_coupon / freq
    current_yield = (annual_coupon / purchase_price) * 100.0 if purchase_price > 0 else 0.0

    # Bisection YTM
    lo, hi = -0.05, 0.50
    for _ in range(90):
        mid = (lo + hi) / 2.0
        if mid <= -0.99:
            break
        pv = sum(period_coupon / ((1.0 + mid) ** t) for t in range(1, n_periods + 1)) + face_value / ((1.0 + mid) ** n_periods)
        if pv > purchase_price:
            lo = mid
        else:
            hi = mid
    ytm_pct = ((lo + hi) / 2.0) * freq * 100.0

    gross_total_coupons = period_coupon * n_periods
    tax_on_coupons = gross_total_coupons * (tax_slab_percent / 100.0)
    capital_diff = face_value - purchase_price
    net_total_return = gross_total_coupons - tax_on_coupons + capital_diff

    return {
        "face_value": float(round_inr(face_value)),
        "purchase_price": float(round_inr(purchase_price)),
        "coupon_rate_pct": coupon_rate_pct,
        "payout_frequency": payout_frequency,
        "years_to_maturity": years_to_maturity,
        "credit_rating_label": credit_rating,
        "annual_coupon_income": float(round_inr(annual_coupon)),
        "current_yield_pct": round(current_yield, 2),
        "yield_to_maturity_pct": round(ytm_pct, 2),
        "gross_coupon_total": float(round_inr(gross_total_coupons)),
        "estimated_coupon_tax": float(round_inr(tax_on_coupons)),
        "capital_gain_or_loss_at_maturity": float(round_inr(capital_diff)),
        "estimated_net_total_return": float(round_inr(net_total_return)),
        "risk_disclosures": [
            "Credit risk: Even high credit ratings (e.g. AAA) are NOT guarantees against issuer default.",
            "Interest-rate risk: Market value of the bond drops if prevailing interest rates rise before maturity.",
            "Liquidity risk: Secondary market buyers may be scarce, forcing sales at a discount before maturity.",
        ],
        "disclaimer": "Educational simulation only — SpendWise AI does not recommend specific securities.",
    }


def calculate_govt_scheme(
    scheme_code: str,
    amount: float,
    tenure_months: int | None = None,
    annual_interest_rate_override: float | None = None,
    holder_age: int | None = None,
    girl_child_age: int | None = None,
    tax_slab_percent: float = 0.0,
) -> dict[str, Any]:
    """Calculate maturity/payout for Indian Government Small Savings Schemes using versioned config."""
    scheme = GOVT_SCHEMES.get(scheme_code.lower())
    if not scheme:
        raise ValueError(f"Unsupported scheme code: {scheme_code}")
    rate = float(annual_interest_rate_override) if annual_interest_rate_override is not None else float(scheme["annual_interest_rate_pct"])
    tenure = int(tenure_months or scheme["default_tenure_months"])

    warnings: list[str] = []
    if scheme_code == "scss" and holder_age is not None and holder_age < 60:
        warnings.append("SCSS generally requires age 60+ (55+ retired civilian / 50+ retired defence).")
    if scheme_code == "ssy" and girl_child_age is not None and girl_child_age > 10:
        warnings.append("SSY accounts can only be opened for a girl child below age 10.")

    min_dep = scheme.get("min_deposit")
    if min_dep is not None and amount < min_dep:
        raise ValueError(f"{scheme['name']} requires a minimum deposit of ₹{min_dep:,.0f}.")
    max_ann = scheme.get("max_annual_deposit")
    if max_ann is not None and amount > max_ann:
        warnings.append(f"Annual deposit exceeds the scheme ceiling of ₹{max_ann:,.0f}/year.")
    max_tot = scheme.get("max_total_balance")
    if max_tot is not None and amount > max_tot:
        warnings.append(f"Deposit exceeds the individual maximum balance limit of ₹{max_tot:,.0f}.")

    if scheme_code in {"ppf", "ssy"}:
        # Annual contribution compounding (for SSY deposits run for first 15 years, matures at 21 years)
        years = max(1, round(tenure / 12))
        deposit_years = min(years, int(scheme.get("deposit_years", years)))
        bal = 0.0
        invested = 0.0
        r = rate / 100.0
        for y in range(1, years + 1):
            if y <= deposit_years:
                bal += amount
                invested += amount
            bal *= 1.0 + r
        maturity = bal
        gross_int = maturity - invested
        periodic_payout = 0.0
    elif scheme_code == "po_rd":
        from app.financial_engine.investments import calculate_rd

        rd = calculate_rd(monthly_deposit=amount, annual_interest_rate=rate, tenure_months=tenure, compounding="quarterly", tax_slab_percent=tax_slab_percent)
        invested = rd["total_deposits"]
        gross_int = rd["gross_interest"]
        maturity = rd["gross_maturity_amount"]
        periodic_payout = 0.0
    else:
        fd = calculate_fd(
            principal=amount,
            annual_interest_rate=rate,
            tenure_months=tenure,
            compounding=scheme["compounding"],
            payout=scheme["payout"],
            tax_slab_percent=tax_slab_percent,
        )
        invested = amount
        gross_int = fd["gross_interest"]
        maturity = fd["gross_maturity_amount"]
        periodic_payout = fd["periodic_net_payout"]

    return {
        "scheme_code": scheme["code"],
        "scheme_name": scheme["name"],
        "config_version": CONFIG_VERSION,
        "effective_date": scheme["effective_date"],
        "last_verified_date": scheme["last_verified_date"],
        "official_source": scheme["official_source"],
        "rate_used_pct": rate,
        "rate_is_override": annual_interest_rate_override is not None,
        "tenure_months": tenure,
        "total_invested": float(round_inr(invested)),
        "gross_interest": float(round_inr(gross_int)),
        "gross_maturity_amount": float(round_inr(maturity)),
        "periodic_net_payout": float(round_inr(periodic_payout)),
        "eligibility": scheme["eligibility"],
        "lock_in_note": scheme["lock_in_note"],
        "tax_note": scheme["tax_note"],
        "warnings": warnings,
        "disclaimer": "Verify current quarterly notified government rates before investing.",
    }


def analyze_dicgc_exposure(
    accounts: list[dict[str, Any]],
    assets: list[dict[str, Any]] | None = None,
    accrued_interest_by_bank: dict[str, float] | None = None,
    limit_override: float | None = None,
) -> dict[str, Any]:
    """Aggregate eligible deposits by normalized bank name under DICGC rules.

    NEVER treats each account/branch as a separate ₹5L limit.
    Excludes cash in hand, mutual funds, stocks, corporate bonds, gold & PPF.
    """
    limit = float(limit_override) if limit_override is not None else float(DICGC_CONFIG["limit_per_bank_per_capacity"])
    accrued_map = {k.strip().lower(): max(0.0, float(v)) for k, v in (accrued_interest_by_bank or {}).items()}
    bank_totals: dict[str, dict[str, Any]] = {}
    excluded_total = 0.0

    # Deduplicate by account/asset id so nothing is double-counted
    seen_acc_ids: set[str] = set()
    seen_ast_ids: set[str] = set()

    for acc in accounts:
        if acc.get("status") == "archived":
            continue
        acc_id = str(acc.get("id") or "")
        if acc_id and acc_id in seen_acc_ids:
            continue
        if acc_id:
            seen_acc_ids.add(acc_id)
        is_wallet = bool(acc.get("is_wallet")) or acc.get("account_type") == "cash_wallet"
        if "current_balance_paise" in acc and acc["current_balance_paise"] is not None:
            bal = max(0.0, paise_to_float(int(acc["current_balance_paise"])))
        else:
            bal = max(0.0, float(acc.get("current_balance", 0.0)))
        if is_wallet:
            excluded_total += bal
            continue
        raw_bank = str(acc.get("bank_name") or "Unknown Bank").strip()
        cap = str(acc.get("ownership_capacity") or "individual").strip().lower()
        key = f"{' '.join(raw_bank.lower().split())}::{cap}"
        entry = bank_totals.setdefault(
            key,
            {
                "bank_name": raw_bank,
                "ownership_capacity": cap,
                "account_count": 0,
                "principal": 0.0,
                "fd_deposits": 0.0,
                "accrued_interest": 0.0,
            },
        )
        entry["account_count"] += 1
        entry["principal"] += bal

    for ast in (assets or []):
        ast_id = str(ast.get("id") or "")
        if ast_id and ast_id in seen_ast_ids:
            continue
        if ast_id:
            seen_ast_ids.add(ast_id)
        cat = str(ast.get("category") or "")
        if "current_value_paise" in ast and ast["current_value_paise"] is not None:
            val = max(0.0, paise_to_float(int(ast["current_value_paise"])))
        else:
            val = max(0.0, float(ast.get("current_value", 0.0)))
        if cat in {"fixed_deposit", "recurring_deposit"}:
            bank_hint = str(ast.get("bank_name") or ast.get("notes") or ast.get("name") or "Bank Deposit").strip()
            cap = str(ast.get("ownership_capacity") or "individual").strip().lower()
            key = f"{' '.join(bank_hint.lower().split())}::{cap}"
            entry = bank_totals.setdefault(
                key,
                {
                    "bank_name": bank_hint,
                    "ownership_capacity": cap,
                    "account_count": 0,
                    "principal": 0.0,
                    "fd_deposits": 0.0,
                    "accrued_interest": 0.0,
                },
            )
            entry["fd_deposits"] += val
        else:
            excluded_total += val

    banks_report: list[dict[str, Any]] = []
    tot_eligible = 0.0
    tot_insured = 0.0
    tot_excess = 0.0
    for key, e in bank_totals.items():
        bank_only_key = key.split("::", 1)[0]
        accrued = accrued_map.get(key, accrued_map.get(bank_only_key, 0.0))
        e["accrued_interest"] = accrued
        elig = e["principal"] + e["fd_deposits"] + accrued
        insured = min(elig, limit)
        excess = max(0.0, elig - limit)
        tot_eligible += elig
        tot_insured += insured
        tot_excess += excess
        banks_report.append({
            "bank_name": e["bank_name"],
            "ownership_capacity": e["ownership_capacity"],
            "account_count": e["account_count"],
            "bank_account_balance": float(round_inr(e["principal"])),
            "fd_rd_balance": float(round_inr(e["fd_deposits"])),
            "accrued_interest": float(round_inr(accrued)),
            "eligible_deposit_amount": float(round_inr(elig)),
            "insured_amount": float(round_inr(insured)),
            "uninsured_excess_amount": float(round_inr(excess)),
            "status": "above_limit" if excess > 0 else "within_limit",
        })

    return {
        "config_version": CONFIG_VERSION,
        "effective_date": DICGC_CONFIG["effective_date"],
        "last_verified_date": DICGC_CONFIG["last_verified_date"],
        "official_source": DICGC_CONFIG["official_source"],
        "insurance_limit_per_bank": float(round_inr(limit)),
        "total_eligible_deposits": float(round_inr(tot_eligible)),
        "total_insured_amount": float(round_inr(tot_insured)),
        "total_uninsured_excess": float(round_inr(tot_excess)),
        "excluded_non_deposit_assets_and_cash": float(round_inr(excluded_total)),
        "banks": sorted(banks_report, key=lambda x: x["uninsured_excess_amount"], reverse=True),
        "rule_summary": DICGC_CONFIG["rule_summary"],
        "disclaimer": (
            "Cash in hand, mutual funds, stocks, corporate bonds, and PPF are excluded from DICGC cover. "
            "Confirm bank-level aggregation if deposits share the same right and capacity."
        ),
    }


def simulate_auto_sweep(
    savings_balance: float,
    threshold_amount: float,
    savings_rate_pct: float,
    fd_rate_pct: float,
    tenure_months: int = 12,
    reverse_sweep_amount: float = 0.0,
    premature_penalty_pct: float = 1.0,
    tax_slab_percent: float = 0.0,
) -> dict[str, Any]:
    """Simulate idle-money Auto-Sweep FD without executing real bank transactions."""
    if savings_balance < 0 or threshold_amount < 0:
        raise ValueError("Balances and thresholds cannot be negative.")
    sweep_amt = max(0.0, savings_balance - threshold_amount)
    retained_liq = min(savings_balance, threshold_amount)

    t_yrs = tenure_months / 12.0
    tax_mult = 1.0 - (tax_slab_percent / 100.0)
    base_int_gross = sweep_amt * (savings_rate_pct / 100.0) * t_yrs
    fd_res = (
        calculate_fd(sweep_amt, fd_rate_pct, tenure_months, compounding="quarterly", payout="cumulative", tax_slab_percent=tax_slab_percent)
        if sweep_amt > 0
        else {"gross_interest": 0.0, "net_interest": 0.0}
    )

    rev_used = min(reverse_sweep_amount, sweep_amt)
    penalty_cost = rev_used * (premature_penalty_pct / 100.0) * (t_yrs / 2.0)
    extra_gross = fd_res["gross_interest"] - base_int_gross - penalty_cost
    extra_net = fd_res["net_interest"] - (base_int_gross * tax_mult) - penalty_cost

    return {
        "savings_balance": float(round_inr(savings_balance)),
        "threshold_amount": float(round_inr(threshold_amount)),
        "immediate_savings_retained": float(round_inr(retained_liq)),
        "potential_sweep_amount": float(round_inr(sweep_amt)),
        "reverse_sweep_simulated": float(round_inr(rev_used)),
        "estimated_savings_interest_on_sweep": float(round_inr(base_int_gross)),
        "estimated_fd_gross_interest": float(round_inr(fd_res["gross_interest"])),
        "estimated_reverse_sweep_penalty": float(round_inr(penalty_cost)),
        "estimated_additional_gross_interest": float(round_inr(extra_gross)),
        "estimated_additional_post_tax_interest": float(round_inr(extra_net)),
        "disclaimer": "Auto-sweep simulation only — no bank funds are moved automatically.",
    }


def compare_flat_vs_reducing(
    principal: float,
    annual_rate_pct: float,
    tenure_months: int,
    processing_fee_percent: float = 0.0,
    processing_fee_flat: float = 0.0,
) -> dict[str, Any]:
    """Side-by-side comparison of Flat Interest vs Reducing-Balance loan with true APR."""
    p = float(principal)
    fee = p * (processing_fee_percent / 100.0) + processing_fee_flat
    years = tenure_months / 12.0

    # Reducing balance
    red_emi = float(calculate_emi(p, annual_rate_pct, tenure_months))
    red_total = red_emi * tenure_months
    red_interest = red_total - p
    red_apr = _solve_effective_apr(p - fee, [(m, red_emi) for m in range(1, tenure_months + 1)])

    # Flat rate
    flat_interest = p * (annual_rate_pct / 100.0) * years
    flat_total = p + flat_interest
    flat_emi = flat_total / tenure_months
    flat_apr = _solve_effective_apr(p - fee, [(m, flat_emi) for m in range(1, tenure_months + 1)])

    return {
        "principal": float(round_inr(p)),
        "stated_rate_pct": annual_rate_pct,
        "tenure_months": tenure_months,
        "processing_fee": float(round_inr(fee)),
        "reducing_balance": {
            "monthly_emi": float(round_inr(red_emi)),
            "total_interest": float(round_inr(red_interest)),
            "total_repayment": float(round_inr(red_total + fee)),
            "effective_apr_pct": red_apr,
        },
        "flat_rate": {
            "monthly_emi": float(round_inr(flat_emi)),
            "total_interest": float(round_inr(flat_interest)),
            "total_repayment": float(round_inr(flat_total + fee)),
            "effective_apr_pct": flat_apr,
        },
        "extra_cost_of_flat_rate": float(round_inr(flat_interest - red_interest)),
        "disclaimer": "Effective APR reflects interest plus upfront processing fees from dated cash flows.",
    }


def analyze_credit_card_payoff(
    outstanding_balance: float,
    monthly_interest_rate_pct: float,
    minimum_due_percent: float = 5.0,
    minimum_due_floor: float = 200.0,
    fixed_monthly_payment: float = 0.0,
    extra_monthly_payment: float = 0.0,
) -> dict[str, Any]:
    """Compare minimum-due trap vs fixed/accelerated credit card repayment."""
    if outstanding_balance <= 0:
        raise ValueError("Outstanding balance must exceed ₹0.")
    r = monthly_interest_rate_pct / 100.0
    max_months = 240

    def _sim(strategy: str) -> dict[str, Any]:
        bal = float(outstanding_balance)
        tot_int = 0.0
        months = 0
        while bal > 0.5 and months < max_months:
            months += 1
            interest = bal * r
            bal += interest
            tot_int += interest
            if strategy == "min_due":
                pay = max(minimum_due_floor, bal * (minimum_due_percent / 100.0))
            else:
                pay = fixed_monthly_payment + extra_monthly_payment
            if pay <= interest + 0.01 and bal > pay:
                return {"months": None, "total_interest": None, "paid_off": False, "warning": "Monthly payment does not cover monthly interest — debt keeps growing."}
            bal -= min(pay, bal)
        return {
            "months": months if bal <= 0.5 else None,
            "total_interest": float(round_inr(tot_int)),
            "paid_off": bal <= 0.5,
            "warning": None if bal <= 0.5 else f"Not cleared within {max_months} months under this payment rule.",
        }

    min_res = _sim("min_due")
    fixed_res = _sim("fixed") if (fixed_monthly_payment + extra_monthly_payment) > 0 else None
    saved = None
    if fixed_res and fixed_res["paid_off"] and min_res["total_interest"] is not None:
        saved = float(round_inr(min_res["total_interest"] - fixed_res["total_interest"]))

    return {
        "outstanding_balance": float(round_inr(outstanding_balance)),
        "monthly_interest_rate_pct": monthly_interest_rate_pct,
        "annualized_interest_pct": round(((1.0 + r) ** 12 - 1.0) * 100.0, 2),
        "minimum_due_plan": min_res,
        "fixed_payment_plan": fixed_res,
        "estimated_interest_saved": saved,
        "disclaimer": "Card terms vary by issuer; grace periods, GST on interest, and late fees are excluded unless added manually.",
    }


def calculate_retirement_plan(
    current_age: int,
    retirement_age: int,
    life_expectancy: int,
    current_monthly_expenses: float,
    existing_savings: float = 0.0,
    expected_inflation_pct: float = 6.0,
    pre_retirement_return_pct: float = 10.0,
    post_retirement_return_pct: float = 7.0,
    monthly_pension_today: float = 0.0,
    employment_type: str = "salaried",
    expected_salary_growth_pct: float = 0.0,
) -> dict[str, Any]:
    """Calculate inflation-adjusted retirement corpus, monthly SIP, simple explanation & depletion."""
    if retirement_age <= current_age:
        raise ValueError("Retirement age must be greater than current age.")
    if life_expectancy <= retirement_age:
        raise ValueError("Life expectancy must be greater than retirement age.")

    yrs_to_ret = retirement_age - current_age
    ret_yrs = life_expectancy - retirement_age
    inf = expected_inflation_pct / 100.0
    pre_r = pre_retirement_return_pct / 100.0
    post_r = post_retirement_return_pct / 100.0

    net_monthly_today = max(0.0, current_monthly_expenses - monthly_pension_today)
    monthly_exp_at_ret = net_monthly_today * ((1.0 + inf) ** yrs_to_ret)
    annual_exp_at_ret = monthly_exp_at_ret * 12.0

    # PV of inflation-indexed retirement annuity (real rate)
    real_post = ((1.0 + post_r) / (1.0 + inf)) - 1.0
    if abs(real_post) < 1e-6:
        required_corpus = annual_exp_at_ret * ret_yrs
    else:
        required_corpus = annual_exp_at_ret * (1.0 - (1.0 + real_post) ** (-ret_yrs)) / real_post * (1.0 + real_post)

    fv_existing = existing_savings * ((1.0 + pre_r) ** yrs_to_ret)
    shortfall = max(0.0, required_corpus - fv_existing)

    # Required monthly SIP
    months_to_ret = yrs_to_ret * 12
    i_pre = (1.0 + pre_r) ** (1.0 / 12.0) - 1.0 if pre_r != 0 else 0.0
    if shortfall <= 0:
        req_monthly = 0.0
    elif i_pre == 0:
        req_monthly = shortfall / months_to_ret
    else:
        req_monthly = shortfall * i_pre / (((1.0 + i_pre) ** months_to_ret) - 1.0)

    # Post-retirement adverse stress (-2% lower post-retirement return)
    def _depletion_age(post_rate: float) -> int | None:
        bal = required_corpus
        w = monthly_exp_at_ret
        rm = (1.0 + post_rate) ** (1.0 / 12.0) - 1.0 if post_rate != 0 else 0.0
        im = (1.0 + inf) ** (1.0 / 12.0) - 1.0 if inf != 0 else 0.0
        for m in range(1, ret_yrs * 12 + 1):
            bal = bal * (1.0 + rm) - w
            w *= 1.0 + im
            if bal <= 0:
                return retirement_age + math.ceil(m / 12)
        return None

    # Exact year-wise accumulation + post-retirement drawdown schedule
    yearly_timeline: list[dict[str, Any]] = []
    acc_bal = float(existing_savings)
    cum_contrib = float(existing_savings)
    for yr in range(1, yrs_to_ret + 1):
        yr_contrib = 0.0
        for _ in range(12):
            acc_bal = acc_bal * (1.0 + i_pre) + req_monthly
            yr_contrib += req_monthly
        cum_contrib += yr_contrib
        yearly_timeline.append({
            "year": yr,
            "age": current_age + yr,
            "phase": "accumulation",
            "total_contributions": float(round_inr(cum_contrib)),
            "annual_withdrawal": 0.0,
            "ending_balance": float(round_inr(acc_bal)),
            "monthly_expense": float(round_inr(current_monthly_expenses * ((1.0 + inf) ** yr))),
        })

    draw_bal = required_corpus
    draw_w = monthly_exp_at_ret
    rm_base = (1.0 + post_r) ** (1.0 / 12.0) - 1.0 if post_r != 0 else 0.0
    im_base = (1.0 + inf) ** (1.0 / 12.0) - 1.0 if inf != 0 else 0.0
    for yr in range(1, ret_yrs + 1):
        yr_wd = 0.0
        for _ in range(12):
            draw_bal = max(0.0, draw_bal * (1.0 + rm_base))
            actual_w = min(draw_bal, draw_w)
            draw_bal -= actual_w
            yr_wd += actual_w
            draw_w *= 1.0 + im_base
        yearly_timeline.append({
            "year": yrs_to_ret + yr,
            "age": retirement_age + yr,
            "phase": "retirement",
            "total_contributions": float(round_inr(cum_contrib)),
            "annual_withdrawal": float(round_inr(yr_wd)),
            "ending_balance": float(round_inr(draw_bal)),
            "monthly_expense": float(round_inr(draw_w)),
        })

    return {
        "employment_type": employment_type,
        "expected_salary_growth_pct": expected_salary_growth_pct,
        "current_age": current_age,
        "retirement_age": retirement_age,
        "life_expectancy": life_expectancy,
        "years_to_retirement": yrs_to_ret,
        "retirement_duration_years": ret_yrs,
        "monthly_expense_at_retirement": float(round_inr(monthly_exp_at_ret)),
        "required_retirement_corpus": float(round_inr(required_corpus)),
        "projected_existing_savings": float(round_inr(fv_existing)),
        "corpus_shortfall": float(round_inr(shortfall)),
        "required_monthly_investment": float(round_inr(req_monthly)),
        "base_depletion_age": _depletion_age(post_r),
        "adverse_depletion_age_minus_2pct": _depletion_age(max(-0.20, post_r - 0.02)),
        "yearly_timeline": yearly_timeline,
        "plain_explanation": (
            f"Based on your current expenses (₹{current_monthly_expenses:,.0f}/month) and "
            f"{expected_inflation_pct:.1f}% inflation, your monthly living expenses may rise to about "
            f"₹{monthly_exp_at_ret:,.0f}/month by age {retirement_age}. You may need a corpus near "
            f"₹{required_corpus:,.0f}, requiring about ₹{req_monthly:,.0f}/month from today."
        ),
        "disclaimer": "Retirement projections depend heavily on inflation, longevity, and market returns (not guaranteed).",
    }


def calculate_child_goal_plan(
    child_current_age: int,
    goal_target_age: int,
    current_estimated_cost: float,
    existing_savings: float = 0.0,
    expected_inflation_pct: float = 8.0,
    expected_return_pct: float = 10.0,
    monthly_capacity: float | None = None,
    goal_category: str = "college_education",
    risk_preference: str = "moderate",
) -> dict[str, Any]:
    """Inflation-adjusted child future / education goal plan with eligible option comparison."""
    if goal_target_age <= child_current_age:
        raise ValueError("Goal target age must be greater than child's current age.")
    years = goal_target_age - child_current_age
    months = years * 12
    inf = expected_inflation_pct / 100.0
    ret = expected_return_pct / 100.0
    future_cost = current_estimated_cost * ((1.0 + inf) ** years)
    fv_existing = existing_savings * ((1.0 + ret) ** years)
    gap = max(0.0, future_cost - fv_existing)
    i = (1.0 + ret) ** (1.0 / 12.0) - 1.0 if ret != 0 else 0.0
    req_monthly = 0.0 if gap <= 0 else (gap / months if i == 0 else gap * i / (((1.0 + i) ** months) - 1.0))

    capacity_shortfall = None
    if monthly_capacity is not None:
        capacity_shortfall = float(round_inr(max(0.0, req_monthly - monthly_capacity)))

    ssy_eligible = child_current_age < 10
    eligible_options = [
        {
            "option": "Fixed Deposit (FD)",
            "eligible": True,
            "reason": "Flexible tenure matches short or long goal dates; lower inflation-beating potential over 10+ years.",
        },
        {
            "option": "Recurring Deposit (RD)",
            "eligible": True,
            "reason": "Predictable monthly savings for 1–10 year goals; interest taxed at slab.",
        },
        {
            "option": "Equity Mutual Fund SIP",
            "eligible": years >= 5 and risk_preference != "conservative",
            "reason": (
                "Strong long-term growth potential for 5+ year horizons (market-linked, not guaranteed)."
                if years >= 5 and risk_preference != "conservative"
                else "Unsuitable for short (<5 yr) or conservative goals due to market volatility."
            ),
        },
        {
            "option": "PPF (Public Provident Fund)",
            "eligible": years >= 15,
            "reason": (
                "15-year lock-in fits distant goals with tax-free compounding under Old Regime."
                if years >= 15
                else f"Ineligible for exact {years}-year maturity due to 15-year lock-in."
            ),
        },
        {
            "option": "Sukanya Samriddhi Yojana (SSY)",
            "eligible": ssy_eligible and years >= 8,
            "reason": (
                "Eligible if opened for a girl child below age 10 (education withdrawal up to 50% at age 18)."
                if ssy_eligible and years >= 8
                else "Only available when opening for a girl child below age 10 for long-term goals."
            ),
        },
    ]

    # Exact year-wise accumulation schedule for child goal
    yearly_timeline: list[dict[str, Any]] = []
    bal = float(existing_savings)
    cum_contrib = float(existing_savings)
    for yr in range(1, years + 1):
        for _ in range(12):
            bal = bal * (1.0 + i) + req_monthly
            cum_contrib += req_monthly
        yearly_timeline.append({
            "year": yr,
            "child_age": child_current_age + yr,
            "total_contributions": float(round_inr(cum_contrib)),
            "projected_value": float(round_inr(bal)),
            "inflated_goal_cost": float(round_inr(current_estimated_cost * ((1.0 + inf) ** yr))),
        })

    return {
        "goal_category": goal_category,
        "risk_preference": risk_preference,
        "years_remaining": years,
        "inflation_adjusted_cost": float(round_inr(future_cost)),
        "projected_existing_savings": float(round_inr(fv_existing)),
        "funding_gap": float(round_inr(gap)),
        "required_monthly_investment": float(round_inr(req_monthly)),
        "monthly_capacity_shortfall": capacity_shortfall,
        "eligible_options": eligible_options,
        "yearly_timeline": yearly_timeline,
        "disclaimer": "Education inflation and market returns are estimates, not guaranteed outcomes.",
    }
