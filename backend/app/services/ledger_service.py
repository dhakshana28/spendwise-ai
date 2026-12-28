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

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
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
from app.utils.ids import mask_account_number, new_id
from app.utils.money import paise_to_float, rupees_to_paise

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
    opening_paise = int(doc.get("opening_balance_paise", 0))
    current_paise = int(doc.get("current_balance_paise", opening_paise))
    od_paise = int(doc.get("overdraft_limit_paise", 0))
    return {
        "id": doc["id"],
        "user_id": doc["user_id"],
        "bank_name": doc["bank_name"],
        "nickname": doc["nickname"],
        "account_type": doc["account_type"],
        "masked_account_number": doc.get("masked_account_number"),
        "opening_balance": paise_to_float(opening_paise),
        "current_balance": paise_to_float(current_paise),
        "opening_balance_paise": opening_paise,
        "current_balance_paise": current_paise,
        "overdraft_limit": paise_to_float(od_paise),
        "currency": doc.get("currency", "INR"),
        "balance_updated_at": doc.get("balance_updated_at", doc.get("updated_at", "")),
        "status": doc.get("status", "active"),
        "include_in_planning": bool(doc.get("include_in_planning", True)),
        "is_primary": bool(doc.get("is_primary", False)),
        "is_wallet": doc.get("account_type") == "cash_wallet",
        "verification_status": "manually_recorded",
        "data_source": doc.get("data_source", "manual"),
        "notes": doc.get("notes"),
        "created_at": doc.get("created_at", ""),
        "updated_at": doc.get("updated_at", ""),
    }


def _format_transaction(doc: dict[str, Any], account_names: dict[str, str] | None = None) -> dict[str, Any]:
    amount_paise = int(doc.get("amount_paise", 0))
    return {
        "id": doc["id"],
        "user_id": doc["user_id"],
        "account_id": doc["account_id"],
        "account_name": (account_names or {}).get(doc["account_id"], doc.get("account_name")),
        "transaction_type": doc["transaction_type"],
        "direction": doc.get("direction", txn_direction(doc["transaction_type"])),
        "amount": paise_to_float(amount_paise),
        "amount_paise": amount_paise,
        "category": doc.get("category", "Other expenses"),
        "predicted_category": doc.get("predicted_category"),
        "category_confidence": doc.get("category_confidence"),
        "category_source": doc.get("category_source"),
        "description": doc.get("description", ""),
        "transaction_date": doc.get("transaction_date", today_iso()),
        "payment_method": doc.get("payment_method", "upi"),
        "reference": doc.get("reference"),
        "is_recurring": bool(doc.get("is_recurring", False)),
        "recurring_frequency": doc.get("recurring_frequency"),
        "is_essential": bool(doc.get("is_essential", True)),
        "transfer_id": doc.get("transfer_id"),
        "data_source": doc.get("data_source", "manual"),
        "created_at": doc.get("created_at", ""),
        "updated_at": doc.get("updated_at", ""),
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
    items.sort(key=lambda x: (x.get("transfer_date", ""), x.get("created_at", "")), reverse=True)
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
    accounts = {a["id"]: a["nickname"] for a in store.list_docs(user_id, "financial_accounts")}
    docs = store.list_docs(user_id, "transactions")
    s_norm = search.lower().strip() if search else None
    filtered: list[dict[str, Any]] = []
    for doc in docs:
        if account_id and doc.get("account_id") != account_id:
            continue
        if transaction_type and doc.get("transaction_type") != transaction_type:
            continue
        if category and doc.get("category", "").lower() != category.lower():
            continue
        tdate = doc.get("transaction_date", "")
        if start_date and tdate < start_date:
            continue
        if end_date and tdate > end_date:
            continue
        if s_norm:
            hay = f"{doc.get('description', '')} {doc.get('category', '')} {doc.get('reference', '')}".lower()
            if s_norm not in hay:
                continue
        filtered.append(doc)
    filtered.sort(key=lambda x: (x.get("transaction_date", ""), x.get("created_at", "")), reverse=True)
    total = len(filtered)
    start = (page - 1) * page_size
    end = start + page_size
    page_items = [_format_transaction(d, accounts) for d in filtered[start:end]]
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
        tdate = t.get("transaction_date", "")
        if not tdate.startswith(cur_month):
            continue
        ttype = t.get("transaction_type")
        amt = int(t.get("amount_paise", 0))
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
