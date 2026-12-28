"""What may and may not leave the server. Every number here is made up."""

import time

import pytest

from app.ai.redaction import HIDDEN, is_aadhaar, remove_personal_details


@pytest.mark.parametrize(
    ("text", "private"),
    [
        # Email addresses and UPI IDs
        ("Mail accounts@sharma.example today", "accounts@sharma.example"),
        ("Mail first.last+gst@shop.co.example", "first.last"),
        ("gst@sharma.example", "gst@sharma"),
        ("scan: accounts @ sharma.example", "sharma.example"),
        ("Pay to sharma-traders@okbank", "sharma-traders@okbank"),
        ("Pay to 9876543210@ybl", "9876543210"),
        # Phone numbers, with and without a label
        ("Phone: 98765 43210", "43210"),
        ("Mob. No. 9876543210", "9876543210"),
        ("Tel: 2345 6789", "2345 6789"),
        ("Phone\n23456789", "23456789"),
        ("Ph9876543210", "9876543210"),
        ("Ramesh 9876543210", "9876543210"),
        ("Ramesh 98765 43210 for queries", "98765"),
        ("Ramesh 98765-43210", "43210"),
        ("987-654-3210", "654"),
        ("+91 98765 43210", "98765"),
        ("+91-9876543210", "9876543210"),
        ("(+91) 9876543210", "9876543210"),
        ("919876543210", "9876543210"),
        ("09876543210", "9876543210"),
        ("9876543210/9876501234", "9876501234"),
        ("9876543210, 9876501234", "9876501234"),
        ("022-23456789", "23456789"),
        ("(022) 2345 6789", "2345 6789"),
        ("+44 20 7946 0958", "7946"),
        ("Contact 98765\u00a043210", "43210"),
        # Bank accounts
        ("Account No: 123456789012", "123456789012"),
        ("A/c No 12345678", "12345678"),
        ("A/c: 1234-567-890123", "890123"),
        ("Example Bank, 50100234567890", "50100234567890"),
        ("Example Bank\n123456789", "123456789"),
        ("Example Bank 1234 5678 9012 3456", "3456"),
        # IFSC
        ("IFSC: ABCD0123456", "ABCD0123456"),
        ("Example Bank ABCD0123456 Pune", "ABCD0123456"),
        ("Example Bank ABCD0EFG123", "ABCD0EFG123"),
        ("scan ABCDO123456", "ABCDO123456"),
        ("ifsc code abcd0123456", "abcd0123456"),
        # PAN
        ("PAN: ABCDE1234F", "ABCDE1234F"),
        ("Proprietor ABCDE1234F", "ABCDE1234F"),
        ("PAN No. ABCDE 1234 F", "1234"),
        # Aadhaar
        ("Aadhaar: 1234 5678 9012", "5678"),
        ("UID 234567890124", "234567890124"),
        ("Ramesh 2345 6789 0124", "6789"),
        ("Ramesh 2345-6789-0124", "6789"),
        ("Ramesh 2345 6789 0125", "6789"),
        # A valid Aadhaar is removed even on a line with an amount.
        ("Ramesh 2345 6789 0124 paid 500.00", "6789"),
        # A document label protects only its own number.
        ("Invoice No: 104 Ramesh 9876543210", "9876543210"),
        ("Invoice No: SF/104, 9876543210", "9876543210"),
        ("Total Rs. 500.00 9876543210", "9876543210"),
    ],
)
def test_private_details_are_removed(text, private):
    cleaned = remove_personal_details(text)
    assert private not in cleaned
    assert HIDDEN in cleaned
    # Nothing is left for a second pass to find.
    assert remove_personal_details(cleaned) == cleaned


@pytest.mark.parametrize(
    "text",
    [
        # Tax expressions
        "CGST@9% 18,000.00  SGST@9% 18,000.00",
        "IGST@18% 1,800.00",
        "CGST @ 9 %  SGST @2.5%  UTGST@9.00%",
        "IGST@Nil  Cess@Zero",
        "GST@18%on 2,00,000.00",
        "10@Rs.250.00  40 Nos@250.00  5 @ Rs. 20",
        # GSTINs, which contain a PAN
        "GSTIN: 27ABCDE1234F1Z5",
        "GSTIN 27 ABCDE1234F 1Z5",
        "GSTIN/UIN: 27PQRST6789K1Z3 State Code: 27",
        # Amounts
        "Total 2,36,000.00",
        "Grand Total ₹98,76,54,321.00",
        "Total 9876543210.00",
        "Total Rs. 9876543210",
        "INR 236000",
        "Taxable 200000.00 Tax 36000.00 Total 236000.00",
        # Table rows: HSN code, quantity, rate, amount
        "Steel bolts M8  73181500  1,000 Nos  120.00  1,20,000.00",
        "Steel bolts 7318 1000 2000 20,00,000.00",
        "Drill bits 6 mm 8207 40 250.00 10,000.00",
        # Document numbers and dates
        "Invoice No: SF/2026/104",
        "Invoice No: 202612000104",
        "Invoice Number 9876543210",
        "Tax Invoice No.\n9876543210",
        "Bill No. 123456789",
        "PO No: 4500012345  Date 05-12-2026",
        "Purchase Order No 4500012345",
        "E-way Bill No: 123456789012",
        "INV-9876543210",
        "Invoice Date: 05-12-2026  Due Date: 04/01/2027",
        "IRN: " + "0123456789abcdef" * 4,
        # Words that look like labels
        "Account services 2026",
        "On account 2026-27",
        "Panel board 100 Nos",
        "Contact cleaner spray 12 Nos 150.00",
        "Pin 411001",
        "Split AC 236000",
    ],
)
def test_invoice_content_is_left_alone(text):
    assert remove_personal_details(text) == text


def test_only_the_private_part_of_a_line_is_removed():
    text = (
        "Phone: 98765 43210   Invoice No: INV-104\n"
        "Mob. No. 9876543210 15-12-2026\n"
        "GSTIN: 27ABCDE1234F1Z5  PAN: ABCDE1234F  CGST@9% 18,000.00\n"
        "Example Bank A/c No: 123456789012 IFSC: ABCD0123456 Total 2,36,000.00"
    )
    assert remove_personal_details(text) == (
        f"Phone: {HIDDEN}   Invoice No: INV-104\n"
        f"Mob. No. {HIDDEN} 15-12-2026\n"
        f"GSTIN: 27ABCDE1234F1Z5  PAN: {HIDDEN}  CGST@9% 18,000.00\n"
        f"Example Bank A/c No: {HIDDEN} IFSC: {HIDDEN} Total 2,36,000.00"
    )


def test_aadhaar_check_digit():
    assert is_aadhaar("234567890124")
    assert not is_aadhaar("234567890125")


@pytest.mark.parametrize("piece", ["a", "a-", "1234-", "12345 ", "a.b", " "])
def test_odd_text_is_not_slow(piece):
    text = (piece * 60_000)[:60_000]
    started = time.perf_counter()
    remove_personal_details(text)
    assert time.perf_counter() - started < 10
