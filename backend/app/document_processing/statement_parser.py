"""Bank statement parser supporting PDF (PyMuPDF), CSV (Indian bank presets + generic), and image OCR preprocessing.

Supports configurable column presets for:
- SBI (State Bank of India)
- HDFC Bank
- ICICI Bank
- Axis Bank
- Generic CSV / manual column mapping

Handles multi-page PDFs, repeated headers, multi-line narrations, Indian comma formatting,
password-protected PDFs, corrupted files, and balance reconciliation checks.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.utils.dates import parse_date_flexible
from app.utils.ids import fingerprint_transaction
from app.utils.money import MoneyError, parse_indian_amount, round_inr, rupees_to_paise

BANK_PRESETS: dict[str, dict[str, list[str]]] = {
    "sbi": {
        "date": ["txn date", "transaction date", "value date", "date"],
        "description": ["description", "narration", "particulars", "details"],
        "reference": ["ref no./cheque no.", "ref no", "cheque no", "utr", "reference"],
        "debit": ["debit", "withdrawal amt.", "withdrawal", "dr"],
        "credit": ["credit", "deposit amt.", "deposit", "cr"],
        "balance": ["balance", "closing balance", "running balance"],
    },
    "hdfc": {
        "date": ["date", "txn date", "value dt"],
        "description": ["narration", "description", "particulars"],
        "reference": ["chq./ref.no.", "ref no", "chq no", "reference"],
        "debit": ["withdrawal amt.", "withdrawal", "debit", "dr"],
        "credit": ["deposit amt.", "deposit", "credit", "cr"],
        "balance": ["closing balance", "balance"],
    },
    "icici": {
        "date": ["transaction date", "value date", "txn date", "date"],
        "description": ["transaction remarks", "remarks", "description", "particulars"],
        "reference": ["cheque number", "ref no", "reference"],
        "debit": ["withdrawal amount (inr )", "withdrawal amount", "debit", "withdrawal"],
        "credit": ["deposit amount (inr )", "deposit amount", "credit", "deposit"],
        "balance": ["balance (inr )", "balance"],
    },
    "axis": {
        "date": ["tran date", "value date", "txn date", "date"],
        "description": ["particulars", "description", "narration"],
        "reference": ["chqno", "chq no", "ref no", "reference"],
        "debit": ["dr", "debit", "withdrawal"],
        "credit": ["cr", "credit", "deposit"],
        "balance": ["bal", "balance"],
    },
}

DATE_REGEX = re.compile(r"\b(\d{1,2}[/\-.](?:\d{1,2}|[A-Za-z]{3})[/\-.]\d{2,4}|\d{4}-\d{2}-\d{2})\b")
AMOUNT_REGEX = re.compile(r"(?:₹|Rs\.?\s*)?\(?-?\d{1,3}(?:,\d{2,3})*\.\d{2}\)?(?:\s*(?:Dr|Cr|DR|CR))?")


@dataclass
class StatementParseResult:
    bank_format: str
    is_scanned: bool
    page_count: int
    transactions: list[dict[str, Any]]
    warnings: list[str]
    opening_balance: float | None
    closing_balance: float | None
    reconciled: bool | None
    ocr_engine: str | None = None
    requires_manual_mapping: bool = False
    detected_columns: list[str] | None = None
    page_counts: list[dict[str, Any]] | None = None
    rejected_rows: list[dict[str, Any]] | None = None
    expected_count: int | None = None
    complete: bool | None = None


def _norm_header(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def _match_column(headers: list[str], candidates: list[str]) -> int | None:
    norm_headers = [_norm_header(h) for h in headers]
    for cand in candidates:
        for idx, h in enumerate(norm_headers):
            if h == cand or cand in h:
                return idx
    return None


def _detect_bank_preset(headers: list[str], hint: str | None) -> str:
    if hint and hint.lower() in BANK_PRESETS:
        return hint.lower()
    joined = " | ".join(_norm_header(h) for h in headers)
    if "transaction remarks" in joined:
        return "icici"
    if "narration" in joined and ("withdrawal amt" in joined or "chq./ref.no" in joined):
        return "hdfc"
    if "tran date" in joined and "particulars" in joined:
        return "axis"
    if "ref no./cheque no." in joined:
        return "sbi"
    return "generic"


def _safe_amount(raw: str | None) -> float:
    if raw is None or not str(raw).strip():
        return 0.0
    try:
        val = float(parse_indian_amount(str(raw)))
        return abs(val)
    except MoneyError:
        return 0.0


def parse_csv_statement(
    content: bytes,
    account_id: str = "",
    bank_hint: str | None = None,
    column_mapping: dict[str, str] | None = None,
) -> StatementParseResult:
    """Parse bank statement CSV with configurable Indian bank presets & manual mapping."""
    warnings: list[str] = []
    text = ""
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if not text.strip():
        raise ValueError("Uploaded CSV file is empty or unreadable.")

    reader = list(csv.reader(io.StringIO(text)))
    if len(reader) < 2:
        raise ValueError("CSV must contain at least a header row and one transaction row.")

    # Find the actual table header row (skip metadata rows common in Indian bank exports)
    header_idx = 0
    for idx, row in enumerate(reader[:25]):
        non_empty = [c for c in row if c and c.strip()]
        joined = " ".join(_norm_header(c) for c in non_empty)
        if len(non_empty) >= 3 and any(k in joined for k in ("date", "narration", "description", "particulars", "debit", "withdrawal")):
            header_idx = idx
            break

    headers = [c.strip() for c in reader[header_idx]]
    bank_fmt = _detect_bank_preset(headers, bank_hint)
    preset = BANK_PRESETS.get(bank_fmt, BANK_PRESETS["sbi"])

    if column_mapping:
        idx_map = {
            field: (headers.index(col) if col in headers else None)
            for field, col in column_mapping.items()
        }
    else:
        idx_map = {
            "date": _match_column(headers, preset["date"]),
            "description": _match_column(headers, preset["description"]),
            "reference": _match_column(headers, preset["reference"]),
            "debit": _match_column(headers, preset["debit"]),
            "credit": _match_column(headers, preset["credit"]),
            "amount": _match_column(headers, ["amount", "txn amount"]),
            "type": _match_column(headers, ["type", "dr/cr", "cr/dr"]),
            "balance": _match_column(headers, preset["balance"]),
        }

    if idx_map.get("date") is None or (
        idx_map.get("debit") is None and idx_map.get("credit") is None and idx_map.get("amount") is None
    ):
        return StatementParseResult(
            bank_format=bank_fmt,
            is_scanned=False,
            page_count=1,
            transactions=[],
            warnings=["Could not automatically detect required date and debit/credit columns. Please map columns manually."],
            opening_balance=None,
            closing_balance=None,
            reconciled=None,
            requires_manual_mapping=True,
            detected_columns=headers,
        )

    extracted: list[dict[str, Any]] = []
    rejected_rows: list[dict[str, Any]] = []
    candidate_rows = 0
    seen_header_norm = [_norm_header(h) for h in headers]

    for row_num, row in enumerate(reader[header_idx + 1 :], start=header_idx + 2):
        if not row or not any(c.strip() for c in row):
            continue
        # Skip repeated table headers
        if [_norm_header(c) for c in row[: len(seen_header_norm)]] == seen_header_norm:
            continue

        raw_date = row[idx_map["date"]].strip() if idx_map["date"] is not None and idx_map["date"] < len(row) else ""
        desc = (
            row[idx_map["description"]].strip()
            if idx_map.get("description") is not None and idx_map["description"] < len(row)
            else ""
        )
        # Handle multi-line continuation rows (no date, only description text)
        if not raw_date:
            if desc and extracted:
                extracted[-1]["description"] = f"{extracted[-1]['description']} {desc}".strip()
            continue

        candidate_rows += 1
        try:
            iso_date = parse_date_flexible(raw_date).isoformat()
        except ValueError:
            warnings.append(f"Row {row_num}: skipped unrecognized date.")
            rejected_rows.append({"page": 1, "candidate_row": candidate_rows, "reason": "Unrecognized date format"})
            continue

        ref = (
            row[idx_map["reference"]].strip()
            if idx_map.get("reference") is not None and idx_map["reference"] < len(row)
            else ""
        )
        debit = _safe_amount(row[idx_map["debit"]]) if idx_map.get("debit") is not None and idx_map["debit"] < len(row) else 0.0
        credit = _safe_amount(row[idx_map["credit"]]) if idx_map.get("credit") is not None and idx_map["credit"] < len(row) else 0.0

        if debit == 0.0 and credit == 0.0 and idx_map.get("amount") is not None and idx_map["amount"] < len(row):
            raw_amt = row[idx_map["amount"]]
            amt_val = _safe_amount(raw_amt)
            raw_type = (
                row[idx_map["type"]].strip().lower()
                if idx_map.get("type") is not None and idx_map["type"] < len(row)
                else ""
            )
            if "cr" in raw_type or "credit" in raw_type or "cr" in raw_amt.lower():
                credit = amt_val
            elif "dr" in raw_type or "debit" in raw_type or "dr" in raw_amt.lower() or raw_amt.strip().startswith("-"):
                debit = amt_val
            else:
                debit = amt_val
                warnings.append(f"Row {row_num}: ambiguous debit/credit sign assumed as debit.")

        if debit == 0.0 and credit == 0.0:
            continue

        direction = "credit" if credit > 0 else "debit"
        amount = credit if credit > 0 else debit
        bal: float | None = None
        if idx_map.get("balance") is not None and idx_map["balance"] < len(row) and row[idx_map["balance"]].strip():
            try:
                bal = float(parse_indian_amount(row[idx_map["balance"]]))
            except MoneyError:
                bal = None

        confidence = 0.95 if (desc and (bal is not None or ref)) else 0.78
        amount_paise = rupees_to_paise(amount)
        extracted.append({
            "transaction_date": iso_date,
            "description": desc or f"Statement entry ({direction})",
            "reference": ref or None,
            "debit": float(round_inr(debit)),
            "credit": float(round_inr(credit)),
            "amount": float(round_inr(amount)),
            "amount_paise": amount_paise,
            "direction": direction,
            "transaction_type": "income" if direction == "credit" else "expense",
            "balance": bal,
            "confidence": confidence,
            "fingerprint": fingerprint_transaction(account_id, iso_date, amount_paise, direction, desc, ref),
        })

    opening_bal, closing_bal, reconciled = _reconcile_balances(extracted, warnings)
    return StatementParseResult(
        bank_format=bank_fmt,
        is_scanned=False,
        page_count=1,
        transactions=extracted,
        warnings=warnings,
        opening_balance=opening_bal,
        closing_balance=closing_bal,
        reconciled=reconciled,
        detected_columns=headers,
        page_counts=[{
            "page": 1,
            "candidate_rows": candidate_rows,
            "extracted_rows": len(extracted),
            "rejected_rows": len(rejected_rows),
        }],
        rejected_rows=rejected_rows,
        expected_count=candidate_rows,
        complete=(bool(extracted) and not rejected_rows and (reconciled is not False)),
    )


def _extract_lines_to_transactions(lines: list[str], account_id: str, warnings: list[str]) -> list[dict[str, Any]]:
    """Heuristic line-by-line parser for bank statement PDF text and OCR output."""
    extracted: list[dict[str, Any]] = []
    skip_keywords = ("opening balance", "closing balance", "statement summary", "page ", "generated on", "account number")
    for raw_line in lines:
        line = " ".join(raw_line.split()).strip()
        if not line or len(line) < 6:
            continue
        low = line.lower()
        if any(k in low for k in ("txn date", "transaction date", "value date")) and ("debit" in low or "withdrawal" in low):
            continue
        if any(k in low for k in skip_keywords) and not DATE_REGEX.search(line):
            continue

        date_match = DATE_REGEX.search(line)
        amt_matches = AMOUNT_REGEX.findall(line)
        if date_match and amt_matches:
            raw_date = date_match.group(1)
            try:
                iso_date = parse_date_flexible(raw_date).isoformat()
            except ValueError:
                continue

            parsed_amts: list[tuple[str, float]] = []
            for raw_a in amt_matches:
                try:
                    parsed_amts.append((raw_a, float(parse_indian_amount(raw_a))))
                except MoneyError:
                    continue
            if not parsed_amts:
                continue

            bal: float | None = None
            txn_raw, txn_amt = parsed_amts[0]
            if len(parsed_amts) >= 2:
                bal = parsed_amts[-1][1]
                txn_raw, txn_amt = parsed_amts[-2]

            txn_amt = abs(txn_amt)
            if txn_amt == 0:
                continue

            upper_line = line.upper()
            if txn_raw.upper().endswith("CR") or " CR " in f" {upper_line} " or "SALARY" in upper_line or "DEPOSIT" in upper_line or "CREDIT" in upper_line:
                direction = "credit"
            elif txn_raw.upper().endswith("DR") or " DR " in f" {upper_line} ":
                direction = "debit"
            elif extracted and bal is not None and extracted[-1].get("balance") is not None:
                diff = bal - float(extracted[-1]["balance"])
                direction = "credit" if diff > 0 else "debit"
            else:
                direction = "debit"

            desc = line[date_match.end():].strip()
            for raw_a in amt_matches:
                desc = desc.replace(raw_a, " ")
            desc = " ".join(desc.split()).strip(" |-:")
            amount_paise = rupees_to_paise(txn_amt)
            extracted.append({
                "transaction_date": iso_date,
                "description": desc or f"Extracted entry ({direction})",
                "reference": None,
                "debit": float(round_inr(txn_amt)) if direction == "debit" else 0.0,
                "credit": float(round_inr(txn_amt)) if direction == "credit" else 0.0,
                "amount": float(round_inr(txn_amt)),
                "amount_paise": amount_paise,
                "direction": direction,
                "transaction_type": "income" if direction == "credit" else "expense",
                "balance": bal,
                "confidence": 0.72 if bal is not None else 0.58,
                "fingerprint": fingerprint_transaction(account_id, iso_date, amount_paise, direction, desc, ""),
            })
        elif extracted and not DATE_REGEX.search(line) and not any(k in low for k in skip_keywords):
            # Likely wrapped multi-line narration
            if len(line) <= 120:
                extracted[-1]["description"] = f"{extracted[-1]['description']} {line}".strip()
    if extracted:
        warnings.append("PDF text extraction is heuristic; please review amounts, dates, and categories before importing.")
    return extracted


def _reconcile_balances(
    txns: list[dict[str, Any]], warnings: list[str]
) -> tuple[float | None, float | None, bool | None]:
    with_bal = [t for t in txns if t.get("balance") is not None]
    if len(with_bal) < 2:
        return None, None, None
    first = with_bal[0]
    last = with_bal[-1]
    first_bal = float(first["balance"])
    first_signed = float(first["amount"]) if first["direction"] == "credit" else -float(first["amount"])
    est_opening = round(first_bal - first_signed, 2)
    closing = round(float(last["balance"]), 2)
    net_flow = sum(float(t["amount"]) if t["direction"] == "credit" else -float(t["amount"]) for t in txns)
    expected_closing = round(est_opening + net_flow, 2)
    ok = abs(expected_closing - closing) <= 1.0
    if not ok:
        warnings.append(
            f"Balance reconciliation mismatch: expected closing ₹{expected_closing:,.2f} vs statement closing ₹{closing:,.2f}. "
            "Check for missing pages or skipped rows."
        )
    return est_opening, closing, ok


def parse_pdf_statement(
    content: bytes,
    account_id: str = "",
    password: str | None = None,
    bank_hint: str | None = None,
) -> StatementParseResult:
    """Extract transactions from digital PDF using PyMuPDF; detect scanned & encrypted PDFs."""
    import pymupdf

    warnings: list[str] = []
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"Corrupted or invalid PDF file: {exc}") from exc

    try:
        if doc.is_encrypted:
            if not password:
                raise ValueError("PDF is password-protected. Provide the statement password to continue.")
            if not doc.authenticate(password):
                raise ValueError("Incorrect PDF password.")

        page_count = doc.page_count
        all_lines: list[str] = []
        total_chars = 0
        for page in doc:
            text = page.get_text("text") or ""
            total_chars += len(text.strip())
            all_lines.extend(text.splitlines())

        is_scanned = total_chars < max(40, page_count * 25)
        if is_scanned:
            ocr_text, ocr_engine, ocr_warn = _try_ocr_pdf_pages(doc)
            if ocr_warn:
                warnings.append(ocr_warn)
            if ocr_text:
                all_lines = ocr_text.splitlines()
                txns = _extract_lines_to_transactions(all_lines, account_id, warnings)
                op, cl, rec = _reconcile_balances(txns, warnings)
                return StatementParseResult(
                    bank_format=bank_hint or "scanned_pdf",
                    is_scanned=True,
                    page_count=page_count,
                    transactions=txns,
                    warnings=warnings,
                    opening_balance=op,
                    closing_balance=cl,
                    reconciled=rec,
                    ocr_engine=ocr_engine,
                )
            return StatementParseResult(
                bank_format=bank_hint or "scanned_pdf",
                is_scanned=True,
                page_count=page_count,
                transactions=[],
                warnings=warnings
                or [
                    "This PDF appears to be scanned (image-only) and no OCR engine (PaddleOCR) is installed "
                    "in this Python environment. Export a digital CSV/PDF statement or install PaddleOCR."
                ],
                opening_balance=None,
                closing_balance=None,
                reconciled=None,
                ocr_engine=None,
            )

        # Digital PDF: run conservative positional table extractor FIRST (exact per-page audit & reconciliation).
        from app.document_processing.positional_parser import parse_pdf as _pos_parse_pdf

        pos = _pos_parse_pdf(content, password=password)
        if pos.rows:
            pos_txns: list[dict[str, Any]] = []
            for r in pos.rows:
                direction = "credit" if r.credit > 0 else "debit"
                amt = float(r.credit if r.credit > 0 else r.debit)
                amt_paise = rupees_to_paise(amt)
                pos_txns.append({
                    "transaction_date": r.date,
                    "description": r.description,
                    "reference": r.reference or None,
                    "debit": float(r.debit),
                    "credit": float(r.credit),
                    "amount": float(round_inr(amt)),
                    "amount_paise": amt_paise,
                    "direction": direction,
                    "transaction_type": "income" if direction == "credit" else "expense",
                    "balance": float(r.balance),
                    "page": r.page,
                    "confidence": 0.98 if pos.complete else 0.85,
                    "fingerprint": fingerprint_transaction(
                        account_id, r.date, amt_paise, direction, r.description, r.reference or ""
                    ),
                })

            pos_warnings = list(pos.issues)
            op = float(pos.opening) if pos.opening is not None else None
            cl = float(pos.closing) if pos.closing is not None else None
            rec: bool | None = None
            if op is not None and cl is not None:
                rec = not any("mismatch" in w.lower() for w in pos.issues)
            else:
                op2, cl2, rec2 = _reconcile_balances(pos_txns, pos_warnings)
                op = op if op is not None else op2
                cl = cl if cl is not None else cl2
                rec = rec2

            # Compare candidate extractors using ACTUAL running-balance reconciliation
            # (never overriding a complete positional extraction; handles single-string Cr/Dr layouts).
            if not pos.complete and pos.rejected_rows:
                h_warnings: list[str] = []
                h_txns = _extract_lines_to_transactions(all_lines, account_id, h_warnings)
                h_op, h_cl, h_rec = _reconcile_balances(h_txns, h_warnings)
                if h_rec is True and len(h_txns) > len(pos_txns):
                    return StatementParseResult(
                        bank_format=bank_hint or "generic_pdf",
                        is_scanned=False,
                        page_count=page_count,
                        transactions=h_txns,
                        warnings=h_warnings,
                        opening_balance=h_op,
                        closing_balance=h_cl,
                        reconciled=h_rec,
                        page_counts=[{
                            "page": p_idx,
                            "candidate_rows": sum(1 for t in h_txns if t.get("page") == p_idx) if any(t.get("page") for t in h_txns) else 0,
                            "extracted_rows": sum(1 for t in h_txns if t.get("page") == p_idx) if any(t.get("page") for t in h_txns) else 0,
                            "rejected_rows": 0,
                        } for p_idx in range(1, page_count + 1)],
                        rejected_rows=[],
                        expected_count=len(h_txns),
                        complete=False,
                    )

            return StatementParseResult(
                bank_format=bank_hint or "positional_pdf",
                is_scanned=False,
                page_count=page_count,
                transactions=pos_txns,
                warnings=pos_warnings,
                opening_balance=op,
                closing_balance=cl,
                reconciled=rec,
                page_counts=pos.page_counts,
                rejected_rows=pos.rejected_rows,
                expected_count=pos.expected_count,
                complete=pos.complete,
            )

        # Fallback heuristic extraction only when no positional digital table header was matched.
        txns = _extract_lines_to_transactions(all_lines, account_id, warnings)
        op, cl, rec = _reconcile_balances(txns, warnings)
        if pos.issues:
            warnings.extend(pos.issues[:5])
        return StatementParseResult(
            bank_format=bank_hint or "generic_pdf",
            is_scanned=False,
            page_count=page_count,
            transactions=txns,
            warnings=warnings,
            opening_balance=op,
            closing_balance=cl,
            reconciled=rec,
            page_counts=pos.page_counts or None,
            rejected_rows=pos.rejected_rows or [],
            expected_count=pos.expected_count,
            complete=False,
        )
    finally:
        doc.close()


def _preprocess_image_cv2(image_bytes: bytes):
    """OpenCV grayscale + adaptive threshold preprocessing for cleaner OCR."""
    import cv2
    import numpy as np

    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Uploaded image file is corrupted or unsupported.")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    denoised = cv2.medianBlur(gray, 3)
    thresh = cv2.adaptiveThreshold(
        denoised, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
    )
    return thresh


def _try_ocr_image_bytes(image_bytes: bytes) -> tuple[str | None, str | None, str | None]:
    """Run PaddleOCR (supporting both v2.x and v3.x APIs) on OpenCV-preprocessed images."""
    preprocessed = _preprocess_image_cv2(image_bytes)
    try:
        from paddleocr import PaddleOCR  # type: ignore[import-not-found]
    except ImportError:
        return (
            None,
            None,
            "Image preprocessed with OpenCV, but PaddleOCR is not installed in this Python environment. "
            "Upload a digital PDF/CSV statement or install paddlepaddle & paddleocr.",
        )
    try:
        import cv2

        # PaddleOCR 3.x expects 3-channel BGR/RGB arrays; convert thresholded grayscale cleanly
        ocr_input = cv2.cvtColor(preprocessed, cv2.COLOR_GRAY2BGR)
        try:
            ocr = PaddleOCR(lang="en", use_textline_orientation=True)
            results = list(ocr.predict(ocr_input))
            lines: list[str] = []
            for res in results:
                texts = getattr(res, "rec_texts", None)
                if texts is None and isinstance(res, dict):
                    texts = res.get("rec_texts", [])
                if texts:
                    lines.extend(str(t) for t in texts if str(t).strip())
            if lines:
                return "\n".join(lines), "paddleocr_v3", None
        except TypeError:
            pass

        # Fallback for PaddleOCR 2.x API
        ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
        result = ocr.ocr(ocr_input, cls=True)
        lines_v2: list[str] = []
        for block in result or []:
            for entry in block or []:
                if entry and len(entry) >= 2 and entry[1]:
                    lines_v2.append(str(entry[1][0]))
        return "\n".join(lines_v2), "paddleocr_v2", None
    except Exception as exc:
        return None, "paddleocr", f"OCR processing failed: {type(exc).__name__}"


def _try_ocr_pdf_pages(doc: Any) -> tuple[str | None, str | None, str | None]:
    try:
        from paddleocr import PaddleOCR  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        return (
            None,
            None,
            "Scanned PDF detected, but PaddleOCR is not installed in this Python 3.13 environment. "
            "Please upload a digital PDF/CSV statement or configure PaddleOCR.",
        )
    collected: list[str] = []
    warn = None
    for page in doc:
        pix = page.get_pixmap(dpi=220)
        text, _, w = _try_ocr_image_bytes(pix.tobytes("png"))
        if w:
            warn = w
        if text:
            collected.append(text)
    return ("\n".join(collected) if collected else None), "paddleocr", warn


def parse_image_statement(content: bytes, account_id: str = "", bank_hint: str | None = None) -> StatementParseResult:
    warnings: list[str] = []
    text, engine, ocr_warn = _try_ocr_image_bytes(content)
    if ocr_warn:
        warnings.append(ocr_warn)
    if not text:
        return StatementParseResult(
            bank_format=bank_hint or "image",
            is_scanned=True,
            page_count=1,
            transactions=[],
            warnings=warnings,
            opening_balance=None,
            closing_balance=None,
            reconciled=None,
            ocr_engine=engine,
        )
    txns = _extract_lines_to_transactions(text.splitlines(), account_id, warnings)
    op, cl, rec = _reconcile_balances(txns, warnings)
    return StatementParseResult(
        bank_format=bank_hint or "image_ocr",
        is_scanned=True,
        page_count=1,
        transactions=txns,
        warnings=warnings,
        opening_balance=op,
        closing_balance=cl,
        reconciled=rec,
        ocr_engine=engine,
    )


def parse_statement_file(
    filename: str,
    content: bytes,
    account_id: str = "",
    bank_hint: str | None = None,
    password: str | None = None,
    column_mapping: dict[str, str] | None = None,
) -> StatementParseResult:
    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        return parse_csv_statement(content, account_id=account_id, bank_hint=bank_hint, column_mapping=column_mapping)
    if ext == ".pdf":
        return parse_pdf_statement(content, account_id=account_id, password=password, bank_hint=bank_hint)
    if ext in {".jpg", ".jpeg", ".png"}:
        return parse_image_statement(content, account_id=account_id, bank_hint=bank_hint)
    raise ValueError(f"Unsupported file extension '{ext}'. Allowed: .pdf, .csv, .jpg, .jpeg, .png.")
