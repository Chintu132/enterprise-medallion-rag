#!/usr/bin/env python3
"""Generate deterministic synthetic ERP/CRM data and vendor PDF documents."""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "raw"
SEED = 20261127

VENDORS = [
    ("Northstar Industrial Supply", "Detroit, MI", "NIS-1042"),
    ("Cedar Ridge Office Products", "Grand Rapids, MI", "CRO-2281"),
    ("Bluewater Logistics Group", "Toledo, OH", "BLG-3910"),
    ("Summit Facilities Partners", "Lansing, MI", "SFP-0873"),
    ("Maple Leaf Technology Services", "Ann Arbor, MI", "MLT-5106"),
    ("Great Lakes Packaging Co.", "Flint, MI", "GLP-6620"),
    ("Pioneer Safety Equipment", "Kalamazoo, MI", "PSE-4439"),
    ("Evergreen Maintenance Supply", "Warren, MI", "EMS-7355"),
]

PRODUCTS = [
    ("Industrial fasteners", "box", 42.50),
    ("Protective gloves", "case", 68.25),
    ("Network switch", "unit", 489.00),
    ("Office paper", "ream", 7.80),
    ("Preventive maintenance", "hour", 112.00),
    ("Freight service", "shipment", 215.00),
    ("Safety eyewear", "case", 54.75),
    ("Packaging materials", "pallet", 138.40),
]

FIRST_NAMES = ["Avery", "Jordan", "Morgan", "Taylor", "Riley", "Casey", "Quinn", "Cameron"]
LAST_NAMES = ["Bennett", "Patel", "Reed", "Kim", "Brooks", "Diaz", "Morgan", "Foster"]
STATUSES = ["approved", "pending", "paid", "open", "disputed"]


def generate_records() -> None:
    rng = random.Random(SEED)
    records: list[dict[str, object]] = []
    start = date(2026, 1, 5)

    for index in range(50):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        vendor_name, _, vendor_code = VENDORS[index % len(VENDORS)]
        item_name, unit, unit_price = rng.choice(PRODUCTS)
        quantity = rng.randint(1, 24)
        record: dict[str, object] = {
            "record_id": f"ERP-{index + 1:05d}",
            "entity_type": "invoice" if index % 2 == 0 else "customer",
            "source_system": "ERP" if index % 2 == 0 else "CRM",
            "customer_name": f"{first} {last}",
            "email": f"{first.lower()}.{last.lower()}{index + 1}@example.com",
            "ssn": f"{rng.randint(100, 899)}-{rng.randint(10, 99)}-{rng.randint(1000, 9999)}",
            "vendor": vendor_name,
            "vendor_code": vendor_code,
            "amount": round(quantity * unit_price, 2),
            "status": rng.choice(STATUSES),
            "created_at": (start + timedelta(days=index * 3)).isoformat(),
            "notes": f"Contact {first} at {first.lower()}.{last.lower()}{index + 1}@example.com; account review complete.",
        }

        # Ten deliberately invalid records exercise contract and quarantine behavior.
        if index in {3, 8, 13, 18, 23, 28, 33, 38, 43, 48}:
            defect = (index // 5) % 5
            if defect == 0:
                record["amount"] = "not-a-number"
            elif defect == 1:
                record.pop("record_id")
            elif defect == 2:
                record["created_at"] = "31/31/2026"
            elif defect == 3:
                record["entity_type"] = "unknown_entity"
            else:
                record["email"] = "not-an-email"

        records.append(record)

    output = RAW_DIR / "erp_crm_records.json"
    output.write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(records)} records to {output}")


def make_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "InvoiceTitle", parent=base["Title"], fontName="Helvetica-Bold", fontSize=20,
            leading=24, textColor=colors.HexColor("#17324d"), alignment=TA_LEFT, spaceAfter=12,
        ),
        "heading": ParagraphStyle(
            "SectionHeading", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=12,
            leading=15, textColor=colors.HexColor("#245b7a"), spaceBefore=8, spaceAfter=6,
        ),
        "body": ParagraphStyle(
            "DocumentBody", parent=base["BodyText"], fontName="Helvetica", fontSize=9,
            leading=13, spaceAfter=6,
        ),
        "small": ParagraphStyle(
            "DocumentSmall", parent=base["BodyText"], fontName="Helvetica", fontSize=8,
            leading=11, textColor=colors.HexColor("#485563"),
        ),
        "center": ParagraphStyle(
            "DocumentCenter", parent=base["BodyText"], fontName="Helvetica-Bold", fontSize=9,
            leading=12, alignment=TA_CENTER,
        ),
    }


def page_footer(canvas, document) -> None:
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor("#d6dee6"))
    canvas.line(0.65 * inch, 0.55 * inch, 7.85 * inch, 0.55 * inch)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#667788"))
    canvas.drawString(0.7 * inch, 0.36 * inch, "SYNTHETIC SAMPLE DOCUMENT - NOT A REAL TRANSACTION")
    canvas.drawRightString(7.8 * inch, 0.36 * inch, f"Page {document.page}")
    canvas.restoreState()


def build_pdf(index: int, vendor: tuple[str, str, str]) -> Path:
    vendor_name, location, vendor_code = vendor
    invoice_number = f"INV-2026-{index + 1:04d}"
    purchase_order = f"PO-ERS-{26000 + index * 37}"
    issue_date = date(2026, 2, 3) + timedelta(days=index * 11)
    due_date = issue_date + timedelta(days=30)
    rng = random.Random(SEED + index)
    path = RAW_DIR / f"vendor_{index + 1:02d}_{'invoice' if index % 2 == 0 else 'contract'}.pdf"
    styles = make_styles()
    document = SimpleDocTemplate(
        str(path), pagesize=letter, rightMargin=0.7 * inch, leftMargin=0.7 * inch,
        topMargin=0.65 * inch, bottomMargin=0.8 * inch,
        title=f"{invoice_number} {vendor_name}", author="Synthetic Enterprise Data Generator",
    )
    story = [
        Paragraph("VENDOR INVOICE &amp; SERVICE AGREEMENT", styles["title"]),
        Paragraph(f"<b>{vendor_name}</b><br/>{location}<br/>Vendor ID: {vendor_code}", styles["body"]),
        Spacer(1, 6),
    ]
    metadata = [
        ["Invoice / Agreement", invoice_number, "Purchase order", purchase_order],
        ["Issue date", issue_date.isoformat(), "Due / review date", due_date.isoformat()],
        ["Bill to", "Enterprise Operations", "Payment terms", "Net 30 days"],
    ]
    meta_table = Table(metadata, colWidths=[1.25 * inch, 2.1 * inch, 1.25 * inch, 2.0 * inch])
    meta_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eaf1f6")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#eaf1f6")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#c6d2dd")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([meta_table, Paragraph("Line items", styles["heading"])])

    item_rows = [["SKU", "Description", "Qty", "Unit", "Unit price", "Line total"]]
    subtotal = 0.0
    for line_no in range(1, 6):
        description, unit, unit_price = rng.choice(PRODUCTS)
        qty = rng.randint(1, 8)
        line_total = round(qty * unit_price, 2)
        subtotal += line_total
        item_rows.append([
            f"{vendor_code}-{line_no:03d}", description, str(qty, ), unit,
            f"${unit_price:,.2f}", f"${line_total:,.2f}",
        ])
    tax = round(subtotal * 0.06, 2)
    total = round(subtotal + tax, 2)
    item_rows.extend([
        ["", "", "", "", "Subtotal", f"${subtotal:,.2f}"],
        ["", "", "", "", "Estimated tax", f"${tax:,.2f}"],
        ["", "", "", "", "Total due", f"${total:,.2f}"],
    ])
    item_table = Table(item_rows, repeatRows=1, colWidths=[0.85 * inch, 2.25 * inch, 0.4 * inch, 0.65 * inch, 1.0 * inch, 1.0 * inch])
    item_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#245b7a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (4, -3), (-1, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#eaf1f6")),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("GRID", (0, 0), (-1, -4), 0.4, colors.HexColor("#c6d2dd")),
        ("LINEABOVE", (4, -3), (-1, -3), 0.7, colors.HexColor("#74889a")),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([item_table, Paragraph("Service terms and controls", styles["heading"])])
    story.append(Paragraph(
        f"This synthetic agreement covers the listed goods and services for order {purchase_order}. "
        "The vendor will provide itemized invoices, maintain commercially reasonable safeguards, "
        "and notify the customer of material delivery delays within two business days. "
        "Payment is due within 30 calendar days after receipt of a correct invoice. Disputed line "
        "items may be held while the parties reconcile quantity, receipt, and pricing records.",
        styles["body"],
    ))
    story.append(Paragraph("Delivery and acceptance schedule", styles["heading"]))
    schedule = [
        ["Milestone", "Target", "Owner", "Acceptance evidence"],
        ["Order confirmation", (issue_date + timedelta(days=2)).isoformat(), "Vendor", "Acknowledgement"],
        ["Shipment or service start", (issue_date + timedelta(days=8)).isoformat(), "Vendor", "Dispatch / work log"],
        ["Receipt validation", (issue_date + timedelta(days=14)).isoformat(), "Operations", "Receipt record"],
        ["Invoice reconciliation", due_date.isoformat(), "Accounts payable", "Approved match"],
    ]
    schedule_table = Table(schedule, repeatRows=1, colWidths=[1.55 * inch, 1.15 * inch, 1.3 * inch, 2.15 * inch])
    schedule_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eaf1f6")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c6d2dd")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([schedule_table, PageBreak()])
    story.extend([
        Paragraph("Controls, Contacts &amp; Approval Record", styles["title"]),
        Paragraph("Commercial and operational controls", styles["heading"]),
        Paragraph(
            "The customer may verify quantities, service hours, and contract rates against its "
            "purchase order and receiving records. The vendor must reference the invoice number "
            "and purchase order on correspondence. Changes to scope, rates, delivery windows, or "
            "renewal dates require written approval by an authorized customer representative.",
            styles["body"],
        ),
        Paragraph("Supporting schedule", styles["heading"]),
    ])
    controls = [
        ["Control", "Requirement", "Evidence retained"],
        ["Purchase order match", "Invoice lines must match approved order", purchase_order],
        ["Tax review", "Tax calculated using applicable jurisdiction", f"Estimated tax ${tax:,.2f}"],
        ["Receipt review", "Confirm quantities before payment release", "Receiving record"],
        ["Access handling", "Share business data only with authorized staff", "Access review log"],
        ["Retention", "Retain agreement and invoice per policy", "Records repository"],
    ]
    control_table = Table(controls, repeatRows=1, colWidths=[1.4 * inch, 3.2 * inch, 1.7 * inch])
    control_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#245b7a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c6d2dd")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([control_table, Paragraph("Approval record", styles["heading"])])
    approval = [
        ["Role", "Name / signature", "Date", "Status"],
        ["Vendor representative", "Synthetic authorized signatory", "________________", "Pending"],
        ["Operations approver", "Synthetic department approver", "________________", "Pending"],
        ["Accounts payable", "Synthetic finance reviewer", "________________", "Pending"],
    ]
    approval_table = Table(approval, repeatRows=1, colWidths=[1.45 * inch, 2.55 * inch, 1.2 * inch, 1.1 * inch])
    approval_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eaf1f6")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c6d2dd")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([
        approval_table,
        Spacer(1, 12),
        Paragraph(
            f"Reference: {invoice_number} · {vendor_code} · Generated for pipeline portfolio use. "
            "All names, vendor details, dates, prices, and transaction identifiers are fictional.",
            styles["small"],
        ),
    ])
    document.build(story, onFirstPage=page_footer, onLaterPages=page_footer)
    return path


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    generate_records()
    created = [build_pdf(index, VENDORS[index]) for index in range(8)]
    print(f"Wrote {len(created)} multi-page synthetic PDF documents to {RAW_DIR}")


if __name__ == "__main__":
    main()
