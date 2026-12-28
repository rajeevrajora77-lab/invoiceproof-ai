"""The payment reference is read on the server. Every number here is made up."""

import time

import pytest

from app.ai.redaction import remove_personal_details
from app.processing.pdf_parser import PageText
from app.validation.payment_reference import read_reference


def read(text, original_order=""):
    return read_reference([PageText(1, text, "pdf_text", original_order)])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("UTR No: ABCDN52026121500", "ABCDN52026121500"),
        ("UTR Number 412345678901", "412345678901"),
        ("UTR: 412345678901 Amount: 500.00", "412345678901"),
        ("RRN 412345678901", "412345678901"),
        ("UPI Ref No (RRN): 412345678901", "412345678901"),
        ("UPI transaction ID\n412345678901\nPaid to", "412345678901"),
        ("Transaction Ref. No.: ABC/2026/12345", "ABC/2026/12345"),
        ("Bank Reference Number : 9876543210", "9876543210"),
        ("Cheque No. 123456", "123456"),
        # A UTR is better than the bank's own number.
        ("Transaction ID: T26121500001\nUTR No: ABCDN52026121500", "ABCDN52026121500"),
        ("UTR No: ABCDN52026121500 again UTR ABCDN52026121500", "ABCDN52026121500"),
    ],
)
def test_a_labelled_reference(text, expected):
    field = read(text)
    assert (field.value, field.source_text, field.reasons) == (expected, expected, [])
    assert (field.page_number, field.method, field.confidence) == (1, "pdf_text", None)


@pytest.mark.parametrize(
    "text",
    [
        "412345678901",
        "A/c No: 123456789012",
        "Beneficiary account 123456789012 IFSC: ABCD0123456",
        "Phone: 9876543210",
        "Invoice Ref No: INV-2026-1040",
        "Customer Reference No: 12345678",
        "Transaction ID: 9876543210@okbank",
        "Bank Ref No: ABCD0123456",
        "Transaction ID: 15-12-2026",
        "UTR No: pending",
        # The value below belongs to another column.
        "UTR No   Amount\n12345678  500.00",
        "Payment reference",
    ],
)
def test_anything_else_is_left_for_a_person(text):
    field = read(text)
    assert (field.value, field.reasons) == (None, ["not_found"])


def test_two_references_are_flagged():
    field = read("UTR No: ABCDN52026121500\nUTR No: ABCDN52026121600")
    assert field.value == "ABCDN52026121500"
    assert field.reasons == ["several_references"]


def test_the_ai_text_still_loses_the_reference():
    text = remove_personal_details("UTR No: ABCDN52026121500  UPI Ref No: 412345678901")
    assert "2026121500" not in text and "412345678901" not in text


@pytest.mark.parametrize("piece", ["UTR ", "UTR no", "ref no a-", "a1/", "utr\n", "txn id "])
def test_odd_text_is_not_slow(piece):
    text = (piece * 60_000)[:60_000]
    started = time.perf_counter()
    read(text, text)
    assert time.perf_counter() - started < 5
