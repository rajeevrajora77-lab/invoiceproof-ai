"""Create synthetic invoices for trying out extraction. Every name and number is made up.

Run from the backend folder: python -m scripts.make_sample_invoices
"""

from pathlib import Path

import pymupdf

OUTPUT_DIR = Path(__file__).resolve().parents[2] / "sample-data" / "invoices"

COLUMNS = (50, 290, 370, 460)
INTRA_STATE = {
    "header": [
        "TAX INVOICE",
        "Sharma Fasteners Pvt Ltd",
        "GSTIN: 27ABCDE1234F1Z5",
        "Phone: 98765 43210   Email: accounts@sharma.example",
        "Invoice No: SF/2026/104",
        "Invoice Date: 05-12-2026",
        "Due Date: 04-01-2027",
        "Bill to: ABC Industries",
        "GSTIN: 27PQRST6789K1Z3",
    ],
    "rows": [
        ("Steel bolts M8", "1,000 Nos", "120.00", "1,20,000.00"),
        ("Hex nuts M8", "500 Nos", "160.00", "80,000.00"),
    ],
    "totals": [
        ("Taxable Amount", "2,00,000.00"),
        ("CGST 9%", "18,000.00"),
        ("SGST 9%", "18,000.00"),
        ("Grand Total", "Rs. 2,36,000.00"),
    ],
}
# Another state, so IGST. It has no due date, and the seller's GSTIN is not printed.
INTER_STATE = {
    "header": [
        "TAX INVOICE",
        "Verma Tools",
        "Invoice No: VT-88",
        "Date: 12 Dec 2026",
        "Bill to: ABC Industries",
        "GSTIN: 27PQRST6789K1Z3",
    ],
    "rows": [("Drill bits 6 mm", "40", "250.00", "10,000.00")],
    "totals": [
        ("Taxable Amount", "10,000.00"),
        ("IGST 18%", "1,800.00"),
        ("Grand Total", "11,800.00"),
    ],
}


def make_invoice(content: dict, *, totals_on_new_page: bool = False) -> bytes:
    pdf = pymupdf.open()
    page = pdf.new_page()
    y = 60
    for line in content["header"]:
        page.insert_text((COLUMNS[0], y), line, fontsize=12)
        y += 20
    y += 20
    for row in [("Description", "Quantity", "Rate", "Amount"), *content["rows"]]:
        for x, cell in zip(COLUMNS, row, strict=True):
            page.insert_text((x, y), cell, fontsize=12)
        y += 20
    if totals_on_new_page:
        page, y = pdf.new_page(), 60
    y += 20
    for label, amount in content["totals"]:
        page.insert_text((COLUMNS[1], y), label, fontsize=12)
        page.insert_text((COLUMNS[3], y), amount, fontsize=12)
        y += 20
    return pdf.tobytes()


def make_scan(content: dict) -> bytes:
    """The same invoice as a picture, with no text inside the file."""
    with pymupdf.open(stream=make_invoice(content), filetype="pdf") as pdf:
        return pdf[0].get_pixmap(dpi=200).tobytes("png")


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    files = {
        "synthetic-invoice-cgst-sgst.pdf": make_invoice(INTRA_STATE),
        "synthetic-invoice-igst-missing-fields.pdf": make_invoice(INTER_STATE),
        "synthetic-invoice-scan.png": make_scan(INTRA_STATE),
    }
    for name, content in files.items():
        (OUTPUT_DIR / name).write_bytes(content)
        print(OUTPUT_DIR / name)


if __name__ == "__main__":
    main()
