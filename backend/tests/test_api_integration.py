"""End-to-end FastAPI integration tests verifying auth, isolation, atomic transfers, CRUD, statements & PDF."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

os.environ["APP_ENV"] = "test"
os.environ["ALLOW_DEV_AUTH"] = "true"
os.environ["STORAGE_BACKEND"] = "local"

from app.config.settings import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.repositories.store import LocalSQLiteStore, override_store  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    get_settings.cache_clear()
    db_file = tmp_path / "test_spendwise.sqlite3"
    store = LocalSQLiteStore(db_file)
    override_store(store)
    with TestClient(app) as tc:
        yield tc
    override_store(None)
    store.close()


USER_A = {"Authorization": "Bearer dev:user_alice"}
USER_B = {"Authorization": "Bearer dev:user_bob"}


def test_health_endpoint_open(client):
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["ml_categorizer_loaded"] is True


def test_unauthenticated_blocked(client):
    for path in ("/api/v1/accounts", "/api/v1/dashboard", "/api/v1/transactions"):
        assert client.get(path).status_code == 401


def test_new_user_empty_state_no_fabricated_data(client):
    dash = client.get("/api/v1/dashboard", headers=USER_A).json()
    assert dash["snapshot"]["net_worth"] == 0.0
    assert dash["snapshot"]["monthly_income"] == 0.0
    assert dash["snapshot"]["monthly_expenses"] == 0.0
    assert dash["snapshot"]["has_accounts"] is False
    assert dash["financial_health"]["score"] is None
    assert dash["forecast_preview"]["status"] == "deferred"

    dash_fc = client.get("/api/v1/dashboard?include_forecast=true", headers=USER_A).json()
    assert dash_fc["forecast_preview"]["status"] == "insufficient_data"

    overview = client.get("/api/v1/accounts/overview", headers=USER_A).json()
    assert overview == {"accounts": [], "assets": [], "liabilities": []}


def test_user_data_isolation(client):
    acc_res = client.post(
        "/api/v1/accounts",
        headers=USER_A,
        json={"bank_name": "SBI", "nickname": "Alice SBI", "account_type": "savings", "opening_balance": 50000},
    )
    assert acc_res.status_code == 201
    acc_id = acc_res.json()["id"]

    # Bob cannot see or access Alice's account
    bob_list = client.get("/api/v1/accounts", headers=USER_B).json()
    assert bob_list == []
    assert client.get(f"/api/v1/accounts/{acc_id}", headers=USER_B).status_code == 404


def test_atm_withdrawal_transfer_invariant_and_idempotency(client):
    bank = client.post(
        "/api/v1/accounts",
        headers=USER_A,
        json={"bank_name": "SBI", "nickname": "SBI Savings", "account_type": "savings", "opening_balance": 50000},
    ).json()
    wallet = client.post(
        "/api/v1/wallets",
        headers=USER_A,
        json={"bank_name": "Cash", "nickname": "Cash Wallet", "opening_balance": 2000},
    ).json()

    # Withdraw ₹10,000 from SBI to Cash Wallet
    xfer_payload = {
        "from_account_id": bank["id"],
        "to_account_id": wallet["id"],
        "amount": 10000,
        "transfer_date": "2026-05-10",
        "description": "ATM cash withdrawal",
        "idempotency_key": "atm-001",
    }
    x1 = client.post("/api/v1/transfers", headers=USER_A, json=xfer_payload)
    assert x1.status_code == 201
    # Replay with same idempotency key must NOT duplicate transfer
    x2 = client.post("/api/v1/transfers", headers=USER_A, json=xfer_payload)
    assert x2.status_code == 201
    assert x1.json()["id"] == x2.json()["id"]

    dash = client.get("/api/v1/dashboard?month=2026-05", headers=USER_A).json()
    assert dash["snapshot"]["consolidated_bank_balance"] == 40000.0
    assert dash["snapshot"]["cash_in_hand"] == 12000.0
    assert dash["snapshot"]["total_assets"] == 52000.0
    # Crucial: ATM withdrawal is NOT income or expense!
    assert dash["snapshot"]["monthly_income"] == 0.0
    assert dash["snapshot"]["monthly_expenses"] == 0.0

    # Insufficient funds check
    bad = client.post(
        "/api/v1/transfers",
        headers=USER_A,
        json={
            "from_account_id": bank["id"],
            "to_account_id": wallet["id"],
            "amount": 999999,
            "transfer_date": "2026-05-11",
        },
    )
    assert bad.status_code == 400


def test_transaction_crud_updates_and_reconciles_balance(client):
    acc = client.post(
        "/api/v1/accounts",
        headers=USER_A,
        json={"bank_name": "HDFC", "nickname": "HDFC Salary", "account_type": "salary", "opening_balance": 10000},
    ).json()
    t1 = client.post(
        "/api/v1/transactions",
        headers=USER_A,
        json={
            "account_id": acc["id"],
            "transaction_type": "income",
            "amount": 80000,
            "description": "SALARY CREDIT INFOSYS",
            "transaction_date": "2026-05-01",
        },
    ).json()
    t2 = client.post(
        "/api/v1/transactions",
        headers=USER_A,
        json={
            "account_id": acc["id"],
            "transaction_type": "expense",
            "amount": 1500,
            "description": "UPI SWIGGY ORDER",
            "transaction_date": "2026-05-02",
        },
    ).json()
    assert t2["category"] == "Food"

    # Update expense from 1500 -> 2500
    upd = client.patch(f"/api/v1/transactions/{t2['id']}", headers=USER_A, json={"amount": 2500})
    assert upd.status_code == 200
    acc_after = client.get(f"/api/v1/accounts/{acc['id']}", headers=USER_A).json()
    assert acc_after["current_balance"] == 87500.0

    # Delete income transaction (80000) -> balance becomes 7500
    assert client.delete(f"/api/v1/transactions/{t1['id']}", headers=USER_A).status_code == 200
    check = client.get(f"/api/v1/accounts/{acc['id']}/ledger-check", headers=USER_A).json()
    assert check["is_balanced"] is True
    assert check["recorded_balance"] == 7500.0


def test_statement_upload_and_duplicate_prevention(client):
    acc = client.post(
        "/api/v1/accounts",
        headers=USER_A,
        json={"bank_name": "SBI", "nickname": "SBI Main", "account_type": "savings", "opening_balance": 20000},
    ).json()
    csv_bytes = (
        b"Txn Date,Description,Ref No./Cheque No.,Debit,Credit,Balance\n"
        b"05-05-2026,UPI ZOMATO ORDER,REF1,500.00,,19500.00\n"
        b"06-05-2026,NEFT CR FREELANCE CLIENT,REF2,,15000.00,34500.00\n"
    )

    parse_res = client.post(
        "/api/v1/statements/parse",
        headers=USER_A,
        data={"account_id": acc["id"], "bank_format": "sbi"},
        files={"file": ("sbi_may.csv", csv_bytes, "text/csv")},
    )
    assert parse_res.status_code == 200
    parsed = parse_res.json()
    assert parsed["extracted_count"] == 2
    assert parsed["reconciled"] is True

    confirm_payload = {
        "import_id": parsed["id"],
        "account_id": acc["id"],
        "rows": [
            {
                "transaction_date": r["transaction_date"],
                "description": r["description"],
                "amount": r["amount"],
                "transaction_type": r["transaction_type"],
                "category": r["suggested_category"],
                "reference": r["reference"],
            }
            for r in parsed["transactions"]
        ],
    }
    imp1 = client.post("/api/v1/statements/confirm", headers=USER_A, json=confirm_payload).json()
    assert imp1["imported_count"] == 2

    # Re-importing the exact same statement must skip duplicates!
    imp2 = client.post("/api/v1/statements/confirm", headers=USER_A, json=confirm_payload).json()
    assert imp2["imported_count"] == 0
    assert imp2["skipped_duplicates"] == 2


def test_calculators_optimisation_assistant_and_pdf_report(client):
    client.put(
        "/api/v1/profile",
        headers=USER_A,
        json={
            "full_name": "Test User",
            "employment_type": "salaried",
            "monthly_take_home_salary": 100000,
            "monthly_living_expenses_estimate": 40000,
            "preferred_emergency_months": 6,
        },
    )
    client.post(
        "/api/v1/accounts",
        headers=USER_A,
        json={"bank_name": "ICICI", "nickname": "ICICI Savings", "account_type": "savings", "opening_balance": 500000},
    )
    opt = client.post(
        "/api/v1/optimisation",
        headers=USER_A,
        json={"purchase_name": "Family Car", "purchase_cost": 1000000, "loan_annual_interest_rate": 9.0, "loan_tenure_months": 60},
    )
    assert opt.status_code == 200
    assert len(opt.json()["strategies"]) == 6

    # Force deterministic fallback mode in unit tests (independent of local .env keys)
    no_key_settings = get_settings().model_copy(update={"gemini_api_key": ""})
    app.dependency_overrides[get_settings] = lambda: no_key_settings
    try:
        ai = client.post(
            "/api/v1/assistant/message",
            headers=USER_A,
            json={"message": "Can I afford a ₹10 lakh car?", "include_financial_context": True, "consent_confirmed": True},
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert ai.status_code == 200
    assert ai.json()["mode"] == "deterministic_fallback"
    assert "EMI" in ai.json()["reply"]

    pdf = client.get("/api/v1/reports/pdf", headers=USER_A)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF-")

    # Full data deletion works
    del_res = client.delete("/api/v1/auth/delete-data", headers=USER_A)
    assert del_res.status_code == 200
    assert client.get("/api/v1/accounts", headers=USER_A).json() == []
