"""Accounts, cash wallets, transfers, transactions, categories, statements, assets, liabilities & ML routes."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field

from app.config.settings import Settings, get_settings
from app.document_processing.statement_parser import parse_statement_file
from app.financial_engine.health import assess_financial_health
from app.ml_engine.analytics_and_forecast import analyze_spending, forecast_expenses
from app.ml_engine.categorizer import TransactionCategorizer, detect_possible_internal_transfers
from app.repositories.store import BaseStore, get_store
from app.schemas.accounts import (
    AccountCreate,
    AccountReconcileRequest,
    AccountResponse,
    AccountUpdate,
    AssetCreate,
    AssetResponse,
    AssetUpdate,
    CategoryCreate,
    CategoryResponse,
    LiabilityCreate,
    LiabilityResponse,
    LiabilityUpdate,
    TransactionCreate,
    TransactionResponse,
    TransactionUpdate,
    TransferCreate,
    TransferResponse,
)
from app.schemas.common import MessageResponse, PaginatedResponse
from app.security.auth import AuthenticatedUser, get_current_user
from app.services import ledger_service
from app.utils.ids import fingerprint_transaction, new_id

router = APIRouter()
logger = logging.getLogger(__name__)

_categorizer_instance: TransactionCategorizer | None = None


def get_categorizer() -> TransactionCategorizer:
    global _categorizer_instance
    if _categorizer_instance is None:
        _categorizer_instance = TransactionCategorizer()
    return _categorizer_instance


# --- Bank Accounts ---
@router.get("/accounts", response_model=list[AccountResponse], tags=["Accounts"])
async def list_accounts(
    include_archived: bool = False,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.list_accounts(store, user.uid, include_archived=include_archived)


@router.post("/accounts", response_model=AccountResponse, status_code=status.HTTP_201_CREATED, tags=["Accounts"])
async def create_account(
    payload: AccountCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.create_account(store, user.uid, payload)


@router.get("/accounts/overview", tags=["Accounts"])
async def accounts_overview(
    include_archived: bool = False,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    """Consolidated single-round-trip endpoint for accounts, assets, and liabilities."""
    return ledger_service.get_accounts_overview(store, user.uid, include_archived=include_archived)


@router.get("/accounts/{account_id}", response_model=AccountResponse, tags=["Accounts"])
async def get_account(
    account_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.get_account(store, user.uid, account_id)


@router.patch("/accounts/{account_id}", response_model=AccountResponse, tags=["Accounts"])
async def update_account(
    account_id: str,
    payload: AccountUpdate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.update_account(store, user.uid, account_id, payload)


@router.delete("/accounts/{account_id}", response_model=AccountResponse, tags=["Accounts"])
async def archive_account(
    account_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.archive_account(store, user.uid, account_id)


@router.post("/accounts/{account_id}/reconcile", response_model=AccountResponse, tags=["Accounts"])
async def reconcile_account(
    account_id: str,
    payload: AccountReconcileRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.reconcile_account(store, user.uid, account_id, payload)


@router.get("/accounts/{account_id}/ledger-check", tags=["Accounts"])
async def check_account_ledger(
    account_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.recalculate_account_balance(store, user.uid, account_id)


# --- Cash Wallets ---
@router.get("/wallets", response_model=list[AccountResponse], tags=["Wallets"])
async def list_wallets(
    include_archived: bool = False,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.list_accounts(store, user.uid, include_archived=include_archived, wallets_only=True)


@router.post("/wallets", response_model=AccountResponse, status_code=status.HTTP_201_CREATED, tags=["Wallets"])
async def create_wallet(
    payload: AccountCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    wallet_payload = payload.model_copy(update={"account_type": "cash_wallet"})
    return ledger_service.create_account(store, user.uid, wallet_payload)


# --- Internal Transfers ---
@router.get("/transfers", response_model=list[TransferResponse], tags=["Transfers"])
async def list_transfers(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.list_transfers(store, user.uid)


@router.post("/transfers", response_model=TransferResponse, status_code=status.HTTP_201_CREATED, tags=["Transfers"])
async def create_transfer(
    payload: TransferCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.create_transfer(store, user.uid, payload)


@router.delete("/transfers/{transfer_id}", response_model=MessageResponse, tags=["Transfers"])
async def delete_transfer(
    transfer_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    res = ledger_service.delete_transfer(store, user.uid, transfer_id)
    return MessageResponse(message="Transfer reversed and deleted.", data=res)


# --- Transactions ---
@router.get("/transactions", response_model=PaginatedResponse[TransactionResponse], tags=["Transactions"])
async def list_transactions(
    account_id: str | None = None,
    transaction_type: str | None = None,
    category: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    try:
        return ledger_service.list_transactions(
            store,
            user.uid,
            account_id=account_id,
            transaction_type=transaction_type,
            category=category,
            start_date=start_date,
            end_date=end_date,
            search=search,
            page=page,
            page_size=page_size,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("GET /transactions failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to load transactions right now. Please retry.",
        ) from exc


@router.post("/transactions", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED, tags=["Transactions"])
async def create_transaction(
    payload: TransactionCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    cat_pred = get_categorizer().predict(payload.description, payload.transaction_type)
    # Record correction feedback if user explicitly overrode prediction
    if payload.category and cat_pred["category"] != payload.category:
        fb_id = new_id("fb")
        store.set_doc(
            user.uid,
            "category_feedback",
            fb_id,
            {
                "id": fb_id,
                "description": payload.description,
                "predicted_category": cat_pred["category"],
                "corrected_category": payload.category,
                "transaction_type": payload.transaction_type,
            },
        )
    return ledger_service.create_transaction(
        store,
        user.uid,
        payload,
        predicted_category=cat_pred["category"],
        category_confidence=cat_pred["confidence"],
        category_source=cat_pred["source"],
    )


@router.patch("/transactions/{txn_id}", response_model=TransactionResponse, tags=["Transactions"])
async def update_transaction(
    txn_id: str,
    payload: TransactionUpdate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    updated = ledger_service.update_transaction(store, user.uid, txn_id, payload)
    if payload.category and updated.get("predicted_category") and updated["predicted_category"] != payload.category:
        fb_id = new_id("fb")
        store.set_doc(
            user.uid,
            "category_feedback",
            fb_id,
            {
                "id": fb_id,
                "description": updated["description"],
                "predicted_category": updated["predicted_category"],
                "corrected_category": payload.category,
            },
        )
    return updated


@router.delete("/transactions/{txn_id}", response_model=MessageResponse, tags=["Transactions"])
async def delete_transaction(
    txn_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    res = ledger_service.delete_transaction(store, user.uid, txn_id)
    return MessageResponse(message="Transaction deleted and account balance updated.", data=res)


class CategorizePreviewRequest(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    transaction_type: str = "expense"


@router.post("/transactions/categorize", tags=["Transactions"])
async def preview_category(
    payload: CategorizePreviewRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    cat = get_categorizer()
    return {**cat.predict(payload.description, payload.transaction_type), "model_metrics": cat.metrics}


# --- Categories ---
@router.get("/categories", response_model=list[CategoryResponse], tags=["Categories"])
async def list_categories(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.list_categories(store, user.uid)


@router.post("/categories", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED, tags=["Categories"])
async def create_category(
    payload: CategoryCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.create_category(store, user.uid, payload)


@router.delete("/categories/{category_id}", response_model=MessageResponse, tags=["Categories"])
async def delete_category(
    category_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    res = ledger_service.delete_category(store, user.uid, category_id)
    return MessageResponse(message="Custom category deleted.", data=res)


# --- Statement Upload & Review ---
@router.post("/statements/parse", tags=["Statements"])
async def parse_statement(
    file: UploadFile = File(...),
    account_id: str = Form(...),
    bank_format: str | None = Form(default=None),
    password: str | None = Form(default=None),
    column_mapping_json: str | None = Form(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
):
    t_total_start = time.perf_counter()
    # Ensure target account belongs to user
    ledger_service.get_account(store, user.uid, account_id)

    filename = file.filename or "statement"
    ext = Path(filename).suffix.lower()
    if ext not in settings.allowed_extensions_set:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(settings.allowed_extensions_set))}.",
        )
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
        )

    mapping = None
    if column_mapping_json:
        try:
            mapping = json.loads(column_mapping_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid column_mapping_json: {exc}") from exc

    t_extract_start = time.perf_counter()
    try:
        parsed = parse_statement_file(
            filename=filename,
            content=content,
            account_id=account_id,
            bank_hint=bank_format,
            password=password,
            column_mapping=mapping,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    pdf_extract_ms = (time.perf_counter() - t_extract_start) * 1000

    t_read_start = time.perf_counter()
    existing_txns = store.list_docs(user.uid, "transactions")
    db_read_ms = (time.perf_counter() - t_read_start) * 1000

    t_dedup_start = time.perf_counter()
    existing_fps: set[str] = set()
    for t in existing_txns:
        if ledger_service._safe_str(t.get("account_id")) != account_id:
            continue
        t_type = ledger_service._normalize_txn_type(t.get("transaction_type"), t.get("direction"))
        t_dir = ledger_service._normalize_direction(t.get("direction"), t_type)
        existing_fps.add(
            fingerprint_transaction(
                account_id,
                ledger_service._safe_str(t.get("transaction_date"))[:10],
                abs(ledger_service._safe_paise(t.get("amount_paise"), t.get("amount"))),
                t_dir,
                ledger_service._safe_str(t.get("description")),
                ledger_service._safe_str(t.get("reference")),
            )
        )
    dedup_ms = (time.perf_counter() - t_dedup_start) * 1000

    t_ml_start = time.perf_counter()
    cat = get_categorizer()
    preds = cat.predict_batch([(r["description"], r["transaction_type"]) for r in parsed.transactions])
    ml_categorize_ms = (time.perf_counter() - t_ml_start) * 1000

    enriched: list[dict[str, Any]] = []
    seen_in_file: set[str] = set()
    dup_count = 0
    for row, pred in zip(parsed.transactions, preds, strict=True):
        fp = row["fingerprint"]
        is_dup = fp in existing_fps or fp in seen_in_file
        seen_in_file.add(fp)
        if is_dup:
            dup_count += 1
        enriched.append({
            **row,
            "account_id": account_id,
            "is_duplicate": is_dup,
            "selected_for_import": not is_dup,
            "suggested_category": pred["category"],
            "category_confidence": pred["confidence"],
            "category_source": pred["source"],
            "needs_manual_review": pred.get("needs_review", False),
            "is_essential": pred["is_essential"],
        })

    t_xfer_start = time.perf_counter()
    transfer_hints = detect_possible_internal_transfers(enriched, existing_txns)
    transfer_detect_ms = (time.perf_counter() - t_xfer_start) * 1000

    total_credits = round(sum(float(r.get("credit") or 0.0) for r in enriched), 2)
    total_debits = round(sum(float(r.get("debit") or 0.0) for r in enriched), 2)
    import_id = new_id("imp")
    timings_ms = {
        "pdf_extract_ms": round(pdf_extract_ms, 1),
        "db_read_ms": round(db_read_ms, 1),
        "dedup_ms": round(dedup_ms, 1),
        "ml_categorize_ms": round(ml_categorize_ms, 1),
        "transfer_detect_ms": round(transfer_detect_ms, 1),
    }
    import_doc = {
        "id": import_id,
        "account_id": account_id,
        "filename": filename,
        "bank_format": parsed.bank_format,
        "is_scanned": parsed.is_scanned,
        "ocr_engine": parsed.ocr_engine,
        "page_count": parsed.page_count,
        "page_counts": parsed.page_counts or [],
        "rejected_rows": parsed.rejected_rows or [],
        "expected_count": parsed.expected_count,
        "complete": parsed.complete,
        "extracted_count": len(enriched),
        "duplicate_count": dup_count,
        "total_credits": total_credits,
        "total_debits": total_debits,
        "opening_balance": parsed.opening_balance,
        "closing_balance": parsed.closing_balance,
        "reconciled": parsed.reconciled,
        "requires_manual_mapping": parsed.requires_manual_mapping,
        "detected_columns": parsed.detected_columns,
        "warnings": parsed.warnings,
        "transfer_hints": transfer_hints,
        "status": "pending_review",
    }
    t_write_start = time.perf_counter()
    store.set_doc(user.uid, "statement_imports", import_id, import_doc)
    timings_ms["db_write_ms"] = round((time.perf_counter() - t_write_start) * 1000, 1)
    timings_ms["total_ms"] = round((time.perf_counter() - t_total_start) * 1000, 1)
    return {**import_doc, "transactions": enriched, "timings_ms": timings_ms}


class ParseOcrTextRequest(BaseModel):
    account_id: str
    filename: str = "scanned_statement"
    raw_text: str = Field(min_length=1, max_length=250_000)
    page_count: int = Field(default=1, ge=1, le=50)
    bank_format: str | None = None
    ocr_engine: str = "google_mlkit_on_device"


@router.post("/statements/parse-text", tags=["Statements"])
async def parse_ocr_statement_text(
    payload: ParseOcrTextRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    """Parse OCR text extracted on-device (Google ML Kit) through the standard pipeline.

    Keeps OCR completely off Render's 512 MB free-tier memory while reusing exact
    deduplication, ML categorisation, transfer detection & balance reconciliation.
    """
    from app.document_processing.statement_parser import (
        _extract_lines_to_transactions,
        _reconcile_balances,
    )

    t_total_start = time.perf_counter()
    ledger_service.get_account(store, user.uid, payload.account_id)
    warnings: list[str] = [
        f"Extracted on-device using {payload.ocr_engine}; please review dates, amounts, and categories carefully before importing."
    ]
    t_extract_start = time.perf_counter()
    lines = payload.raw_text.splitlines()
    raw_rows = _extract_lines_to_transactions(lines, payload.account_id, warnings)
    opening_bal, closing_bal, reconciled = _reconcile_balances(raw_rows, warnings)
    pdf_extract_ms = (time.perf_counter() - t_extract_start) * 1000

    t_read_start = time.perf_counter()
    existing_txns = store.list_docs(user.uid, "transactions")
    db_read_ms = (time.perf_counter() - t_read_start) * 1000

    t_dedup_start = time.perf_counter()
    existing_fps: set[str] = set()
    for t in existing_txns:
        if ledger_service._safe_str(t.get("account_id")) != payload.account_id:
            continue
        t_type = ledger_service._normalize_txn_type(t.get("transaction_type"), t.get("direction"))
        t_dir = ledger_service._normalize_direction(t.get("direction"), t_type)
        existing_fps.add(
            fingerprint_transaction(
                payload.account_id,
                ledger_service._safe_str(t.get("transaction_date"))[:10],
                abs(ledger_service._safe_paise(t.get("amount_paise"), t.get("amount"))),
                t_dir,
                ledger_service._safe_str(t.get("description")),
                ledger_service._safe_str(t.get("reference")),
            )
        )
    dedup_ms = (time.perf_counter() - t_dedup_start) * 1000

    t_ml_start = time.perf_counter()
    cat = get_categorizer()
    preds = cat.predict_batch([(r["description"], r["transaction_type"]) for r in raw_rows])
    ml_categorize_ms = (time.perf_counter() - t_ml_start) * 1000

    enriched: list[dict[str, Any]] = []
    seen_in_file: set[str] = set()
    dup_count = 0
    for row, pred in zip(raw_rows, preds, strict=True):
        fp = row["fingerprint"]
        is_dup = fp in existing_fps or fp in seen_in_file
        seen_in_file.add(fp)
        if is_dup:
            dup_count += 1
        enriched.append({
            **row,
            "account_id": payload.account_id,
            "is_duplicate": is_dup,
            "selected_for_import": not is_dup,
            "suggested_category": pred["category"],
            "category_confidence": pred["confidence"],
            "category_source": pred["source"],
            "needs_manual_review": pred.get("needs_review", False),
            "is_essential": pred["is_essential"],
        })

    t_xfer_start = time.perf_counter()
    transfer_hints = detect_possible_internal_transfers(enriched, existing_txns)
    transfer_detect_ms = (time.perf_counter() - t_xfer_start) * 1000
    import_id = new_id("imp")
    import_doc = {
        "id": import_id,
        "account_id": payload.account_id,
        "filename": payload.filename,
        "bank_format": payload.bank_format or "on_device_ocr",
        "is_scanned": True,
        "ocr_engine": payload.ocr_engine,
        "page_count": payload.page_count,
        "extracted_count": len(enriched),
        "duplicate_count": dup_count,
        "opening_balance": opening_bal,
        "closing_balance": closing_bal,
        "reconciled": reconciled,
        "requires_manual_mapping": False,
        "detected_columns": None,
        "warnings": warnings,
        "transfer_hints": transfer_hints,
        "status": "pending_review",
    }
    t_write_start = time.perf_counter()
    store.set_doc(user.uid, "statement_imports", import_id, import_doc)
    timings_ms = {
        "pdf_extract_ms": round(pdf_extract_ms, 1),
        "db_read_ms": round(db_read_ms, 1),
        "dedup_ms": round(dedup_ms, 1),
        "ml_categorize_ms": round(ml_categorize_ms, 1),
        "transfer_detect_ms": round(transfer_detect_ms, 1),
        "db_write_ms": round((time.perf_counter() - t_write_start) * 1000, 1),
        "total_ms": round((time.perf_counter() - t_total_start) * 1000, 1),
    }
    return {**import_doc, "transactions": enriched, "timings_ms": timings_ms}


class ImportRow(BaseModel):
    transaction_date: str
    description: str
    amount: float = Field(gt=0)
    transaction_type: str
    category: str | None = None
    reference: str | None = None
    is_essential: bool = True
    payment_method: str = "net_banking"


class StatementConfirmRequest(BaseModel):
    import_id: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=120)
    account_id: str
    rows: list[ImportRow] = Field(min_length=1, max_length=5000)
    skip_duplicates: bool = True


@router.post("/statements/confirm", tags=["Statements"])
async def confirm_statement_import(
    payload: StatementConfirmRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.bulk_create_transactions(
        store=store,
        user_id=user.uid,
        account_id=payload.account_id,
        rows=[row.model_dump() for row in payload.rows],
        skip_duplicates=payload.skip_duplicates,
        idempotency_key=payload.idempotency_key,
        import_id=payload.import_id,
    )


@router.get("/statements/history", tags=["Statements"])
async def list_statement_imports(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return store.list_docs(user.uid, "statement_imports")


# --- Assets & Liabilities ---
@router.get("/assets", response_model=list[AssetResponse], tags=["Assets"])
async def list_assets(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.list_assets(store, user.uid)


@router.post("/assets", response_model=AssetResponse, status_code=status.HTTP_201_CREATED, tags=["Assets"])
async def create_asset(
    payload: AssetCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.create_asset(store, user.uid, payload)


@router.patch("/assets/{asset_id}", response_model=AssetResponse, tags=["Assets"])
async def update_asset(
    asset_id: str,
    payload: AssetUpdate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.update_asset(store, user.uid, asset_id, payload)


@router.delete("/assets/{asset_id}", response_model=MessageResponse, tags=["Assets"])
async def delete_asset(
    asset_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    res = ledger_service.delete_asset(store, user.uid, asset_id)
    return MessageResponse(message="Asset deleted.", data=res)


@router.get("/liabilities", response_model=list[LiabilityResponse], tags=["Liabilities"])
async def list_liabilities(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.list_liabilities(store, user.uid)


@router.post("/liabilities", response_model=LiabilityResponse, status_code=status.HTTP_201_CREATED, tags=["Liabilities"])
async def create_liability(
    payload: LiabilityCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.create_liability(store, user.uid, payload)


@router.patch("/liabilities/{liability_id}", response_model=LiabilityResponse, tags=["Liabilities"])
async def update_liability(
    liability_id: str,
    payload: LiabilityUpdate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return ledger_service.update_liability(store, user.uid, liability_id, payload)


@router.delete("/liabilities/{liability_id}", response_model=MessageResponse, tags=["Liabilities"])
async def delete_liability(
    liability_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    res = ledger_service.delete_liability(store, user.uid, liability_id)
    return MessageResponse(message="Liability deleted.", data=res)


# --- Analytics, Expense Forecasting & Financial Health ---
@router.get("/analytics", tags=["Analytics"])
async def get_analytics(
    months: int = Query(default=12, ge=1, le=36),
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    txns = store.list_docs(user.uid, "transactions")
    review_docs = store.list_docs(user.uid, "anomaly_reviews")
    reviewed_map = {str(d.get("transaction_id")): str(d.get("status", "pending")) for d in review_docs}
    return analyze_spending(txns, months_window=months, reviewed_anomalies=reviewed_map)


@router.post("/analytics/anomalies/review", tags=["Analytics"])
async def review_anomaly(
    payload: dict,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    txn_id = str(payload.get("transaction_id", "")).strip()
    decision = str(payload.get("status", "")).strip().lower()
    if not txn_id or decision not in {"confirmed", "dismissed"}:
        raise HTTPException(status_code=422, detail="Provide valid transaction_id and status ('confirmed' or 'dismissed').")
    if not store.get_doc(user.uid, "transactions", txn_id):
        raise HTTPException(status_code=404, detail="Transaction not found.")
    doc = {"id": txn_id, "transaction_id": txn_id, "status": decision}
    store.set_doc(user.uid, "anomaly_reviews", txn_id, doc)
    return {"status": "ok", **doc}


@router.get("/ml/model-info", tags=["Analytics"])
async def get_ml_model_info(
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Return actual loaded ML categorizer metrics and controlled benchmark metadata."""
    import json

    cat = get_categorizer()
    models_dir = cat.model_path.parent
    metrics = dict(cat.metrics) if cat.is_loaded else {}
    if not metrics and (models_dir / "metrics.json").exists():
        metrics = json.loads((models_dir / "metrics.json").read_text(encoding="utf-8"))
    benchmarks = {}
    bench_path = models_dir / "ml_benchmarks.json"
    if bench_path.exists():
        benchmarks = json.loads(bench_path.read_text(encoding="utf-8"))
    return {
        "categorizer_loaded": cat.is_loaded,
        "categorizer": {
            "model_type": metrics.get("model_type"),
            "selected_classifier": metrics.get("selected_classifier"),
            "training_corpus_size": metrics.get("training_corpus_size"),
            "unseen_benchmark_size": metrics.get("unseen_benchmark_size"),
            "classes_count": len(metrics.get("classes", [])),
            "holdout_accuracy": metrics.get("holdout_accuracy"),
            "holdout_weighted_f1": metrics.get("holdout_weighted_f1"),
            "holdout_macro_f1": metrics.get("holdout_macro_f1"),
            "unseen_accuracy": metrics.get("unseen_accuracy"),
            "unseen_weighted_f1": metrics.get("unseen_weighted_f1"),
            "cv_5fold_mean_f1": metrics.get("cv_5fold_mean_f1"),
            "cv_5fold_std_f1": metrics.get("cv_5fold_std_f1"),
            "confidence_policy": metrics.get("confidence_policy"),
            "corpus_note": metrics.get("corpus_note"),
        },
        "forecasting": {
            "algorithms": ["Moving Average Baseline", "Ridge Linear Regression", "Random Forest Regression"],
            "evaluation_method": "Chronological 75/25 holdout split (MAE & RMSE)",
            "min_months_for_ml": 6,
        },
        "anomaly_detection": {
            "algorithm": "Isolation Forest (fallback: IQR rule when < 15 expenses)",
            "features": ["log1p(amount)", "amount / category_median", "category_frequency_share", "is_weekend"],
            "min_expenses_for_if": 15,
        },
        "controlled_benchmarks": benchmarks,
    }


@router.get("/predictions", tags=["Predictions"])
async def get_predictions(
    horizon_months: int = Query(default=3, ge=1, le=12),
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    txns = store.list_docs(user.uid, "transactions")
    profile = store.get_doc(user.uid, "financial_profile", "main") or {}
    prof_income = float(profile.get("monthly_take_home_salary", 0)) + float(profile.get("additional_monthly_income", 0))
    result = forecast_expenses(txns, horizon_months=horizon_months, profile_monthly_income=prof_income)
    store.set_doc(user.uid, "predictions", f"forecast_{horizon_months}m", result)
    return result


@router.get("/financial-health", tags=["Financial Health"])
async def get_financial_health(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    snapshot = ledger_service.compute_financial_snapshot(store, user.uid)
    txns = store.list_docs(user.uid, "transactions")
    spending = analyze_spending(txns)
    profile = snapshot.get("profile_estimates") or {}
    health = assess_financial_health(
        total_assets=snapshot["total_assets"],
        total_liabilities=snapshot["total_liabilities"],
        liquid_funds=snapshot["liquid_funds"],
        monthly_income=snapshot["monthly_income"] or float(profile.get("monthly_income", 0.0)),
        monthly_expenses=snapshot["monthly_expenses"] or float(profile.get("monthly_expenses", 0.0)),
        monthly_emi=snapshot["upcoming_emi_total"] or float(profile.get("existing_obligations", 0.0)),
        preferred_emergency_months=int(profile.get("preferred_emergency_months", 6)),
        expense_growth_pct=spending.get("expense_growth_pct"),
    )
    store.set_doc(user.uid, "financial_health", "latest", health)
    return health
