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

_COMPILED_RULES: list[tuple[str, str, list[re.Pattern[str]]]] = [
    (cat, kind, [re.compile(pat) for pat in pats]) for cat, kind, pats in RULE_PATTERNS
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

    def _build_prediction(
        self,
        description: str,
        txn_type: str,
        ml_pred: str | None,
        ml_conf: float,
    ) -> dict[str, Any]:
        if ml_pred and ml_conf >= 0.55:
            return {
                "category": ml_pred,
                "confidence": round(ml_conf, 3),
                "source": "ml_tfidf_model",
                "needs_review": False,
                "is_essential": ml_pred in ESSENTIAL_CATEGORIES,
            }

        lower = description.lower()
        expected_kind = "income" if txn_type in {"income", "refund"} else "expense"
        for category, kind, patterns in _COMPILED_RULES:
            if kind != expected_kind:
                continue
            if any(pat.search(lower) for pat in patterns):
                return {
                    "category": category,
                    "confidence": 0.85,
                    "source": "rule_fallback",
                    "needs_review": False,
                    "is_essential": category in ESSENTIAL_CATEGORIES,
                }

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

    def predict(self, description: str, txn_type: str = "expense") -> dict[str, Any]:
        """Return category prediction, confidence score, and prediction source."""
        if not description or not description.strip():
            default = "Other income" if txn_type == "income" else "Other expenses"
            return {"category": default, "confidence": 0.0, "source": "default", "needs_review": True, "is_essential": False}

        ml_pred: str | None = None
        ml_conf = 0.0
        if self.pipeline is not None:
            cleaned = preprocess_text(description)
            probs = self.pipeline.predict_proba([cleaned])[0]
            classes = list(self.pipeline.classes_)
            best_idx = int(probs.argmax())
            ml_pred = str(classes[best_idx])
            ml_conf = float(probs[best_idx])

        return self._build_prediction(description, txn_type, ml_pred, ml_conf)

    def predict_batch(self, items: list[tuple[str, str]]) -> list[dict[str, Any]]:
        """Vectorized batch prediction calling TF-IDF + LogisticRegression ONCE for all rows."""
        if not items:
            return []

        results: list[dict[str, Any] | None] = [None] * len(items)
        non_empty_indices: list[int] = []
        cleaned_texts: list[str] = []

        for idx, (desc, txn_type) in enumerate(items):
            if not desc or not desc.strip():
                default = "Other income" if txn_type == "income" else "Other expenses"
                results[idx] = {
                    "category": default,
                    "confidence": 0.0,
                    "source": "default",
                    "needs_review": True,
                    "is_essential": False,
                }
            else:
                non_empty_indices.append(idx)
                cleaned_texts.append(preprocess_text(desc))

        if non_empty_indices:
            ml_preds: list[str | None] = [None] * len(non_empty_indices)
            ml_confs: list[float] = [0.0] * len(non_empty_indices)
            if self.pipeline is not None:
                prob_matrix = self.pipeline.predict_proba(cleaned_texts)
                classes = [str(c) for c in self.pipeline.classes_]
                best_indices = prob_matrix.argmax(axis=1)
                for k, b_idx in enumerate(best_indices):
                    idx_i = int(b_idx)
                    ml_preds[k] = classes[idx_i]
                    ml_confs[k] = float(prob_matrix[k, idx_i])

            for k, orig_idx in enumerate(non_empty_indices):
                desc, txn_type = items[orig_idx]
                results[orig_idx] = self._build_prediction(desc, txn_type, ml_preds[k], ml_confs[k])

        return [r for r in results if r is not None]


def _safe_paise(doc: dict[str, Any]) -> int:
    raw = doc.get("amount_paise")
    if raw is not None:
        try:
            return int(raw)
        except (TypeError, ValueError):
            pass
    try:
        return round(float(doc.get("amount", 0)) * 100)
    except (TypeError, ValueError):
        return 0


def detect_possible_internal_transfers(
    candidates: list[dict[str, Any]],
    existing_transactions: list[dict[str, Any]] | None = None,
    max_days_apart: int = 2,
) -> list[dict[str, Any]]:
    """Detect probable internal transfers across accounts using amount-indexed matching.

    Pre-parses dates once and buckets pool transactions by exact integer paise so
    large statements (235–1,000+ rows) run in linear-ish time instead of O(N*M) strptime calls.
    """
    from collections import defaultdict

    matches: list[dict[str, Any]] = []
    # Bucket pool entries by amount_paise -> list of (entry, parsed_date, direction, account_id, norm_ref)
    buckets: dict[int, list[tuple[dict[str, Any], Any, str, str, str]]] = defaultdict(list)

    def _index_entry(entry: dict[str, Any]) -> tuple[Any, int, str, str, str] | None:
        raw_dt = entry.get("transaction_date")
        if not raw_dt:
            return None
        try:
            pdate = parse_date_flexible(raw_dt)
        except Exception:
            return None
        amt = _safe_paise(entry)
        if amt <= 0:
            return None
        direction = str(entry.get("direction", "debit"))
        acc = str(entry.get("account_id", ""))
        norm_ref = str(entry.get("reference") or "").strip().lower()
        return pdate, amt, direction, acc, norm_ref

    for other in existing_transactions or []:
        parsed = _index_entry(other)
        if parsed is None:
            continue
        pdate, amt, direction, acc, norm_ref = parsed
        buckets[amt].append((other, pdate, direction, acc, norm_ref))

    indexed_cands: list[tuple[int, dict[str, Any], Any, int, str, str, str]] = []
    for i, cand in enumerate(candidates):
        parsed = _index_entry(cand)
        if parsed is None:
            continue
        pdate, amt, direction, acc, norm_ref = parsed
        buckets[amt].append((cand, pdate, direction, acc, norm_ref))
        indexed_cands.append((i, cand, pdate, amt, direction, acc, norm_ref))

    for i, cand, cand_date, cand_amt, cand_dir, cand_acc, cand_ref in indexed_cands:
        cand_desc = str(cand.get("description") or "").lower()
        self_transfer_hint = any(
            kw in cand_desc
            for kw in ("self transfer", "atm withdrawal", "cash withdrawal", "own account", "fund transfer")
        )

        best_match: dict[str, Any] | None = None
        for other, other_date, other_dir, other_acc, other_ref in buckets.get(cand_amt, ()):
            if other is cand:
                continue
            if other_acc == cand_acc and cand_acc:
                continue
            if other_dir == cand_dir:
                continue
            days_diff = abs((cand_date - other_date).days)
            if days_diff > max_days_apart:
                continue

            score = 0.65
            reasons = [f"Matching amount and opposite direction within {days_diff} day(s)"]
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
                "matched_account_id": other_acc or None,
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
