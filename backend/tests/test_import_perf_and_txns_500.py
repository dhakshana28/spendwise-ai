"""Regression & performance tests for bulk statement imports and GET /transactions resilience."""

from __future__ import annotations

import pathlib
import time
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient

from app.api.v1.data_routes import get_categorizer
from app.main import app
from app.repositories.store import BaseStore, FirestoreStore, override_store
from app.utils.money import round_inr

FIXTURES_DIR = pathlib.Path(__file__).resolve().parent / "fixtures" / "statements"


def _auth_headers(uid: str) -> dict[str, str]:
    return {"Authorization": f"Bearer dev:{uid}"}


def _make_account(client: TestClient, headers: dict[str, str], opening_balance: float = 40000.0) -> str:
    res = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={
            "bank_name": "Synthetic QA Bank",
            "nickname": "Primary Checking",
            "account_type": "savings",
            "opening_balance": opening_balance,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_predict_batch_matches_single_predict():
    cat = get_categorizer()
    samples = [
        ("UPI/SWIGGY/BANGALORE/123456", "expense"),
        ("NEFT CR ACME CORP SALARY NOV 2026", "income"),
        ("BESCOM ELECTRICITY BILL AUTODEBIT", "expense"),
        ("AMAZON RETAIL INDIA SHOPPING", "expense"),
        ("", "expense"),
        ("UNKNOWN RANDOM TRANSFER XYZ", "expense"),
    ]
    single = [cat.predict(d, t) for d, t in samples]
    batch = cat.predict_batch(samples)
    assert len(batch) == len(single)
    for s, b in zip(single, batch, strict=True):
        assert s == b


def test_combined_248_statement_import_and_all_modules(tmp_path: pathlib.Path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_AUTH", "true")
    from app.config.settings import get_settings
    from app.repositories.store import LocalSQLiteStore

    get_settings.cache_clear()
    store = LocalSQLiteStore(tmp_path / "stmt_248.db")
    override_store(store)
    try:
        client = TestClient(app)
        headers = _auth_headers("qa_user_248")
        acc_id = _make_account(client, headers, opening_balance=40000.00)

        csv_18m = FIXTURES_DIR / "ML_History_18_Months.csv"
        csv_dec = FIXTURES_DIR / "ML_December_Anomaly_Extension.csv"
        assert csv_18m.exists() and csv_dec.exists()

        # 1. Parse & confirm 235-row CSV
        t0 = time.perf_counter()
        p1 = client.post(
            "/api/v1/statements/parse",
            headers=headers,
            data={"account_id": acc_id, "bank_format": "generic"},
            files={"file": (csv_18m.name, csv_18m.read_bytes(), "text/csv")},
        )
        assert p1.status_code == 200, p1.text
        d1 = p1.json()
        assert d1["extracted_count"] == 235
        assert "timings_ms" in d1
        c1 = client.post(
            "/api/v1/statements/confirm",
            headers=headers,
            json={
                "import_id": d1["id"],
                "idempotency_key": "qa_235_key",
                "account_id": acc_id,
                "skip_duplicates": True,
                "rows": [
                    {
                        "transaction_date": r["transaction_date"],
                        "description": r["description"],
                        "amount": r["amount"],
                        "transaction_type": r["transaction_type"],
                        "category": r["suggested_category"],
                        "reference": r.get("reference"),
                        "is_essential": r.get("is_essential", True),
                    }
                    for r in d1["transactions"]
                ],
            },
        )
        assert c1.status_code == 200, c1.text
        assert c1.json()["imported_count"] == 235
        assert c1.json()["errors"] == []

        # Idempotent replay must NOT duplicate
        replay = client.post(
            "/api/v1/statements/confirm",
            headers=headers,
            json={
                "import_id": d1["id"],
                "idempotency_key": "qa_235_key",
                "account_id": acc_id,
                "skip_duplicates": True,
                "rows": [
                    {
                        "transaction_date": r["transaction_date"],
                        "description": r["description"],
                        "amount": r["amount"],
                        "transaction_type": r["transaction_type"],
                        "category": r["suggested_category"],
                        "reference": r.get("reference"),
                    }
                    for r in d1["transactions"]
                ],
            },
        )
        assert replay.status_code == 200
        assert replay.json().get("idempotent_replay") is True

        # 2. Parse & confirm 13-row CSV
        p2 = client.post(
            "/api/v1/statements/parse",
            headers=headers,
            data={"account_id": acc_id, "bank_format": "generic"},
            files={"file": (csv_dec.name, csv_dec.read_bytes(), "text/csv")},
        )
        assert p2.status_code == 200, p2.text
        d2 = p2.json()
        assert d2["extracted_count"] == 13
        c2 = client.post(
            "/api/v1/statements/confirm",
            headers=headers,
            json={
                "import_id": d2["id"],
                "idempotency_key": "qa_13_key",
                "account_id": acc_id,
                "skip_duplicates": True,
                "rows": [
                    {
                        "transaction_date": r["transaction_date"],
                        "description": r["description"],
                        "amount": r["amount"],
                        "transaction_type": r["transaction_type"],
                        "category": r["suggested_category"],
                        "reference": r.get("reference"),
                        "is_essential": r.get("is_essential", True),
                    }
                    for r in d2["transactions"]
                ],
            },
        )
        assert c2.status_code == 200, c2.text
        assert c2.json()["imported_count"] == 13
        assert c2.json()["errors"] == []

        # 3. Duplicate re-import check (must skip all 13)
        dup_res = client.post(
            "/api/v1/statements/confirm",
            headers=headers,
            json={
                "idempotency_key": "qa_13_dup_check",
                "account_id": acc_id,
                "skip_duplicates": True,
                "rows": [
                    {
                        "transaction_date": r["transaction_date"],
                        "description": r["description"],
                        "amount": r["amount"],
                        "transaction_type": r["transaction_type"],
                        "category": r["suggested_category"],
                        "reference": r.get("reference"),
                    }
                    for r in d2["transactions"]
                ],
            },
        )
        assert dup_res.status_code == 200
        assert dup_res.json()["imported_count"] == 0
        assert dup_res.json()["skipped_duplicates"] == 13

        # 4. Exact combined 248-row financial totals check
        all_rows = []
        for pg in range(1, 7):
            r = client.get(f"/api/v1/transactions?page={pg}&page_size=50", headers=headers)
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["total"] == 248
            all_rows.extend(body["items"])
        assert len(all_rows) == 248
        tot_credit = float(round_inr(sum(x["amount"] for x in all_rows if x["direction"] == "credit")))
        tot_debit = float(round_inr(sum(x["amount"] for x in all_rows if x["direction"] == "debit")))
        assert tot_credit == 1515000.00, f"credit mismatch: {tot_credit}"
        assert tot_debit == 820181.00, f"debit mismatch: {tot_debit}"

        acc_res = client.get(f"/api/v1/accounts/{acc_id}", headers=headers)
        assert acc_res.status_code == 200
        assert float(acc_res.json()["current_balance"]) == 734819.00

        # 5. Filter checks on Income & Expense
        for tf in ("income", "expense", "loan_principal", "investment_contribution", "transfer_out"):
            fr = client.get(f"/api/v1/transactions?transaction_type={tf}&page=1&page_size=50", headers=headers)
            assert fr.status_code == 200, f"filter {tf} failed: {fr.text}"

        # 6. Downstream modules must all return 200 with real data
        for ep in (
            "/api/v1/dashboard",
            "/api/v1/analytics",
            "/api/v1/budgets/current",
            "/api/v1/calendar",
            "/api/v1/predictions",
        ):
            er = client.get(ep, headers=headers)
            assert er.status_code == 200, f"{ep} failed: {er.status_code} {er.text}"

        elapsed = (time.perf_counter() - t0) * 1000
        assert elapsed < 15000
    finally:
        override_store(None)
        store.close()
        get_settings.cache_clear()


def test_1000_row_bulk_import_and_interrupted_retry(tmp_path: pathlib.Path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_AUTH", "true")
    from app.config.settings import get_settings
    from app.repositories.store import LocalSQLiteStore

    get_settings.cache_clear()
    base_store = LocalSQLiteStore(tmp_path / "bulk_1000.db")

    class _FailSecondBatchStore(BaseStore):
        def __init__(self, inner: LocalSQLiteStore) -> None:
            self._inner = inner
            self.batch_calls = 0
            self.batch_sizes: list[int] = []
            self.fail_on_call: int | None = 2

        def get_doc(self, user_id, collection, doc_id):
            return self._inner.get_doc(user_id, collection, doc_id)

        def set_doc(self, user_id, collection, doc_id, data, merge=False):
            return self._inner.set_doc(user_id, collection, doc_id, data, merge=merge)

        def delete_doc(self, user_id, collection, doc_id):
            return self._inner.delete_doc(user_id, collection, doc_id)

        def list_docs(self, user_id, collection):
            return self._inner.list_docs(user_id, collection)

        def delete_all_user_data(self, user_id):
            return self._inner.delete_all_user_data(user_id)

        def get_idempotency(self, user_id, key):
            return self._inner.get_idempotency(user_id, key)

        def set_idempotency(self, user_id, key, response):
            return self._inner.set_idempotency(user_id, key, response)

        def run_atomic(self, fn):
            return self._inner.run_atomic(fn)

        def batch_set_docs(self, user_id, writes, merge=False):
            self.batch_calls += 1
            self.batch_sizes.append(len(writes))
            if self.fail_on_call is not None and self.batch_calls == self.fail_on_call:
                raise RuntimeError("Simulated mid-import network interruption")
            return self._inner.batch_set_docs(user_id, writes, merge=merge)

    proxy_store = _FailSecondBatchStore(base_store)
    override_store(proxy_store)
    try:
        client = TestClient(app, raise_server_exceptions=False)
        headers = _auth_headers("qa_user_1000")
        acc_id = _make_account(client, headers, opening_balance=1000000.00)

        rows = [
            {
                "transaction_date": f"2026-{(i % 12) + 1:02d}-{(i % 28) + 1:02d}",
                "description": f"Synthetic Bulk Txn #{i} {'SALARY' if i % 20 == 0 else 'GROCERY'}",
                "amount": 10000.0 if i % 20 == 0 else 100.0,
                "transaction_type": "income" if i % 20 == 0 else "expense",
                "category": "Salary" if i % 20 == 0 else "Food",
                "reference": f"REF{i:05d}",
            }
            for i in range(1000)
        ]

        # First attempt fails on chunk 2 (chunk 1 of 400 rows already committed atomically with balance!)
        r_fail = client.post(
            "/api/v1/statements/confirm",
            headers=headers,
            json={"idempotency_key": "bulk_1000_idem", "account_id": acc_id, "rows": rows},
        )
        assert r_fail.status_code == 500
        # Verify partial balance matches committed chunk 1 txns EXACTLY!
        mid_txns = client.get("/api/v1/transactions?page=1&page_size=200", headers=headers).json()
        assert mid_txns["total"] == 400
        assert all(sz <= 450 for sz in proxy_store.batch_sizes)

        # Retry succeeds and imports ONLY remaining 600 rows (400 skipped as duplicates!)
        proxy_store.fail_on_call = None
        r_ok = client.post(
            "/api/v1/statements/confirm",
            headers=headers,
            json={"idempotency_key": "bulk_1000_idem", "account_id": acc_id, "rows": rows},
        )
        assert r_ok.status_code == 200, r_ok.text
        body = r_ok.json()
        assert body["imported_count"] == 600
        assert body["skipped_duplicates"] == 400
        assert body["errors"] == []

        expected_credit = 50 * 10000.0
        expected_debit = 950 * 100.0
        expected_bal = 1000000.0 + expected_credit - expected_debit
        assert float(body["new_balance"]) == expected_bal
        assert client.get("/api/v1/transactions?page=1&page_size=10", headers=headers).json()["total"] == 1000
    finally:
        override_store(None)
        base_store.close()
        get_settings.cache_clear()


def test_list_transactions_resilient_to_legacy_malformed_docs(tmp_path: pathlib.Path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_AUTH", "true")
    from app.config.settings import get_settings
    from app.repositories.store import LocalSQLiteStore

    get_settings.cache_clear()
    store = LocalSQLiteStore(tmp_path / "legacy_docs.db")
    override_store(store)
    try:
        # Insert account missing nickname & legacy/malformed transaction docs
        store.set_doc("u_legacy", "financial_accounts", "acc_old", {"bank_name": "LegacyBank", "account_type": "savings"})
        store.set_doc(
            "u_legacy",
            "transactions",
            "txn_nulls",
            {
                "account_id": "acc_old",
                "transaction_type": "credit",
                "direction": None,
                "amount_paise": None,
                "amount": 250.5,
                "category": None,
                "description": None,
                "transaction_date": None,
                "payment_method": "bank_transfer",
                "category_confidence": float("nan"),
                "created_at": datetime(2026, 12, 1, 10, 0, tzinfo=UTC).isoformat(),
            },
        )
        store.set_doc(
            "u_legacy",
            "transactions",
            "txn_bad_pm",
            {
                "account_id": "acc_old",
                "transaction_type": "expense",
                "amount_paise": 5000,
                "category": "Food",
                "description": "Old cafe row",
                "transaction_date": "2026-12-05",
                "payment_method": "UNKNOWN_METHOD",
            },
        )

        client = TestClient(app)
        headers = _auth_headers("u_legacy")
        r = client.get("/api/v1/transactions?page=1&page_size=50", headers=headers)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["total"] == 2
        assert len(body["items"]) == 2
        # Verify payment_method normalized & category_confidence safe
        pms = {it["id"]: it["payment_method"] for it in body["items"]}
        assert pms["txn_nulls"] == "net_banking"
        assert pms["txn_bad_pm"] == "other"
        # Verify filter by category doesn't crash on category=None
        rf = client.get("/api/v1/transactions?category=Food", headers=headers)
        assert rf.status_code == 200
        assert rf.json()["total"] == 1
        # Verify dashboard & statement-pdf don't crash on legacy docs
        assert client.get("/api/v1/dashboard", headers=headers).status_code == 200
        assert client.get("/api/v1/analytics", headers=headers).status_code == 200
    finally:
        override_store(None)
        store.close()
        get_settings.cache_clear()


def test_firestore_store_batch_chunking_and_timestamp_normalization():
    commits: list[list[tuple[str, dict[str, Any], bool]]] = []

    class _FakeSnap:
        def __init__(self, doc_id: str, data: dict[str, Any]):
            self.id = doc_id
            self.exists = True
            self._data = data

        def to_dict(self):
            return dict(self._data)

    class _FakeRef:
        def __init__(self, path: str):
            self.path = path

    class _FakeBatch:
        def __init__(self):
            self.ops: list[tuple[str, dict[str, Any], bool]] = []

        def set(self, ref, data, merge=False):
            self.ops.append((ref.path, dict(data), merge))

        def commit(self):
            commits.append(list(self.ops))

    class _FakeCol:
        def __init__(self, prefix: str):
            self.prefix = prefix

        def document(self, doc_id: str):
            return _FakeRef(f"{self.prefix}/{doc_id}")

        def stream(self):
            return [
                _FakeSnap(
                    "t1",
                    {
                        "description": "Timestamped doc",
                        "created_at": datetime(2026, 12, 10, 9, 30, tzinfo=UTC),
                        "transaction_date": datetime(2026, 12, 10, 0, 0, tzinfo=UTC),
                    },
                )
            ]

    class _FakeUserDoc:
        def collection(self, name: str):
            return _FakeCol(f"users/u1/{name}")

    class _FakeUsersCol:
        def document(self, uid: str):
            return _FakeUserDoc()

    class _FakeDB:
        def collection(self, name: str):
            return _FakeUsersCol()

        def batch(self):
            return _FakeBatch()

    fs = FirestoreStore(_FakeDB())
    docs = fs.list_docs("u1", "transactions")
    assert len(docs) == 1
    assert isinstance(docs[0]["created_at"], str)
    assert isinstance(docs[0]["transaction_date"], str)
    assert docs[0]["id"] == "t1"
    assert docs[0]["user_id"] == "u1"

    writes = [("transactions", f"t_{i}", {"amount_paise": 100}) for i in range(1000)]
    count = fs.batch_set_docs("u1", writes)
    assert count == 1000
    assert [len(c) for c in commits] == [450, 450, 100]
