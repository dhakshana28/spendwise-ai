"""Atomic financial ledger service for accounts, wallets, transfers, transactions & net worth.

Key accounting invariants:
- All account balances and transaction amounts are stored in integer paise.
- Internal transfers execute inside an atomic store transaction:
  * Source balance decreases by amount_paise.
  * Destination balance increases by amount_paise.
  * Total liquid assets remain strictly unchanged.
  * Neither leg counts as income or expense.
- Editing or deleting a transaction atomically reverses its old effect and applies the new one.
- Overdraft is rejected unless explicitly supported by account_type == 'overdraft' or overdraft_limit > 0.
- Assets linked to an account or bank/cash balances are never double-counted in Net Worth.
"""

from __future__ import annotations

import logging
import math
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

from fastapi import HTTPException, status

from app.repositories.store import BaseStore, TransactionContext
from app.schemas.accounts import (
    AccountCreate,
    AccountReconcileRequest,
    AccountUpdate,
    AssetCreate,
    AssetUpdate,
    CategoryCreate,
    LiabilityCreate,
    LiabilityUpdate,
    TransactionCreate,
    TransactionUpdate,
    TransferCreate,
)
from app.utils.dates import month_key, parse_date_flexible, today_iso, utc_now_iso
from app.utils.ids import fingerprint_transaction, mask_account_number, new_id
from app.utils.money import paise_to_float, rupees_to_paise

logger = logging.getLogger(__name__)

VALID_TRANSACTION_TYPES = {
    "income",
    "expense",
    "loan_principal",
    "loan_interest",
    "investment_contribution",
    "investment_withdrawal",
    "refund",
    "transfer_in",
    "transfer_out",
}
VALID_CREATABLE_TXN_TYPES = {
    "income",
    "expense",
    "loan_principal",
    "loan_interest",
    "investment_contribution",
    "investment_withdrawal",
    "refund",
}
VALID_PAYMENT_METHODS = {
    "upi",
    "neft_rtgs_imps",
    "debit_card",
    "credit_card",
    "cash",
    "net_banking",
    "auto_debit",
    "cheque",
    "other",
}


def _safe_str(val: Any, default: str = "") -> str:
    if val is None:
        return default
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _safe_paise(val: Any, fallback_rupees: Any = None) -> int:
    if val is not None:
        try:
            f = float(val)
            if math.isfinite(f):
                return int(round(f))
        except (TypeError, ValueError):
            pass
    if fallback_rupees is not None:
        try:
            f = float(fallback_rupees)
            if math.isfinite(f):
                return rupees_to_paise(f)
        except (TypeError, ValueError):
            pass
    return 0


def _safe_finite_float(val: Any, default: float | None = None) -> float | None:
    if val is None:
        return default
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _normalize_txn_type(raw: Any, direction_hint: Any = None) -> str:
    s = _safe_str(raw).strip().lower()
    if s in VALID_TRANSACTION_TYPES:
        return s
    if s in {"credit", "cr", "deposit"}:
        return "income"
    if s in {"debit", "dr", "withdrawal"}:
        return "expense"
    d = _safe_str(direction_hint).strip().lower()
    return "income" if d == "credit" else "expense"


def _normalize_payment_method(raw: Any) -> str:
    s = _safe_str(raw, "upi").strip().lower()
    if s in VALID_PAYMENT_METHODS:
        return s
    aliases = {
        "bank_transfer": "net_banking",
        "netbanking": "net_banking",
        "neft": "neft_rtgs_imps",
        "rtgs": "neft_rtgs_imps",
        "imps": "neft_rtgs_imps",
        "card": "debit_card",
        "debit": "debit_card",
        "credit": "credit_card",
        "nach": "auto_debit",
        "ecs": "auto_debit",
        "check": "cheque",
    }
    return aliases.get(s, "other")


def _normalize_direction(raw: Any, txn_type: str) -> str:
    s = _safe_str(raw).strip().lower()
    if s in {"credit", "debit"}:
        return s
    return txn_direction(txn_type)

CREDIT_TYPES = {"income", "investment_withdrawal", "refund", "transfer_in"}
DEBIT_TYPES = {"expense", "loan_principal", "loan_interest", "investment_contribution", "transfer_out"}

DEFAULT_CATEGORIES: list[dict[str, Any]] = [
    # Income
    {"id": "cat_inc_salary", "name": "Salary", "kind": "income", "is_essential": True},
    {"id": "cat_inc_business", "name": "Business", "kind": "income", "is_essential": True},
    {"id": "cat_inc_freelancing", "name": "Freelancing", "kind": "income", "is_essential": True},
    {"id": "cat_inc_rental", "name": "Rental income", "kind": "income", "is_essential": True},
    {"id": "cat_inc_interest", "name": "Interest income", "kind": "income", "is_essential": False},
    {"id": "cat_inc_other", "name": "Other income", "kind": "income", "is_essential": False},
    # Expense
    {"id": "cat_exp_food", "name": "Food", "kind": "expense", "is_essential": True},
    {"id": "cat_exp_shopping", "name": "Shopping", "kind": "expense", "is_essential": False},
    {"id": "cat_exp_transport", "name": "Transport", "kind": "expense", "is_essential": True},
    {"id": "cat_exp_rent", "name": "Rent", "kind": "expense", "is_essential": True},
    {"id": "cat_exp_electricity", "name": "Electricity", "kind": "expense", "is_essential": True},
    {"id": "cat_exp_education", "name": "Education", "kind": "expense", "is_essential": True},
    {"id": "cat_exp_healthcare", "name": "Healthcare", "kind": "expense", "is_essential": True},
    {"id": "cat_exp_entertainment", "name": "Entertainment", "kind": "expense", "is_essential": False},
    {"id": "cat_exp_insurance", "name": "Insurance", "kind": "expense", "is_essential": True},
    {"id": "cat_exp_subscriptions", "name": "Subscriptions", "kind": "expense", "is_essential": False},
    {"id": "cat_exp_other", "name": "Other expenses", "kind": "expense", "is_essential": False},
]


def txn_direction(txn_type: str) -> str:
    return "credit" if txn_type in CREDIT_TYPES else "debit"


def txn_delta_paise(txn_type: str, amount_paise: int) -> int:
    return amount_paise if txn_type in CREDIT_TYPES else -amount_paise


def _format_account(doc: dict[str, Any]) -> dict[str, Any]:
    opening_paise = _safe_paise(doc.get("opening_balance_paise"), doc.get("opening_balance"))
    current_paise = _safe_paise(doc.get("current_balance_paise"), opening_paise / 100.0)
    od_paise = _safe_paise(doc.get("overdraft_limit_paise"), doc.get("overdraft_limit"))
    acc_type = _safe_str(doc.get("account_type"), "savings").lower()
    if acc_type not in {"savings", "current", "salary", "overdraft", "nro_nre", "cash_wallet", "other"}:
        acc_type = "other"
    acc_status = _safe_str(doc.get("status"), "active").lower()
    if acc_status not in {"active", "archived"}:
        acc_status = "active"
    updated_at = _safe_str(doc.get("updated_at"), "")
    return {
        "id": _safe_str(doc.get("id"), ""),
        "user_id": _safe_str(doc.get("user_id"), ""),
        "bank_name": _safe_str(doc.get("bank_name"), "Bank"),
        "nickname": _safe_str(doc.get("nickname"), _safe_str(doc.get("bank_name"), "Account")),
        "account_type": acc_type,
        "masked_account_number": doc.get("masked_account_number"),
        "opening_balance": paise_to_float(opening_paise),
        "current_balance": paise_to_float(current_paise),
        "opening_balance_paise": opening_paise,
        "current_balance_paise": current_paise,
        "overdraft_limit": paise_to_float(od_paise),
        "currency": _safe_str(doc.get("currency"), "INR").upper()[:3] or "INR",
        "balance_updated_at": _safe_str(doc.get("balance_updated_at"), updated_at),
        "status": acc_status,
        "include_in_planning": bool(doc.get("include_in_planning", True)),
        "is_primary": bool(doc.get("is_primary", False)),
        "is_wallet": acc_type == "cash_wallet",
        "verification_status": "manually_recorded",
        "data_source": _safe_str(doc.get("data_source"), "manual"),
        "notes": _safe_str(doc.get("notes")) if doc.get("notes") is not None else None,
        "created_at": _safe_str(doc.get("created_at"), ""),
        "updated_at": updated_at,
    }


def _format_transaction(doc: dict[str, Any], account_names: dict[str, str] | None = None) -> dict[str, Any]:
    amount_paise = abs(_safe_paise(doc.get("amount_paise"), doc.get("amount")))
    acc_id = _safe_str(doc.get("account_id"), "")
    t_type = _normalize_txn_type(doc.get("transaction_type"), doc.get("direction"))
    direction = _normalize_direction(doc.get("direction"), t_type)
    raw_date = _safe_str(doc.get("transaction_date"), today_iso())
    if not raw_date.strip():
        raw_date = today_iso()
    cat_default = "Other income" if direction == "credit" else "Other expenses"
    category = _safe_str(doc.get("category"), cat_default).strip() or cat_default
    rec_freq = doc.get("recurring_frequency")
    return {
        "id": _safe_str(doc.get("id"), ""),
        "user_id": _safe_str(doc.get("user_id"), ""),
        "account_id": acc_id,
        "account_name": (account_names or {}).get(acc_id, _safe_str(doc.get("account_name")) or None),
        "transaction_type": t_type,
        "direction": direction,
        "amount": paise_to_float(amount_paise),
        "amount_paise": amount_paise,
        "category": category,
        "predicted_category": _safe_str(doc.get("predicted_category")) or None,
        "category_confidence": _safe_finite_float(doc.get("category_confidence")),
        "category_source": _safe_str(doc.get("category_source")) or None,
        "description": _safe_str(doc.get("description"), ""),
        "transaction_date": raw_date[:10] if len(raw_date) >= 10 else raw_date,
        "payment_method": _normalize_payment_method(doc.get("payment_method")),
        "reference": _safe_str(doc.get("reference")) or None,
        "is_recurring": bool(doc.get("is_recurring", False)),
        "recurring_frequency": _safe_str(rec_freq) or None,
        "is_essential": bool(doc.get("is_essential", True)),
        "transfer_id": _safe_str(doc.get("transfer_id")) or None,
        "data_source": _safe_str(doc.get("data_source"), "manual") or "manual",
        "created_at": _safe_str(doc.get("created_at"), ""),
        "updated_at": _safe_str(doc.get("updated_at"), ""),
    }


def _format_asset(doc: dict[str, Any]) -> dict[str, Any]:
    purchase_paise = int(doc.get("purchase_value_paise", 0))
    current_paise = int(doc.get("current_value_paise", 0))
    penalty_pct = float(doc.get("withdrawal_penalty_percent", 0.0))
    net_redeem_paise = round(current_paise * (1.0 - penalty_pct / 100.0))
    return {
        "id": doc["id"],
        "user_id": doc["user_id"],
        "name": doc["name"],
        "category": doc["category"],
        "purchase_value": paise_to_float(purchase_paise),
        "current_value": paise_to_float(current_paise),
        "gain_loss": paise_to_float(current_paise - purchase_paise),
        "expected_annual_return": float(doc.get("expected_annual_return", 0.0)),
        "interest_rate": doc.get("interest_rate"),
        "maturity_date": doc.get("maturity_date"),
        "is_liquid": bool(doc.get("is_liquid", False)),
        "has_lock_in": bool(doc.get("has_lock_in", False)),
        "lock_in_until": doc.get("lock_in_until"),
        "withdrawal_penalty_percent": penalty_pct,
        "estimated_net_redeemable_value": paise_to_float(net_redeem_paise),
        "linked_account_id": doc.get("linked_account_id"),
        "notes": doc.get("notes"),
        "data_source": doc.get("data_source", "manual"),
        "created_at": doc.get("created_at", ""),
        "updated_at": doc.get("updated_at", ""),
    }


def _format_liability(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": doc["id"],
        "user_id": doc["user_id"],
        "name": doc["name"],
        "category": doc["category"],
        "lender": doc.get("lender"),
        "original_principal": paise_to_float(int(doc.get("original_principal_paise", 0))),
        "outstanding_balance": paise_to_float(int(doc.get("outstanding_balance_paise", 0))),
        "annual_interest_rate": float(doc.get("annual_interest_rate", 0.0)),
        "monthly_emi": paise_to_float(int(doc.get("monthly_emi_paise", 0))),
        "remaining_tenure_months": doc.get("remaining_tenure_months"),
        "interest_type": doc.get("interest_type", "fixed"),
        "due_day_of_month": doc.get("due_day_of_month"),
        "notes": doc.get("notes"),
        "data_source": doc.get("data_source", "manual"),
        "created_at": doc.get("created_at", ""),
        "updated_at": doc.get("updated_at", ""),
    }


def _check_sufficient_balance(account: dict[str, Any], new_balance_paise: int) -> None:
    acc_type = account.get("account_type", "savings")
    od_limit_paise = int(account.get("overdraft_limit_paise", 0))
    floor_paise = -od_limit_paise if (acc_type == "overdraft" or od_limit_paise > 0) else 0
    if new_balance_paise < floor_paise:
        avail = paise_to_float(int(account.get("current_balance_paise", 0)) + od_limit_paise)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Insufficient balance in '{account.get('nickname', 'account')}'. "
                f"Available funds (including overdraft if applicable): ₹{avail:,.2f}."
            ),
        )


def _check_account_exists(ctx: TransactionContext, user_id: str, account_id: str) -> dict[str, Any]:
    acc = ctx.get_doc(user_id, "financial_accounts", account_id)
    if not acc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Account '{account_id}' not found.",
        )
    if acc.get("status") == "archived":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Account '{acc.get('nickname', account_id)}' is archived.",
        )
    return acc


def create_account(store: BaseStore, user_id: str, payload: AccountCreate) -> dict[str, Any]:
    opening_paise = rupees_to_paise(payload.opening_balance)
    od_paise = rupees_to_paise(payload.overdraft_limit)
    if payload.account_type != "overdraft" and opening_paise < -od_paise:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Opening balance cannot be negative unless overdraft limit covers it or account type is 'overdraft'.",
        )
    acc_id = new_id("wlt" if payload.account_type == "cash_wallet" else "acc")
    now = utc_now_iso()

    def _op(ctx: TransactionContext) -> dict[str, Any]:
        if payload.is_primary:
            for existing in ctx.list_docs(user_id, "financial_accounts"):
                if existing.get("is_primary"):
                    existing["is_primary"] = False
                    ctx.set_doc(user_id, "financial_accounts", existing["id"], existing)
        doc = {
            "id": acc_id,
            "user_id": user_id,
            "bank_name": payload.bank_name,
            "nickname": payload.nickname,
            "account_type": payload.account_type,
            "masked_account_number": mask_account_number(payload.account_number),
            "opening_balance_paise": opening_paise,
            "current_balance_paise": opening_paise,
            "overdraft_limit_paise": od_paise,
            "currency": payload.currency,
            "balance_updated_at": now,
            "status": "active",
            "include_in_planning": payload.include_in_planning,
            "is_primary": payload.is_primary,
            "data_source": "manual",
            "notes": payload.notes,
        }
        ctx.set_doc(user_id, "financial_accounts", acc_id, doc)
        return doc

    return _format_account(store.run_atomic(_op))


def list_accounts(store: BaseStore, user_id: str, include_archived: bool = False, wallets_only: bool = False) -> list[dict[str, Any]]:
    docs = store.list_docs(user_id, "financial_accounts")
    result = []
    for doc in docs:
        if not include_archived and doc.get("status") == "archived":
            continue
        is_wallet = doc.get("account_type") == "cash_wallet"
        if wallets_only and not is_wallet:
            continue
        result.append(_format_account(doc))
    return result


def get_account(store: BaseStore, user_id: str, account_id: str) -> dict[str, Any]:
    doc = store.get_doc(user_id, "financial_accounts", account_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    return _format_account(doc)


def update_account(store: BaseStore, user_id: str, account_id: str, payload: AccountUpdate) -> dict[str, Any]:
    updates = payload.model_dump(exclude_unset=True)

    def _op(ctx: TransactionContext) -> dict[str, Any]:
        doc = ctx.get_doc(user_id, "financial_accounts", account_id)
        if not doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
        if updates.get("is_primary") is True:
            for other in ctx.list_docs(user_id, "financial_accounts"):
                if other["id"] != account_id and other.get("is_primary"):
                    other["is_primary"] = False
                    ctx.set_doc(user_id, "financial_accounts", other["id"], other)
        if "account_number" in updates:
            doc["masked_account_number"] = mask_account_number(updates.pop("account_number"))
        if "overdraft_limit" in updates and updates["overdraft_limit"] is not None:
            doc["overdraft_limit_paise"] = rupees_to_paise(updates.pop("overdraft_limit"))
        for k, v in updates.items():
            doc[k] = v
        doc["updated_at"] = utc_now_iso()
        ctx.set_doc(user_id, "financial_accounts", account_id, doc)
        return doc

    return _format_account(store.run_atomic(_op))


def archive_account(store: BaseStore, user_id: str, account_id: str) -> dict[str, Any]:
    return update_account(store, user_id, account_id, AccountUpdate(status="archived", is_primary=False))


def reconcile_account(store: BaseStore, user_id: str, account_id: str, payload: AccountReconcileRequest) -> dict[str, Any]:
    target_paise = rupees_to_paise(payload.actual_balance)
    now = utc_now_iso()

    def _op(ctx: TransactionContext) -> dict[str, Any]:
        doc = ctx.get_doc(user_id, "financial_accounts", account_id)
        if not doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
        current_paise = int(doc.get("current_balance_paise", 0))
        diff_paise = target_paise - current_paise
        if diff_paise != 0:
            doc["current_balance_paise"] = target_paise
            doc["balance_updated_at"] = now
            ctx.set_doc(user_id, "financial_accounts", account_id, doc)
            recon_id = new_id("rec")
            ctx.set_doc(
                user_id,
                "reconciliations",
                recon_id,
                {
                    "id": recon_id,
                    "user_id": user_id,
                    "account_id": account_id,
                    "previous_balance_paise": current_paise,
                    "new_balance_paise": target_paise,
                    "difference_paise": diff_paise,
                    "note": payload.note or "Manual reconciliation",
                    "reconciled_at": now,
                },
            )
        return doc

    return _format_account(store.run_atomic(_op))


def recalculate_account_balance(store: BaseStore, user_id: str, account_id: str) -> dict[str, Any]:
    """Recompute balance strictly from opening_balance + sum(transactions) + reconciliation deltas."""
    def _op(ctx: TransactionContext) -> dict[str, Any]:
        acc = ctx.get_doc(user_id, "financial_accounts", account_id)
        if not acc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
        expected = int(acc.get("opening_balance_paise", 0))
        for txn in ctx.list_docs(user_id, "transactions"):
            if txn.get("account_id") == account_id:
                expected += txn_delta_paise(txn["transaction_type"], int(txn.get("amount_paise", 0)))
        for rec in ctx.list_docs(user_id, "reconciliations"):
            if rec.get("account_id") == account_id:
                expected += int(rec.get("difference_paise", 0))
        recorded = int(acc.get("current_balance_paise", 0))
        return {
            "account_id": account_id,
            "recorded_balance": paise_to_float(recorded),
            "reconciled_ledger_balance": paise_to_float(expected),
            "discrepancy": paise_to_float(recorded - expected),
            "is_balanced": recorded == expected,
        }

    return store.run_atomic(_op)


def create_transfer(store: BaseStore, user_id: str, payload: TransferCreate) -> dict[str, Any]:
    if payload.from_account_id == payload.to_account_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Source and destination accounts must be different.",
        )
    if payload.idempotency_key:
        cached = store.get_idempotency(user_id, f"xfer:{payload.idempotency_key}")
        if cached:
            return cached.get("response", cached)

    parsed_date = parse_date_flexible(payload.transfer_date).isoformat()
    amount_paise = rupees_to_paise(payload.amount)
    if amount_paise <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Transfer amount must be positive.")

    def _op(ctx: TransactionContext) -> dict[str, Any]:
        src = _check_account_exists(ctx, user_id, payload.from_account_id)
        dst = _check_account_exists(ctx, user_id, payload.to_account_id)

        src_new = int(src.get("current_balance_paise", 0)) - amount_paise
        _check_sufficient_balance(src, src_new)
        dst_new = int(dst.get("current_balance_paise", 0)) + amount_paise

        now = utc_now_iso()
        transfer_id = new_id("xfr")
        out_txn_id = new_id("txn")
        in_txn_id = new_id("txn")

        src_is_wallet = src.get("account_type") == "cash_wallet"
        dst_is_wallet = dst.get("account_type") == "cash_wallet"
        if not src_is_wallet and dst_is_wallet:
            kind = "bank_to_cash"
        elif src_is_wallet and not dst_is_wallet:
            kind = "cash_to_bank"
        elif src_is_wallet and dst_is_wallet:
            kind = "wallet_to_wallet"
        else:
            kind = "bank_to_bank"

        src["current_balance_paise"] = src_new
        src["balance_updated_at"] = now
        dst["current_balance_paise"] = dst_new
        dst["balance_updated_at"] = now
        ctx.set_doc(user_id, "financial_accounts", src["id"], src)
        ctx.set_doc(user_id, "financial_accounts", dst["id"], dst)

        out_txn = {
            "id": out_txn_id,
            "user_id": user_id,
            "account_id": src["id"],
            "account_name": src["nickname"],
            "transaction_type": "transfer_out",
            "direction": "debit",
            "amount_paise": amount_paise,
            "category": "Internal transfer",
            "description": f"{payload.description} → {dst['nickname']}",
            "transaction_date": parsed_date,
            "payment_method": "cash" if src_is_wallet else "net_banking",
            "reference": payload.reference,
            "is_recurring": False,
            "is_essential": False,
            "transfer_id": transfer_id,
            "data_source": "transfer",
        }
        in_txn = {
            "id": in_txn_id,
            "user_id": user_id,
            "account_id": dst["id"],
            "account_name": dst["nickname"],
            "transaction_type": "transfer_in",
            "direction": "credit",
            "amount_paise": amount_paise,
            "category": "Internal transfer",
            "description": f"{payload.description} ← {src['nickname']}",
            "transaction_date": parsed_date,
            "payment_method": "cash" if dst_is_wallet else "net_banking",
            "reference": payload.reference,
            "is_recurring": False,
            "is_essential": False,
            "transfer_id": transfer_id,
            "data_source": "transfer",
        }
        ctx.set_doc(user_id, "transactions", out_txn_id, out_txn)
        ctx.set_doc(user_id, "transactions", in_txn_id, in_txn)

        transfer_doc = {
            "id": transfer_id,
            "user_id": user_id,
            "from_account_id": src["id"],
            "from_account_name": src["nickname"],
            "to_account_id": dst["id"],
            "to_account_name": dst["nickname"],
            "transfer_kind": kind,
            "amount": paise_to_float(amount_paise),
            "amount_paise": amount_paise,
            "transfer_date": parsed_date,
            "description": payload.description,
            "reference": payload.reference,
            "out_transaction_id": out_txn_id,
            "in_transaction_id": in_txn_id,
            "from_new_balance": paise_to_float(src_new),
            "to_new_balance": paise_to_float(dst_new),
            "created_at": now,
        }
        ctx.set_doc(user_id, "fund_transfers", transfer_id, transfer_doc)
        return transfer_doc

    result = store.run_atomic(_op)
    if payload.idempotency_key:
        store.set_idempotency(user_id, f"xfer:{payload.idempotency_key}", result)
    return result


def list_transfers(store: BaseStore, user_id: str) -> list[dict[str, Any]]:
    items = store.list_docs(user_id, "fund_transfers")
    items.sort(
        key=lambda x: (_safe_str(x.get("transfer_date")), _safe_str(x.get("created_at"))),
        reverse=True,
    )
    return items


def delete_transfer(store: BaseStore, user_id: str, transfer_id: str) -> dict[str, Any]:
    """Atomically reverse and remove an internal transfer and both linked transaction legs."""
    def _op(ctx: TransactionContext) -> dict[str, Any]:
        xfer = ctx.get_doc(user_id, "fund_transfers", transfer_id)
        if not xfer:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer not found.")
        src = ctx.get_doc(user_id, "financial_accounts", xfer["from_account_id"])
        dst = ctx.get_doc(user_id, "financial_accounts", xfer["to_account_id"])
        amt = int(xfer["amount_paise"])
        now = utc_now_iso()
        if dst:
            dst_new = int(dst.get("current_balance_paise", 0)) - amt
            _check_sufficient_balance(dst, dst_new)
            dst["current_balance_paise"] = dst_new
            dst["balance_updated_at"] = now
            ctx.set_doc(user_id, "financial_accounts", dst["id"], dst)
        if src:
            src["current_balance_paise"] = int(src.get("current_balance_paise", 0)) + amt
            src["balance_updated_at"] = now
            ctx.set_doc(user_id, "financial_accounts", src["id"], src)
        ctx.delete_doc(user_id, "transactions", xfer["out_transaction_id"])
        ctx.delete_doc(user_id, "transactions", xfer["in_transaction_id"])
        ctx.delete_doc(user_id, "fund_transfers", transfer_id)
        return {"deleted": True, "transfer_id": transfer_id}

    return store.run_atomic(_op)


def create_transaction(
    store: BaseStore,
    user_id: str,
    payload: TransactionCreate,
    predicted_category: str | None = None,
    category_confidence: float | None = None,
    category_source: str | None = None,
) -> dict[str, Any]:
    if payload.idempotency_key:
        cached = store.get_idempotency(user_id, f"txn:{payload.idempotency_key}")
        if cached:
            return cached.get("response", cached)

    parsed_date = parse_date_flexible(payload.transaction_date).isoformat()
    amount_paise = rupees_to_paise(payload.amount)
    if amount_paise <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Transaction amount must be positive.")

    chosen_category = payload.category or predicted_category or (
        "Other income" if payload.transaction_type in {"income", "refund", "investment_withdrawal"} else "Other expenses"
    )
    cat_source = "user" if payload.category else (category_source or "default")

    def _op(ctx: TransactionContext) -> dict[str, Any]:
        acc = _check_account_exists(ctx, user_id, payload.account_id)
        delta = txn_delta_paise(payload.transaction_type, amount_paise)
        new_bal = int(acc.get("current_balance_paise", 0)) + delta
        if delta < 0:
            _check_sufficient_balance(acc, new_bal)
        now = utc_now_iso()
        txn_id = new_id("txn")
        acc["current_balance_paise"] = new_bal
        acc["balance_updated_at"] = now
        ctx.set_doc(user_id, "financial_accounts", acc["id"], acc)

        doc = {
            "id": txn_id,
            "user_id": user_id,
            "account_id": acc["id"],
            "account_name": acc["nickname"],
            "transaction_type": payload.transaction_type,
            "direction": txn_direction(payload.transaction_type),
            "amount_paise": amount_paise,
            "category": chosen_category,
            "predicted_category": predicted_category,
            "category_confidence": category_confidence,
            "category_source": cat_source,
            "description": payload.description,
            "transaction_date": parsed_date,
            "payment_method": payload.payment_method,
            "reference": payload.reference,
            "is_recurring": payload.is_recurring,
            "recurring_frequency": payload.recurring_frequency,
            "is_essential": payload.is_essential,
            "transfer_id": None,
            "data_source": payload.data_source,
        }
        ctx.set_doc(user_id, "transactions", txn_id, doc)
        return _format_transaction(doc, {acc["id"]: acc["nickname"]})

    result = store.run_atomic(_op)
    if payload.idempotency_key:
        store.set_idempotency(user_id, f"txn:{payload.idempotency_key}", result)
    return result


def update_transaction(store: BaseStore, user_id: str, txn_id: str, payload: TransactionUpdate) -> dict[str, Any]:
    updates = payload.model_dump(exclude_unset=True)

    def _op(ctx: TransactionContext) -> dict[str, Any]:
        existing = ctx.get_doc(user_id, "transactions", txn_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")
        if existing.get("transfer_id"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Internal transfer legs cannot be edited individually. Delete and recreate the transfer instead.",
            )

        old_acc_id = existing["account_id"]
        old_delta = txn_delta_paise(existing["transaction_type"], int(existing["amount_paise"]))

        new_acc_id = updates.get("account_id") or old_acc_id
        new_type = updates.get("transaction_type") or existing["transaction_type"]
        new_amount_paise = (
            rupees_to_paise(updates["amount"]) if updates.get("amount") is not None else int(existing["amount_paise"])
        )
        new_delta = txn_delta_paise(new_type, new_amount_paise)

        now = utc_now_iso()
        old_acc = ctx.get_doc(user_id, "financial_accounts", old_acc_id)
        if old_acc_id == new_acc_id:
            if old_acc:
                adjusted = int(old_acc["current_balance_paise"]) - old_delta + new_delta
                if adjusted < int(old_acc["current_balance_paise"]):
                    _check_sufficient_balance(old_acc, adjusted)
                old_acc["current_balance_paise"] = adjusted
                old_acc["balance_updated_at"] = now
                ctx.set_doc(user_id, "financial_accounts", old_acc_id, old_acc)
                target_name = old_acc["nickname"]
            else:
                target_name = existing.get("account_name")
        else:
            new_acc = _check_account_exists(ctx, user_id, new_acc_id)
            if old_acc:
                reverted = int(old_acc["current_balance_paise"]) - old_delta
                if reverted < int(old_acc["current_balance_paise"]):
                    _check_sufficient_balance(old_acc, reverted)
                old_acc["current_balance_paise"] = reverted
                old_acc["balance_updated_at"] = now
                ctx.set_doc(user_id, "financial_accounts", old_acc_id, old_acc)
            applied = int(new_acc["current_balance_paise"]) + new_delta
            if new_delta < 0:
                _check_sufficient_balance(new_acc, applied)
            new_acc["current_balance_paise"] = applied
            new_acc["balance_updated_at"] = now
            ctx.set_doc(user_id, "financial_accounts", new_acc_id, new_acc)
            target_name = new_acc["nickname"]

        existing["account_id"] = new_acc_id
        existing["account_name"] = target_name
        existing["transaction_type"] = new_type
        existing["direction"] = txn_direction(new_type)
        existing["amount_paise"] = new_amount_paise

        if "category" in updates and updates["category"]:
            existing["category"] = updates["category"]
            existing["category_source"] = "user_corrected"
        if "description" in updates and updates["description"] is not None:
            existing["description"] = updates["description"]
        if "transaction_date" in updates and updates["transaction_date"] is not None:
            existing["transaction_date"] = parse_date_flexible(updates["transaction_date"]).isoformat()
        for field in ("payment_method", "reference", "is_recurring", "recurring_frequency", "is_essential"):
            if field in updates:
                existing[field] = updates[field]

        ctx.set_doc(user_id, "transactions", txn_id, existing)
        return _format_transaction(existing)

    return store.run_atomic(_op)


def delete_transaction(store: BaseStore, user_id: str, txn_id: str) -> dict[str, Any]:
    def _op(ctx: TransactionContext) -> dict[str, Any]:
        existing = ctx.get_doc(user_id, "transactions", txn_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")
        if existing.get("transfer_id"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This transaction is part of an internal transfer. Delete the transfer instead.",
            )
        acc = ctx.get_doc(user_id, "financial_accounts", existing["account_id"])
        if acc:
            delta = txn_delta_paise(existing["transaction_type"], int(existing["amount_paise"]))
            new_bal = int(acc["current_balance_paise"]) - delta
            acc["current_balance_paise"] = new_bal
            acc["balance_updated_at"] = utc_now_iso()
            ctx.set_doc(user_id, "financial_accounts", acc["id"], acc)
        ctx.delete_doc(user_id, "transactions", txn_id)
        return {"deleted": True, "transaction_id": txn_id}

    return store.run_atomic(_op)


def bulk_create_transactions(
    store: BaseStore,
    user_id: str,
    account_id: str,
    rows: list[dict[str, Any]],
    skip_duplicates: bool = True,
    idempotency_key: str | None = None,
    import_id: str | None = None,
    chunk_size: int = 400,
) -> dict[str, Any]:
    """Import hundreds or thousands of statement transactions using batched writes.

    Performance & consistency guarantees:
    - Reads target account and existing transactions ONCE (not per row).
    - Deduplicates strictly by SHA-256 fingerprint across both existing records and intra-batch rows.
    - Sorts valid rows chronologically so historical statements don't trigger premature overdraft errors.
    - Commits transactions + updated account balance (+ idempotency marker on final chunk)
      in atomic chunks of <= 400 transactions per WriteBatch (safely below Firestore's 500-op limit).
    - If a multi-chunk import is interrupted mid-way, every committed chunk keeps its account balance
      exact and retrying safely skips already-written rows via fingerprint deduplication.
    """
    t_total_start = time.perf_counter()

    t_read_start = time.perf_counter()
    if idempotency_key:
        prev = store.get_doc(user_id, "idempotency_keys", f"stmt_{idempotency_key}")
        if prev:
            return {
                "imported_count": int(prev.get("imported_count", 0)),
                "skipped_duplicates": int(prev.get("skipped_duplicates", 0)),
                "errors": [],
                "idempotent_replay": True,
                "timings_ms": {
                    "db_read_ms": round((time.perf_counter() - t_read_start) * 1000, 1),
                    "dedup_ms": 0.0,
                    "db_write_ms": 0.0,
                    "total_ms": round((time.perf_counter() - t_total_start) * 1000, 1),
                },
            }

    acc = store.get_doc(user_id, "financial_accounts", account_id)
    if not acc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Account '{account_id}' not found.")
    if acc.get("status") == "archived":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Account '{acc.get('nickname', account_id)}' is archived.",
        )

    existing_txns = store.list_docs(user_id, "transactions")
    db_read_ms = (time.perf_counter() - t_read_start) * 1000

    t_dedup_start = time.perf_counter()
    existing_fps: set[str] = set()
    for t in existing_txns:
        if _safe_str(t.get("account_id")) != account_id:
            continue
        t_date = _safe_str(t.get("transaction_date"))[:10]
        t_amt = abs(_safe_paise(t.get("amount_paise"), t.get("amount")))
        t_type = _normalize_txn_type(t.get("transaction_type"), t.get("direction"))
        t_dir = _normalize_direction(t.get("direction"), t_type)
        existing_fps.add(
            fingerprint_transaction(
                account_id,
                t_date,
                t_amt,
                t_dir,
                _safe_str(t.get("description")),
                _safe_str(t.get("reference")),
            )
        )

    prepared_rows: list[tuple[str, int, dict[str, Any]]] = []
    errors: list[str] = []
    for idx, raw in enumerate(rows):
        try:
            iso_date = parse_date_flexible(raw["transaction_date"]).isoformat()
            amt_paise = rupees_to_paise(float(raw["amount"]))
            if amt_paise <= 0:
                raise ValueError("Transaction amount must be positive.")
            t_type = _safe_str(raw.get("transaction_type"), "expense").strip().lower()
            if t_type not in VALID_CREATABLE_TXN_TYPES:
                raise ValueError(f"Unsupported transaction_type '{t_type}'.")
            desc = _safe_str(raw.get("description")).strip()
            if not desc:
                raise ValueError("Transaction description cannot be empty.")
            pm = _normalize_payment_method(raw.get("payment_method", "net_banking"))
            ref = _safe_str(raw.get("reference")).strip() or None
            cat_raw = _safe_str(raw.get("category")).strip()
            direction = txn_direction(t_type)
            chosen_cat = cat_raw or ("Other income" if direction == "credit" else "Other expenses")
            fp = fingerprint_transaction(account_id, iso_date, amt_paise, direction, desc, ref or "")
            prepared_rows.append(
                (
                    iso_date,
                    idx,
                    {
                        "iso_date": iso_date,
                        "amt_paise": amt_paise,
                        "t_type": t_type,
                        "direction": direction,
                        "description": desc[:300],
                        "payment_method": pm,
                        "reference": ref[:80] if ref else None,
                        "category": chosen_cat[:60],
                        "is_essential": bool(raw.get("is_essential", True)),
                        "cat_source": "user" if cat_raw else "default",
                        "fp": fp,
                    },
                )
            )
        except Exception as exc:
            errors.append(f"Row {idx + 1}: {exc}")

    # Process chronologically while preserving original row order within each date
    prepared_rows.sort(key=lambda item: (item[0], item[1]))

    skipped = 0
    to_insert: list[tuple[str, str, dict[str, Any]]] = []
    delta_queue: list[int] = []
    acc_name = _safe_str(acc.get("nickname"), _safe_str(acc.get("bank_name"), "Account"))
    running_bal = _safe_paise(acc.get("current_balance_paise"), acc.get("current_balance"))
    acc_type = _safe_str(acc.get("account_type"), "savings").lower()
    od_limit_paise = _safe_paise(acc.get("overdraft_limit_paise"), acc.get("overdraft_limit"))
    floor_paise = -od_limit_paise if (acc_type == "overdraft" or od_limit_paise > 0) else 0
    now = utc_now_iso()

    for _, orig_idx, item in prepared_rows:
        fp = item["fp"]
        if skip_duplicates and fp in existing_fps:
            skipped += 1
            continue
        delta = txn_delta_paise(item["t_type"], item["amt_paise"])
        next_bal = running_bal + delta
        if delta < 0 and next_bal < floor_paise:
            avail = paise_to_float(running_bal + od_limit_paise)
            errors.append(
                f"Row {orig_idx + 1}: Insufficient balance in '{acc_name}'. Available funds: ₹{avail:,.2f}."
            )
            continue
        running_bal = next_bal
        existing_fps.add(fp)
        txn_id = new_id("txn")
        doc = {
            "id": txn_id,
            "user_id": user_id,
            "account_id": account_id,
            "account_name": acc_name,
            "transaction_type": item["t_type"],
            "direction": item["direction"],
            "amount_paise": item["amt_paise"],
            "category": item["category"],
            "predicted_category": item["category"],
            "category_confidence": None,
            "category_source": item["cat_source"],
            "description": item["description"],
            "transaction_date": item["iso_date"],
            "payment_method": item["payment_method"],
            "reference": item["reference"],
            "is_recurring": False,
            "recurring_frequency": None,
            "is_essential": item["is_essential"],
            "transfer_id": None,
            "data_source": "statement_import",
            "created_at": now,
            "updated_at": now,
        }
        to_insert.append(("transactions", txn_id, doc))
        delta_queue.append(delta)

    dedup_ms = (time.perf_counter() - t_dedup_start) * 1000

    # Commit atomically in safe chunks (<=400 txn writes + 1 account balance update + <=1 meta doc)
    t_write_start = time.perf_counter()
    safe_chunk = max(1, min(chunk_size, 400))
    committed_bal = _safe_paise(acc.get("current_balance_paise"), acc.get("current_balance"))
    imported = 0
    chunk_count = 0

    if to_insert:
        total_chunks = (len(to_insert) + safe_chunk - 1) // safe_chunk
        for c_idx in range(total_chunks):
            start = c_idx * safe_chunk
            end = min(start + safe_chunk, len(to_insert))
            chunk_writes = list(to_insert[start:end])
            chunk_delta = sum(delta_queue[start:end])
            committed_bal += chunk_delta
            acc_updated = dict(acc)
            acc_updated["current_balance_paise"] = committed_bal
            acc_updated["balance_updated_at"] = utc_now_iso()
            chunk_writes.append(("financial_accounts", account_id, acc_updated))

            is_last = c_idx == total_chunks - 1
            if is_last and idempotency_key:
                chunk_writes.append(
                    (
                        "idempotency_keys",
                        f"stmt_{idempotency_key}",
                        {
                            "id": f"stmt_{idempotency_key}",
                            "imported_count": imported + (end - start),
                            "skipped_duplicates": skipped,
                        },
                    )
                )
            store.batch_set_docs(user_id, chunk_writes, merge=False)
            imported += end - start
            chunk_count += 1
    else:
        if idempotency_key:
            store.set_doc(
                user_id,
                "idempotency_keys",
                f"stmt_{idempotency_key}",
                {
                    "id": f"stmt_{idempotency_key}",
                    "imported_count": 0,
                    "skipped_duplicates": skipped,
                },
            )

    if import_id:
        store.set_doc(
            user_id,
            "statement_imports",
            import_id,
            {"status": "imported", "imported_count": imported, "skipped_duplicates": skipped},
            merge=True,
        )
    db_write_ms = (time.perf_counter() - t_write_start) * 1000
    total_ms = (time.perf_counter() - t_total_start) * 1000

    return {
        "imported_count": imported,
        "skipped_duplicates": skipped,
        "errors": errors,
        "new_balance": paise_to_float(committed_bal),
        "chunk_count": chunk_count,
        "timings_ms": {
            "db_read_ms": round(db_read_ms, 1),
            "dedup_ms": round(dedup_ms, 1),
            "db_write_ms": round(db_write_ms, 1),
            "total_ms": round(total_ms, 1),
        },
    }


def list_transactions(
    store: BaseStore,
    user_id: str,
    account_id: str | None = None,
    transaction_type: str | None = None,
    category: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    cols, _ = fetch_user_collections_parallel(store, user_id, ["financial_accounts", "transactions"])
    accounts: dict[str, str] = {}
    for a in cols["financial_accounts"]:
        aid = _safe_str(a.get("id"))
        if aid:
            accounts[aid] = _safe_str(a.get("nickname"), _safe_str(a.get("bank_name"), "Account"))

    docs = cols["transactions"]
    s_norm = search.lower().strip() if search else None
    cat_norm = category.lower().strip() if category else None
    type_norm = transaction_type.strip().lower() if transaction_type else None
    filtered: list[tuple[str, str, dict[str, Any]]] = []
    for doc in docs:
        try:
            doc_acc = _safe_str(doc.get("account_id"))
            if account_id and doc_acc != account_id:
                continue
            doc_type = _normalize_txn_type(doc.get("transaction_type"), doc.get("direction"))
            if type_norm and doc_type != type_norm:
                continue
            doc_cat = _safe_str(doc.get("category"))
            if cat_norm and doc_cat.lower() != cat_norm:
                continue
            tdate = _safe_str(doc.get("transaction_date"))[:10]
            if start_date and tdate < start_date:
                continue
            if end_date and tdate > end_date:
                continue
            if s_norm:
                hay = (
                    f"{_safe_str(doc.get('description'))} "
                    f"{doc_cat} "
                    f"{_safe_str(doc.get('reference'))}"
                ).lower()
                if s_norm not in hay:
                    continue
            filtered.append((tdate, _safe_str(doc.get("created_at")), doc))
        except Exception as exc:
            logger.warning(
                "Skipped unreadable transaction record during listing (%s: %s)",
                type(exc).__name__,
                _safe_str(doc.get("id"), "unknown"),
            )
            continue

    filtered.sort(key=lambda item: (item[0], item[1]), reverse=True)
    total = len(filtered)
    start = (page - 1) * page_size
    end = start + page_size
    page_items = [_format_transaction(item[2], accounts) for item in filtered[start:end]]
    return {
        "items": page_items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "has_more": end < total,
    }


def list_categories(store: BaseStore, user_id: str) -> list[dict[str, Any]]:
    custom = store.list_docs(user_id, "categories")
    items = [{**c, "user_id": None, "is_custom": False} for c in DEFAULT_CATEGORIES]
    for c in custom:
        items.append({
            "id": c["id"],
            "user_id": user_id,
            "name": c["name"],
            "kind": c["kind"],
            "is_essential": bool(c.get("is_essential", True)),
            "is_custom": True,
        })
    return items


def create_category(store: BaseStore, user_id: str, payload: CategoryCreate) -> dict[str, Any]:
    existing = list_categories(store, user_id)
    for c in existing:
        if c["name"].lower() == payload.name.lower() and c["kind"] == payload.kind:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Category '{payload.name}' already exists for {payload.kind}.",
            )
    cat_id = new_id("cat")
    doc = {
        "id": cat_id,
        "user_id": user_id,
        "name": payload.name,
        "kind": payload.kind,
        "is_essential": payload.is_essential,
        "is_custom": True,
    }
    store.set_doc(user_id, "categories", cat_id, doc)
    return doc


def delete_category(store: BaseStore, user_id: str, category_id: str) -> dict[str, Any]:
    deleted = store.delete_doc(user_id, "categories", category_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Custom category not found.")
    return {"deleted": True, "category_id": category_id}


def create_asset(store: BaseStore, user_id: str, payload: AssetCreate) -> dict[str, Any]:
    asset_id = new_id("ast")
    doc = {
        "id": asset_id,
        "user_id": user_id,
        "name": payload.name,
        "category": payload.category,
        "purchase_value_paise": rupees_to_paise(payload.purchase_value),
        "current_value_paise": rupees_to_paise(payload.current_value),
        "expected_annual_return": payload.expected_annual_return,
        "interest_rate": payload.interest_rate,
        "maturity_date": payload.maturity_date,
        "is_liquid": payload.is_liquid,
        "has_lock_in": payload.has_lock_in,
        "lock_in_until": payload.lock_in_until,
        "withdrawal_penalty_percent": payload.withdrawal_penalty_percent,
        "linked_account_id": payload.linked_account_id,
        "notes": payload.notes,
        "data_source": "manual",
    }
    saved = store.set_doc(user_id, "assets", asset_id, doc)
    return _format_asset(saved)


def list_assets(store: BaseStore, user_id: str) -> list[dict[str, Any]]:
    return [_format_asset(d) for d in store.list_docs(user_id, "assets")]


def update_asset(store: BaseStore, user_id: str, asset_id: str, payload: AssetUpdate) -> dict[str, Any]:
    doc = store.get_doc(user_id, "assets", asset_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.")
    updates = payload.model_dump(exclude_unset=True)
    if "purchase_value" in updates and updates["purchase_value"] is not None:
        doc["purchase_value_paise"] = rupees_to_paise(updates.pop("purchase_value"))
    if "current_value" in updates and updates["current_value"] is not None:
        doc["current_value_paise"] = rupees_to_paise(updates.pop("current_value"))
    doc.update(updates)
    return _format_asset(store.set_doc(user_id, "assets", asset_id, doc))


def delete_asset(store: BaseStore, user_id: str, asset_id: str) -> dict[str, Any]:
    if not store.delete_doc(user_id, "assets", asset_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.")
    return {"deleted": True, "asset_id": asset_id}


def create_liability(store: BaseStore, user_id: str, payload: LiabilityCreate) -> dict[str, Any]:
    lia_id = new_id("lia")
    doc = {
        "id": lia_id,
        "user_id": user_id,
        "name": payload.name,
        "category": payload.category,
        "lender": payload.lender,
        "original_principal_paise": rupees_to_paise(payload.original_principal),
        "outstanding_balance_paise": rupees_to_paise(payload.outstanding_balance),
        "annual_interest_rate": payload.annual_interest_rate,
        "monthly_emi_paise": rupees_to_paise(payload.monthly_emi),
        "remaining_tenure_months": payload.remaining_tenure_months,
        "interest_type": payload.interest_type,
        "due_day_of_month": payload.due_day_of_month,
        "notes": payload.notes,
        "data_source": "manual",
    }
    saved = store.set_doc(user_id, "liabilities", lia_id, doc)
    return _format_liability(saved)


def list_liabilities(store: BaseStore, user_id: str) -> list[dict[str, Any]]:
    return [_format_liability(d) for d in store.list_docs(user_id, "liabilities")]


def update_liability(store: BaseStore, user_id: str, lia_id: str, payload: LiabilityUpdate) -> dict[str, Any]:
    doc = store.get_doc(user_id, "liabilities", lia_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Liability not found.")
    updates = payload.model_dump(exclude_unset=True)
    if "outstanding_balance" in updates and updates["outstanding_balance"] is not None:
        doc["outstanding_balance_paise"] = rupees_to_paise(updates.pop("outstanding_balance"))
    if "monthly_emi" in updates and updates["monthly_emi"] is not None:
        doc["monthly_emi_paise"] = rupees_to_paise(updates.pop("monthly_emi"))
    doc.update(updates)
    return _format_liability(store.set_doc(user_id, "liabilities", lia_id, doc))


def delete_liability(store: BaseStore, user_id: str, lia_id: str) -> dict[str, Any]:
    if not store.delete_doc(user_id, "liabilities", lia_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Liability not found.")
    return {"deleted": True, "liability_id": lia_id}


def fetch_user_collections_parallel(
    store: BaseStore,
    user_id: str,
    collections: list[str],
    include_profile: bool = False,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any] | None]:
    """Fetch multiple independent user-scoped collections concurrently to minimize Firestore RTTs."""
    results: dict[str, list[dict[str, Any]]] = {}
    profile_doc: dict[str, Any] | None = None
    total_tasks = len(collections) + (1 if include_profile else 0)
    if total_tasks == 0:
        return results, None
    with ThreadPoolExecutor(max_workers=min(6, total_tasks)) as pool:
        futures = {col: pool.submit(store.list_docs, user_id, col) for col in collections}
        prof_future = pool.submit(store.get_doc, user_id, "financial_profile", "main") if include_profile else None
        for col, fut in futures.items():
            results[col] = fut.result()
        if prof_future is not None:
            profile_doc = prof_future.result()
    return results, profile_doc


def get_accounts_overview(store: BaseStore, user_id: str, include_archived: bool = False) -> dict[str, Any]:
    """Consolidated single-round-trip fetch for the Accounts & Net Worth hub."""
    cols, _ = fetch_user_collections_parallel(
        store, user_id, ["financial_accounts", "assets", "liabilities"]
    )
    accounts = []
    for doc in cols["financial_accounts"]:
        if not include_archived and doc.get("status") == "archived":
            continue
        accounts.append(_format_account(doc))
    assets = [_format_asset(d) for d in cols["assets"]]
    liabilities = [_format_liability(d) for d in cols["liabilities"]]
    return {
        "accounts": accounts,
        "assets": assets,
        "liabilities": liabilities,
    }


def compute_financial_snapshot(
    store: BaseStore,
    user_id: str,
    target_month: str | None = None,
    preloaded: dict[str, list[dict[str, Any]]] | None = None,
    preloaded_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Single authoritative financial summary derived dynamically from DB records.

    Accepts optional preloaded collections so callers like `/dashboard` never
    read Firestore collections twice.
    """
    if preloaded is None:
        preloaded, preloaded_profile = fetch_user_collections_parallel(
            store,
            user_id,
            ["financial_accounts", "assets", "liabilities", "transactions", "financial_goals"],
            include_profile=True,
        )

    accounts = [
        a for a in preloaded.get("financial_accounts", []) if a.get("status", "active") == "active"
    ]
    bank_paise = 0
    cash_paise = 0
    planning_liquid_paise = 0
    for acc in accounts:
        bal = int(acc.get("current_balance_paise", 0))
        if acc.get("account_type") == "cash_wallet":
            cash_paise += bal
        else:
            bank_paise += bal
        if acc.get("include_in_planning", True) and bal > 0:
            planning_liquid_paise += bal

    assets = preloaded.get("assets", [])
    active_acc_ids = {a["id"] for a in accounts}
    investments_paise = 0
    other_assets_paise = 0
    liquid_investments_paise = 0
    asset_allocation: dict[str, int] = defaultdict(int)
    for ast in assets:
        if ast.get("linked_account_id") and ast["linked_account_id"] in active_acc_ids:
            # Avoid double counting bank-backed accounts already counted above
            continue
        val = int(ast.get("current_value_paise", 0))
        cat = ast.get("category", "other_asset")
        asset_allocation[cat] += val
        if cat in {"other_asset", "real_estate"}:
            other_assets_paise += val
        else:
            investments_paise += val
        if ast.get("is_liquid") and not ast.get("has_lock_in"):
            penalty_pct = float(ast.get("withdrawal_penalty_percent", 0.0))
            liquid_investments_paise += round(val * (1.0 - penalty_pct / 100.0))

    if bank_paise > 0:
        asset_allocation["bank_balances"] += bank_paise
    if cash_paise > 0:
        asset_allocation["cash"] += cash_paise

    liabilities = preloaded.get("liabilities", [])
    total_liabilities_paise = sum(int(item.get("outstanding_balance_paise", 0)) for item in liabilities)
    total_emi_paise = sum(int(item.get("monthly_emi_paise", 0)) for item in liabilities)

    total_assets_paise = bank_paise + cash_paise + investments_paise + other_assets_paise
    net_worth_paise = total_assets_paise - total_liabilities_paise
    liquid_funds_paise = planning_liquid_paise + liquid_investments_paise

    # Transaction rollups for target_month (defaults to current calendar month)
    cur_month = target_month or month_key(today_iso())
    txns = preloaded.get("transactions", [])
    monthly_income_paise = 0
    monthly_expense_paise = 0
    monthly_loan_outflow_paise = 0
    monthly_investment_contrib_paise = 0
    essential_expense_paise = 0
    discretionary_expense_paise = 0
    for t in txns:
        tdate = _safe_str(t.get("transaction_date"))
        if not tdate.startswith(cur_month):
            continue
        ttype = _normalize_txn_type(t.get("transaction_type"), t.get("direction"))
        amt = abs(_safe_paise(t.get("amount_paise"), t.get("amount")))
        if ttype in {"income", "refund"}:
            monthly_income_paise += amt
        elif ttype == "expense":
            monthly_expense_paise += amt
            if t.get("is_essential", True):
                essential_expense_paise += amt
            else:
                discretionary_expense_paise += amt
        elif ttype in {"loan_principal", "loan_interest"}:
            monthly_loan_outflow_paise += amt
        elif ttype == "investment_contribution":
            monthly_investment_contrib_paise += amt
        elif ttype == "investment_withdrawal":
            # Investment withdrawal is liquidity inflow, not earned income
            pass

    monthly_surplus_paise = monthly_income_paise - monthly_expense_paise - monthly_loan_outflow_paise

    profile = preloaded_profile
    profile_estimates = None
    if profile:
        profile_estimates = {
            "monthly_income": float(profile.get("monthly_take_home_salary", 0))
            + float(profile.get("additional_monthly_income", 0)),
            "monthly_expenses": float(profile.get("monthly_living_expenses_estimate", 0)),
            "existing_obligations": float(profile.get("existing_obligations_estimate", 0)),
            "preferred_emergency_months": int(profile.get("preferred_emergency_months", 6)),
            "risk_tolerance": profile.get("risk_tolerance", "moderate"),
            "employment_type": profile.get("employment_type", "salaried"),
            "age": profile.get("age"),
        }

    goals = preloaded.get("financial_goals", [])
    return {
        "month": cur_month,
        "has_accounts": len(accounts) > 0,
        "has_transactions": len(txns) > 0,
        "account_count": len([a for a in accounts if a.get("account_type") != "cash_wallet"]),
        "wallet_count": len([a for a in accounts if a.get("account_type") == "cash_wallet"]),
        "consolidated_bank_balance": paise_to_float(bank_paise),
        "cash_in_hand": paise_to_float(cash_paise),
        "total_investments": paise_to_float(investments_paise),
        "other_assets": paise_to_float(other_assets_paise),
        "total_assets": paise_to_float(total_assets_paise),
        "total_liabilities": paise_to_float(total_liabilities_paise),
        "net_worth": paise_to_float(net_worth_paise),
        "liquid_funds": paise_to_float(liquid_funds_paise),
        "monthly_income": paise_to_float(monthly_income_paise),
        "monthly_expenses": paise_to_float(monthly_expense_paise),
        "essential_expenses": paise_to_float(essential_expense_paise),
        "discretionary_expenses": paise_to_float(discretionary_expense_paise),
        "monthly_loan_outflow": paise_to_float(monthly_loan_outflow_paise),
        "monthly_investment_contributions": paise_to_float(monthly_investment_contrib_paise),
        "monthly_surplus": paise_to_float(monthly_surplus_paise),
        "upcoming_emi_total": paise_to_float(total_emi_paise),
        "asset_allocation": {k: paise_to_float(v) for k, v in asset_allocation.items() if v > 0},
        "goals_count": len(goals),
        "liabilities_count": len(liabilities),
        "assets_count": len(assets),
        "profile_estimates": profile_estimates,
        "data_source_note": (
            "Balances come from active accounts/wallets; monthly cash flows come from recorded "
            "transactions excluding internal transfers. Profile estimates are separate."
        ),
    }
