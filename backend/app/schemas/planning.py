"""Schemas for loans, investments, goals, optimisation, stress tests, AI & notifications."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.common import APIModel
from app.utils.dates import parse_date_flexible

LoanType = Literal["home", "vehicle", "personal", "education", "custom"]
CompoundingFreq = Literal["monthly", "quarterly", "half_yearly", "yearly"]
PayoutFreq = Literal["cumulative", "monthly", "quarterly", "half_yearly", "yearly"]
GoalPriority = Literal["high", "medium", "low"]


class LoanCalculateRequest(APIModel):
    loan_type: LoanType = "vehicle"
    purchase_amount: float = Field(gt=0, le=100_000_000_000)
    down_payment: float = Field(default=0, ge=0, le=100_000_000_000)
    annual_interest_rate: float = Field(ge=0, le=60)
    tenure_months: int = Field(ge=1, le=600)
    processing_fee_percent: float = Field(default=0, ge=0, le=15)
    processing_fee_flat: float = Field(default=0, ge=0, le=10_000_000)
    interest_type: Literal["fixed", "floating"] = "fixed"
    existing_emi: float = Field(default=0, ge=0, le=100_000_000)
    monthly_prepayment: float = Field(default=0, ge=0, le=100_000_000)
    lump_sum_prepayment: float = Field(default=0, ge=0, le=100_000_000_000)
    prepayment_month: int = Field(default=12, ge=1, le=600)
    prepayment_mode: Literal["reduce_tenure", "reduce_emi"] = "reduce_tenure"

    @model_validator(mode="after")
    def validate_down_payment(self):
        if self.down_payment >= self.purchase_amount:
            raise ValueError("Down payment must be strictly less than purchase amount.")
        principal = self.purchase_amount - self.down_payment
        if self.lump_sum_prepayment > principal:
            raise ValueError("Lump-sum prepayment cannot exceed loan principal.")
        return self


class LoanSaveRequest(LoanCalculateRequest):
    name: str = Field(min_length=1, max_length=120)
    start_date: str | None = None
    notes: str | None = Field(default=None, max_length=300)


class LoanPrepaymentRequest(APIModel):
    principal: float = Field(gt=0, le=100_000_000_000)
    annual_interest_rate: float = Field(ge=0, le=60)
    tenure_months: int = Field(ge=1, le=600)
    monthly_extra: float = Field(default=0, ge=0, le=100_000_000)
    lump_sum_amount: float = Field(default=0, ge=0, le=100_000_000_000)
    lump_sum_month: int = Field(default=12, ge=1, le=600)
    mode: Literal["reduce_tenure", "reduce_emi"] = "reduce_tenure"

    @model_validator(mode="after")
    def validate_prepay(self):
        if self.lump_sum_amount > self.principal:
            raise ValueError("Lump-sum prepayment cannot exceed loan principal.")
        return self


class LoanAffordabilityRequest(APIModel):
    proposed_emi: float = Field(ge=0, le=100_000_000)
    proposed_principal: float = Field(default=0, ge=0, le=100_000_000_000)
    down_payment: float = Field(default=0, ge=0, le=100_000_000_000)
    # Optional overrides when user wants to run a what-if without altering profile
    monthly_income_override: float | None = Field(default=None, ge=0, le=1_000_000_000)
    monthly_expenses_override: float | None = Field(default=None, ge=0, le=1_000_000_000)
    existing_emi_override: float | None = Field(default=None, ge=0, le=100_000_000)
    other_commitments: float = Field(default=0, ge=0, le=100_000_000)
    comfort_emi_ratio_pct: float = Field(default=35.0, ge=5, le=80)
    caution_emi_ratio_pct: float = Field(default=50.0, ge=10, le=90)

    @model_validator(mode="after")
    def validate_ratios(self):
        if self.comfort_emi_ratio_pct > self.caution_emi_ratio_pct:
            raise ValueError("Comfort EMI ratio cannot exceed caution EMI ratio.")
        return self


class FDRequest(APIModel):
    principal: float = Field(gt=0, le=100_000_000_000)
    annual_interest_rate: float = Field(ge=0, le=40)
    tenure_months: int = Field(ge=1, le=600)
    compounding: CompoundingFreq = "quarterly"
    payout: PayoutFreq = "cumulative"
    tax_slab_percent: float = Field(default=0, ge=0, le=50)
    premature_penalty_percent: float = Field(default=1.0, ge=0, le=10)


class RDRequest(APIModel):
    monthly_deposit: float = Field(gt=0, le=100_000_000)
    annual_interest_rate: float = Field(ge=0, le=40)
    tenure_months: int = Field(ge=1, le=600)
    compounding: CompoundingFreq = "quarterly"
    timing: Literal["beginning", "end"] = "beginning"
    tax_slab_percent: float = Field(default=0, ge=0, le=50)


class SIPRequest(APIModel):
    monthly_investment: float = Field(gt=0, le=100_000_000)
    expected_annual_return: float = Field(ge=-50, le=60)
    tenure_months: int = Field(ge=1, le=600)
    timing: Literal["beginning", "end"] = "end"
    annual_step_up_percent: float = Field(default=0, ge=0, le=50)
    inflation_rate: float = Field(default=0, ge=0, le=30)


class SWPRequest(APIModel):
    initial_corpus: float = Field(gt=0, le=100_000_000_000)
    monthly_withdrawal: float = Field(gt=0, le=100_000_000)
    expected_annual_return: float = Field(ge=-50, le=60)
    tenure_months: int = Field(ge=1, le=600)
    annual_withdrawal_increase_percent: float = Field(default=0, ge=0, le=30)


class LumpSumRequest(APIModel):
    principal: float = Field(gt=0, le=100_000_000_000)
    tenure_years: float = Field(gt=0, le=60)
    conservative_return: float = Field(default=6.5, ge=-50, le=60)
    moderate_return: float = Field(default=10.5, ge=-50, le=60)
    optimistic_return: float = Field(default=14.0, ge=-50, le=60)
    inflation_rate: float = Field(default=6.0, ge=0, le=30)


class GoalCreate(APIModel):
    name: str = Field(min_length=1, max_length=120)
    goal_type: Literal[
        "car",
        "house",
        "education",
        "marriage",
        "retirement",
        "travel",
        "emergency_fund",
        "other",
    ] = "other"
    target_amount: float = Field(gt=0, le=100_000_000_000)
    existing_savings: float = Field(default=0, ge=0, le=100_000_000_000)
    target_date: str = Field(min_length=8, max_length=32)
    expected_inflation: float = Field(default=6.0, ge=0, le=30)
    expected_return: float = Field(default=8.0, ge=0, le=40)
    priority: GoalPriority = "medium"
    protect_as_emergency_fund: bool = False
    notes: str | None = Field(default=None, max_length=300)

    @field_validator("target_date")
    @classmethod
    def check_target_date(cls, value: str) -> str:
        return parse_date_flexible(value).isoformat()


class GoalUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    target_amount: float | None = Field(default=None, gt=0, le=100_000_000_000)
    existing_savings: float | None = Field(default=None, ge=0, le=100_000_000_000)
    target_date: str | None = None
    expected_inflation: float | None = Field(default=None, ge=0, le=30)
    expected_return: float | None = Field(default=None, ge=0, le=40)
    priority: GoalPriority | None = None
    protect_as_emergency_fund: bool | None = None
    notes: str | None = Field(default=None, max_length=300)

    @field_validator("target_date")
    @classmethod
    def check_opt_target_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return parse_date_flexible(value).isoformat()


class OptimisationRequest(APIModel):
    purchase_name: str = Field(default="Planned Purchase", min_length=1, max_length=120)
    purchase_cost: float = Field(gt=0, le=100_000_000_000)
    available_capital: float | None = Field(default=None, ge=0, le=100_000_000_000)
    monthly_income: float | None = Field(default=None, ge=0, le=1_000_000_000)
    monthly_expenses: float | None = Field(default=None, ge=0, le=1_000_000_000)
    existing_emi: float | None = Field(default=None, ge=0, le=100_000_000)
    emergency_reserve_required: float | None = Field(default=None, ge=0, le=100_000_000_000)
    min_liquid_reserve: float = Field(default=0, ge=0, le=100_000_000_000)
    max_acceptable_emi: float | None = Field(default=None, gt=0, le=100_000_000)
    loan_annual_interest_rate: float = Field(default=9.0, ge=0, le=50)
    loan_tenure_months: int = Field(default=60, ge=6, le=360)
    fd_annual_rate: float = Field(default=7.0, ge=0, le=30)
    sip_expected_return: float = Field(default=11.0, ge=-30, le=40)
    swp_expected_return: float = Field(default=8.0, ge=-30, le=40)
    tax_slab_percent: float = Field(default=0.0, ge=0, le=50)
    horizon_months: int | None = Field(default=None, ge=6, le=360)
    asset_depreciation_annual_pct: float = Field(default=0.0, ge=0, le=40)
    monthly_prepayment_budget: float = Field(default=0.0, ge=0, le=100_000_000)
    preference: Literal[
        "lowest_borrowing_cost",
        "lowest_monthly_emi",
        "maximum_liquidity",
        "highest_net_worth",
        "lower_risk",
        "balanced",
    ] = "balanced"
    save_scenario: bool = True


class StressTestRequest(APIModel):
    name: str = Field(default="Custom Stress Scenario", min_length=1, max_length=120)
    duration_months: int = Field(default=12, ge=1, le=120)
    salary_reduction_percent: float = Field(default=0, ge=0, le=100)
    job_loss_months: int = Field(default=0, ge=0, le=60)
    expense_increase_percent: float = Field(default=0, ge=0, le=200)
    inflation_increase_percent: float = Field(default=0, ge=0, le=40)
    medical_emergency_amount: float = Field(default=0, ge=0, le=100_000_000)
    medical_emergency_month: int = Field(default=1, ge=1, le=120)
    market_loss_percent: float = Field(default=0, ge=0, le=90)
    floating_rate_increase_pct: float = Field(default=0, ge=0, le=20)
    fd_premature_withdrawal_amount: float = Field(default=0, ge=0, le=100_000_000_000)
    fd_penalty_percent: float = Field(default=1.0, ge=0, le=10)
    swp_monthly_withdrawal: float = Field(default=0, ge=0, le=100_000_000)
    swp_initial_corpus: float = Field(default=0, ge=0, le=100_000_000_000)
    swp_expected_return: float = Field(default=7.0, ge=-50, le=40)
    # Optional explicit baseline overrides (defaults to user's actual DB figures)
    monthly_income_override: float | None = Field(default=None, ge=0, le=1_000_000_000)
    monthly_expenses_override: float | None = Field(default=None, ge=0, le=1_000_000_000)
    monthly_emi_override: float | None = Field(default=None, ge=0, le=100_000_000)
    emergency_fund_override: float | None = Field(default=None, ge=0, le=100_000_000_000)
    investment_corpus_override: float | None = Field(default=None, ge=0, le=100_000_000_000)
    loan_principal_override: float | None = Field(default=None, ge=0, le=100_000_000_000)
    loan_rate_override: float | None = Field(default=None, ge=0, le=50)
    loan_tenure_override: int | None = Field(default=None, ge=1, le=600)
    save_result: bool = True


class AssistantMessageRequest(APIModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, max_length=80)
    include_financial_context: bool = True
    consent_confirmed: bool = False

    @field_validator("message")
    @classmethod
    def non_blank_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Please enter a message before sending.")
        return cleaned


class StepUpSIPRequest(APIModel):
    monthly_investment: float = Field(gt=0, le=100_000_000)
    expected_annual_return: float = Field(ge=-50, le=60)
    tenure_months: int = Field(ge=1, le=600)
    annual_step_up_percent: float = Field(default=0, ge=0, le=50)
    annual_step_up_amount: float = Field(default=0, ge=0, le=10_000_000)
    inflation_rate: float = Field(default=0, ge=0, le=30)
    monthly_surplus: float | None = Field(default=None, ge=0, le=1_000_000_000)

    @model_validator(mode="after")
    def validate_single_step_mode(self):
        if self.annual_step_up_percent > 0 and self.annual_step_up_amount > 0:
            raise ValueError("Choose either annual % step-up OR fixed ₹ step-up, not both.")
        return self


class STPRequest(APIModel):
    source_initial_corpus: float = Field(gt=0, le=100_000_000_000)
    transfer_amount: float = Field(gt=0, le=100_000_000)
    source_annual_return: float = Field(ge=-50, le=40)
    destination_annual_return: float = Field(ge=-50, le=60)
    tenure_months: int = Field(ge=1, le=600)
    frequency: Literal["monthly", "quarterly"] = "monthly"
    exit_load_percent: float = Field(default=0, ge=0, le=10)
    estimated_tax_rate_on_gain_pct: float = Field(default=0, ge=0, le=50)


class FDLadderRung(APIModel):
    amount: float = Field(gt=0, le=100_000_000_000)
    annual_interest_rate: float = Field(ge=0, le=40)
    tenure_months: int = Field(ge=1, le=600)


class FDLadderRequest(APIModel):
    total_amount: float = Field(gt=0, le=100_000_000_000)
    rungs: list[FDLadderRung] = Field(min_length=1, max_length=12)
    compounding: CompoundingFreq = "quarterly"
    tax_slab_percent: float = Field(default=0, ge=0, le=50)
    reinvest_rate_pct: float | None = Field(default=None, ge=0, le=40)
    horizon_months: int | None = Field(default=None, ge=1, le=600)


class BondRequest(APIModel):
    face_value: float = Field(gt=0, le=100_000_000_000)
    purchase_price: float = Field(gt=0, le=100_000_000_000)
    coupon_rate_pct: float = Field(ge=0, le=40)
    years_to_maturity: float = Field(gt=0, le=50)
    payout_frequency: Literal["yearly", "half_yearly", "quarterly"] = "yearly"
    tax_slab_percent: float = Field(default=0, ge=0, le=50)
    credit_rating: str = Field(default="AAA", max_length=20)


class GovtSchemeRequest(APIModel):
    scheme_code: Literal["ppf", "po_rd", "po_td_1y", "po_td_5y", "kvp", "nsc", "ssy", "scss", "pomis"]
    amount: float = Field(gt=0, le=100_000_000_000)
    tenure_months: int | None = Field(default=None, ge=1, le=600)
    annual_interest_rate_override: float | None = Field(default=None, ge=0, le=25)
    holder_age: int | None = Field(default=None, ge=1, le=120)
    girl_child_age: int | None = Field(default=None, ge=0, le=25)
    tax_slab_percent: float = Field(default=0, ge=0, le=50)


class DicgcRequest(APIModel):
    accrued_interest_by_bank: dict[str, float] = Field(default_factory=dict)
    limit_override: float | None = Field(default=None, gt=0, le=100_000_000)


class AutoSweepRequest(APIModel):
    savings_balance: float = Field(ge=0, le=100_000_000_000)
    threshold_amount: float = Field(ge=0, le=100_000_000_000)
    savings_rate_pct: float = Field(default=3.0, ge=0, le=15)
    fd_rate_pct: float = Field(default=7.0, ge=0, le=25)
    tenure_months: int = Field(default=12, ge=1, le=120)
    reverse_sweep_amount: float = Field(default=0, ge=0, le=100_000_000_000)
    premature_penalty_pct: float = Field(default=1.0, ge=0, le=10)
    tax_slab_percent: float = Field(default=0, ge=0, le=50)


class FlatVsReducingRequest(APIModel):
    principal: float = Field(gt=0, le=100_000_000_000)
    annual_rate_pct: float = Field(ge=0, le=60)
    tenure_months: int = Field(ge=1, le=600)
    processing_fee_percent: float = Field(default=0, ge=0, le=15)
    processing_fee_flat: float = Field(default=0, ge=0, le=10_000_000)


class CreditCardPayoffRequest(APIModel):
    outstanding_balance: float = Field(gt=0, le=100_000_000)
    monthly_interest_rate_pct: float = Field(default=3.5, ge=0, le=10)
    minimum_due_percent: float = Field(default=5.0, gt=0, le=50)
    minimum_due_floor: float = Field(default=200.0, ge=0, le=50_000)
    fixed_monthly_payment: float = Field(default=0, ge=0, le=100_000_000)
    extra_monthly_payment: float = Field(default=0, ge=0, le=100_000_000)


class RetirementPlanRequest(APIModel):
    current_age: int = Field(ge=18, le=90)
    retirement_age: int = Field(ge=19, le=95)
    life_expectancy: int = Field(ge=20, le=115)
    current_monthly_expenses: float = Field(gt=0, le=100_000_000)
    existing_savings: float = Field(default=0, ge=0, le=100_000_000_000)
    expected_inflation_pct: float = Field(default=6.0, ge=0, le=20)
    pre_retirement_return_pct: float = Field(default=10.0, ge=-30, le=40)
    post_retirement_return_pct: float = Field(default=7.0, ge=-30, le=30)
    monthly_pension_today: float = Field(default=0, ge=0, le=100_000_000)
    employment_type: Literal["salaried", "self_employed", "irregular", "other"] = "salaried"
    expected_salary_growth_pct: float = Field(default=0.0, ge=-20, le=30)

    @model_validator(mode="after")
    def validate_ages(self):
        if self.retirement_age <= self.current_age:
            raise ValueError("Retirement age must be greater than current age.")
        if self.life_expectancy <= self.retirement_age:
            raise ValueError("Life expectancy must be greater than retirement age.")
        return self


class ChildGoalPlanRequest(APIModel):
    child_current_age: int = Field(ge=0, le=25)
    goal_target_age: int = Field(ge=1, le=40)
    current_estimated_cost: float = Field(gt=0, le=100_000_000_000)
    existing_savings: float = Field(default=0, ge=0, le=100_000_000_000)
    expected_inflation_pct: float = Field(default=8.0, ge=0, le=25)
    expected_return_pct: float = Field(default=10.0, ge=-30, le=40)
    monthly_capacity: float | None = Field(default=None, ge=0, le=100_000_000)
    goal_category: Literal["school_education", "college_education", "higher_studies", "marriage", "custom"] = "college_education"
    risk_preference: Literal["conservative", "moderate", "aggressive"] = "moderate"

    @model_validator(mode="after")
    def validate_child_ages(self):
        if self.goal_target_age <= self.child_current_age:
            raise ValueError("Goal target age must be greater than child's current age.")
        return self
