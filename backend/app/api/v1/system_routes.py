"""Auth, profile, settings, dashboard, notifications & reports routers."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.config.settings import Settings, get_settings
from app.financial_engine.health import assess_financial_health
from app.ml_engine.analytics_and_forecast import analyze_spending, forecast_expenses
from app.repositories.store import BaseStore, get_store
from app.schemas.common import HealthResponse, MessageResponse
from app.schemas.profile import (
    AuthMeResponse,
    FinancialProfilePayload,
    FinancialProfileResponse,
    SettingsPayload,
    SettingsResponse,
)
from app.security.auth import AuthenticatedUser, get_current_user, get_firebase_app
from app.services.ledger_service import (
    _format_transaction,
    compute_financial_snapshot,
    fetch_user_collections_parallel,
    list_accounts,
    list_assets,
    list_liabilities,
)
from app.services.report_generator import generate_financial_report_pdf
from app.utils.dates import parse_date_flexible, today_iso, utc_now_iso
from app.utils.ids import new_id
from app.utils.money import format_inr

router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check(settings: Settings = Depends(get_settings)):
    from app.api.v1.data_routes import get_categorizer

    ocr_available = False
    try:
        import paddleocr  # type: ignore[import-not-found]  # noqa: F401

        ocr_available = True
    except ImportError:
        ocr_available = False

    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version="1.0.0",
        environment=settings.app_env,
        storage_backend=settings.storage_backend,
        firebase_configured=bool(get_firebase_app(settings) is not None),
        gemini_configured=bool(settings.gemini_api_key),
        ml_categorizer_loaded=get_categorizer().is_loaded,
        ocr_available=ocr_available,
        timestamp=utc_now_iso(),
    )


@router.get("/auth/me", response_model=AuthMeResponse, tags=["Auth"])
async def auth_me(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    profile = store.get_doc(user.uid, "financial_profile", "main")
    user_settings = store.get_doc(user.uid, "settings", "main")
    return AuthMeResponse(
        uid=user.uid,
        email=user.email,
        email_verified=user.email_verified,
        auth_provider=user.auth_provider,
        has_profile=profile is not None,
        has_consent_for_ai=bool(user_settings and user_settings.get("ai_data_consent")),
    )


@router.get("/auth/export-data", tags=["Auth"])
async def export_user_data(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    """Export all user-owned financial data in portable JSON format."""
    collections = (
        "financial_profile",
        "settings",
        "financial_accounts",
        "transactions",
        "fund_transfers",
        "categories",
        "assets",
        "liabilities",
        "loans",
        "financial_goals",
        "budgets",
        "calendar_events",
        "calendar_reviews",
        "anomaly_reviews",
        "statement_imports",
        "financial_scenarios",
        "stress_tests",
        "ai_conversations",
        "notifications",
    )
    export_payload = {
        "exported_at": utc_now_iso(),
        "user_id": user.uid,
        "collections": {col: store.list_docs(user.uid, col) for col in collections},
    }
    return export_payload


@router.delete("/auth/delete-data", response_model=MessageResponse, tags=["Auth"])
async def delete_user_data(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    """Permanently purge all server-stored records for the authenticated user."""
    count = store.delete_all_user_data(user.uid)
    return MessageResponse(message="All user financial records permanently deleted.", data={"deleted_documents": count})


@router.get("/profile", response_model=FinancialProfileResponse | None, tags=["Profile"])
async def get_profile(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return store.get_doc(user.uid, "financial_profile", "main")


@router.put("/profile", response_model=FinancialProfileResponse, tags=["Profile"])
async def upsert_profile(
    payload: FinancialProfilePayload,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    data = payload.model_dump()
    data["data_source"] = "profile_estimate"
    saved = store.set_doc(user.uid, "financial_profile", "main", data, merge=True)
    return saved


@router.get("/settings", response_model=SettingsResponse, tags=["Settings"])
async def get_user_settings(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    doc = store.get_doc(user.uid, "settings", "main")
    if doc:
        return doc
    defaults = SettingsPayload().model_dump()
    return store.set_doc(user.uid, "settings", "main", defaults)


@router.put("/settings", response_model=SettingsResponse, tags=["Settings"])
async def update_user_settings(
    payload: SettingsPayload,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    return store.set_doc(user.uid, "settings", "main", payload.model_dump(), merge=True)


@router.get("/dashboard", tags=["Dashboard"])
async def get_dashboard(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    include_forecast: bool = Query(default=False),
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    # Single parallel Firestore batch (zero duplicate collection reads)
    cols, profile_doc = fetch_user_collections_parallel(
        store,
        user.uid,
        ["financial_accounts", "assets", "liabilities", "transactions", "financial_goals"],
        include_profile=True,
    )
    snapshot = compute_financial_snapshot(
        store,
        user.uid,
        target_month=month,
        preloaded=cols,
        preloaded_profile=profile_doc,
    )
    txns = cols["transactions"]
    # Defer expensive IsolationForest fit from critical Home load (runs on /analytics)
    spending = analyze_spending(txns, months_window=6, include_anomalies=False)
    profile = snapshot.get("profile_estimates") or {}

    eff_income = snapshot["monthly_income"] or float(profile.get("monthly_income", 0.0))
    eff_expenses = snapshot["monthly_expenses"] or float(profile.get("monthly_expenses", 0.0))
    eff_emi = snapshot["upcoming_emi_total"] or float(profile.get("existing_obligations", 0.0))

    health = assess_financial_health(
        total_assets=snapshot["total_assets"],
        total_liabilities=snapshot["total_liabilities"],
        liquid_funds=snapshot["liquid_funds"],
        monthly_income=eff_income,
        monthly_expenses=eff_expenses,
        monthly_emi=eff_emi,
        preferred_emergency_months=int(profile.get("preferred_emergency_months", 6)),
        expense_growth_pct=spending.get("expense_growth_pct"),
    )
    # Defer heavy Linear/RandomForest training from Home critical path unless requested
    if include_forecast:
        forecast = forecast_expenses(txns, horizon_months=3, profile_monthly_income=eff_income)
        forecast_preview = {
            "status": forecast["status"],
            "selected_model": forecast["selected_model"],
            "forecasts": forecast["forecasts"],
        }
    else:
        forecast_preview = {
            "status": "deferred",
            "selected_model": "none",
            "forecasts": [],
        }

    goals = cols["financial_goals"]
    account_names = {
        str(a.get("id")): str(a.get("nickname") or a.get("bank_name") or "Account")
        for a in cols["financial_accounts"]
        if a.get("id")
    }
    recent_txns = [
        _format_transaction(t, account_names)
        for t in sorted(
            txns,
            key=lambda x: (str(x.get("transaction_date") or ""), str(x.get("created_at") or "")),
            reverse=True,
        )[:8]
    ]

    insights: list[str] = []
    if not snapshot["has_accounts"]:
        insights.append("Start by adding your bank accounts or cash wallet to track your real net worth.")
    if snapshot["has_transactions"] and spending.get("expense_growth_pct") is not None:
        eg = spending["expense_growth_pct"]
        if eg > 15:
            insights.append(f"Your recorded expenses increased by {eg:.1f}% compared with the prior month.")
        elif eg < -10:
            insights.append(f"Great discipline: expenses decreased by {abs(eg):.1f}% vs the prior month.")
    if health.get("emergency_fund_months") is not None:
        em_m = health["emergency_fund_months"]
        target_m = int(profile.get("preferred_emergency_months", 6))
        if em_m < target_m:
            insights.append(
                f"Liquid reserves currently cover ~{em_m:.1f} months of expenses (target: {target_m} months)."
            )

    return {
        "snapshot": snapshot,
        "financial_health": health,
        "spending_summary": {
            "category_breakdown": spending.get("category_breakdown", [])[:6],
            "monthly_trends": spending.get("monthly_trends", []),
            "expense_growth_pct": spending.get("expense_growth_pct"),
        },
        "forecast_preview": forecast_preview,
        "goals_summary": goals[:5],
        "recent_transactions": recent_txns,
        "insights": insights,
    }


@router.get("/notifications", tags=["Notifications"])
async def list_notifications(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    """Generate actionable alerts dynamically from actual user data (zero fabricated alerts)."""
    alerts: list[dict] = []
    today = date.today()
    horizon = today + timedelta(days=30)

    # Read persisted read/dismissed states
    read_ids = {d["id"] for d in store.list_docs(user.uid, "notifications") if d.get("is_read")}

    snapshot = compute_financial_snapshot(store, user.uid)
    profile = snapshot.get("profile_estimates") or {}
    burn = (snapshot["monthly_expenses"] or float(profile.get("monthly_expenses", 0.0))) + (
        snapshot["upcoming_emi_total"] or float(profile.get("existing_obligations", 0.0))
    )
    target_m = int(profile.get("preferred_emergency_months", 6))
    if burn > 0 and snapshot["liquid_funds"] < burn * target_m:
        nid = "alert_emergency_fund_low"
        alerts.append({
            "id": nid,
            "type": "emergency_fund_warning",
            "severity": "warning",
            "title": "Emergency Fund Below Target",
            "message": (
                f"Your liquid funds ({format_inr(snapshot['liquid_funds'])}) cover "
                f"{snapshot['liquid_funds'] / burn:.1f} months vs your {target_m}-month target "
                f"({format_inr(burn * target_m)})."
            ),
            "is_read": nid in read_ids,
            "created_at": utc_now_iso(),
        })

    if snapshot["has_transactions"] and snapshot["monthly_surplus"] < 0:
        nid = f"alert_cashflow_{snapshot['month']}"
        alerts.append({
            "id": nid,
            "type": "cash_flow_shortage",
            "severity": "critical",
            "title": "Monthly Cash-Flow Deficit",
            "message": f"Recorded outflows exceed income by {format_inr(abs(snapshot['monthly_surplus']))} in {snapshot['month']}.",
            "is_read": nid in read_ids,
            "created_at": utc_now_iso(),
        })

    for lia in list_liabilities(store, user.uid):
        due_day = lia.get("due_day_of_month")
        if due_day and lia.get("monthly_emi", 0) > 0:
            days_away = due_day - today.day
            if 0 <= days_away <= 7:
                nid = f"alert_emi_{lia['id']}_{today.year}_{today.month}"
                alerts.append({
                    "id": nid,
                    "type": "emi_reminder",
                    "severity": "info",
                    "title": f"Upcoming EMI: {lia['name']}",
                    "message": f"EMI of {format_inr(lia['monthly_emi'])} is due on day {due_day} ({days_away} day(s) away).",
                    "is_read": nid in read_ids,
                    "created_at": utc_now_iso(),
                })

    for ast in list_assets(store, user.uid):
        mdate_raw = ast.get("maturity_date")
        if mdate_raw:
            try:
                mdate = parse_date_flexible(mdate_raw)
                if today <= mdate <= horizon:
                    nid = f"alert_maturity_{ast['id']}"
                    alerts.append({
                        "id": nid,
                        "type": "maturity_reminder",
                        "severity": "info",
                        "title": f"Upcoming Maturity: {ast['name']}",
                        "message": f"Matures on {mdate.isoformat()} (current value {format_inr(ast['current_value'])}).",
                        "is_read": nid in read_ids,
                        "created_at": utc_now_iso(),
                    })
            except ValueError:
                pass

    txns = store.list_docs(user.uid, "transactions")
    spending = analyze_spending(txns)
    for anom in spending.get("anomalies", {}).get("items", [])[:3]:
        nid = f"alert_anom_{anom['transaction_id']}"
        alerts.append({
            "id": nid,
            "type": "unusual_spending",
            "severity": "warning",
            "title": f"Unusual Spending: {anom['category']}",
            "message": f"{anom['description']} ({format_inr(anom['amount'])}) — {anom['reason']}",
            "is_read": nid in read_ids,
            "created_at": anom.get("transaction_date", today_iso()),
        })

    return {"items": alerts, "unread_count": sum(1 for a in alerts if not a["is_read"])}


@router.post("/notifications/{notification_id}/read", response_model=MessageResponse, tags=["Notifications"])
async def mark_notification_read(
    notification_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    store.set_doc(user.uid, "notifications", notification_id, {"id": notification_id, "is_read": True, "read_at": utc_now_iso()})
    return MessageResponse(message="Notification marked as read.")


@router.get("/reports/pdf", tags=["Reports"])
async def generate_pdf_report(
    period: str = Query(default="monthly", pattern=r"^(monthly|yearly)$"),
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    """Generate and download a real-time A4 PDF financial report (monthly or yearly)."""
    cols, profile_doc = fetch_user_collections_parallel(
        store,
        user.uid,
        ["financial_accounts", "assets", "liabilities", "transactions", "financial_goals", "financial_scenarios"],
        include_profile=True,
    )
    snapshot = compute_financial_snapshot(
        store,
        user.uid,
        target_month=month,
        preloaded=cols,
        preloaded_profile=profile_doc,
    )
    txns = cols["transactions"]
    # For yearly reports, aggregate cash flows across the target year
    if period == "yearly":
        year = snapshot["month"][:4]
        yr_inc = sum(
            int(t.get("amount_paise", 0))
            for t in txns
            if str(t.get("transaction_date", "")).startswith(year)
            and t.get("transaction_type") in {"income", "refund"}
        )
        yr_exp = sum(
            int(t.get("amount_paise", 0))
            for t in txns
            if str(t.get("transaction_date", "")).startswith(year)
            and t.get("transaction_type") == "expense"
        )
        snapshot = {
            **snapshot,
            "month": f"{year} (Annual)",
            "monthly_income": round(yr_inc / 100.0, 2),
            "monthly_expenses": round(yr_exp / 100.0, 2),
            "monthly_surplus": round((yr_inc - yr_exp) / 100.0, 2),
        }

    accounts = list_accounts(store, user.uid)
    assets = list_assets(store, user.uid)
    liabilities = list_liabilities(store, user.uid)
    spending = analyze_spending(txns, include_anomalies=False)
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
    scenarios = cols["financial_scenarios"]
    pdf_bytes = generate_financial_report_pdf(
        user_email=user.email,
        snapshot=snapshot,
        accounts=accounts,
        assets=assets,
        liabilities=liabilities,
        health=health,
        scenarios=scenarios,
    )
    report_id = new_id("rep")
    store.set_doc(
        user.uid,
        "reports",
        report_id,
        {
            "id": report_id,
            "report_type": f"{period}_financial_summary",
            "period": snapshot["month"],
            "byte_size": len(pdf_bytes),
        },
    )
    safe_label = snapshot["month"].replace(" ", "_").replace("(", "").replace(")", "")
    filename = f"SpendWise_Report_{safe_label}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/reports/statement-pdf", tags=["Reports"])
async def generate_styled_statement_pdf(
    account_id: str | None = Query(default=None),
    start_date: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    end_date: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    """Export complete chronological styled Transaction Statement PDF (no pagination cap!)."""
    from decimal import Decimal

    from fastapi import HTTPException

    from app.document_processing.positional_parser import Transaction as StmtTxn
    from app.document_processing.statement_report import export_statement

    cols, profile_doc = fetch_user_collections_parallel(
        store,
        user.uid,
        ["financial_accounts", "transactions"],
        include_profile=True,
    )
    all_accounts = [a for a in cols["financial_accounts"] if a.get("status", "active") == "active"]
    if account_id:
        selected_accounts = [a for a in all_accounts if a.get("id") == account_id]
        if not selected_accounts:
            raise HTTPException(status_code=404, detail="Account not found.")
        raw_txns = [t for t in cols["transactions"] if t.get("account_id") == account_id]
        acc = selected_accounts[0]
        raw_num = str(acc.get("masked_account_number") or acc.get("account_number") or "").strip()
        if len(raw_num) > 4:
            masked_acc = f"{acc.get('bank_name') or 'Account'} ••{raw_num[-4:]}"
        else:
            masked_acc = f"{acc.get('bank_name') or 'Account'} ({acc.get('nickname') or 'Main'})"
    else:
        selected_accounts = all_accounts
        raw_txns = list(cols["transactions"])
        masked_acc = f"Consolidated ({len(selected_accounts)} account(s))"

    # Stable chronological sort (date, created_at, id) across ALL records (zero cap!).
    raw_txns.sort(
        key=lambda t: (
            str(t.get("transaction_date") or ""),
            str(t.get("created_at") or ""),
            str(t.get("id") or ""),
        )
    )
    if not raw_txns:
        raise HTTPException(status_code=400, detail="No transactions recorded to export.")

    p_start = start_date or str(raw_txns[0].get("transaction_date", ""))[:10]
    p_end = end_date or str(raw_txns[-1].get("transaction_date", ""))[:10]
    if p_start > p_end:
        raise HTTPException(status_code=422, detail="start_date cannot be after end_date.")

    # Compute exact opening balance from account opening balances + ALL movements strictly before start_date.
    base_opening_paise = sum(int(a.get("opening_balance_paise", 0)) for a in selected_accounts)
    prior_delta_paise = 0
    in_period: list[dict] = []
    for t in raw_txns:
        td = str(t.get("transaction_date", ""))[:10]
        amt_p = int(t.get("amount_paise", 0))
        direction = str(t.get("direction", "debit"))
        signed_p = amt_p if direction == "credit" else -amt_p
        if td < p_start:
            prior_delta_paise += signed_p
        elif td <= p_end:
            in_period.append(t)

    if not in_period:
        raise HTTPException(
            status_code=400,
            detail=f"No transactions found between {p_start} and {p_end}.",
        )

    opening_dec = (Decimal(base_opening_paise + prior_delta_paise) / Decimal(100)).quantize(Decimal("0.01"))
    running = opening_dec
    stmt_rows: list[StmtTxn] = []
    for t in in_period:
        amt_dec = (Decimal(int(t.get("amount_paise", 0))) / Decimal(100)).quantize(Decimal("0.01"))
        if amt_dec <= Decimal("0.00"):
            continue
        is_cr = str(t.get("direction", "debit")) == "credit"
        credit_d = amt_dec if is_cr else Decimal("0.00")
        debit_d = Decimal("0.00") if is_cr else amt_dec
        running += credit_d - debit_d
        stmt_rows.append(
            StmtTxn(
                date=str(t.get("transaction_date", ""))[:10],
                description=str(t.get("description") or t.get("category") or "Transaction")[:280],
                reference=str(t.get("reference") or "")[:60],
                debit=debit_d,
                credit=credit_d,
                balance=running,
                page=1,
            )
        )

    holder_name = str(
        (profile_doc or {}).get("full_name") or (user.email or "Account Holder").split("@")[0]
    )
    meta = export_statement(
        None,
        stmt_rows,
        opening_dec,
        name=holder_name,
        masked_account=masked_acc,
        period_start=p_start,
        period_end=p_end,
        synthetic=False,
    )
    pdf_bytes = meta["pdf_bytes"]
    report_id = new_id("rep")
    store.set_doc(
        user.uid,
        "reports",
        report_id,
        {
            "id": report_id,
            "report_type": "transaction_statement",
            "period": f"{p_start}_to_{p_end}",
            "row_count": meta["transactions"],
            "byte_size": len(pdf_bytes),
        },
    )
    fname = f"SpendWise_Statement_{p_start}_to_{p_end}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "X-Export-Row-Count": str(meta["transactions"]),
            "X-Export-Date-Range": f"{p_start}..{p_end}",
            "X-Export-Pages": str(meta["pages"]),
            "X-Export-Opening": str(meta["opening"]),
            "X-Export-Closing": str(meta["closing"]),
        },
    )


@router.get("/reports", tags=["Reports"])
async def list_reports(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    items = store.list_docs(user.uid, "reports")
    if not items:
        return {"items": []}
    return {"items": items}
