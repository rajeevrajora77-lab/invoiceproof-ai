"""Create synthetic transaction packs for trying out matching. Every name and number is made up.

Run from the backend folder: python -m scripts.make_sample_packs
"""

from pathlib import Path

import pymupdf

OUTPUT_DIR = Path(__file__).resolve().parents[2] / "sample-data" / "packs"
COLUMNS = (50, 290, 370, 460)

SELLER = ("Sharma Fasteners Pvt Ltd", "27ABCDE1234F1Z5")
BUYER = ("ABC Industries", "27PQRST6789K1Z3")


def purchase_order(rows: list[tuple], totals: list[tuple]) -> bytes:
    header = [
        "PURCHASE ORDER",
        BUYER[0],
        f"GSTIN: {BUYER[1]}",
        "PO No: PO-2026-045",
        "PO Date: 20-11-2026",
        f"Vendor: {SELLER[0]}",
        f"GSTIN: {SELLER[1]}",
    ]
    return _pdf(header, ("Description", "Quantity", "Rate", "Amount"), rows, totals)


def invoice(rows: list[tuple], totals: list[tuple]) -> bytes:
    header = [
        "TAX INVOICE",
        SELLER[0],
        f"GSTIN: {SELLER[1]}",
        "Invoice No: INV-104",
        "Invoice Date: 05-12-2026",
        "Due Date: 04-01-2027",
        "PO No: PO-2026-045",
        f"Bill to: {BUYER[0]}",
        f"GSTIN: {BUYER[1]}",
    ]
    return _pdf(header, ("Description", "Quantity", "Rate", "Amount"), rows, totals)


def challan(rows: list[tuple], number: str = "DC-88") -> bytes:
    header = [
        "DELIVERY CHALLAN",
        SELLER[0],
        f"GSTIN: {SELLER[1]}",
        f"Challan No: {number}",
        "Challan Date: 05-12-2026",
        "Invoice No: INV-104",
        "PO No: PO-2026-045",
        f"Deliver to: {BUYER[0]}",
        f"GSTIN: {BUYER[1]}",
    ]
    return _pdf(header, ("Description", "Quantity"), rows, [])


def payment(amount: str, invoice_number: str, utr: str, date: str) -> bytes:
    """A bank receipt. Its account number and IFSC must never reach the AI service."""
    header = [
        "FUNDS TRANSFER RECEIPT",
        f"From: {BUYER[0]}",
        f"To: {SELLER[0]}",
        "Beneficiary A/c No: 123456789012",
        "IFSC: ABCD0123456",
        "Payment Mode: NEFT",
        f"Transaction Date: {date}",
        f"UTR No: {utr}",
        f"Amount: Rs. {amount}",
        f"Remarks: Payment for Invoice No: {invoice_number}",
    ]
    return _pdf(header, (), [], [])


def _pdf(header: list[str], headings: tuple, rows: list[tuple], totals: list[tuple]) -> bytes:
    pdf = pymupdf.open()
    page = pdf.new_page()
    y = 60
    for line in header:
        page.insert_text((COLUMNS[0], y), line, fontsize=12)
        y += 20
    y += 20
    for row in [headings, *rows]:
        for x, cell in zip(COLUMNS, row, strict=False):
            page.insert_text((x, y), cell, fontsize=12)
        y += 20
    y += 20
    for label, amount in totals:
        page.insert_text((COLUMNS[1], y), label, fontsize=12)
        page.insert_text((COLUMNS[3], y), amount, fontsize=12)
        y += 20
    return pdf.tobytes()


def _totals(taxable: str, tax: str, total: str) -> list[tuple]:
    return [
        ("Taxable Amount", taxable),
        ("CGST 9%", tax),
        ("SGST 9%", tax),
        ("Grand Total", total),
    ]


ORDERED = [("Steel bolts M8", "100", "1,000.00", "1,00,000.00")]
ORDER_TOTALS = _totals("1,00,000.00", "9,000.00", "1,18,000.00")
OVERBILLED = [("Steel bolts M8", "120", "1,000.00", "1,20,000.00")]
OVERBILLED_TOTALS = _totals("1,20,000.00", "10,800.00", "1,41,600.00")
HIGHER_RATE = [("Steel bolts M8", "100", "1,100.00", "1,10,000.00")]
HIGHER_RATE_TOTALS = _totals("1,10,000.00", "9,900.00", "1,29,800.00")

AGREED = {
    "purchase-order.pdf": purchase_order(ORDERED, ORDER_TOTALS),
    "invoice.pdf": invoice(ORDERED, ORDER_TOTALS),
    "delivery-challan.pdf": challan([("Steel bolts M8", "100")]),
}
PACKS = {
    # Everything agrees.
    "1-clean": AGREED,
    # Ordered 100, billed 120, delivered 100.
    "2-quantity-mismatch": {
        "purchase-order.pdf": purchase_order(ORDERED, ORDER_TOTALS),
        "invoice.pdf": invoice(OVERBILLED, OVERBILLED_TOTALS),
        "delivery-challan.pdf": challan([("Steel bolts M8", "100")]),
    },
    # 58,000 of 1,18,000 is paid.
    "3-part-payment": {
        **AGREED,
        "payment-proof.pdf": payment("58,000.00", "INV-104", "ABCDN52026121500", "15-12-2026"),
    },
    # The payment is for another invoice.
    "4-unmatched-payment": {
        **AGREED,
        "payment-proof.pdf": payment("1,18,000.00", "INV-140", "ABCDN52026121600", "16-12-2026"),
    },
    # Required delivery challan is missing.
    "5-missing-challan": {
        "purchase-order.pdf": purchase_order(ORDERED, ORDER_TOTALS),
        "invoice.pdf": invoice(ORDERED, ORDER_TOTALS),
    },
    # Invoice bills at a higher unit price (1,100 vs 1,000) and payment exceeds invoice total.
    "6-rate-mismatch-and-overpayment": {
        "purchase-order.pdf": purchase_order(ORDERED, ORDER_TOTALS),
        "invoice.pdf": invoice(HIGHER_RATE, HIGHER_RATE_TOTALS),
        "delivery-challan.pdf": challan([("Steel bolts M8", "100")]),
        "payment-proof.pdf": payment("1,35,000.00", "INV-104", "ABCDN52026121700", "17-12-2026"),
    },
}


def main() -> None:
    for pack, files in PACKS.items():
        folder = OUTPUT_DIR / pack
        folder.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            (folder / name).write_bytes(content)
            print(folder / name)


if __name__ == "__main__":
    main()
