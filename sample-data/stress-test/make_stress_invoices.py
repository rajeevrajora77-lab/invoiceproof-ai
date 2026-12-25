"""Creates the five stress-test invoices and ground-truth.json. Everything in them is made up.

The GSTINs have a wrong check digit on purpose, so they cannot belong to a real business.
Run with the backend's Python, then run degrade_scan.py with a Python that has Pillow.
"""

import json
from decimal import Decimal as D
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parent
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def check_digit(first14: str) -> str:
    total = 0
    for i, char in enumerate(first14):
        product = CHARS.index(char) * (1 + i % 2)
        total += product // 36 + product % 36
    return CHARS[-total % 36]


def fake_gstin(first14: str) -> str:
    return first14 + CHARS[(CHARS.index(check_digit(first14)) + 1) % 36]


def inr(value) -> str:
    whole, cents = f"{D(value):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([*groups, tail]) + "." + cents


G = {
    "quor": fake_gstin("27QQQQV0417R1Z"),
    "zind": fake_gstin("27ZZZZK0932F1Z"),
    "plov": fake_gstin("29PPVVX0258L1Z"),
    "tarn": fake_gstin("27TTRRW0761N1Z"),
    "blix": fake_gstin("27BBXXJ0385M1Z"),
}
BUYER = {"name": "Quorvane Traders", "gstin": G["quor"]}


class Sheet:
    def __init__(self):
        self.pdf = pymupdf.open()
        self.new()

    def new(self):
        self.page, self.y = self.pdf.new_page(), 50

    def row(self, *cells, size=9, step=14):
        for x, value in cells:
            self.page.insert_text((x, self.y), value, fontsize=size)
        self.y += step

    def save(self, name):
        (OUT / name).write_bytes(self.pdf.tobytes())


def row(description, quantity, rate, amount):
    return {"description": description, "quantity": quantity, "rate": rate, "amount": amount}


TRUTH = {}


def side_by_side():
    s, L, R = Sheet(), 45, 320
    s.row((230, "TAX INVOICE"), size=13, step=26)
    # The buyer is on the left, where many layouts put the seller.
    for left, right in [
        ("Billed To", "Supplier"),
        ("Quorvane Traders", "Zindlewick Fabrication Works"),
        ("Shed 7, Marrowfen Lane", "Plot 14, Quillmere Estate"),
        ("Nodhampur 400998", "Nodhampur 400999"),
        (f"GSTIN: {G['quor']}", f"GSTIN: {G['zind']}"),
        ("Ph: 90000 10001", "Ph: 90000 20002"),
        ("stores@quorvane.example", "billing@zindlewick.example"),
    ]:
        s.row((L, left), (R, right))
    s.y += 8
    s.row((L, "Ship To: Quorvane Traders, Godown 3, Pellgate Road, Nodhampur 400997"))
    s.y += 8
    s.row((L, "Invoice No: ZFW-1182"), (R, "Date: 09/11/2026"))
    s.row((L, "Payment terms: 30 days"), (R, "Due Date: 09/12/2026"), step=24)
    s.row((L, "Description"), (300, "Qty"), (380, "Rate"), (470, "Amount"))
    s.row((L, "Bracket plate 4 mm"), (300, "10 Nos"), (380, "2,350.00"), (470, "23,500.00"))
    s.row((L, "Hinge pin 12 mm"), (300, "50 Nos"), (380, "500.00"), (470, "25,000.00"), step=24)
    s.row((330, "Taxable Value"), (470, "48,500.00"))
    s.row((330, "CGST 6%"), (470, "2,910.00"))
    s.row((330, "SGST 6%"), (470, "2,910.00"))
    s.row((330, "Invoice Total"), (470, "54,320.00"), step=30)
    s.row((L, "Bank A/c No: 000111222333   IFSC: ZZZZ0000123"))
    s.save("stress-1-side-by-side.pdf")
    TRUTH["stress-1-side-by-side.pdf"] = {
        "invoice_number": "ZFW-1182", "document_date": "2026-11-09", "due_date": "2026-12-09",
        "seller_name": "Zindlewick Fabrication Works", "seller_gstin": G["zind"],
        "buyer_name": BUYER["name"], "buyer_gstin": G["quor"], "taxable_value": "48500.00",
        "cgst_amount": "2910.00", "sgst_amount": "2910.00", "igst_amount": None,
        "tax_amount": "5820.00", "total_amount": "54320.00",
        "line_items": [row("Bracket plate 4 mm", "10", "2350.00", "23500.00"),
                       row("Hinge pin 12 mm", "50", "500.00", "25000.00")],
    }


def similar_numbers():
    s, L = Sheet(), 45
    s.row((L, "Plovermint Tooling"), size=14, step=18)
    s.row((L, "Unit 5, Harrowdeep Park, Velsingra 560999"))
    s.row((L, f"GSTIN: {G['plov']}"), step=24)
    s.row((L, "INVOICE"), size=12, step=20)
    # The labels stand above the values, and the numbers differ by two swapped digits.
    s.row((L, "PO No"), (160, "Invoice No"), (290, "Challan No"), (420, "Quotation No"))
    s.row((L, "KT/2026/0457"), (160, "KT/2026/0475"), (290, "KT/2026/0547"), (420, "KT/2026/0745"))
    s.y += 4
    s.row((L, "PO Date"), (160, "Invoice Date"), (290, "Challan Date"), (420, "Due Date"))
    s.row((L, "03/11/2026"), (160, "11/12/2026"), (290, "10/12/2026"), (420, "12/01/2027"), step=24)
    s.row((L, "Buyer: Quorvane Traders"))
    s.row((L, "Shed 7, Marrowfen Lane, Nodhampur 400998"))
    s.row((L, f"GSTIN: {G['quor']}"), step=24)
    s.row((L, "Description"), (300, "Qty"), (380, "Rate"), (470, "Amount"))
    s.row((L, "Reamer set, against KT/2026/0457"), (300, "24"), (380, "1,375.00"),
          (470, "33,000.00"), step=24)
    s.row((330, "Taxable Amount"), (470, "33,000.00"))
    s.row((330, "IGST 18%"), (470, "5,940.00"))
    s.row((330, "Total"), (470, "38,940.00"))
    s.save("stress-2-similar-numbers.pdf")
    TRUTH["stress-2-similar-numbers.pdf"] = {
        "invoice_number": "KT/2026/0475", "document_date": "2026-12-11", "due_date": "2027-01-12",
        "seller_name": "Plovermint Tooling", "seller_gstin": G["plov"],
        "buyer_name": BUYER["name"], "buyer_gstin": G["quor"], "taxable_value": "33000.00",
        "cgst_amount": None, "sgst_amount": None, "igst_amount": "5940.00",
        "tax_amount": "5940.00", "total_amount": "38940.00",
        "line_items": [row("Reamer set, against KT/2026/0457", "24", "1375.00", "33000.00")],
    }


def multi_page():
    kinds = ["Hex bolt", "Flat washer", "Spring clip", "Drive belt", "Oil seal"]
    items = []
    for i in range(45):
        quantity, rate = 5 + (i * 7) % 60, D(35 + (i * 13) % 240) + D("0.50")
        items.append((f"{kinds[i % 5]} type {101 + i}", f"7318{1500 + i}", quantity, rate,
                      quantity * rate))
    s, L = Sheet(), 45
    total = running = D(0)
    for n, start in enumerate(range(0, 45, 15)):
        if n:
            s.new()
        s.row((L, "Tarnhollow Components"), size=13, step=16)
        s.row((L, f"GSTIN: {G['tarn']}"), (400, f"Page {n + 1} of 3"))
        s.row((L, "Invoice No: TC/88/2026"), (400, "Date: 21-Nov-2026"))
        s.row((L, "Bill To: Quorvane Traders"), (260, f"GSTIN: {G['quor']}"), step=22)
        s.row((L, "S.No"), (80, "Description"), (240, "HSN"), (310, "Qty"), (380, "Rate"),
              (470, "Amount"))
        if n:
            s.row((80, "Brought forward"), (470, inr(running)))
        page_sum = D(0)
        for k, (name, hsn, quantity, rate, amount) in enumerate(items[start : start + 15]):
            s.row((L, str(start + k + 1)), (80, name), (240, hsn), (310, f"{quantity} Nos"),
                  (380, inr(rate)), (470, inr(amount)))
            page_sum += amount
        running += page_sum
        s.row((80, "Page total"), (470, inr(page_sum)))
        if n < 2:
            s.row((80, "Carried forward"), (470, inr(running)))
    total = running
    half = (total * D("0.09")).quantize(D("0.01"))
    s.y += 10
    s.row((330, "Taxable Amount"), (470, inr(total)))
    s.row((330, "CGST 9%"), (470, inr(half)))
    s.row((330, "SGST 9%"), (470, inr(half)))
    s.row((330, "Grand Total"), (470, inr(total + 2 * half)))
    s.save("stress-3-multi-page.pdf")
    TRUTH["stress-3-multi-page.pdf"] = {
        "invoice_number": "TC/88/2026", "document_date": "2026-11-21", "due_date": None,
        "seller_name": "Tarnhollow Components", "seller_gstin": G["tarn"],
        "buyer_name": BUYER["name"], "buyer_gstin": G["quor"], "taxable_value": f"{total:.2f}",
        "cgst_amount": f"{half:.2f}", "sgst_amount": f"{half:.2f}", "igst_amount": None,
        "tax_amount": f"{2 * half:.2f}", "total_amount": f"{total + 2 * half:.2f}",
        "line_items": [row(a, str(q), f"{r:.2f}", f"{m:.2f}") for a, _, q, r, m in items],
    }


def scan_source():
    s, L = Sheet(), 45
    s.row((L, "Blixenmoor Electricals"), size=14, step=18)
    s.row((L, "18 Fennick Row, Nodhampur 400996"))
    s.row((L, f"GSTIN: {G['blix']}"))
    s.row((L, "Mobile: 90000 30003   Email: sales@blixenmoor.example"), step=24)
    s.row((L, "Tax Invoice No: BE-60815"), (330, "Date: 18-11-2026"))
    s.row((L, "PO No: QT-5508"), (330, "Due Date: 18-12-2026"), step=22)
    s.row((L, "Bill To: Quorvane Traders"))
    s.row((L, f"GSTIN: {G['quor']}"), step=24)
    s.row((L, "Description"), (300, "Qty"), (380, "Rate"), (470, "Amount"))
    s.row((L, "Contactor 32 A"), (300, "8 Nos"), (380, "1,865.00"), (470, "14,920.00"))
    s.row((L, "Relay base 11 pin"), (300, "36 Nos"), (380, "138.50"), (470, "4,986.00"))
    s.row((L, "Cable lug 6 sqmm"), (300, "250 Nos"), (380, "6.80"), (470, "1,700.00"), step=24)
    s.row((330, "Taxable Amount"), (470, "21,606.00"))
    s.row((330, "CGST 9%"), (470, "1,944.54"))
    s.row((330, "SGST 9%"), (470, "1,944.54"))
    s.row((330, "Grand Total"), (470, "25,495.08"))
    page = s.pdf[0]
    page.get_pixmap(dpi=120, clip=(0, 0, 595, 420)).save(OUT / "_scan-source.png")
    TRUTH["stress-4-blurry-scan.jpg"] = {
        "invoice_number": "BE-60815", "document_date": "2026-11-18", "due_date": "2026-12-18",
        "seller_name": "Blixenmoor Electricals", "seller_gstin": G["blix"],
        "buyer_name": BUYER["name"], "buyer_gstin": G["quor"], "taxable_value": "21606.00",
        "cgst_amount": "1944.54", "sgst_amount": "1944.54", "igst_amount": None,
        "tax_amount": "3889.08", "total_amount": "25495.08",
        "line_items": [row("Contactor 32 A", "8", "1865.00", "14920.00"),
                       row("Relay base 11 pin", "36", "138.50", "4986.00"),
                       row("Cable lug 6 sqmm", "250", "6.80", "1700.00")],
    }


def negatives():
    s, L, z = Sheet(), 45, G["zind"]
    spaced = f"{z[:2]} {z[2:7]} {z[7:11]} {z[11]} {z[12:]}"
    s.row((L, "Zindlewick Fabrication Works"), size=14, step=18)
    s.row((L, f"GST Regn. No. {spaced}"), step=22)
    s.row((L, "Bill No. ZFW/N/77"), (330, "Dt. 2nd December 2026"), step=22)
    s.row((L, "M/s Quorvane Traders (Buyer)"))
    s.row((L, f"GSTIN/UIN: {G['quor'].lower()}"), step=24)
    s.row((L, "Particulars"), (250, "GST"), (300, "Qty"), (380, "Rate"), (470, "Amount"))
    s.row((L, "Cable gland brass"), (250, "5%"), (300, "100 Nos"), (380, "60.10"),
          (470, "6,010.00"))
    s.row((L, "Returned: cable gland"), (250, "5%"), (300, "-20 Nos"), (380, "50.00"),
          (470, "(1,000.00)"))
    s.row((L, "Control panel shell"), (250, "18%"), (300, "2 Nos"), (380, "6,000.00"),
          (470, "12,000.00"), step=22)
    s.row((260, "Gross"), (470, "17,010.00"))
    s.row((260, "Less: Trade discount on panels"), (470, "(-) 2,000.00"))
    s.row((260, "Net value before GST"), (470, "15,010.00"))
    s.row((260, "C.G.S.T. @ 2.5% on 5,010.00"), (470, "125.25"))
    s.row((260, "S.G.S.T. @ 2.5% on 5,010.00"), (470, "125.25"))
    s.row((260, "C.G.S.T. @ 9% on 10,000.00"), (470, "900.00"))
    s.row((260, "S.G.S.T. @ 9% on 10,000.00"), (470, "900.00"))
    s.row((260, "Round off"), (470, "-0.50"))
    s.row((260, "Net payable"), (470, "Rs. 17,060.00/-"))
    s.save("stress-5-negative-amounts.pdf")
    TRUTH["stress-5-negative-amounts.pdf"] = {
        "invoice_number": "ZFW/N/77", "document_date": "2026-12-02", "due_date": None,
        "seller_name": "Zindlewick Fabrication Works", "seller_gstin": z,
        "buyer_name": BUYER["name"], "buyer_gstin": G["quor"], "taxable_value": "15010.00",
        # The two CGST and the two SGST lines are never printed as one total.
        "cgst_amount": "1025.25", "sgst_amount": "1025.25", "igst_amount": None,
        "tax_amount": "2050.50", "total_amount": "17060.00",
        "line_items": [row("Cable gland brass", "100", "60.10", "6010.00"),
                       row("Returned: cable gland", "-20", "50.00", "-1000.00"),
                       row("Control panel shell", "2", "6000.00", "12000.00")],
    }


for make in (side_by_side, similar_numbers, multi_page, scan_source, negatives):
    make()
(OUT / "ground-truth.json").write_text(
    json.dumps({"buyer": BUYER, "invoices": TRUTH}, indent=1), encoding="utf-8")
