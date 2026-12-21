"""Real ML transaction categorization (TF-IDF + Logistic Regression) and transfer matching.

- Loads a Joblib-persisted scikit-learn pipeline trained on clearly-labelled Indian
  transaction descriptions (never presented as user financial history).
- Uses a transparent rule-based fallback when confidence is low or model is absent.
- Supports storing user corrections for future model retraining.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import joblib

from app.utils.dates import parse_date_flexible

logger = logging.getLogger(__name__)

# Deterministic keyword fallback rules (used only when ML confidence is low or unavailable)
RULE_PATTERNS: list[tuple[str, str, list[str]]] = [
    ("Salary", "income", [r"\bsalary\b", r"\bpayroll\b", r"\bpay slip\b", r"\bwages\b", r"\bcredited sal\b"]),
    ("Business", "income", [r"\bclient payment\b", r"\binvoice\b", r"\bbusiness receipt\b", r"\bmerchant settle\b"]),
    ("Freelancing", "income", [r"\bfreelanc", r"\bconsulting fee\b", r"\bupwork\b", r"\bfiverr\b"]),
    ("Rental income", "income", [r"\brent received\b", r"\btenant\b", r"\brental inc\b"]),
    ("Interest income", "income", [r"\bint\.?pd\b", r"\bsb interest\b", r"\bfd interest\b", r"\binterest credited\b", r"\bdividend\b"]),
    ("Food", "expense", [r"\bswiggy\b", r"\bzomato\b", r"\bblinkit\b", r"\bzepto\b", r"\bbigbasket\b", r"\brestaurant\b", r"\bcafe\b", r"\bgrocery\b", r"\bdomino", r"\bkfc\b", r"\bmcdonald", r"\bstarbucks\b"]),
    ("Shopping", "expense", [r"\bamazon\b", r"\bflipkart\b", r"\bmyntra\b", r"\bajio\b", r"\bnykaa\b", r"\bdmart\b", r"\breliance retail\b", r"\bshopping\b", r"\bmall\b"]),
    ("Transport", "expense", [r"\buber\b", r"\bola\b", r"\brapido\b", r"\bmetro\b", r"\birctc\b", r"\bfuel\b", r"\bpetrol\b", r"\bdiesel\b", r"\bindian oil\b", r"\bhpcl\b", r"\bbpcl\b", r"\bfastag\b", r"\bindigo\b"]),
    ("Rent", "expense", [r"\bhouse rent\b", r"\bflat rent\b", r"\blandlord\b", r"\brent payment\b", r"\bno ?broker\b"]),
    ("Electricity", "expense", [r"\belectricity\b", r"\bbescom\b", r"\btata power\b", r"\bmseb\b", r"\badani elect\b", r"\bpower bill\b", r"\bgas bill\b", r"\bwater bill\b", r"\bbroadband\b", r"\bjiofiber\b", r"\bairtel bill\b"]),
    ("Education", "expense", [r"\btuition\b", r"\bschool fee\b", r"\bcollege fee\b", r"\budemy\b", r"\bcoursera\b", r"\bbyju", r"\bunacademy\b", r"\bexam fee\b", r"\bbooks\b"]),
    ("Healthcare", "expense", [r"\bapollo\b", r"\bpharmacy\b", r"\bpharmeasy\b", r"\b1mg\b", r"\bhospital\b", r"\bclinic\b", r"\bdoctor\b", r"\bmedical\b", r"\bdiagnostic\b", r"\bpracto\b"]),
    ("Entertainment", "expense", [r"\bbookmyshow\b", r"\bpvr\b", r"\binox\b", r"\bcinema\b", r"\bmovie\b", r"\bconcert\b", r"\bsteam\b", r"\bgaming\b"]),
    ("Insurance", "expense", [r"\blic\b", r"\bhdfc ergo\b", r"\bicici lombard\b", r"\bstar health\b", r"\binsurance\b", r"\bpremium\b", r"\bpolicy\b"]),
    ("Subscriptions", "expense", [r"\bnetflix\b", r"\bspotify\b", r"\bamazon prime\b", r"\bhotstar\b", r"\byoutube premium\b", r"\bapple icloud\b", r"\bgoogle one\b", r"\bsubscription\b", r"\bmembership\b"]),
]

ESSENTIAL_CATEGORIES = {
    "Food",
    "Transport",
    "Rent",
    "Electricity",
    "Education",
    "Healthcare",
    "Insurance",
    "Salary",
    "Business",
    "Freelancing",
    "Rental income",
}


def preprocess_text(text: str) -> str:
    """Clean bank narration strings (remove UPI IDs, numbers, long refs) for TF-IDF."""
    lower = text.lower()
    lower = re.sub(r"upi[/:\-]?[a-z0-9._@-]*", " ", lower)
    lower = re.sub(r"\b\d{6,}\b", " ", lower)
    lower = re.sub(r"[^a-z0-9\s]", " ", lower)
    lower = re.sub(r"\b(upi|imps|neft|rtgs|pos|atm|dr|cr|ref|txn|inr|rs|india|pvt|ltd)\b", " ", lower)
    lower = re.sub(r"\s+", " ", lower).strip()
    return lower or text.lower().strip()


class TransactionCategorizer:
    """Loads the trained TF-IDF + LogisticRegression model with rule fallback."""

    def __init__(self, model_path: Path | None = None) -> None:
        default_path = Path(__file__).resolve().parent.parent.parent / "trained_models" / "categorizer.joblib"
        self.model_path = model_path or default_path
        self.pipeline = None
        self.metrics: dict[str, Any] = {}
        self.reload()

    def reload(self) -> bool:
        if self.model_path.exists():
            try:
                bundle = joblib.load(self.model_path)
                self.pipeline = bundle["pipeline"]
                self.metrics = bundle.get("metrics", {})
                logger.info("Loaded transaction categorizer from %s", self.model_path.name)
                return True
            except Exception as exc:  # pragma: no cover
                logger.warning("Failed to load categorizer model: %s", type(exc).__name__)
        self.pipeline = None
        return False

    @property
    def is_loaded(self) -> bool:
        return self.pipeline is not None

    def predict(self, description: str, txn_type: str = "expense") -> dict[str, Any]:
        """Return category prediction, confidence score, and prediction source."""
        if not description or not description.strip():
            default = "Other income" if txn_type == "income" else "Other expenses"
            return {"category": default, "confidence": 0.0, "source": "default", "needs_review": True, "is_essential": False}

        lower = description.lower()
        # 1. Try ML model if loaded
        ml_pred: str | None = None
        ml_conf = 0.0
        if self.pipeline is not None:
            cleaned = preprocess_text(description)
            probs = self.pipeline.predict_proba([cleaned])[0]
            classes = list(self.pipeline.classes_)
            best_idx = int(probs.argmax())
            ml_pred = str(classes[best_idx])
            ml_conf = float(probs[best_idx])

        # 2. High-confidence ML prediction (>= 0.55 -> confident)
        if ml_pred and ml_conf >= 0.55:
            return {
                "category": ml_pred,
                "confidence": round(ml_conf, 3),
                "source": "ml_tfidf_model",
                "needs_review": False,
                "is_essential": ml_pred in ESSENTIAL_CATEGORIES,
            }

        # 3. Rule-based fallback for clear merchant patterns when ML confidence < 0.55
        expected_kind = "income" if txn_type in {"income", "refund"} else "expense"
        for category, kind, patterns in RULE_PATTERNS:
            if kind != expected_kind:
                continue
            if any(re.search(pat, lower) for pat in patterns):
                return {
                    "category": category,
                    "confidence": 0.85,
                    "source": "rule_fallback",
                    "needs_review": False,
                    "is_essential": category in ESSENTIAL_CATEGORIES,
                }

        # 4. Medium-confidence ML suggestion (0.35 - 0.55) flagged for manual review
        if ml_pred and ml_conf >= 0.35:
            return {
                "category": ml_pred,
                "confidence": round(ml_conf, 3),
                "source": "ml_suggested_review",
                "needs_review": True,
                "is_essential": ml_pred in ESSENTIAL_CATEGORIES,
            }

        default = "Other income" if expected_kind == "income" else "Other expenses"
        return {
            "category": default,
            "confidence": round(ml_conf, 3),
            "source": "manual_review_required" if ml_pred else "default",
            "needs_review": True,
            "is_essential": False,
        }


def detect_possible_internal_transfers(
    candidates: list[dict[str, Any]],
    existing_transactions: list[dict[str, Any]] | None = None,
    max_days_apart: int = 2,
) -> list[dict[str, Any]]:
    """Detect probable internal transfers across accounts using amount, direction, UTR & date."""
    matches: list[dict[str, Any]] = []
    pool = list(candidates) + list(existing_transactions or [])

    for i, cand in enumerate(candidates):
        cand_amt = int(cand.get("amount_paise", round(float(cand.get("amount", 0)) * 100)))
        cand_dir = cand.get("direction", "debit")
        cand_acc = cand.get("account_id", "")
        cand_ref = (cand.get("reference") or "").strip().lower()
        cand_desc = (cand.get("description") or "").lower()
        try:
            cand_date = parse_date_flexible(cand["transaction_date"])
        except Exception:
            continue

        # Narration heuristic
        self_transfer_hint = any(
            kw in cand_desc for kw in ("self transfer", "atm withdrawal", "cash withdrawal", "own account", "fund transfer")
        )

        best_match: dict[str, Any] | None = None
        for j, other in enumerate(pool):
            if i == j and other is cand:
                continue
            if other.get("account_id", "") == cand_acc and cand_acc:
                continue
            if other.get("direction", "") == cand_dir:
                continue
            other_amt = int(other.get("amount_paise", round(float(other.get("amount", 0)) * 100)))
            if other_amt != cand_amt:
                continue
            try:
                other_date = parse_date_flexible(other["transaction_date"])
            except Exception:
                continue
            days_diff = abs((cand_date - other_date).days)
            if days_diff > max_days_apart:
                continue

            score = 0.65
            reasons = [f"Matching amount and opposite direction within {days_diff} day(s)"]
            other_ref = (other.get("reference") or "").strip().lower()
            if cand_ref and other_ref and cand_ref == other_ref:
                score += 0.30
                reasons.append("Exact matching reference/UTR number")
            if days_diff == 0:
                score += 0.05
                reasons.append("Same transaction date")
            if self_transfer_hint:
                score = min(0.99, score + 0.05)
                reasons.append("Transfer narration detected")

            candidate_match = {
                "candidate_index": i,
                "matched_transaction_id": other.get("id"),
                "matched_account_id": other.get("account_id"),
                "amount": round(cand_amt / 100.0, 2),
                "confidence": round(min(0.99, score), 2),
                "requires_confirmation": score < 0.92,
                "reasons": reasons,
            }
            if best_match is None or candidate_match["confidence"] > best_match["confidence"]:
                best_match = candidate_match

        if best_match:
            matches.append(best_match)
        elif self_transfer_hint:
            matches.append({
                "candidate_index": i,
                "matched_transaction_id": None,
                "matched_account_id": None,
                "amount": round(cand_amt / 100.0, 2),
                "confidence": 0.50,
                "requires_confirmation": True,
                "reasons": ["Narration suggests ATM withdrawal or self-transfer; select matching account to confirm."],
            })
    return matches
