"""Comprehensive validation, security, and AI Financial Assistant audit tests."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.ai_assistant.assistant import (
    _extract_purchase_scenario,
    _mask_sensitive_numbers,
    compute_verified_facts,
    generate_assistant_reply,
)
from app.config.settings import Settings, get_settings
from app.main import app
from app.repositories.store import LocalSQLiteStore, override_store


@pytest.fixture()
def client(tmp_path):
    settings = Settings(
        app_env="test",
        storage_backend="local",
        local_db_path=str(tmp_path / "audit_test.sqlite3"),
        allow_dev_auth=True,
        gemini_api_key="",
    )
    store = LocalSQLiteStore(settings.local_db_path)
    override_store(store)
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.pop(get_settings, None)
    override_store(None)
    store.close()


def _hdr(uid: str) -> dict[str, str]:
    return {"Authorization": f"Bearer dev:{uid}"}


def _create_account(client: TestClient, uid: str, name: str, balance: float) -> str:
    r = client.post(
        "/api/v1/accounts",
        headers=_hdr(uid),
        json={"bank_name": "SBI", "nickname": name, "account_type": "savings", "opening_balance": balance},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


# --- 1. Backend Centralised Validation (Bypassing Frontend) ---


@pytest.mark.parametrize("bad_amount", [0, -100, "NaN", "Infinity", "-Infinity", "abc", ""])
def test_transaction_rejects_invalid_amounts(client: TestClient, bad_amount):
    acc_id = _create_account(client, "u_val", "Main", 50000)
    r = client.post(
        "/api/v1/transactions",
        headers=_hdr("u_val"),
        json={
            "account_id": acc_id,
            "transaction_type": "expense",
            "amount": bad_amount,
            "description": "Test",
            "transaction_date": "2026-12-01",
        },
    )
    assert r.status_code == 422


@pytest.mark.parametrize("bad_date", ["", "not-a-date", "2026-02-31", "2026-13-01"])
def test_transaction_rejects_invalid_dates(client: TestClient, bad_date):
    acc_id = _create_account(client, "u_date", "Main", 50000)
    r = client.post(
        "/api/v1/transactions",
        headers=_hdr("u_date"),
        json={
            "account_id": acc_id,
            "transaction_type": "expense",
            "amount": 500,
            "description": "Bad date test",
            "transaction_date": bad_date,
        },
    )
    assert r.status_code == 422


def test_transfer_rejects_same_account_and_insufficient_balance(client: TestClient):
    a1 = _create_account(client, "u_tr", "SBI", 5000)
    a2 = _create_account(client, "u_tr", "HDFC", 1000)

    r_same = client.post(
        "/api/v1/transfers",
        headers=_hdr("u_tr"),
        json={"from_account_id": a1, "to_account_id": a1, "amount": 500, "transfer_date": "2026-12-01"},
    )
    assert r_same.status_code == 422

    r_over = client.post(
        "/api/v1/transfers",
        headers=_hdr("u_tr"),
        json={"from_account_id": a1, "to_account_id": a2, "amount": 9000, "transfer_date": "2026-12-01"},
    )
    assert r_over.status_code in (400, 422)


def test_loan_and_investment_boundary_validation(client: TestClient):
    # Down payment >= purchase amount must be 422
    r_dp = client.post(
        "/api/v1/loans/calculate",
        headers=_hdr("u_loan"),
        json={"purchase_amount": 500000, "down_payment": 500000, "annual_interest_rate": 9, "tenure_months": 60},
    )
    assert r_dp.status_code == 422

    # Zero-interest loan must work accurately (1,20,000 / 12 = 10,000)
    r_zero = client.post(
        "/api/v1/loans/calculate",
        headers=_hdr("u_loan"),
        json={"purchase_amount": 120000, "down_payment": 0, "annual_interest_rate": 0, "tenure_months": 12},
    )
    assert r_zero.status_code == 200
    assert r_zero.json()["monthly_emi"] == pytest.approx(10000.0, abs=0.01)
    assert r_zero.json()["total_interest"] == 0.0

    # Negative SIP return allowed (market downturn modeling)
    r_neg = client.post(
        "/api/v1/investments/sip",
        headers=_hdr("u_loan"),
        json={"monthly_investment": 5000, "expected_annual_return": -10, "tenure_months": 24},
    )
    assert r_neg.status_code == 200

    # Affordability ratio inversion rejected
    r_rat = client.post(
        "/api/v1/loans/affordability",
        headers=_hdr("u_loan"),
        json={"proposed_emi": 10000, "comfort_emi_ratio_pct": 60, "caution_emi_ratio_pct": 40},
    )
    assert r_rat.status_code == 422


def test_planner_rejects_inverted_dp_bounds_and_non_finite(client: TestClient):
    r_inv = client.post(
        "/api/v1/planner/purchase/optimise",
        headers=_hdr("u_plan"),
        json={"purchase_price": 1000000, "min_dp_pct": 80, "max_dp_pct": 20},
    )
    assert r_inv.status_code == 422

    r_nan = client.post(
        "/api/v1/planner/purchase/optimise",
        headers={**_hdr("u_plan"), "content-type": "application/json"},
        content='{"purchase_price": NaN}',
    )
    assert r_nan.status_code == 422


def test_assistant_rejects_whitespace_and_isolates_conversations(client: TestClient):
    r_ws = client.post(
        "/api/v1/assistant/message",
        headers=_hdr("u_a"),
        json={"message": "   \n\t  "},
    )
    assert r_ws.status_code == 422

    r_ok = client.post(
        "/api/v1/assistant/message",
        headers=_hdr("u_a"),
        json={"message": "What is an EMI?", "include_financial_context": False, "consent_confirmed": False},
    )
    assert r_ok.status_code == 200
    cid = r_ok.json()["conversation_id"]

    # User B cannot see or delete User A's conversation
    assert client.get("/api/v1/assistant/conversations", headers=_hdr("u_b")).json() == []
    r_del = client.delete(f"/api/v1/assistant/conversations/{cid}", headers=_hdr("u_b"))
    assert r_del.status_code == 404


def test_statement_rejects_unsupported_extension_and_empty_file(client: TestClient):
    acc_id = _create_account(client, "u_st", "SBI", 10000)
    r_ext = client.post(
        "/api/v1/statements/parse",
        headers=_hdr("u_st"),
        data={"account_id": acc_id},
        files={"file": ("virus.exe", b"MZ1234", "application/octet-stream")},
    )
    assert r_ext.status_code == 400

    r_empty = client.post(
        "/api/v1/statements/parse",
        headers=_hdr("u_st"),
        data={"account_id": acc_id},
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert r_empty.status_code == 400


# --- 2. AI Financial Assistant Accuracy, Privacy & Fallback Tests ---


def test_ai_extracts_exact_car_scenario_without_inventing_missing_inputs():
    q = "I have ₹10 lakh and want to purchase a ₹10 lakh car with ₹3 lakh down payment."
    sc = _extract_purchase_scenario(q)
    assert sc["available_cash"] == 1_000_000.0
    assert sc["purchase_cost"] == 1_000_000.0
    assert sc["down_payment"] == 300_000.0

    facts = compute_verified_facts(q, {"liquid_funds": 0.0, "monthly_income": 0.0, "monthly_expenses": 0.0})
    pa = facts["purchase_analysis"]
    assert pa["purchase_cost"] == 1_000_000.0
    assert pa["down_payment"] == 300_000.0
    assert pa["loan_required"] == 700_000.0
    assert pa["remaining_savings_before_extra_costs"] == 700_000.0
    assert pa["calculated_emi"] is None
    assert "loan interest rate" in pa["missing_inputs"]
    assert "repayment period (tenure)" in pa["missing_inputs"]


def test_ai_masks_sensitive_account_numbers_and_respects_consent():
    masked = _mask_sensitive_numbers("My SBI account 123456789012 has ₹50,000")
    assert "123456789012" not in masked
    assert "[REDACTED_NUMBER]" in masked

    settings = Settings(app_env="test", storage_backend="local", gemini_api_key="")
    res = generate_assistant_reply(
        settings=settings,
        question="What is my balance?",
        snapshot={"liquid_funds": 250000.0, "monthly_income": 90000.0},
        include_context=True,
        consent_confirmed=False,
    )
    assert res["context_shared"] is False
    assert res["mode"] == "deterministic_fallback"
    assert "2,50,000" not in res["reply"]


def test_ai_gemini_model_fallback_and_outage_handling():
    settings = Settings(
        app_env="test",
        storage_backend="local",
        gemini_api_key="dummy-test-key",
        gemini_model="gemini-2.5-flash",
    )

    resp_404 = MagicMock(status_code=404)
    resp_200 = MagicMock(status_code=200)
    resp_200.raise_for_status.return_value = None
    resp_200.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": "Loan required is ₹7,00,000."}]}}]
    }

    with patch("httpx.Client.post", side_effect=[resp_404, resp_200]) as mock_post:
        res = generate_assistant_reply(
            settings=settings,
            question="I have ₹10 lakh and want to buy a ₹10 lakh car with ₹3 lakh down payment.",
            snapshot={},
            include_context=False,
            consent_confirmed=False,
        )
        # Pre-seeded retired gemini-2.5-flash is skipped in 0ms; falls back from 404 to gemini-flash-lite-latest.
        assert mock_post.call_count == 2
        assert res["mode"] == "gemini"
        assert res["model"] == "gemini-flash-lite-latest"
        assert "7,00,000" in res["reply"]

    # Complete outage falls back cleanly with honest warning
    with patch("httpx.Client.post", side_effect=RuntimeError("network down")):
        res_fail = generate_assistant_reply(
            settings=settings,
            question="I have ₹10 lakh and want to buy a ₹10 lakh car with ₹3 lakh down payment.",
            snapshot={},
            include_context=False,
            consent_confirmed=False,
        )
        assert res_fail["mode"] == "deterministic_fallback"
        assert res_fail["warning"] is not None
        assert "temporarily unavailable" in res_fail["warning"].lower()
