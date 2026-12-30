"""Conservative positional digital PDF bank statement extractor with per-page audit.

Adapted from the SpendWise Statement Fix Pack for PyMuPDF (`pymupdf` / `fitz`).
Never imports transactions without reviewing completeness and running-balance reconciliation.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pymupdf

DATE = re.compile(r"\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}$")
AMOUNT = re.compile(r"(?:₹|Rs\.?|INR)?\s*\d[\d,]*(?:\.\d{1,2})?\s*$", re.I)
ZERO = Decimal("0.00")
ALIASES = {
    "credit": {"credit", "deposit", "deposits", "cr"},
    "debit": {"debit", "withdrawal", "withdrawals", "dr"},
    "balance": {"balance", "bal"},
}


def decimal_amount(value: str) -> Decimal:
    if not AMOUNT.fullmatch(value.strip()):
        raise ValueError("Invalid monetary cell")
    amt = Decimal(re.sub(r"[^\d.]", "", value)).quantize(Decimal(".01"))
    if amt < ZERO:
        raise ValueError("Negative unsigned cell")
    return amt


@dataclass
class Transaction:
    date: str
    description: str
    reference: str
    debit: Decimal
    credit: Decimal
    balance: Decimal
    page: int


@dataclass
class ParseResult:
    rows: list[Transaction] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    rejected_rows: list[dict[str, Any]] = field(default_factory=list)
    page_counts: list[dict[str, Any]] = field(default_factory=list)
    opening: Decimal | None = None
    closing: Decimal | None = None
    expected_count: int | None = None
    page_count: int = 0
    encrypted: bool = False

    @property
    def complete(self) -> bool:
        # Unverified boundaries/count never permit unattended import.
        return (
            bool(self.rows)
            and not self.issues
            and self.opening is not None
            and self.closing is not None
            and self.expected_count is not None
        )

    def public_dict(self) -> dict[str, Any]:
        return {
            "rows": [
                {
                    **asdict(r),
                    "debit": str(r.debit),
                    "credit": str(r.credit),
                    "balance": str(r.balance),
                }
                for r in self.rows
            ],
            "issues": self.issues,
            "rejected_rows": self.rejected_rows,
            "page_counts": self.page_counts,
            "expected_count": self.expected_count,
            "opening": str(self.opening) if self.opening is not None else None,
            "closing": str(self.closing) if self.closing is not None else None,
            "complete": self.complete,
        }


def visual_lines(words: list[tuple[Any, ...]], tolerance: float = 3.0) -> list[list[tuple[Any, ...]]]:
    result: list[tuple[float, list[tuple[Any, ...]]]] = []
    for w in sorted(words, key=lambda x: ((x[1] + x[3]) / 2, x[0])):
        cy = (w[1] + w[3]) / 2
        if result and abs(cy - result[-1][0]) <= tolerance:
            result[-1][1].append(w)
        else:
            result.append((cy, [w]))
    return [sorted(group, key=lambda w: w[0]) for _, group in result]


def normalize(t: str) -> str:
    return re.sub(r"[^a-z]", "", t.lower())


def header(line: list[tuple[Any, ...]]) -> dict[str, Any] | None:
    by: dict[str, tuple[Any, ...]] = {}
    for word in line:
        token = normalize(str(word[4]))
        for col, aliases in ALIASES.items():
            if token in aliases:
                by[col] = word
    date_tok = next((w for w in line if normalize(str(w[4])) == "date"), None)
    narration = next(
        (
            w
            for w in line
            if normalize(str(w[4])) in {"description", "particulars", "narration", "transaction"}
        ),
        None,
    )
    ref = next(
        (
            w
            for w in line
            if normalize(str(w[4])) in {"ref", "refno", "reference", "chqno", "refnochqno"}
            and (narration is None or w[0] > narration[0] + 35)
        ),
        None,
    )
    if not (date_tok and narration and len(by) == 3):
        return None
    cols = sorted((w[2], k) for k, w in by.items())
    # Amount fields are right-aligned; assign by nearest header right edge.
    return {
        "date_x": date_tok[0],
        "description_x": narration[0],
        "ref_x": ref[0] if ref else None,
        "amount_start": cols[0][0] - min(75, (cols[1][0] - cols[0][0]) * 1.1),
        "cols": cols,
    }


def date_iso(s: str) -> str:
    cleaned = s.replace("-", "/").replace(".", "/")
    return (
        datetime.strptime(cleaned, "%d/%m/%Y" if len(cleaned.split("/")[-1]) == 4 else "%d/%m/%y")
        .date()
        .isoformat()
    )


def boundary(text: str, label: str) -> Decimal | None:
    pattern = rf"\b{label}\s*(?:\(INR\))?\s*:?\s*(?:INR|Rs\.?|₹)?\s*([0-9][0-9,]*\.\d{{2}})\b"
    m = re.search(pattern, text, re.I)
    return decimal_amount(m.group(1)) if m else None


def parse_pdf(
    source: bytes | str | Path,
    password: str | None = None,
    max_pages: int = 300,
) -> ParseResult:
    result = ParseResult()
    doc = (
        pymupdf.open(stream=source, filetype="pdf")
        if isinstance(source, bytes)
        else pymupdf.open(str(source))
    )
    try:
        if doc.needs_pass:
            result.encrypted = True
            if not password or not doc.authenticate(password):
                result.issues.append("Encrypted PDF: correct document password required.")
                return result
        if len(doc) > max_pages:
            result.issues.append(
                "Page limit exceeded; split the statement or use approved large-file workflow."
            )
            return result
        result.page_count = len(doc)
        raw = "\n".join(p.get_text() for p in doc)
        result.opening = boundary(raw, "opening balance")
        result.closing = boundary(raw, "closing balance")
        cnt = re.search(r"\b(\d+)\s+transactions\b", raw, re.I)
        if cnt:
            result.expected_count = int(cnt.group(1))

        for i, page in enumerate(doc, 1):
            lines = visual_lines(page.get_text("words"))
            h: dict[str, Any] | None = None
            pending: dict[str, Any] | None = None
            seen = 0
            extracted = 0
            rejected = 0

            def flush(
                _page_num: int = i,
            ) -> None:
                nonlocal pending, extracted, rejected
                if pending is None:
                    return
                try:
                    desc = " ".join(pending["desc"]).strip()
                    if not desc:
                        raise ValueError("Missing description")
                    amounts: dict[str, Decimal] = {}
                    for key, vals in pending["values"].items():
                        if len(vals) > 1:
                            raise ValueError("Ambiguous amount column")
                        amounts[key] = decimal_amount(vals[0]) if vals else ZERO
                    if not pending["values"]["balance"]:
                        raise ValueError("Missing balance")
                    if (amounts["credit"] > ZERO) == (amounts["debit"] > ZERO):
                        raise ValueError("Expected one positive credit or debit")
                    result.rows.append(
                        Transaction(
                            date_iso(pending["date"]),
                            desc,
                            " ".join(pending["ref"]),
                            amounts["debit"],
                            amounts["credit"],
                            amounts["balance"],
                            _page_num,
                        )
                    )
                    extracted += 1
                except (ValueError, InvalidOperation) as exc:
                    rejected += 1
                    msg = f"Page {_page_num}, candidate row {pending['index']}: {exc}; manual review required."
                    result.issues.append(msg)
                    result.rejected_rows.append({
                        "page": _page_num,
                        "candidate_row": pending["index"],
                        "reason": str(exc),
                    })
                pending = None

            for ln in lines:
                found = header(ln)
                if found:
                    flush()
                    h = found
                    continue
                if h is None:
                    continue
                s = " ".join(str(w[4]) for w in ln).lower()
                if s.startswith((
                    "page ",
                    "spendwise ai",
                    "fictional ",
                    "synthetic ",
                    "your closing balance",
                    "closing balance",
                    "total debit",
                    "total credit",
                    "total ",
                    "statement total",
                    "continued on",
                    "end of statement",
                )):
                    flush()
                    continue
                first = ln[0]
                is_date = bool(DATE.fullmatch(str(first[4]))) and first[0] < h["description_x"] - 7
                if is_date:
                    flush()
                    seen += 1
                    pending = {
                        "date": str(first[4]),
                        "desc": [],
                        "ref": [],
                        "values": {k: [] for k in ALIASES},
                        "index": seen,
                    }
                    ln = ln[1:]
                elif pending is None:
                    continue
                for w in ln:
                    txt = str(w[4])
                    if w[0] >= h["amount_start"] and AMOUNT.fullmatch(txt):
                        col = min(h["cols"], key=lambda c: abs(c[0] - w[2]))[1]
                        pending["values"][col].append(txt)
                    elif h["description_x"] - 7 <= w[0] < h["amount_start"]:
                        key = "ref" if h["ref_x"] is not None and w[0] >= h["ref_x"] - 5 else "desc"
                        pending[key].append(txt)
            flush()
            result.page_counts.append({
                "page": i,
                "candidate_rows": seen,
                "extracted_rows": extracted,
                "rejected_rows": rejected,
            })
            if not h:
                result.issues.append(
                    f"Page {i}: no supported digital transaction header; OCR or manual review needed."
                )
            elif not seen:
                result.issues.append(f"Page {i}: header found but no transaction rows; review page.")

        if not result.rows:
            result.issues.append("No transactions extracted.")
        if result.expected_count is not None and result.expected_count != len(result.rows):
            result.issues.append("Statement transaction count does not match extracted rows.")
        if result.rows:
            ascending = all(a.date <= b.date for a, b in zip(result.rows, result.rows[1:], strict=False))
            if not ascending:
                result.issues.append(
                    "Transaction date order is not ascending; review before reconciliation."
                )
            prev = result.opening
            for n, r in enumerate(result.rows, 1):
                if prev is not None and prev + r.credit - r.debit != r.balance:
                    result.issues.append(
                        f"Running balance mismatch at extracted row {n} (page {r.page})."
                    )
                prev = r.balance
            if result.closing is not None and prev != result.closing:
                result.issues.append("Closing balance mismatch.")
            if result.opening is None or result.closing is None:
                result.issues.append(
                    "Opening/closing balance missing; manual reconciliation required."
                )
            if result.expected_count is None:
                result.issues.append(
                    "No explicit statement row count; check candidate rows and manually verify complete pages."
                )
        return result
    finally:
        doc.close()
