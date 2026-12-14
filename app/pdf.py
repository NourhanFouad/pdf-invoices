"""The invoice PDF, drawn with reportlab. No template engine, no external call."""

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

BRAND = colors.HexColor("#1f3b57")


def money(cents, currency="EGP"):
    return f"{currency} {cents / 100:,.2f}"


def invoice_pdf(invoice, items, business_name, business_details):
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
        title=f"Invoice {invoice['number']}", author=business_name,
    )
    styles = getSampleStyleSheet()
    title = ParagraphStyle("title", parent=styles["Title"], fontSize=22, textColor=BRAND,
                           alignment=0, spaceAfter=2)
    small = ParagraphStyle("small", parent=styles["Normal"], fontSize=9,
                           textColor=colors.HexColor("#555555"), leading=12)
    body = ParagraphStyle("body", parent=styles["Normal"], fontSize=10, leading=14)

    story = [
        Paragraph(business_name, title),
        Paragraph(business_details.replace("\n", "<br/>"), small),
        Spacer(1, 10 * mm),
        Table(
            [[Paragraph(f"<b>Invoice {invoice['number']}</b>", body),
              Paragraph(f"Issued: {invoice['issued_on']}<br/>Due: {invoice['due_on']}", small)],
             [Paragraph(f"<b>Bill to</b><br/>{invoice['client_name']}"
                        f"{('<br/>' + invoice['client_email']) if invoice['client_email'] else ''}"
                        f"{('<br/>' + invoice['client_address'].replace(chr(10), '<br/>')) if invoice['client_address'] else ''}", body),
              Paragraph(f"Status: <b>{invoice['status']}</b>", small)]],
            colWidths=[95 * mm, 75 * mm],
        ),
        Spacer(1, 8 * mm),
    ]

    rows = [["Description", "Qty", "Unit price", "Line total"]]
    for item in items:
        rows.append([
            Paragraph(item["description"], body),
            str(item["quantity"]),
            money(item["unit_price_cents"]),
            money(item["quantity"] * item["unit_price_cents"]),
        ])
    table = Table(rows, colWidths=[95 * mm, 18 * mm, 28 * mm, 29 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BRAND),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f6f8")]),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#dde3e8")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(table)
    story.append(Spacer(1, 6 * mm))

    vat_label = f"VAT ({invoice['vat_rate_bp'] / 100:.0f}%)"
    totals = Table(
        [["", "Subtotal", money(invoice["subtotal_cents"])],
         ["", vat_label, money(invoice["vat_cents"])],
         ["", "Total", money(invoice["total_cents"])]],
        colWidths=[110 * mm, 30 * mm, 30 * mm],
    )
    totals.setStyle(TableStyle([
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("FONTNAME", (0, 2), (-1, 2), "Helvetica-Bold"),
        ("LINEABOVE", (1, 2), (-1, 2), 0.6, BRAND),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(totals)

    if invoice["notes"]:
        story += [Spacer(1, 6 * mm), Paragraph("Notes", small),
                  Paragraph(invoice["notes"], body)]
    story += [
        Spacer(1, 10 * mm),
        Paragraph("Thank you for your business.", small),
    ]
    doc.build(story)
    return buffer.getvalue()
