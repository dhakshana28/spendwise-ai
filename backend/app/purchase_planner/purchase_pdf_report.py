"""Dynamic ReportLab PDF generator for Smart Purchase & Wealth Planner reports."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _inr(val: Any) -> str:
    try:
        return f"Rs. {float(val):,.0f}"
    except (TypeError, ValueError):
        return "Rs. 0"


def generate_purchase_plan_pdf(result: dict[str, Any], user_email: str | None = None) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("SWTitle", parent=styles["Heading1"], textColor=colors.HexColor("#065F46"), fontSize=18, spaceAfter=6)
    h2 = ParagraphStyle("SWH2", parent=styles["Heading2"], textColor=colors.HexColor("#0F172A"), fontSize=12, spaceBefore=10, spaceAfter=4)
    small = ParagraphStyle("SWSmall", parent=styles["Normal"], fontSize=8.5, textColor=colors.HexColor("#475569"), leading=11)

    story: list[Any] = [
        Paragraph("SpendWise AI – Smart Purchase & Capital Allocation Report", title_style),
        Paragraph(
            f"Generated: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')} | "
            f"Engine v{result.get('engine_version', '2.0.0')} | Account: {user_email or 'Authenticated User'}",
            small,
        ),
        Spacer(1, 10),
        Paragraph("1. Purchase & Resource Overview", h2),
    ]

    ov_data = [
        ["Purchase Purpose", str(result.get("purchase_purpose", "")).title(), "Total Cost", _inr(result.get("total_purchase_cost"))],
        ["Available Capital", _inr(result.get("available_capital")), "Horizon", f"{result.get('horizon_months', 0)} months"],
        ["Surplus Policy", str(result.get("surplus_policy", "cash")).upper(), "Feasible Strategies", f"{result.get('feasible_count', 0)} / {result.get('total_strategies', 0)}"],
    ]
    t_ov = Table(ov_data, colWidths=[3.8 * cm, 4.7 * cm, 4.0 * cm, 4.7 * cm])
    t_ov.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F1F5F9")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(t_ov)
    story.append(Spacer(1, 10))
    story.append(Paragraph("2. Strategy Comparison (Post-Tax Projected Outcomes)", h2))

    rows = [["Strategy", "Status", "EMI/mo", "Total Cost", "Post-Tax NW", "Break-Even", "Score"]]
    for s in result.get("strategies", [])[:12]:
        be = s.get("break_even") or {}
        be_txt = f"{be['break_even_annual_return_pct']:.1f}%" if be.get("break_even_annual_return_pct") is not None else "—"
        rows.append([
            str(s.get("strategy_label", ""))[:28],
            "Feasible" if s.get("feasible") else "Blocked",
            _inr(s["loan_summary"]["monthly_emi"]),
            _inr(s["loan_summary"]["total_borrowing_cost"]),
            _inr(s["outcomes"]["final_post_tax_net_worth"]),
            be_txt,
            f"{s.get('weighted_score', 0):.1f}",
        ])
    t_s = Table(rows, colWidths=[4.9 * cm, 1.7 * cm, 2.2 * cm, 2.3 * cm, 2.5 * cm, 1.9 * cm, 1.7 * cm])
    t_s.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#065F46")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 7.8),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("PADDING", (0, 0), (-1, -1), 4.5),
    ]))
    story.append(t_s)
    story.append(Spacer(1, 10))

    tax_meta = result.get("tax_metadata") or {}
    story.append(Paragraph("3. Assumptions, Taxation & Regulatory Disclaimers", h2))
    story.append(Paragraph(f"Tax Ruleset: {tax_meta.get('ruleset_version', 'IN-FY2025-26-v1')} ({tax_meta.get('source_url', 'https://www.incometax.gov.in/')}). {tax_meta.get('note', '')}", small))
    story.append(Spacer(1, 4))
    story.append(Paragraph(result.get("disclaimer", ""), small))
    story.append(Spacer(1, 4))
    story.append(Paragraph("References: RBI KFS (https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12663&Mode=), SEBI (https://investor.sebi.gov.in/), AMFI (https://www.amfiindia.com/).", small))

    doc.build(story)
    return buf.getvalue()
