"""User-scoped document store abstraction with atomic transactions.

Supports:
1. Cloud Firestore (production, when FIREBASE_CREDENTIALS_PATH / ADC is configured)
2. Local SQLite (persistent local development & automated testing without cloud creds)

All documents are strictly scoped under users/{user_id}/{collection}/{doc_id}.
All monetary balance mutations execute inside atomic transactions.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config.settings import Settings
from app.utils.dates import utc_now_iso


def _normalize_value(value: Any) -> Any:
    """Convert Firestore DatetimeWithNanoseconds / datetime objects to ISO strings safely."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _normalize_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize_value(v) for v in value]
    return value


def _normalize_doc(doc: dict[str, Any] | None, fallback_id: str | None = None, user_id: str | None = None) -> dict[str, Any] | None:
    if doc is None:
        return None
    out = _normalize_value(doc)
    if isinstance(out, dict):
        if fallback_id and not out.get("id"):
            out["id"] = fallback_id
        if user_id and not out.get("user_id"):
            out["user_id"] = user_id
    return out


class StoreConflictError(Exception):
    """Raised when an atomic constraint or idempotency check fails."""


class BaseStore(ABC):
    """Abstract interface for user-scoped persistent document storage."""

    @abstractmethod
    def get_doc(self, user_id: str, collection: str, doc_id: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def set_doc(
        self,
        user_id: str,
        collection: str,
        doc_id: str,
        data: dict[str, Any],
        merge: bool = False,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def delete_doc(self, user_id: str, collection: str, doc_id: str) -> bool: ...

    @abstractmethod
    def list_docs(self, user_id: str, collection: str) -> list[dict[str, Any]]: ...

    @abstractmethod
    def delete_all_user_data(self, user_id: str) -> int: ...

    @abstractmethod
    def get_idempotency(self, user_id: str, key: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def set_idempotency(self, user_id: str, key: str, response: dict[str, Any]) -> None: ...

    @abstractmethod
    def run_atomic(self, fn: Callable[[TransactionContext], Any]) -> Any: ...

    def batch_set_docs(
        self,
        user_id: str,
        writes: list[tuple[str, str, dict[str, Any]]],
        merge: bool = False,
    ) -> int:
        """Write multiple (collection, doc_id, data) tuples efficiently in chunks.

        Subclasses override this with single SQLite transactions or Firestore WriteBatch
        (chunked safely below Firestore's 500-op hard limit).
        """
        for collection, doc_id, data in writes:
            self.set_doc(user_id, collection, doc_id, data, merge=merge)
        return len(writes)


class TransactionContext(ABC):
    """Transactional read/write context scoped to an atomic operation."""

    @abstractmethod
    def get_doc(self, user_id: str, collection: str, doc_id: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def set_doc(self, user_id: str, collection: str, doc_id: str, data: dict[str, Any]) -> None: ...

    @abstractmethod
    def delete_doc(self, user_id: str, collection: str, doc_id: str) -> None: ...

    @abstractmethod
    def list_docs(self, user_id: str, collection: str) -> list[dict[str, Any]]: ...


class _SQLiteTxnContext(TransactionContext):
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def get_doc(self, user_id: str, collection: str, doc_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT data_json FROM documents WHERE user_id=? AND collection=? AND doc_id=?",
            (user_id, collection, doc_id),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def set_doc(self, user_id: str, collection: str, doc_id: str, data: dict[str, Any]) -> None:
        now = utc_now_iso()
        record = dict(data)
        record.setdefault("id", doc_id)
        record["user_id"] = user_id
        record.setdefault("created_at", now)
        record["updated_at"] = now
        self._conn.execute(
            """
            INSERT INTO documents (user_id, collection, doc_id, data_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, collection, doc_id) DO UPDATE SET
                data_json = excluded.data_json,
                updated_at = excluded.updated_at
            """,
            (user_id, collection, doc_id, json.dumps(record, default=str), record["created_at"], record["updated_at"]),
        )

    def delete_doc(self, user_id: str, collection: str, doc_id: str) -> None:
        self._conn.execute(
            "DELETE FROM documents WHERE user_id=? AND collection=? AND doc_id=?",
            (user_id, collection, doc_id),
        )

    def list_docs(self, user_id: str, collection: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT data_json FROM documents WHERE user_id=? AND collection=? ORDER BY created_at DESC",
            (user_id, collection),
        ).fetchall()
        return [json.loads(r[0]) for r in rows]


class LocalSQLiteStore(BaseStore):
    """Thread-safe persistent SQLite store mirroring Firestore's user-scoped model."""

    def __init__(self, db_path: str | Path) -> None:
        path = Path(db_path)
        if str(db_path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(db_path),
            check_same_thread=False,
            isolation_level=None,
        )
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    user_id TEXT NOT NULL,
                    collection TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, collection, doc_id)
                )
                """
            )
            self._conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_docs_user_collection
                ON documents (user_id, collection, created_at DESC)
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS idempotency_keys (
                    user_id TEXT NOT NULL,
                    idem_key TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, idem_key)
                )
                """
            )

    def get_doc(self, user_id: str, collection: str, doc_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT data_json FROM documents WHERE user_id=? AND collection=? AND doc_id=?",
                (user_id, collection, doc_id),
            ).fetchone()
            return json.loads(row[0]) if row else None

    def set_doc(
        self,
        user_id: str,
        collection: str,
        doc_id: str,
        data: dict[str, Any],
        merge: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            now = utc_now_iso()
            if merge:
                existing = self.get_doc(user_id, collection, doc_id) or {}
                record = {**existing, **data}
                record.setdefault("created_at", now)
            else:
                record = dict(data)
                record.setdefault("created_at", now)
            record["id"] = doc_id
            record["user_id"] = user_id
            record["updated_at"] = now
            self._conn.execute(
                """
                INSERT INTO documents (user_id, collection, doc_id, data_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, collection, doc_id) DO UPDATE SET
                    data_json = excluded.data_json,
                    updated_at = excluded.updated_at
                """,
                (user_id, collection, doc_id, json.dumps(record, default=str), record["created_at"], record["updated_at"]),
            )
            return record

    def delete_doc(self, user_id: str, collection: str, doc_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM documents WHERE user_id=? AND collection=? AND doc_id=?",
                (user_id, collection, doc_id),
            )
            return cur.rowcount > 0

    def list_docs(self, user_id: str, collection: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT data_json FROM documents WHERE user_id=? AND collection=? ORDER BY created_at DESC",
                (user_id, collection),
            ).fetchall()
            return [json.loads(r[0]) for r in rows]

    def delete_all_user_data(self, user_id: str) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM documents WHERE user_id=?", (user_id,))
            self._conn.execute("DELETE FROM idempotency_keys WHERE user_id=?", (user_id,))
            return cur.rowcount

    def get_idempotency(self, user_id: str, key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT response_json FROM idempotency_keys WHERE user_id=? AND idem_key=?",
                (user_id, key),
            ).fetchone()
            return json.loads(row[0]) if row else None

    def set_idempotency(self, user_id: str, key: str, response: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO idempotency_keys (user_id, idem_key, response_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, key, json.dumps(response, default=str), utc_now_iso()),
            )

    def run_atomic(self, fn: Callable[[TransactionContext], Any]) -> Any:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                ctx = _SQLiteTxnContext(self._conn)
                result = fn(ctx)
                self._conn.execute("COMMIT")
                return result
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def batch_set_docs(
        self,
        user_id: str,
        writes: list[tuple[str, str, dict[str, Any]]],
        merge: bool = False,
    ) -> int:
        if not writes:
            return 0
        with self._lock:
            now = utc_now_iso()
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                rows_to_write: list[tuple[str, str, str, str, str, str]] = []
                for collection, doc_id, data in writes:
                    if merge:
                        cur = self._conn.execute(
                            "SELECT data_json FROM documents WHERE user_id=? AND collection=? AND doc_id=?",
                            (user_id, collection, doc_id),
                        ).fetchone()
                        existing = json.loads(cur[0]) if cur else {}
                        record = {**existing, **data}
                        record.setdefault("created_at", now)
                    else:
                        record = dict(data)
                        record.setdefault("created_at", now)
                    record["id"] = doc_id
                    record["user_id"] = user_id
                    record["updated_at"] = now
                    rows_to_write.append(
                        (
                            user_id,
                            collection,
                            doc_id,
                            json.dumps(record, default=str),
                            str(record["created_at"]),
                            str(record["updated_at"]),
                        )
                    )
                self._conn.executemany(
                    """
                    INSERT INTO documents (user_id, collection, doc_id, data_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, collection, doc_id) DO UPDATE SET
                        data_json = excluded.data_json,
                        updated_at = excluded.updated_at
                    """,
                    rows_to_write,
                )
                self._conn.execute("COMMIT")
                return len(rows_to_write)
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def close(self) -> None:
        with self._lock:
            self._conn.close()


class _FirestoreTxnContext(TransactionContext):
    def __init__(self, db: Any, txn: Any) -> None:
        self._db = db
        self._txn = txn

    def _ref(self, user_id: str, collection: str, doc_id: str):
        return self._db.collection("users").document(user_id).collection(collection).document(doc_id)

    def get_doc(self, user_id: str, collection: str, doc_id: str) -> dict[str, Any] | None:
        snap = self._ref(user_id, collection, doc_id).get(transaction=self._txn)
        return _normalize_doc(snap.to_dict(), fallback_id=snap.id, user_id=user_id) if snap.exists else None

    def set_doc(self, user_id: str, collection: str, doc_id: str, data: dict[str, Any]) -> None:
        now = utc_now_iso()
        record = dict(data)
        record["id"] = doc_id
        record["user_id"] = user_id
        record.setdefault("created_at", now)
        record["updated_at"] = now
        self._txn.set(self._ref(user_id, collection, doc_id), record)

    def delete_doc(self, user_id: str, collection: str, doc_id: str) -> None:
        self._txn.delete(self._ref(user_id, collection, doc_id))

    def list_docs(self, user_id: str, collection: str) -> list[dict[str, Any]]:
        query = self._db.collection("users").document(user_id).collection(collection)
        return [
            _normalize_doc(doc.to_dict(), fallback_id=doc.id, user_id=user_id)  # type: ignore[misc]
            for doc in query.stream(transaction=self._txn)
            if doc.exists
        ]


class FirestoreStore(BaseStore):  # pragma: no cover - requires live Firestore credentials
    """Production Cloud Firestore store under users/{userId}/{collection}/{docId}."""

    _MAX_BATCH_SIZE = 450

    def __init__(self, db: Any) -> None:
        self._db = db

    def _ref(self, user_id: str, collection: str, doc_id: str):
        return self._db.collection("users").document(user_id).collection(collection).document(doc_id)

    def get_doc(self, user_id: str, collection: str, doc_id: str) -> dict[str, Any] | None:
        snap = self._ref(user_id, collection, doc_id).get()
        return _normalize_doc(snap.to_dict(), fallback_id=snap.id, user_id=user_id) if snap.exists else None

    def set_doc(
        self,
        user_id: str,
        collection: str,
        doc_id: str,
        data: dict[str, Any],
        merge: bool = False,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        record = dict(data)
        record["id"] = doc_id
        record["user_id"] = user_id
        record.setdefault("created_at", now)
        record["updated_at"] = now
        self._ref(user_id, collection, doc_id).set(record, merge=merge)
        return record

    def delete_doc(self, user_id: str, collection: str, doc_id: str) -> bool:
        ref = self._ref(user_id, collection, doc_id)
        if not ref.get().exists:
            return False
        ref.delete()
        return True

    def list_docs(self, user_id: str, collection: str) -> list[dict[str, Any]]:
        col = self._db.collection("users").document(user_id).collection(collection)
        return [
            _normalize_doc(doc.to_dict(), fallback_id=doc.id, user_id=user_id)  # type: ignore[misc]
            for doc in col.stream()
            if doc.exists
        ]

    def batch_set_docs(
        self,
        user_id: str,
        writes: list[tuple[str, str, dict[str, Any]]],
        merge: bool = False,
    ) -> int:
        if not writes:
            return 0
        now = utc_now_iso()
        total = 0
        for start in range(0, len(writes), self._MAX_BATCH_SIZE):
            chunk = writes[start : start + self._MAX_BATCH_SIZE]
            batch = self._db.batch()
            for collection, doc_id, data in chunk:
                record = dict(data)
                record["id"] = doc_id
                record["user_id"] = user_id
                if not merge:
                    record.setdefault("created_at", now)
                record["updated_at"] = now
                batch.set(self._ref(user_id, collection, doc_id), record, merge=merge)
            batch.commit()
            total += len(chunk)
        return total

    def delete_all_user_data(self, user_id: str) -> int:
        user_ref = self._db.collection("users").document(user_id)
        count = 0
        for subcol in user_ref.collections():
            for doc in subcol.stream():
                doc.reference.delete()
                count += 1
        user_ref.delete()
        return count

    def get_idempotency(self, user_id: str, key: str) -> dict[str, Any] | None:
        return self.get_doc(user_id, "idempotency_keys", key)

    def set_idempotency(self, user_id: str, key: str, response: dict[str, Any]) -> None:
        self.set_doc(user_id, "idempotency_keys", key, {"response": response})

    def run_atomic(self, fn: Callable[[TransactionContext], Any]) -> Any:
        from google.cloud import firestore

        @firestore.transactional
        def _wrapped(txn):
            return fn(_FirestoreTxnContext(self._db, txn))

        return _wrapped(self._db.transaction())


_store_instance: BaseStore | None = None
_store_lock = threading.Lock()


def create_store(settings: Settings) -> BaseStore:
    if settings.storage_backend == "firestore":
        from firebase_admin import firestore

        from app.security.auth import get_firebase_app

        app = get_firebase_app(settings)
        if app is None:
            raise RuntimeError(
                "STORAGE_BACKEND is set to 'firestore', but Firebase Admin SDK is not configured."
            )
        return FirestoreStore(firestore.client(app=app))
    return LocalSQLiteStore(settings.local_db_path)


def get_store() -> BaseStore:
    """FastAPI dependency returning the singleton configured store."""
    global _store_instance
    if _store_instance is None:
        with _store_lock:
            if _store_instance is None:
                from app.config.settings import get_settings

                _store_instance = create_store(get_settings())
    return _store_instance


def override_store(store: BaseStore | None) -> None:
    """Helper for tests to inject an isolated temporary store."""
    global _store_instance
    with _store_lock:
        _store_instance = store
