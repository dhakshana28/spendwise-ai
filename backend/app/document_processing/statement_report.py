"""Dynamic statement-style PDF export using ReportLab.

Renders masked account details, period summary cards, and full chronological
transaction overview with green credits (#087A39), red debits (#BA242F),
muted zeros, neutral balances, and ZERO +/- sign prefixes.
"""

from __future__ import annotations

import io
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

from app.document_processing.positional_parser import Transaction

W, H = A4
TEAL = HexColor("#237F75")
INK = HexColor("#163B39")
MUTED = HexColor("#586A6C")
PALE = HexColor("#EDF6F4")
GRID = HexColor("#CDDCD9")
GREEN = HexColor("#087A39")
RED = HexColor("#BA242F")


def amount(v: Decimal) -> str:
    return f"{v:,.2f}"


def fmt_date(v: str) -> str:
    return datetime.fromisoformat(v[:10]).strftime("%d-%m-%y")


def export_statement(
    destination: str | Path | io.BytesIO | None,
    rows: list[Transaction],
    opening: Decimal,
    *,
    name: str,
    masked_account: str,
    period_start: str,
    period_end: str,
    synthetic: bool = False,
) -> dict[str, Any]:
    """Export an entire selected, chronologically ordered account period to A4 PDF.

    Raises ValueError on inconsistent running balances or invalid rows rather than
    producing misleading financial statements. Supply masked account details only.
    When `destination` is `None`, returns `pdf_bytes` inside the returned metadata dict.
    """
    if not rows:
        raise ValueError("No transactions in selected period")
    if not all(period_start <= r.date <= period_end for r in rows):
        raise ValueError("Row outside selected period")

    running = opening
    for n, row in enumerate(rows, 1):
        if n > 1 and row.date < rows[n - 2].date:
            raise ValueError("Rows must be chronological")
        if (row.debit > 0) == (row.credit > 0) or min(row.credit, row.debit) < 0:
            raise ValueError("Use separate positive credit/debit values")
        running += row.credit - row.debit
        if running != row.balance:
            raise ValueError(f"Running balance mismatch at row {n}")
    closing = running
    credits = sum((r.credit for r in rows), Decimal("0.00"))
    debits = sum((r.debit for r in rows), Decimal("0.00"))

    # Prepare ALL rows before pagination: zero fixed-size slicing or silent truncation.
    prepared: list[tuple[Transaction, list[str], list[str], int]] = []
    for r in rows:
        desc = simpleSplit(r.description.replace("\n", " "), "Helvetica", 8.2, 164) or [""]
        refs = simpleSplit(r.reference or "", "Helvetica", 7.3, 65) or [""]
        height = max(18, 10 + 10 * max(len(desc), len(refs)))
        if height > 305:
            raise ValueError("Excessively long description; review before exporting.")
        prepared.append((r, desc, refs, height))

    blocks: list[list[tuple[Transaction, list[str], list[str], int]]] = []
    block: list[tuple[Transaction, list[str], list[str], int]] = []
    remaining = H - 268 - 60
    for item in prepared:
        if item[3] > remaining and block:
            blocks.append(block)
            block = []
            remaining = H - 225 - 60
        block.append(item)
        remaining -= item[3]
    if block:
        blocks.append(block)

    buf = io.BytesIO() if destination is None else None
    target: Any = buf if buf is not None else (destination if isinstance(destination, io.BytesIO) else str(destination))
    c = canvas.Canvas(target, pagesize=A4)
    c.setTitle("SpendWise AI - Transaction Statement")
    c.setAuthor("SpendWise AI")
    c.setSubject(
        "Synthetic QA data"
        if synthetic
        else "Personal account activity; not a bank-issued document"
    )
    for i, blk in enumerate(blocks):
        c.setFillColor(TEAL)
        c.rect(0, H - 8, W, 8, fill=1, stroke=0)
        c.setFont("Helvetica-Bold", 12)
        c.drawString(30, H - 31, "SPENDWISE AI")
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 21)
        c.drawString(30, H - 56, "Transaction statement")
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 9)
        c.drawString(
            30,
            H - 72,
            "SYNTHETIC QA DATA - NOT A BANK-ISSUED STATEMENT"
            if synthetic
            else "Personal finance report - not a bank-issued statement",
        )
        # Masked account information header card
        c.setFillColor(PALE)
        c.roundRect(30, H - 130, W - 60, 45, 4, stroke=0, fill=1)
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 8)
        c.drawString(40, H - 100, "Account holder")
        c.drawString(300, H - 100, "Account / Currency")
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(40, H - 115, name[:45])
        c.drawString(300, H - 115, f"{masked_account}  |  INR")
        c.setFont("Helvetica", 9)
        c.drawString(
            30,
            H - 145,
            f"Statement period: {fmt_date(period_start)} to {fmt_date(period_end)} | {len(rows)} transactions",
        )
        if i == 0:
            # Separate label & number text objects (compatible with positional PDF extraction).
            for j, (label, val, col) in enumerate([
                ("Opening balance", opening, INK),
                ("Total credit", credits, GREEN),
                ("Total debit", debits, RED),
                ("Closing balance", closing, INK),
            ]):
                x = 30 + j * (W - 60) / 4
                c.setFillColor(PALE)
                c.rect(x, H - 197, (W - 60) / 4 - 3, 41, fill=1, stroke=0)
                c.setFont("Helvetica", 8)
                c.setFillColor(MUTED)
                c.drawString(x + 7, H - 170, label)
                c.setFont("Helvetica-Bold", 11)
                c.setFillColor(col)
                c.drawString(x + 7, H - 187, amount(val))
            y = H - 221
        else:
            y = H - 178

        c.setFillColor(TEAL)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(30, y + 8, "TRANSACTION OVERVIEW")
        # Independent Credit & Debit columns — NO + or - prefixes on amounts.
        c.rect(30, y - 21, W - 60, 21, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont("Helvetica-Bold", 8.6)
        c.drawString(36, y - 14, "Date")
        c.drawString(88, y - 14, "Transaction description")
        c.drawString(259, y - 14, "Ref. No.")
        c.drawRightString(397, y - 14, "Credit")
        c.drawRightString(468, y - 14, "Debit")
        c.drawRightString(W - 36, y - 14, "Balance")
        y -= 21
        for j, (r, desc, refs, h) in enumerate(blk):
            if j % 2 == 0:
                c.setFillColor(PALE)
                c.rect(30, y - h, W - 60, h, fill=1, stroke=0)
            c.setFillColor(INK)
            c.setFont("Helvetica", 8.2)
            c.drawString(36, y - 12, fmt_date(r.date))
            for k, t in enumerate(desc):
                c.drawString(88, y - 12 - 10 * k, t)
            c.setFont("Helvetica", 7.3)
            for k, t in enumerate(refs):
                c.drawString(259, y - 12 - 10 * k, t)
            c.setFont("Helvetica-Bold" if r.credit else "Helvetica", 8.3)
            c.setFillColor(GREEN if r.credit else MUTED)
            c.drawRightString(397, y - 12, amount(r.credit))
            c.setFont("Helvetica-Bold" if r.debit else "Helvetica", 8.3)
            c.setFillColor(RED if r.debit else MUTED)
            c.drawRightString(468, y - 12, amount(r.debit))
            c.setFont("Helvetica", 8.3)
            c.setFillColor(INK)
            c.drawRightString(W - 36, y - 12, amount(r.balance))
            c.setStrokeColor(GRID)
            c.setLineWidth(0.35)
            c.line(30, y - h, W - 30, y - h)
            y -= h

        if i == len(blocks) - 1:
            c.setFillColor(TEAL)
            c.setFont("Helvetica-Bold", 9)
            c.drawString(36, y - 16, "End of statement")
            c.drawRightString(W - 36, y - 16, f"{len(rows)} transactions")
        c.setStrokeColor(GRID)
        c.line(30, 40, W - 30, 40)
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 8)
        c.drawString(
            30,
            26,
            "Fictional transactions for software testing only."
            if synthetic
            else "SpendWise AI | All amounts in INR",
        )
        c.drawRightString(W - 30, 26, f"Page {i + 1} of {len(blocks)}")
        c.showPage()
    c.save()
    meta: dict[str, Any] = {
        "transactions": len(rows),
        "pages": len(blocks),
        "opening": str(opening),
        "credit": str(credits),
        "debit": str(debits),
        "closing": str(closing),
    }
    if buf is not None:
        meta["pdf_bytes"] = buf.getvalue()
    return meta
