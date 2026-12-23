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
