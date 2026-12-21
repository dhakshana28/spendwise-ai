"""Dynamic PDF financial report generator using ReportLab."""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.utils.money import format_inr

PRIMARY = colors.HexColor("#065F46")
NAVY = colors.HexColor("#0F172A")
ACCENT = colors.HexColor("#10B981")
LIGHT_BG = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#CBD5E1")


def _styled_table(data: list[list[str]], col_widths: list[float] | None = None) -> Table:
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PRIMARY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 7),
        ("TOPPADDING", (0, 0), (-1, 0), 7),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 1), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
    ]))
    return tbl


def generate_financial_report_pdf(
    user_email: str | None,
    snapshot: dict[str, Any],
    accounts: list[dict[str, Any]],
    assets: list[dict[str, Any]],
    liabilities: list[dict[str, Any]],
    health: dict[str, Any],
    scenarios: list[dict[str, Any]] | None = None,
) -> bytes:
    """Build a polished A4 PDF financial report purely from actual user records."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
        topMargin=1.6 * cm,
        bottomMargin=1.6 * cm,
        title="SpendWise AI Financial Report",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("SWTitle", parent=styles["Heading1"], textColor=PRIMARY, fontSize=18, spaceAfter=4)
    sub_style = ParagraphStyle("SWSub", parent=styles["Normal"], textColor=colors.HexColor("#475569"), fontSize=9, spaceAfter=12)
    h2_style = ParagraphStyle("SWH2", parent=styles["Heading2"], textColor=NAVY, fontSize=12, spaceBefore=12, spaceAfter=6)
    body_style = ParagraphStyle("SWBody", parent=styles["Normal"], fontSize=9, leading=13)

    story: list[Any] = []
    gen_ts = datetime.now().strftime("%d %b %Y, %I:%M %p")
    story.append(Paragraph("SpendWise AI — Personal Financial Summary", title_style))
    story.append(Paragraph(f"Generated on: {gen_ts} | Account: {user_email or 'Authenticated User'} | Month: {snapshot.get('month', '')}", sub_style))

    # Executive Summary
    story.append(Paragraph("1. Executive Financial Position", h2_style))
    summary_rows = [
        ["Metric", "Value (INR)", "Metric", "Value (INR)"],
        ["Liquid Funds", format_inr(snapshot.get("liquid_funds", 0)), "Total Assets", format_inr(snapshot.get("total_assets", 0))],
        ["Consolidated Bank", format_inr(snapshot.get("consolidated_bank_balance", 0)), "Total Liabilities", format_inr(snapshot.get("total_liabilities", 0))],
        ["Cash in Hand", format_inr(snapshot.get("cash_in_hand", 0)), "Net Worth", format_inr(snapshot.get("net_worth", 0))],
        ["Total Investments", format_inr(snapshot.get("total_investments", 0)), "Monthly Income", format_inr(snapshot.get("monthly_income", 0))],
        ["Monthly Expenses", format_inr(snapshot.get("monthly_expenses", 0)), "Monthly Surplus", format_inr(snapshot.get("monthly_surplus", 0))],
    ]
    story.append(_styled_table(summary_rows, [4.2 * cm, 4.3 * cm, 4.2 * cm, 4.3 * cm]))

    # Financial Health
    story.append(Paragraph("2. Financial Health Assessment", h2_style))
    score_txt = f"{health['score']}/100 ({health['rating']})" if health.get("score") is not None else "Insufficient data"
    story.append(Paragraph(f"Overall Indicator: <b>{score_txt}</b>", body_style))
    story.append(Spacer(1, 4))
    if health.get("factors"):
        h_rows = [["Factor", "Score", "Explanation"]]
        for f in health["factors"]:
            h_rows.append([f["name"], f"{f['score']}/{f['max_score']}", f["explanation"]])
        story.append(_styled_table(h_rows, [4.8 * cm, 2.2 * cm, 10.0 * cm]))

    # Accounts & Wallets
    story.append(Paragraph("3. Bank Accounts & Cash Wallets", h2_style))
    if accounts:
        a_rows = [["Name", "Institution", "Type", "Balance (INR)"]]
        for a in accounts:
            a_rows.append([a["nickname"], a["bank_name"], a["account_type"], format_inr(a["current_balance"])])
        story.append(_styled_table(a_rows, [4.5 * cm, 4.8 * cm, 3.5 * cm, 4.2 * cm]))
    else:
        story.append(Paragraph("No active bank accounts or cash wallets recorded.", body_style))

    # Assets & Liabilities
    story.append(Paragraph("4. Assets & Investments", h2_style))
    if assets:
        ast_rows = [["Name", "Category", "Current Value", "Liquidity"]]
        for ast in assets:
            liq_label = "Liquid" if (ast.get("is_liquid") and not ast.get("has_lock_in")) else "Restricted/Illiquid"
            ast_rows.append([ast["name"], ast["category"], format_inr(ast["current_value"]), liq_label])
        story.append(_styled_table(ast_rows, [5.4 * cm, 4.0 * cm, 4.0 * cm, 3.6 * cm]))
    else:
        story.append(Paragraph("No separate assets or investments recorded.", body_style))

    story.append(Paragraph("5. Liabilities & Loans", h2_style))
    if liabilities:
        l_rows = [["Name", "Category", "Outstanding", "Rate", "EMI/mo"]]
        for lia in liabilities:
            l_rows.append([
                lia["name"],
                lia["category"],
                format_inr(lia["outstanding_balance"]),
                f"{lia['annual_interest_rate']:.2f}%",
                format_inr(lia["monthly_emi"]),
            ])
        story.append(_styled_table(l_rows, [4.5 * cm, 3.5 * cm, 3.5 * cm, 2.0 * cm, 3.5 * cm]))
    else:
        story.append(Paragraph("No active liabilities recorded.", body_style))

    # Recent saved optimisation scenarios
    if scenarios:
        story.append(Paragraph("6. Saved Loan & Investment Scenarios", h2_style))
        sc = scenarios[0]
        story.append(Paragraph(f"Purchase: <b>{sc.get('purchase_name', 'Scenario')}</b> | Preference: {sc.get('preference', '')}", body_style))
        story.append(Spacer(1, 4))
        s_rows = [["Strategy", "Feasible", "EMI/mo", "Total Interest", "Projected Net Worth"]]
        for st in sc.get("strategies", [])[:6]:
            s_rows.append([
                st["strategy_name"],
                "Yes" if st["feasible"] else "Flagged",
                format_inr(st["loan"]["monthly_emi"]),
                format_inr(st["loan"]["total_interest_full_tenure"]),
                format_inr(st["outcome_at_horizon"]["projected_net_worth"]),
            ])
        story.append(_styled_table(s_rows, [5.2 * cm, 1.8 * cm, 3.0 * cm, 3.2 * cm, 3.8 * cm]))

    # Assumptions & disclaimer
    story.append(Spacer(1, 14))
    story.append(Paragraph(
        "<b>Assumptions & Disclaimer:</b> All account balances reflect manually recorded or imported ledger entries "
        "and are not live bank-verified balances. Investment returns, tax impacts, and strategy comparisons are "
        "non-guaranteed educational projections. The financial health score is a personal planning indicator and "
        "not an official credit score or loan approval guarantee.",
        ParagraphStyle("Disc", parent=styles["Normal"], fontSize=7.5, textColor=colors.HexColor("#64748B"), leading=10),
    ))

    doc.build(story)
    return buf.getvalue()
