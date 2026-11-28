"""PDF customer statement rendering using ReportLab (ASCII/Latin-1 safe labels)."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import CustomerLedgerOut

_IST = timezone(timedelta(hours=5, minutes=30))


def _ascii_safe(text: object) -> str:
    """Keep Helvetica labels free of tofu glyphs when non-Latin scripts appear."""
    raw = str(text or "").strip()
    return raw.encode("ascii", "replace").decode("ascii")


def _format_ist_timestamp(iso_str: str) -> str:
    try:
        parsed = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(_IST).strftime("%d %b %Y, %H:%M IST")
    except ValueError:
        return _ascii_safe(iso_str)


def build_customer_statement_pdf(
    customer: CustomerLedgerOut,
    shop_name: str,
    shop_upi_id: str,
) -> bytes:
    """Generate a crisp A4 PDF ledger statement with English labels for one customer."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Statement - {_ascii_safe(customer.name)}",
    )
    styles = getSampleStyleSheet()
    elements: list[object] = []

    elements.append(Paragraph("<b>Zabaani Digital Khata — Customer Statement</b>", styles["Title"]))
    elements.append(
        Paragraph(
            f"Shop: <b>{_ascii_safe(shop_name)}</b> | UPI ID: {_ascii_safe(shop_upi_id) or 'Not configured'}",
            styles["Normal"],
        )
    )
    elements.append(
        Paragraph(
            f"Customer: <b>{_ascii_safe(customer.name)}</b> | Generated: {datetime.now(_IST).strftime('%d %b %Y, %H:%M IST')}",
            styles["Normal"],
        )
    )
    elements.append(Spacer(1, 8 * mm))

    limit_str = f"Rs. {customer.credit_limit:,.2f}" if customer.credit_limit is not None else "No limit"
    summary_data = [
        ["Total Credit (Udhaar)", "Total Paid (Jama)", "Pending Balance", "Credit Limit"],
        [
            f"Rs. {customer.total_credit:,.2f}",
            f"Rs. {customer.total_paid:,.2f}",
            f"Rs. {customer.balance:,.2f}",
            limit_str,
        ],
    ]
    summary_table = Table(summary_data, colWidths=[44 * mm, 44 * mm, 45 * mm, 45 * mm])
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#FFF7ED")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#9A3412")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#D6D3D1")),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(summary_table)
    elements.append(Spacer(1, 7 * mm))

    rows: list[list[str]] = [["Date (IST)", "Type", "Items / Note", "Amount"]]
    for tx in reversed(customer.transactions):
        if tx.items:
            desc = ", ".join(
                f"{_ascii_safe(it.name)} ({_ascii_safe(it.quantity)})" if it.quantity else _ascii_safe(it.name)
                for it in tx.items
            )
        else:
            desc = _ascii_safe(tx.transcript) or ("Credit Entry" if tx.tx_type == "credit" else "Payment Received")
        tx_label = "Udhaar (+)" if tx.tx_type == "credit" else "Jama (-)"
        rows.append(
            [
                _format_ist_timestamp(tx.created_at),
                tx_label,
                desc[:85],
                f"Rs. {tx.total_amount:,.2f}",
            ]
        )
    if len(rows) == 1:
        rows.append(["-", "-", "No transactions recorded yet.", "Rs. 0.00"])

    tx_table = Table(rows, colWidths=[40 * mm, 26 * mm, 82 * mm, 30 * mm], repeatRows=1)
    tx_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#18181B")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (3, 0), (3, -1), "RIGHT"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAFAF9")]),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D6D3D1")),
                ("PADDING", (0, 0), (-1, -1), 5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    elements.append(tx_table)
    doc.build(elements)
    return buffer.getvalue()
