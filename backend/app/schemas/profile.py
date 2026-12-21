"""Core financial profile, auth status, settings, and system schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import APIModel

EmploymentType = Literal["salaried", "self_employed", "irregular", "student", "retired", "other"]
IncomeFrequency = Literal["monthly", "biweekly", "weekly", "quarterly", "irregular"]
RiskTolerance = Literal["conservative", "moderate", "aggressive"]


class FinancialProfilePayload(APIModel):
    full_name: str = Field(min_length=1, max_length=120)
    age: int | None = Field(default=None, ge=16, le=105)
    employment_type: EmploymentType = "salaried"
    monthly_take_home_salary: float = Field(default=0, ge=0, le=1_000_000_000)
    additional_monthly_income: float = Field(default=0, ge=0, le=1_000_000_000)
    income_frequency: IncomeFrequency = "monthly"
    monthly_living_expenses_estimate: float = Field(default=0, ge=0, le=1_000_000_000)
    existing_obligations_estimate: float = Field(default=0, ge=0, le=1_000_000_000)
    financial_goals_summary: list[str] = Field(default_factory=list, max_length=15)
    risk_tolerance: RiskTolerance = "moderate"
    preferred_emergency_months: int = Field(default=6, ge=1, le=24)
    currency: str = Field(default="INR", min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, value: str) -> str:
        return value.upper()


class FinancialProfileResponse(FinancialProfilePayload):
    id: str
    user_id: str
    data_source: str = "profile_estimate"
    note: str = (
        "Profile estimates are kept separate from recorded bank transactions "
        "to avoid double counting."
    )
    created_at: str
    updated_at: str


class SettingsPayload(APIModel):
    theme_mode: Literal["system", "light", "dark"] = "system"
    currency: str = Field(default="INR", min_length=3, max_length=3)
    date_format: Literal["dd/MM/yyyy", "yyyy-MM-dd", "dd MMM yyyy"] = "dd MMM yyyy"
    notifications_enabled: bool = True
    emi_reminders: bool = True
    fd_maturity_reminders: bool = True
    sip_reminders: bool = True
    goal_reminders: bool = True
    unusual_spending_alerts: bool = True
    emergency_fund_warnings: bool = True
    ai_data_consent: bool = False
    ai_include_transaction_summaries: bool = False

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, value: str) -> str:
        return value.upper()


class SettingsResponse(SettingsPayload):
    id: str
    user_id: str
    created_at: str
    updated_at: str


class AuthMeResponse(APIModel):
    uid: str
    email: str | None = None
    email_verified: bool
    auth_provider: str
    has_profile: bool
    has_consent_for_ai: bool
