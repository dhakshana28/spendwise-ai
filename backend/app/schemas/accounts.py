"""Schemas for bank accounts, cash wallets, transfers, transactions, categories, assets & liabilities."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.common import APIModel
from app.utils.dates import parse_date_flexible

AccountType = Literal[
    "savings",
    "current",
    "salary",
    "overdraft",
    "nro_nre",
    "cash_wallet",
    "other",
]
AccountStatus = Literal["active", "archived"]

TransactionType = Literal[
    "income",
    "expense",
    "loan_principal",
    "loan_interest",
    "investment_contribution",
    "investment_withdrawal",
    "refund",
    "transfer_in",
    "transfer_out",
]
PaymentMethod = Literal[
    "upi",
    "neft_rtgs_imps",
    "debit_card",
    "credit_card",
    "cash",
    "net_banking",
    "auto_debit",
    "cheque",
    "other",
]
DataSource = Literal["manual", "statement_import", "transfer", "reconciliation", "goal_allocation"]


class AccountCreate(APIModel):
    bank_name: str = Field(min_length=1, max_length=100)
    nickname: str = Field(min_length=1, max_length=80)
    account_type: AccountType = "savings"
    account_number: str | None = Field(default=None, max_length=32)
    opening_balance: float = Field(default=0, ge=-1_000_000_000, le=10_000_000_000)
    overdraft_limit: float = Field(default=0, ge=0, le=100_000_000)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    include_in_planning: bool = True
    is_primary: bool = False
    notes: str | None = Field(default=None, max_length=300)

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, value: str) -> str:
        return value.upper()


class AccountUpdate(APIModel):
    bank_name: str | None = Field(default=None, min_length=1, max_length=100)
    nickname: str | None = Field(default=None, min_length=1, max_length=80)
    account_type: AccountType | None = None
    account_number: str | None = Field(default=None, max_length=32)
    overdraft_limit: float | None = Field(default=None, ge=0, le=100_000_000)
    include_in_planning: bool | None = None
    is_primary: bool | None = None
    status: AccountStatus | None = None
    notes: str | None = Field(default=None, max_length=300)


class AccountReconcileRequest(APIModel):
    actual_balance: float = Field(ge=-1_000_000_000, le=10_000_000_000)
    note: str | None = Field(default="Manual balance reconciliation", max_length=240)


class AccountResponse(APIModel):
    id: str
    user_id: str
    bank_name: str
    nickname: str
    account_type: AccountType
    masked_account_number: str | None = None
    opening_balance: float
    current_balance: float
    opening_balance_paise: int
    current_balance_paise: int
    overdraft_limit: float = 0.0
    currency: str
    balance_updated_at: str
    status: AccountStatus
    include_in_planning: bool
    is_primary: bool
    is_wallet: bool = False
    verification_status: str = "manually_recorded"
    data_source: str = "manual"
    notes: str | None = None
    created_at: str
    updated_at: str


class TransferCreate(APIModel):
    from_account_id: str = Field(min_length=1, max_length=80)
    to_account_id: str = Field(min_length=1, max_length=80)
    amount: float = Field(gt=0, le=1_000_000_000)
    transfer_date: str = Field(min_length=8, max_length=32)
    description: str = Field(default="Internal fund transfer", min_length=1, max_length=200)
    reference: str | None = Field(default=None, max_length=80)
    idempotency_key: str | None = Field(default=None, max_length=100)

    @field_validator("transfer_date")
    @classmethod
    def check_transfer_date(cls, value: str) -> str:
        return parse_date_flexible(value).isoformat()

    @model_validator(mode="after")
    def check_distinct_accounts(self):
        if self.from_account_id == self.to_account_id:
            raise ValueError("Source and destination accounts must be different.")
        return self


class TransferResponse(APIModel):
    id: str
    user_id: str
    from_account_id: str
    from_account_name: str
    to_account_id: str
    to_account_name: str
    transfer_kind: str
    amount: float
    amount_paise: int
    transfer_date: str
    description: str
    reference: str | None = None
    out_transaction_id: str
    in_transaction_id: str
    from_new_balance: float
    to_new_balance: float
    created_at: str


class TransactionCreate(APIModel):
    account_id: str = Field(min_length=1, max_length=80)
    transaction_type: Literal[
        "income",
        "expense",
        "loan_principal",
        "loan_interest",
        "investment_contribution",
        "investment_withdrawal",
        "refund",
    ]
    amount: float = Field(gt=0, le=1_000_000_000)
    category: str | None = Field(default=None, max_length=60)
    description: str = Field(min_length=1, max_length=300)
    transaction_date: str = Field(min_length=8, max_length=32)
    payment_method: PaymentMethod = "upi"
    reference: str | None = Field(default=None, max_length=80)
    is_recurring: bool = False
    recurring_frequency: Literal["weekly", "monthly", "quarterly", "yearly"] | None = None
    is_essential: bool = True
    data_source: DataSource = "manual"
    idempotency_key: str | None = Field(default=None, max_length=100)

    @field_validator("transaction_date")
    @classmethod
    def check_txn_date(cls, value: str) -> str:
        return parse_date_flexible(value).isoformat()


class TransactionUpdate(APIModel):
    account_id: str | None = Field(default=None, min_length=1, max_length=80)
    transaction_type: Literal[
        "income",
        "expense",
        "loan_principal",
        "loan_interest",
        "investment_contribution",
        "investment_withdrawal",
        "refund",
    ] | None = None
    amount: float | None = Field(default=None, gt=0, le=1_000_000_000)
    category: str | None = Field(default=None, max_length=60)
    description: str | None = Field(default=None, min_length=1, max_length=300)
    transaction_date: str | None = Field(default=None, min_length=8, max_length=32)
    payment_method: PaymentMethod | None = None
    reference: str | None = Field(default=None, max_length=80)
    is_recurring: bool | None = None
    recurring_frequency: Literal["weekly", "monthly", "quarterly", "yearly"] | None = None
    is_essential: bool | None = None

    @field_validator("transaction_date")
    @classmethod
    def check_opt_txn_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return parse_date_flexible(value).isoformat()


class TransactionResponse(APIModel):
    id: str
    user_id: str
    account_id: str
    account_name: str | None = None
    transaction_type: TransactionType
    direction: Literal["credit", "debit"]
    amount: float
    amount_paise: int
    category: str
    predicted_category: str | None = None
    category_confidence: float | None = None
    category_source: str | None = None
    description: str
    transaction_date: str
    payment_method: PaymentMethod
    reference: str | None = None
    is_recurring: bool
    recurring_frequency: str | None = None
    is_essential: bool
    transfer_id: str | None = None
    data_source: str
    created_at: str
    updated_at: str


class CategoryCreate(APIModel):
    name: str = Field(min_length=1, max_length=50)
    kind: Literal["income", "expense"]
    is_essential: bool = True


class CategoryResponse(APIModel):
    id: str
    user_id: str | None = None
    name: str
    kind: Literal["income", "expense"]
    is_essential: bool
    is_custom: bool


AssetCategory = Literal[
    "fixed_deposit",
    "recurring_deposit",
    "mutual_fund",
    "stocks",
    "gold",
    "ppf",
    "epf_nps",
    "real_estate",
    "other_investment",
    "other_asset",
]


class AssetCreate(APIModel):
    name: str = Field(min_length=1, max_length=120)
    category: AssetCategory
    purchase_value: float = Field(ge=0, le=100_000_000_000)
    current_value: float = Field(ge=0, le=100_000_000_000)
    expected_annual_return: float = Field(default=0, ge=-50, le=100)
    interest_rate: float | None = Field(default=None, ge=0, le=50)
    maturity_date: str | None = None
    is_liquid: bool = False
    has_lock_in: bool = False
    lock_in_until: str | None = None
    withdrawal_penalty_percent: float = Field(default=0, ge=0, le=50)
    linked_account_id: str | None = None
    notes: str | None = Field(default=None, max_length=300)


class AssetUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: AssetCategory | None = None
    purchase_value: float | None = Field(default=None, ge=0, le=100_000_000_000)
    current_value: float | None = Field(default=None, ge=0, le=100_000_000_000)
    expected_annual_return: float | None = Field(default=None, ge=-50, le=100)
    interest_rate: float | None = Field(default=None, ge=0, le=50)
    maturity_date: str | None = None
    is_liquid: bool | None = None
    has_lock_in: bool | None = None
    lock_in_until: str | None = None
    withdrawal_penalty_percent: float | None = Field(default=None, ge=0, le=50)
    notes: str | None = Field(default=None, max_length=300)


class AssetResponse(APIModel):
    id: str
    user_id: str
    name: str
    category: AssetCategory
    purchase_value: float
    current_value: float
    gain_loss: float
    expected_annual_return: float
    interest_rate: float | None = None
    maturity_date: str | None = None
    is_liquid: bool
    has_lock_in: bool
    lock_in_until: str | None = None
    withdrawal_penalty_percent: float
    estimated_net_redeemable_value: float
    linked_account_id: str | None = None
    notes: str | None = None
    data_source: str = "manual"
    created_at: str
    updated_at: str


LiabilityCategory = Literal[
    "home_loan",
    "vehicle_loan",
    "personal_loan",
    "education_loan",
    "credit_card",
    "other_debt",
]


class LiabilityCreate(APIModel):
    name: str = Field(min_length=1, max_length=120)
    category: LiabilityCategory
    lender: str | None = Field(default=None, max_length=100)
    original_principal: float = Field(ge=0, le=100_000_000_000)
    outstanding_balance: float = Field(ge=0, le=100_000_000_000)
    annual_interest_rate: float = Field(ge=0, le=80)
    monthly_emi: float = Field(default=0, ge=0, le=100_000_000)
    remaining_tenure_months: int | None = Field(default=None, ge=0, le=600)
    interest_type: Literal["fixed", "floating"] = "fixed"
    due_day_of_month: int | None = Field(default=None, ge=1, le=31)
    notes: str | None = Field(default=None, max_length=300)


class LiabilityUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: LiabilityCategory | None = None
    lender: str | None = Field(default=None, max_length=100)
    outstanding_balance: float | None = Field(default=None, ge=0, le=100_000_000_000)
    annual_interest_rate: float | None = Field(default=None, ge=0, le=80)
    monthly_emi: float | None = Field(default=None, ge=0, le=100_000_000)
    remaining_tenure_months: int | None = Field(default=None, ge=0, le=600)
    interest_type: Literal["fixed", "floating"] | None = None
    due_day_of_month: int | None = Field(default=None, ge=1, le=31)
    notes: str | None = Field(default=None, max_length=300)


class LiabilityResponse(APIModel):
    id: str
    user_id: str
    name: str
    category: LiabilityCategory
    lender: str | None = None
    original_principal: float
    outstanding_balance: float
    annual_interest_rate: float
    monthly_emi: float
    remaining_tenure_months: int | None = None
    interest_type: Literal["fixed", "floating"]
    due_day_of_month: int | None = None
    notes: str | None = None
    data_source: str = "manual"
    created_at: str
    updated_at: str
