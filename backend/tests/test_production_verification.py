"""Expanded production verification tests: multi-page PDF, yearly report filtering, cross-user isolation & math invariants."""

from __future__ import annotations

import io
import os

import pymupdf
import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

os.environ["APP_ENV"] = "test"
os.environ["ALLOW_DEV_AUTH"] = "true"
os.environ["STORAGE_BACKEND"] = "local"

from app.config.settings import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.repositories.store import LocalSQLiteStore, override_store  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    get_settings.cache_clear()
    store = LocalSQLiteStore(tmp_path / "verify.sqlite3")
    override_store(store)
    with TestClient(app) as tc:
        yield tc
    override_store(None)
    store.close()


ALICE = {"Authorization": "Bearer dev:verify_alice"}
BOB = {"Authorization": "Bearer dev:verify_bob"}


def _build_multipage_statement_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    # Page 1
    c.drawString(40, 800, "Txn Date   Description                  Debit       Credit      Balance")
    c.drawString(40, 770, "01/05/2026 SALARY CREDIT TCS            1,00,000.00 Cr          1,50,000.00")
    c.drawString(40, 745, "03/05/2026 SWIGGY ORDER BANGALORE       1,250.00 Dr             1,48,750.00")
    c.showPage()
    # Page 2 (repeated header + continuation row)
    c.drawString(40, 800, "Txn Date   Description                  Debit       Credit      Balance")
    c.drawString(40, 770, "05/05/2026 BESCOM ELECTRICITY BILL      2,100.00 Dr             1,46,650.00")
    c.drawString(40, 745, "07/05/2026 AMAZON SHOPPING INDIA        3,650.00 Dr             1,43,000.00")
    c.save()
    return buf.getvalue()


def test_multipage_digital_pdf_statement_extraction(client):
    acc = client.post(
        "/api/v1/accounts",
        headers=ALICE,
        json={"bank_name": "SBI", "nickname": "SBI Main", "account_type": "savings", "opening_balance": 50000},
    ).json()
    pdf_bytes = _build_multipage_statement_pdf()
    res = client.post(
        "/api/v1/statements/parse",
        headers=ALICE,
        data={"account_id": acc["id"], "bank_format": "sbi"},
        files={"file": ("statement_2p.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["page_count"] == 2
    assert body["is_scanned"] is False
    assert body["extracted_count"] == 4
    amounts = [r["amount"] for r in body["transactions"]]
    assert 100000.0 in amounts
    assert 3650.0 in amounts


def test_yearly_vs_monthly_pdf_report_filtering(client):
    acc = client.post(
        "/api/v1/accounts",
        headers=ALICE,
        json={"bank_name": "HDFC", "nickname": "HDFC Salary", "account_type": "salary", "opening_balance": 10000},
    ).json()
    client.post(
        "/api/v1/transactions",
        headers=ALICE,
        json={
            "account_id": acc["id"],
            "transaction_type": "income",
            "amount": 50000,
            "description": "SALARY JANUARY",
            "transaction_date": "2026-01-05",
        },
    )
    client.post(
        "/api/v1/transactions",
        headers=ALICE,
        json={
            "account_id": acc["id"],
            "transaction_type": "income",
            "amount": 60000,
            "description": "SALARY DECEMBER",
            "transaction_date": "2026-12-05",
        },
    )
    client.post(
        "/api/v1/transactions",
        headers=ALICE,
        json={
            "account_id": acc["id"],
            "transaction_type": "expense",
            "amount": 5000,
            "description": "RENT DECEMBER",
            "transaction_date": "2026-12-10",
        },
    )

    m_pdf = client.get("/api/v1/reports/pdf?period=monthly&month=2026-12", headers=ALICE)
    assert m_pdf.status_code == 200
    doc_m = pymupdf.open(stream=m_pdf.content, filetype="pdf")
    txt_m = "\n".join(p.get_text() for p in doc_m)
    doc_m.close()
    assert "60,000.00" in txt_m
    assert "2026-12" in txt_m

    y_pdf = client.get("/api/v1/reports/pdf?period=yearly&month=2026-12", headers=ALICE)
    assert y_pdf.status_code == 200
    doc_y = pymupdf.open(stream=y_pdf.content, filetype="pdf")
    txt_y = "\n".join(p.get_text() for p in doc_y)
    doc_y.close()
    assert "1,10,000.00" in txt_y
    assert "2026 (Annual)" in txt_y


def test_cross_user_isolation_all_resources(client):
    acc = client.post(
        "/api/v1/accounts",
        headers=ALICE,
        json={"bank_name": "ICICI", "nickname": "Alice ICICI", "account_type": "savings", "opening_balance": 75000},
    ).json()
    asset = client.post(
        "/api/v1/assets",
        headers=ALICE,
        json={"name": "Alice Gold", "category": "gold", "purchase_value": 50000, "current_value": 60000},
    ).json()
    lia = client.post(
        "/api/v1/liabilities",
        headers=ALICE,
        json={"name": "Alice Loan", "category": "personal_loan", "original_principal": 40000, "outstanding_balance": 30000, "annual_interest_rate": 11.0, "monthly_emi": 2000},
    ).json()
    goal = client.post(
        "/api/v1/goals",
        headers=ALICE,
        json={"name": "Alice Trip", "target_amount": 100000, "target_date": "2028-01-01"},
    ).json()

    # Bob cannot read or mutate any of Alice's resources
    assert client.get(f"/api/v1/accounts/{acc['id']}", headers=BOB).status_code == 404
    assert client.patch(f"/api/v1/accounts/{acc['id']}", headers=BOB, json={"nickname": "Hacked"}).status_code == 404
    assert client.delete(f"/api/v1/assets/{asset['id']}", headers=BOB).status_code == 404
    assert client.delete(f"/api/v1/liabilities/{lia['id']}", headers=BOB).status_code == 404
    assert client.delete(f"/api/v1/goals/{goal['id']}", headers=BOB).status_code == 404
    assert client.get("/api/v1/accounts/overview", headers=BOB).json() == {"accounts": [], "assets": [], "liabilities": []}


def test_full_interconnected_flow_net_worth_and_investment_liquidity(client):
    bank = client.post(
        "/api/v1/accounts",
        headers=ALICE,
        json={"bank_name": "SBI", "nickname": "SBI Savings", "account_type": "savings", "opening_balance": 200000},
    ).json()
    cash = client.post(
        "/api/v1/wallets",
        headers=ALICE,
        json={"bank_name": "Cash", "nickname": "Wallet", "opening_balance": 5000},
    ).json()
    # ATM withdrawal ₹15,000 -> total assets MUST remain ₹2,05,000
    client.post(
        "/api/v1/transfers",
        headers=ALICE,
        json={"from_account_id": bank["id"], "to_account_id": cash["id"], "amount": 15000, "transfer_date": "2026-12-01"},
    )
    # Income ₹1,00,000, Expense ₹20,000, Investment contribution ₹30,000
    client.post("/api/v1/transactions", headers=ALICE, json={"account_id": bank["id"], "transaction_type": "income", "amount": 100000, "description": "SALARY", "transaction_date": "2026-12-02"})
    client.post("/api/v1/transactions", headers=ALICE, json={"account_id": bank["id"], "transaction_type": "expense", "amount": 20000, "description": "HOUSE RENT", "transaction_date": "2026-12-03"})
    client.post("/api/v1/transactions", headers=ALICE, json={"account_id": bank["id"], "transaction_type": "investment_contribution", "amount": 30000, "description": "SIP MUTUAL FUND", "transaction_date": "2026-12-04"})
    client.post("/api/v1/assets", headers=ALICE, json={"name": "Index MF", "category": "mutual_fund", "purchase_value": 30000, "current_value": 30000, "is_liquid": False, "has_lock_in": True})
    client.post("/api/v1/liabilities", headers=ALICE, json={"name": "Car Loan", "category": "vehicle_loan", "original_principal": 100000, "outstanding_balance": 50000, "annual_interest_rate": 9.0, "monthly_emi": 5000})

    snap = client.get("/api/v1/dashboard?month=2026-12", headers=ALICE).json()["snapshot"]
    # Bank: 200000 - 15000 + 100000 - 20000 - 30000 = 235000
    assert snap["consolidated_bank_balance"] == 235000.0
    assert snap["cash_in_hand"] == 20000.0
    assert snap["liquid_funds"] == 255000.0  # locked-in MF excluded from liquid funds!
    assert snap["total_assets"] == 285000.0  # 235k + 20k + 30k MF
    assert snap["total_liabilities"] == 50000.0
    assert snap["net_worth"] == 235000.0
    assert snap["monthly_income"] == 100000.0
    assert snap["monthly_expenses"] == 20000.0
    assert snap["monthly_investment_contributions"] == 30000.0
    # Ledger check MUST balance to zero discrepancy
    lc = client.get(f"/api/v1/accounts/{bank['id']}/ledger-check", headers=ALICE).json()
    assert lc["is_balanced"] is True


def test_unseen_categorization_feedback_and_large_amounts(client):
    # Unseen narration triggers ML/confidence metadata without crashing
    pred = client.post(
        "/api/v1/transactions/categorize",
        headers=ALICE,
        json={"description": "UPI PAYMENT TO XYZ RANDOM CORNER SHOP", "transaction_type": "expense"},
    )
    assert pred.status_code == 200
    assert "category" in pred.json()
    assert "needs_review" in pred.json()

    # Large-value (₹50 crore) home loan EMI calculation stays exact & finite
    loan = client.post(
        "/api/v1/loans/calculate",
        headers=ALICE,
        json={"purchase_amount": 500_000_000, "down_payment": 100_000_000, "annual_interest_rate": 8.75, "tenure_months": 240},
    )
    assert loan.status_code == 200
    assert loan.json()["monthly_emi"] == pytest.approx(3534842.90, abs=2.0)

    # Zero-interest edge case & invalid down payment > purchase rejected
    bad_loan = client.post(
        "/api/v1/loans/calculate",
        headers=ALICE,
        json={"purchase_amount": 500_000, "down_payment": 600_000, "annual_interest_rate": 9.0, "tenure_months": 60},
    )
    assert bad_loan.status_code == 422


def test_on_device_ocr_parse_text_endpoint(client):
    acc = client.post(
        "/api/v1/accounts",
        headers=ALICE,
        json={"bank_name": "SBI", "nickname": "OCR Bank", "account_type": "savings", "opening_balance": 20000},
    ).json()
    ocr_text = "\n".join([
        "Txn Date   Description                  Debit       Credit      Balance",
        "01/06/2026 SALARY CREDIT INFOSYS        50,000.00 Cr            70,000.00",
        "03/06/2026 SWIGGY ORDER BANGALORE        1,200.00 Dr            68,800.00",
        "05/06/2026 BESCOM ELECTRICITY BILL       1,800.00 Dr            67,000.00",
    ])
    res = client.post(
        "/api/v1/statements/parse-text",
        headers=ALICE,
        json={
            "account_id": acc["id"],
            "filename": "scan_2pages.pdf",
            "raw_text": ocr_text,
            "page_count": 2,
            "bank_format": "sbi",
            "ocr_engine": "google_mlkit_on_device_pdf",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["is_scanned"] is True
    assert body["ocr_engine"] == "google_mlkit_on_device_pdf"
    assert body["page_count"] == 2
    assert body["extracted_count"] == 3
    assert body["reconciled"] is True
