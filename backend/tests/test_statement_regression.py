"""Comprehensive statement parsing, reconciliation, PDF export & API regression tests.

Uses ONLY synthetic QA fixtures from `backend/tests/fixtures/statements/`.
"""

from __future__ import annotations

import csv
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.config.settings import Settings, get_settings
from app.document_processing.positional_parser import Transaction, parse_pdf
from app.document_processing.statement_report import export_statement
from app.main import app
from app.repositories.store import LocalSQLiteStore, override_store

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "statements"

CASES = [
    ("SpendWise_Bank_Statement_18_Months.pdf", "ML_History_18_Months.csv"),
    ("SpendWise_18_Months_RowText_Test.pdf", "ML_History_18_Months.csv"),
    ("SpendWise_Styled_18_Month_Statement.pdf", "ML_History_18_Months.csv"),
    ("SpendWise_Bank_Statement_December_2026.pdf", "ML_December_Anomaly_Extension.csv"),
    ("SpendWise_December_RowText_Test.pdf", "ML_December_Anomaly_Extension.csv"),
    ("SpendWise_Styled_December_Statement.pdf", "ML_December_Anomaly_Extension.csv"),
]


@pytest.fixture()
def client(tmp_path):
    settings = Settings(
        app_env="test",
        storage_backend="local",
        local_db_path=str(tmp_path / "stmt_reg.sqlite3"),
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


@pytest.mark.parametrize("pdf_name,csv_name", CASES)
def test_exact_row_recovery_all_six_formats(pdf_name: str, csv_name: str):
    r = parse_pdf(FIXTURES / pdf_name)
    assert r.complete, r.issues
    with (FIXTURES / csv_name).open(newline="", encoding="utf-8") as f:
        expected = list(csv.DictReader(f))
    assert len(r.rows) == len(expected)
    assert sum(p["extracted_rows"] for p in r.page_counts) == len(expected)
    for a, b in zip(r.rows, expected, strict=True):
        assert a.date == datetime.strptime(b["Date"], "%d/%m/%Y").date().isoformat()
        assert a.description == b["Description"]
        assert a.debit == Decimal(b["Debit"] or "0")
        assert a.credit == Decimal(b["Credit"] or "0")
        assert a.balance == Decimal(b["Balance"])

    tot_cr = sum((x.credit for x in r.rows), Decimal("0.00"))
    tot_dr = sum((x.debit for x in r.rows), Decimal("0.00"))
    if "18_Month" in pdf_name:
        assert len(r.rows) == 235
        assert r.opening == Decimal("40000.00")
        assert tot_cr == Decimal("1430000.00")
        assert tot_dr == Decimal("747382.00")
        assert r.closing == Decimal("722618.00")
    else:
        assert len(r.rows) == 13
        assert r.opening == Decimal("722618.00")
        assert tot_cr == Decimal("85000.00")
        assert tot_dr == Decimal("72799.00")
        assert r.closing == Decimal("734819.00")


def test_missing_page_blocks_import():
    with pymupdf.open(FIXTURES / "SpendWise_Styled_18_Month_Statement.pdf") as doc:
        doc.delete_page(3)
        r = parse_pdf(doc.tobytes())
    assert not r.complete
    assert any("count" in s.lower() or "balance" in s.lower() for s in r.issues)


def test_missing_row_blocks_import():
    with pymupdf.open(FIXTURES / "SpendWise_Styled_December_Statement.pdf") as doc:
        pg = doc[0]
        hit = pg.search_for("UPI AMAZON SHOPPING")[0]
        pg.add_redact_annot(pymupdf.Rect(30, hit.y0 - 1, pg.rect.width - 30, hit.y1 + 1), fill=False)
        pg.apply_redactions()
        r = parse_pdf(doc.tobytes())
    assert not r.complete
    assert len(r.rows) < 13


def test_encrypted_pdf_password_handling(tmp_path: Path):
    with pymupdf.open(FIXTURES / "SpendWise_Styled_December_Statement.pdf") as doc:
        locked = tmp_path / "locked.pdf"
        doc.save(
            locked,
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="qa_owner_only",
            user_pw="qa_test_only",
        )
    assert not parse_pdf(locked).complete
    assert not parse_pdf(locked, "wrong").complete
    assert parse_pdf(locked, "qa_test_only").complete


def test_colored_amounts_and_no_sign_prefixes():
    with pymupdf.open(FIXTURES / "SpendWise_Styled_December_Statement.pdf") as doc:
        spans = [
            s
            for p in doc
            for b in p.get_text("dict")["blocks"]
            if "lines" in b
            for ln in b["lines"]
            for s in ln["spans"]
        ]
    assert any(s["text"].strip() == "85,000.00" and s["color"] == 0x087A39 for s in spans)
    assert any(s["text"].strip() == "35,000.00" and s["color"] == 0xBA242F for s in spans)
    assert not any(
        s["text"].strip().startswith(("+", "-")) and any(ch.isdigit() for ch in s["text"])
        for s in spans
    )


def test_multiline_narration_and_reference_round_trip(tmp_path: Path):
    out_pdf = tmp_path / "wrapped.pdf"
    desc = "UPI PAYMENT FOR HOUSEHOLD ESSENTIALS WITH A LONG TRANSACTION NARRATION REQUIRING MULTIPLE LINES"
    row = Transaction("2026-12-01", desc, "QA-261201-001", Decimal("100.00"), Decimal("0.00"), Decimal("900.00"), 1)
    export_statement(
        out_pdf,
        [row],
        Decimal("1000.00"),
        name="Test customer",
        masked_account="TEST-0001",
        period_start=row.date,
        period_end=row.date,
        synthetic=True,
    )
    r = parse_pdf(out_pdf)
    assert r.complete, r.issues
    assert r.rows[0].description == desc
    assert r.rows[0].reference == row.reference


def test_invalid_running_balance_export_rejected(tmp_path: Path):
    row = Transaction("2026-12-01", "EXPENSE", "QA-001", Decimal("100.00"), Decimal("0.00"), Decimal("800.00"), 1)
    with pytest.raises(ValueError):
        export_statement(
            tmp_path / "invalid.pdf",
            [row],
            Decimal("1000.00"),
            name="Test",
            masked_account="TEST",
            period_start=row.date,
            period_end=row.date,
            synthetic=True,
        )


def test_empty_scanned_like_pdf_requires_review():
    with pymupdf.open() as doc:
        doc.new_page()
        r = parse_pdf(doc.tobytes())
    assert not r.complete
    assert len(r.rows) == 0


def test_api_parse_confirm_dedup_idempotency_and_248_row_statement_pdf(client: TestClient):
    u1 = {"Authorization": "Bearer dev:u_stmt_1"}
    u2 = {"Authorization": "Bearer dev:u_stmt_2"}
    acc = client.post(
        "/api/v1/accounts",
        headers=u1,
        json={"bank_name": "Synthetic QA Bank", "nickname": "QA Main", "opening_balance": 40000.0},
    )
    assert acc.status_code == 201
    acc_id = acc.json()["id"]

    # 1. Parse & import 18-month statement (235 rows)
    p18 = (FIXTURES / "SpendWise_Styled_18_Month_Statement.pdf").read_bytes()
    r1 = client.post(
        "/api/v1/statements/parse",
        headers=u1,
        data={"account_id": acc_id, "bank_format": "generic"},
        files={"file": ("18m.pdf", p18, "application/pdf")},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["complete"] is True
    assert d1["extracted_count"] == 235
    assert d1["total_credits"] == 1430000.0
    assert d1["total_debits"] == 747382.0
    assert d1["closing_balance"] == 722618.0
    assert sum(p["extracted_rows"] for p in d1["page_counts"]) == 235

    c1 = client.post(
        "/api/v1/statements/confirm",
        headers=u1,
        json={
            "import_id": d1["id"],
            "idempotency_key": "qa-18m-key",
            "account_id": acc_id,
            "skip_duplicates": True,
            "rows": [
                {
                    "transaction_date": t["transaction_date"],
                    "description": t["description"],
                    "amount": t["amount"],
                    "transaction_type": t["transaction_type"],
                    "category": t["suggested_category"],
                    "reference": t["reference"],
                }
                for t in d1["transactions"]
            ],
        },
    )
    assert c1.status_code == 200
    assert c1.json()["imported_count"] == 235

    # Idempotency replay skips cleanly
    replay = client.post(
        "/api/v1/statements/confirm",
        headers=u1,
        json={
            "import_id": d1["id"],
            "idempotency_key": "qa-18m-key",
            "account_id": acc_id,
            "skip_duplicates": True,
            "rows": [
                {
                    "transaction_date": d1["transactions"][0]["transaction_date"],
                    "description": d1["transactions"][0]["description"],
                    "amount": d1["transactions"][0]["amount"],
                    "transaction_type": d1["transactions"][0]["transaction_type"],
                }
            ],
        },
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True

    # 2. Parse & import December statement (13 rows)
    pdec = (FIXTURES / "SpendWise_Styled_December_Statement.pdf").read_bytes()
    r2 = client.post(
        "/api/v1/statements/parse",
        headers=u1,
        data={"account_id": acc_id, "bank_format": "generic"},
        files={"file": ("dec.pdf", pdec, "application/pdf")},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["complete"] is True
    assert d2["extracted_count"] == 13
    assert d2["total_credits"] == 85000.0
    assert d2["total_debits"] == 72799.0
    assert d2["closing_balance"] == 734819.0

    c2 = client.post(
        "/api/v1/statements/confirm",
        headers=u1,
        json={
            "import_id": d2["id"],
            "idempotency_key": "qa-dec-key",
            "account_id": acc_id,
            "skip_duplicates": True,
            "rows": [
                {
                    "transaction_date": t["transaction_date"],
                    "description": t["description"],
                    "amount": t["amount"],
                    "transaction_type": t["transaction_type"],
                    "category": t["suggested_category"],
                    "reference": t["reference"],
                }
                for t in d2["transactions"]
            ],
        },
    )
    assert c2.status_code == 200
    assert c2.json()["imported_count"] == 13

    # Duplicate re-import of December rows skips ALL 13 with zero balance drift!
    c2_dup = client.post(
        "/api/v1/statements/confirm",
        headers=u1,
        json={
            "account_id": acc_id,
            "skip_duplicates": True,
            "rows": [
                {
                    "transaction_date": t["transaction_date"],
                    "description": t["description"],
                    "amount": t["amount"],
                    "transaction_type": t["transaction_type"],
                    "reference": t["reference"],
                }
                for t in d2["transactions"]
            ],
        },
    )
    assert c2_dup.status_code == 200
    assert c2_dup.json()["imported_count"] == 0
    assert c2_dup.json()["skipped_duplicates"] == 13

    # 3. Verify combined account balance == 734,819.00
    acc_after = client.get(f"/api/v1/accounts/{acc_id}", headers=u1).json()
    assert acc_after["current_balance"] == 734819.0

    # 4. Export FULL 248-row styled Statement PDF (> 100 UI page cap!) and round-trip parse it
    pdf_resp = client.get(f"/api/v1/reports/statement-pdf?account_id={acc_id}", headers=u1)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["X-Export-Row-Count"] == "248"
    assert pdf_resp.headers["X-Export-Opening"] == "40000.00"
    assert pdf_resp.headers["X-Export-Closing"] == "734819.00"

    reparsed = parse_pdf(pdf_resp.content)
    assert reparsed.complete, reparsed.issues
    assert len(reparsed.rows) == 248
    assert reparsed.opening == Decimal("40000.00")
    assert reparsed.closing == Decimal("734819.00")
    assert sum((x.credit for x in reparsed.rows), Decimal("0.00")) == Decimal("1515000.00")
    assert sum((x.debit for x in reparsed.rows), Decimal("0.00")) == Decimal("820181.00")

    # Verify green/red colors & zero +/- prefixes inside exported PDF
    with pymupdf.open(stream=pdf_resp.content, filetype="pdf") as out_doc:
        spans = [
            s
            for p in out_doc
            for b in p.get_text("dict")["blocks"]
            if "lines" in b
            for ln in b["lines"]
            for s in ln["spans"]
        ]
    assert any(s["color"] == 0x087A39 for s in spans)
    assert any(s["color"] == 0xBA242F for s in spans)
    assert not any(
        s["text"].strip().startswith(("+", "-")) and any(ch.isdigit() for ch in s["text"])
        for s in spans
    )

    # 5. Cross-user isolation: u2 cannot export u1's statement
    assert client.get(f"/api/v1/reports/statement-pdf?account_id={acc_id}", headers=u2).status_code == 404
    assert client.get("/api/v1/reports/statement-pdf", headers=u2).status_code == 400
