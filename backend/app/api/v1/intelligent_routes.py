"""FastAPI REST endpoints for Modules 12–15:
- AI Safe-to-Spend Engine (/api/v1/safe-to-spend*)
- Intelligent Budget Planner (/api/v1/budgets*)
- Predictive Financial Calendar (/api/v1/calendar*)
- Portfolio Risk Analysis (/api/v1/portfolio/risk*)
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import Field

from app.financial_engine.intelligent_features import (
    analyze_portfolio_risk,
    build_financial_calendar,
    compute_safe_to_spend,
    evaluate_budget_plan,
    generate_budget_proposal,
)
from app.repositories.store import BaseStore, get_store
from app.schemas.common import APIModel, MessageResponse
from app.security.auth import AuthenticatedUser, get_current_user
from app.services.ledger_service import fetch_user_collections_parallel
from app.utils.dates import month_key
from app.utils.ids import new_id

router = APIRouter()


# --- Schemas ---
class SafeToSpendRequest(APIModel):
    salary_day_of_month: int = Field(default=1, ge=1, le=31)
    unexpected_expense: float = Field(default=0.0, ge=0.0, le=50_000_000.0)
    new_purchase: float = Field(default=0.0, ge=0.0, le=100_000_000.0)
    additional_emi: float = Field(default=0.0, ge=0.0, le=5_000_000.0)
    income_reduction_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    extra_investment_monthly: float = Field(default=0.0, ge=0.0, le=5_000_000.0)
    delayed_salary_days: int = Field(default=0, ge=0, le=60)


class BudgetCategoryItem(APIModel):
    category: str = Field(min_length=1, max_length=80)
    limit: float = Field(ge=0.0, le=50_000_000.0)


class SaveBudgetRequest(APIModel):
    categories: list[BudgetCategoryItem] = Field(min_length=1, max_length=50)


class CalendarEventCreate(APIModel):
    title: str = Field(min_length=1, max_length=120)
    direction: str = Field(default="outflow", pattern="^(inflow|outflow|milestone)$")
    amount: float = Field(ge=0.0, le=100_000_000.0)
    day_of_month: int = Field(default=1, ge=1, le=31)
    is_recurring: bool = True
    event_date: str | None = None
    category: str = Field(default="Other", max_length=60)


class CalendarReviewRequest(APIModel):
    event_key: str = Field(min_length=1, max_length=120)
    status: str = Field(pattern="^(confirmed|dismissed)$")
    override_day: int | None = Field(default=None, ge=1, le=31)


class PortfolioStressRequest(APIModel):
    equity_shock_pct: float = Field(default=0.0, ge=-90.0, le=100.0)
    bond_shock_pct: float = Field(default=0.0, ge=-50.0, le=50.0)
    rate_hike_pct: float = Field(default=0.0, ge=-5.0, le=10.0)
    inflation_pct: float = Field(default=6.0, ge=0.0, le=25.0)
    unexpected_withdrawal: float = Field(default=0.0, ge=0.0, le=100_000_000.0)
    contribution_cut_pct: float = Field(default=0.0, ge=0.0, le=100.0)


# --- Module 12: AI Safe-to-Spend ---
@router.get("/safe-to-spend", tags=["Safe-to-Spend"])
async def get_safe_to_spend(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    cols, prof = fetch_user_collections_parallel(
        store,
        user.uid,
        ["financial_accounts", "transactions", "liabilities", "financial_goals", "budgets"],
        include_profile=True,
    )
    saved_budget = next((b for b in cols.get("budgets", []) if b.get("id") == "current"), None)
    return compute_safe_to_spend(
        accounts=cols["financial_accounts"],
        transactions=cols["transactions"],
        liabilities=cols["liabilities"],
        goals=cols["financial_goals"],
        profile=prof,
        saved_budget=saved_budget,
    )


@router.post("/safe-to-spend/calculate", tags=["Safe-to-Spend"])
async def calculate_safe_to_spend(
    payload: SafeToSpendRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    cols, prof = fetch_user_collections_parallel(
        store,
        user.uid,
        ["financial_accounts", "transactions", "liabilities", "financial_goals", "budgets"],
        include_profile=True,
    )
    saved_budget = next((b for b in cols.get("budgets", []) if b.get("id") == "current"), None)
    return compute_safe_to_spend(
        accounts=cols["financial_accounts"],
        transactions=cols["transactions"],
        liabilities=cols["liabilities"],
        goals=cols["financial_goals"],
        profile=prof,
        saved_budget=saved_budget,
        **payload.model_dump(),
    )


# --- Module 13: Intelligent Budget Planner ---
@router.get("/budgets/current", tags=["Budget Planner"])
async def get_current_budget(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    cols, prof = fetch_user_collections_parallel(
        store,
        user.uid,
        ["transactions", "liabilities", "financial_goals", "budgets"],
        include_profile=True,
    )
    saved_budget = next((b for b in cols.get("budgets", []) if b.get("id") == "current"), None)
    return evaluate_budget_plan(
        saved_budget=saved_budget,
        transactions=cols["transactions"],
        liabilities=cols["liabilities"],
        goals=cols["financial_goals"],
        profile=prof,
    )


@router.post("/budgets/propose", tags=["Budget Planner"])
async def propose_budget(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    cols, prof = fetch_user_collections_parallel(
        store,
        user.uid,
        ["transactions", "liabilities", "financial_goals"],
        include_profile=True,
    )
    return generate_budget_proposal(
        transactions=cols["transactions"],
        liabilities=cols["liabilities"],
        goals=cols["financial_goals"],
        profile=prof,
    )


@router.put("/budgets/current", tags=["Budget Planner"])
async def save_current_budget(
    payload: SaveBudgetRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    clean: dict[str, Any] = {
        "id": "current",
        "categories": [c.model_dump() for c in payload.categories],
    }
    store.set_doc(user.uid, "budgets", "current", clean)
    cols, prof = fetch_user_collections_parallel(
        store,
        user.uid,
        ["transactions", "liabilities", "financial_goals"],
        include_profile=True,
    )
    return evaluate_budget_plan(
        saved_budget=clean,
        transactions=cols["transactions"],
        liabilities=cols["liabilities"],
        goals=cols["financial_goals"],
        profile=prof,
    )


# --- Module 14: Predictive Financial Calendar ---
@router.get("/calendar", tags=["Financial Calendar"])
async def get_financial_calendar(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    target_month = month or month_key(date.today())
    cols, _ = fetch_user_collections_parallel(
        store,
        user.uid,
        [
            "financial_accounts",
            "transactions",
            "liabilities",
            "assets",
            "financial_goals",
            "calendar_events",
            "calendar_reviews",
        ],
    )
    return build_financial_calendar(
        month_str=target_month,
        accounts=cols["financial_accounts"],
        transactions=cols["transactions"],
        liabilities=cols["liabilities"],
        assets=cols["assets"],
        goals=cols["financial_goals"],
        custom_events=cols["calendar_events"],
        reviewed_events=cols["calendar_reviews"],
    )


@router.post("/calendar/events", status_code=status.HTTP_201_CREATED, tags=["Financial Calendar"])
async def add_calendar_event(
    payload: CalendarEventCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    ev_id = new_id("cal")
    doc = {"id": ev_id, **payload.model_dump()}
    return store.set_doc(user.uid, "calendar_events", ev_id, doc)


@router.put("/calendar/events/{event_id}", tags=["Financial Calendar"])
async def update_calendar_event(
    event_id: str,
    payload: CalendarEventCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    existing = store.get_doc(user.uid, "calendar_events", event_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Calendar event not found.")
    doc = {**existing, "id": event_id, **payload.model_dump()}
    return store.set_doc(user.uid, "calendar_events", event_id, doc)


@router.delete("/calendar/events/{event_id}", response_model=MessageResponse, tags=["Financial Calendar"])
async def delete_calendar_event(
    event_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    if not store.delete_doc(user.uid, "calendar_events", event_id):
        raise HTTPException(status_code=404, detail="Calendar event not found.")
    return MessageResponse(message="Calendar event deleted.")


@router.post("/calendar/events/review", tags=["Financial Calendar"])
async def review_calendar_event(
    payload: CalendarReviewRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    doc = {"id": payload.event_key, **payload.model_dump()}
    store.set_doc(user.uid, "calendar_reviews", payload.event_key, doc)
    return {"status": "ok", **doc}


# --- Module 15: Portfolio Risk Analysis ---
@router.get("/portfolio/risk", tags=["Portfolio Risk"])
async def get_portfolio_risk(
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    cols, _ = fetch_user_collections_parallel(store, user.uid, ["assets", "financial_accounts"])
    return analyze_portfolio_risk(
        assets=cols["assets"],
        accounts=cols["financial_accounts"],
    )


@router.post("/portfolio/risk/simulate", tags=["Portfolio Risk"])
async def simulate_portfolio_risk(
    payload: PortfolioStressRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: BaseStore = Depends(get_store),
):
    cols, _ = fetch_user_collections_parallel(store, user.uid, ["assets", "financial_accounts"])
    return analyze_portfolio_risk(
        assets=cols["assets"],
        accounts=cols["financial_accounts"],
        **payload.model_dump(),
    )
