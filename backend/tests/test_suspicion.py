"""Values that are printed on the invoice, but are the wrong ones."""

from decimal import Decimal

import pytest

from app.processing.pdf_parser import PageText, read_pages
from app.schemas.extraction import InvoiceProposal
from app.validation.invoice_fields import check_invoice
from app.validation.suspicion import KnownBuyer
from scripts.make_sample_invoices import INTRA_STATE, make_invoice

SELLER_GSTIN = "27ABCDE1234F1Z5"
BUYER_GSTIN = "27PQRST6789K1Z3"
RIGHT_PARTIES = {
    "seller_name": "Sharma Fasteners Pvt Ltd",
    "seller_gstin": SELLER_GSTIN,
    "buyer_name": "ABC Industries",
    "buyer_gstin": BUYER_GSTIN,
}
SWAPPED_PARTIES = {
    "seller_name": "ABC Industries",
    "seller_gstin": BUYER_GSTIN,
    "buyer_name": "Sharma Fasteners Pvt Ltd",
    "buyer_gstin": SELLER_GSTIN,
}


def check(text, known_buyer=None, line_items=(), **proposed) -> dict:
    pages = [PageText(1, text, "pdf_text")] if isinstance(text, str) else text
    answer = {
        name: {"text": value, "page": 1, "confidence": 0.99} for name, value in proposed.items()
    }
    answer["line_items"] = {"items": list(line_items), "confidence": 0.99}
    fields = check_invoice(
        InvoiceProposal.model_validate(answer), pages, 0.75, Decimal("1.00"), known_buyer
    )
    return {field.name: field for field in fields}


def flagged(fields: dict, reason: str) -> set[str]:
    return {name for name, field in fields.items() if reason in field.reasons}


# --- Seller and buyer --------------------------------------------------------

SAMPLE_PAGES = read_pages(make_invoice(INTRA_STATE), "pdf", None)[0]
LAYOUTS = {
    "letterhead": SAMPLE_PAGES,
    "headings": f"Seller: Sharma Fasteners Pvt Ltd\nGSTIN {SELLER_GSTIN}\n"
    f"Buyer (Bill to): ABC Industries\nGSTIN {BUYER_GSTIN}\nBuyer's Order No: 7",
    "buyer first": f"Billed To\nABC Industries\nGSTIN {BUYER_GSTIN}\n"
    f"Supplier:\nSharma Fasteners Pvt Ltd\nGSTIN {SELLER_GSTIN}",
    "signature": f"Sharma Fasteners Pvt Ltd\nGSTIN {SELLER_GSTIN}\nCustomer Copy\n"
    f"Bill to: ABC Industries\nGSTIN {BUYER_GSTIN}\nFor Sharma Fasteners Pvt Ltd",
}


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_right_parties_are_not_flagged(layout):
    assert flagged(check(LAYOUTS[layout], **RIGHT_PARTIES), "party_swap") == set()


@pytest.mark.parametrize("layout", LAYOUTS)
def test_swapped_parties_are_flagged_and_not_changed(layout):
    fields = check(LAYOUTS[layout], **SWAPPED_PARTIES)
    assert {"seller_name", "seller_gstin", "buyer_gstin"} <= flagged(fields, "party_swap")
    assert {name: fields[name].value for name in SWAPPED_PARTIES} == SWAPPED_PARTIES


def test_columns_of_a_scan_are_not_guessed():
    text = "Seller:                     Bill to:\nSharma Fasteners Pvt Ltd    ABC Industries"
    fields = check(text, seller_name="Sharma Fasteners Pvt Ltd", buyer_name="ABC Industries")
    assert flagged(fields, "party_swap") == set()


def test_the_transaction_buyer_cannot_be_the_seller():
    text = f"ABC INDUSTRIES {BUYER_GSTIN}\nSharma Fasteners Pvt Ltd {SELLER_GSTIN}"
    buyer = KnownBuyer("A.B.C. Industries", BUYER_GSTIN)
    swapped = {**SWAPPED_PARTIES, "seller_name": "ABC INDUSTRIES"}
    assert flagged(check(text, buyer, **swapped), "party_swap") == {"seller_name", "seller_gstin"}
    right = {**RIGHT_PARTIES, "buyer_name": "ABC INDUSTRIES"}
    assert flagged(check(text, buyer, **right), "party_swap") == set()
    assert flagged(check(text, KnownBuyer("Other", None), **swapped), "party_swap") == set()


def test_the_same_party_twice_is_flagged():
    text = f"{SELLER_GSTIN} {BUYER_GSTIN} ABC Industries"
    fields = check(text, seller_gstin=SELLER_GSTIN, buyer_gstin=SELLER_GSTIN.lower())
    assert flagged(fields, "same_party") == {"seller_gstin", "buyer_gstin"}
    assert fields["buyer_gstin"].value == SELLER_GSTIN
    fields = check(text, seller_name="ABC Industries", buyer_name="ABC Industries")
    assert flagged(fields, "same_party") == {"seller_name", "buyer_name"}
    fields = check(text, seller_gstin=SELLER_GSTIN, buyer_gstin=BUYER_GSTIN)
    assert flagged(fields, "same_party") == set()
    assert flagged(check(text, seller_gstin=SELLER_GSTIN), "same_party") == set()


# --- Invoice number ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("PO No: 4500012\nInvoice No: 104", "4500012"),
        ("P.O. Number 4500012  Invoice No: 104", "4500012"),
        ("Buyer's Order No. 4500012", "4500012"),
        ("Purchase Order: 4500012", "4500012"),
        ("Challan No: DC-7   Invoice No: 104", "DC-7"),
        ("Invoice No     PO No        Date\n104            4500012      05-12-2026", "4500012"),
        ("Our ref PO/2026/7", "PO/2026/7"),
    ],
)
def test_another_documents_number_is_flagged(text, number):
    field = check(text, invoice_number=number)["invoice_number"]
    assert field.reasons == ["other_document_number"]
    assert field.value == number


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("PO No: 4500012\nInvoice No: 104", "104"),
        ("PO No: 4500012  Invoice No: 104", "104"),
        ("Tax Invoice # SF/2026/104", "SF/2026/104"),
        ("Bill No. 104", "104"),
        ("Invoice No     PO No        Date\n104            4500012      05-12-2026", "104"),
        ("Invoice No: PO-104", "PO-104"),
        ("Invoice No: 104\nPO No: 104", "104"),
        ("Ref 104", "104"),
        ("Invoice No: POLY-104", "POLY-104"),
    ],
)
def test_an_invoice_number_is_not_flagged(text, number):
    assert check(text, invoice_number=number)["invoice_number"].reasons == []


# --- Minus signs -------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Total -500.00",
        "Total: - 500.00",
        "Total      - 500.00",
        "Total \u2212500.00",
        "Total -Rs. 500.00",
        "Total Rs. -500.00",
        "Total \u20b9 - 500.00",
        "Total (500.00)",
        "Total (Rs. 500.00)",
        "Total (-) 500.00",
        "Total 500.00-",
        "Total 500.00 Cr",
    ],
)
def test_a_dropped_minus_sign_is_flagged(text):
    field = check(text, total_amount="500.00")["total_amount"]
    assert "negative_sign" in field.reasons
    assert field.value == Decimal("500.00")


@pytest.mark.parametrize(
    "text",
    [
        "Total 500.00",
        "Total - 500.00",
        "Total Rs. 500.00/-",
        "Total: 500.00",
        "Total 500.00 credit terms",
        "Total (INR) 500.00",
        "Round off -0.40\nTotal 500.00",
        "(incl. tax) 500.00 (five hundred)",
    ],
)
def test_a_positive_amount_is_not_flagged(text):
    assert check(text, total_amount="500.00")["total_amount"].reasons == []


# --- Percentages -------------------------------------------------------------


@pytest.mark.parametrize("text", ["CGST 9% 18,000.00", "CGST @ 9 % 18,000.00", "CGST 9 percent"])
def test_a_percentage_taken_as_an_amount_is_flagged(text):
    field = check(text, cgst_amount="9")["cgst_amount"]
    assert field.reasons == ["percentage"]
    assert field.value == Decimal("9.00")


def test_a_rate_without_a_percent_sign_is_flagged():
    text = "Taxable 2,00,000.00 CGST 9 18,000.00 SGST 9 18,000.00"
    fields = check(text, taxable_amount="2,00,000.00", cgst_amount="9", sgst_amount="9")
    assert flagged(fields, "percentage") == {"cgst_amount", "sgst_amount"}
    # A suspicious part is not added up into a tax total.
    assert fields["tax_amount"].value is None


def test_a_real_amount_that_equals_a_rate_is_not_flagged():
    text = "Taxable 100.00 CGST 9.00% 9.00 SGST 9.00% 9.00 Total 118.00"
    fields = check(
        text,
        taxable_amount="100.00",
        cgst_amount="9.00",
        sgst_amount="9.00",
        total_amount="118.00",
    )
    assert flagged(fields, "percentage") == set()
    assert fields["tax_amount"].value == Decimal("18.00")
    fields = check("50.00 9.00", taxable_amount="50.00", cgst_amount="9.00")
    assert flagged(fields, "percentage") == set()


def test_line_items_are_checked_too():
    row = {"description": "Bolts", "quantity": "10", "rate": "18", "amount": "500.00", "page": 1}
    fields = check("Bolts 10 18% -500.00", line_items=[row])
    assert {"negative_sign", "percentage"} <= set(fields["line_items"].reasons)
    assert fields["line_items"].value[0]["amount"] == Decimal("500.00")
    row["rate"] = "50.00"
    fields = check("Bolts 10 @ 50.00 500.00 18%", line_items=[row])
    assert fields["line_items"].reasons == []
