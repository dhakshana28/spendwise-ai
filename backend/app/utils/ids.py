"""Unique identifier and hashing utilities."""

from __future__ import annotations

import hashlib
import uuid


def new_id(prefix: str = "") -> str:
    raw = uuid.uuid4().hex
    return f"{prefix}_{raw}" if prefix else raw


def fingerprint_transaction(
    account_id: str,
    txn_date: str,
    amount_paise: int,
    direction: str,
    description: str,
    reference: str = "",
) -> str:
    """Deterministic hash for duplicate detection in statement imports."""
    norm_desc = " ".join(description.lower().strip().split())
    norm_ref = reference.lower().strip()
    payload = f"{account_id}|{txn_date}|{amount_paise}|{direction.lower()}|{norm_ref}|{norm_desc}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def mask_account_number(raw: str | None) -> str | None:
    """Mask bank account number keeping only the last 4 digits."""
    if not raw:
        return None
    digits = "".join(ch for ch in raw if ch.isdigit())
    if not digits:
        return None
    if len(digits) <= 4:
        return f"XXXX{digits}"
    return "X" * max(4, len(digits) - 4) + digits[-4:]
