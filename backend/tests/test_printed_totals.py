"""Line items against the totals, and dates against their labels.

The layouts are those of the made-up invoices of the stress test. The tests named "missed" repeat
the 11 wrong values that passed without a warning there.
"""

import pytest

from app.processing.pdf_parser import PageText
from app.validation.printed_totals import read_totals
from tests.test_suspicion import check, flagged


def row(description, quantity, rate, amount, page=1) -> dict:
    return {
        "description": description,
        "quantity": quantity,
        "rate": rate,
        "amount": amount,
        "page": page,
    }


SIDE_BY_SIDE = """\
Invoice No: ZFW-1182                                           Date: 09/11/2026
Payment terms: 30 days                                Due Date: 09/12/2026
"""

COLUMNS = """\
PO No                      Invoice No                    Challan No
KT/2026/0457            KT/2026/0475                KT/2026/0547
PO Date                    Invoice Date                  Challan Date              Due Date
03/11/2026                11/12/2026                   10/12/2026                   12/01/2027
"""

SCAN = """\
Tax Invoice No: BE-60815                                          Date: 18-11-2026
PO No; OT-5508                                          Due Date: 18-12-2026
"""

RETURNS = """\
Bill No. ZFW/N/77                                                        Dt. 2nd December 2026
Particulars                          GST       Qty              Rate              Amount
Cable gland brass                    5%       100 Nos          60.10               6,010.00
Returned: cable gland                  5%         -20 Nos           50.00                (1,000.00)
Control panel shell                      18%      2 Nos             6,000.00            12,000.00
                                             Gross                                 17,010.00
                              Less: Trade discount on panels                    (-) 2,000.00
                                              Net value before GST                 15,010.00
                                     C.G.S.T. @ 2.5% on 5,010.00                    125.25
                                      S.G.S.T. @ 2.5% on 5,010.00                    125.25
                                     C.G.S.T. @ 9% on 10,000.00                    900.00
                                      S.G.S.T. @ 9% on 10,000.00                    900.00
                                         Round off                                  -0.50
                                              Net payable                Rs. 17,060.00/-
"""
RETURN_ROWS = [
    row("Cable gland brass", "100 Nos", "60.10", "6,010.00"),
    row("Returned: cable gland", "-20 Nos", "50.00", "(1,000.00)"),
    row("Control panel shell", "2 Nos", "6,000.00", "12,000.00"),
]
RETURN_TOTALS = {"taxable_amount": "15,010.00", "total_amount": "Rs. 17,060.00/-"}


def long_invoice() -> tuple[list[PageText], list[dict], dict]:
    """45 numbered rows on three pages, with page totals and amounts carried forward."""
    pages, rows, total = [], [], 0
    for number in (1, 2, 3):
        lines = ["S.No  Item                Qty        Rate        Amount"]
        if number > 1:
            lines.append(f"      Brought forward                      {total:,}.00")
        page_total = 0
        for index in range(15 * number - 14, 15 * number + 1):
            quantity, amount = index + 4, (index + 4) * 10
            page_total += amount
            rows.append(
                row(f"Hex bolt type {100 + index}", f"{quantity} Nos", "10.00", f"{amount}.00")
                | {"page": number}
            )
            lines.append(
                f"{index}   Hex bolt type {100 + index}   {quantity} Nos   10.00   {amount}.00"
            )
        total += page_total
        lines.append(f"      Page total                      {page_total:,}.00")
        if number == 3:
            lines.append(f"      Taxable Amount                      {total:,}.00")
        pages.append(PageText(number, "\n".join(lines), "pdf_text"))
    return pages, rows, {"taxable_amount": f"{total:,}.00"}


# --- Line items: the missed cases --------------------------------------------


def test_a_right_long_invoice_is_not_flagged():
    pages, rows, totals = long_invoice()
    fields = check(pages, line_items=rows, **totals)
    assert fields["line_items"].reasons == []
    assert fields["taxable_value"].reasons == []


@pytest.mark.parametrize("kept", [slice(1, None), slice(None, 30)])
def test_missed_missing_rows_are_flagged(kept):
    pages, rows, totals = long_invoice()
    items = check(pages, line_items=rows[kept], **totals)["line_items"]
    assert items.reasons == ["line_total_mismatch", "missing_rows"]
    assert len(items.value) == len(rows[kept])


def test_missed_repeated_row_is_flagged_and_kept():
    pages, rows, totals = long_invoice()
    items = check(pages, line_items=[*rows, rows[4]], **totals)["line_items"]
    assert items.reasons == ["duplicate_rows", "line_total_mismatch"]
    assert len(items.value) == 46


def test_a_right_invoice_with_a_return_and_a_discount():
    fields = check(RETURNS, line_items=RETURN_ROWS, **RETURN_TOTALS)
    assert fields["line_items"].reasons == []
    assert [str(line["amount"]) for line in fields["line_items"].value] == [
        "6010.00",
        "-1000.00",
        "12000.00",
    ]
    assert fields["line_items"].value[1]["quantity"] == -20
    assert fields["taxable_value"].reasons == fields["total_amount"].reasons == []
    # Each tax is printed at two rates, so its total is empty. A person has to fill it in.
    for name in ("cgst_amount", "sgst_amount", "tax_amount"):
        assert fields[name].value is None
        assert fields[name].reasons == ["not_found"]
    assert fields["igst_amount"].reasons == []


def test_missed_return_row_is_flagged():
    fields = check(RETURNS, line_items=[RETURN_ROWS[0], RETURN_ROWS[2]], **RETURN_TOTALS)
    assert "line_items" in flagged(fields, "line_total_mismatch")


@pytest.mark.parametrize("name", ["taxable_amount", "total_amount"])
def test_missed_gross_amount_is_flagged_without_a_known_tax(name):
    fields = check(RETURNS, line_items=RETURN_ROWS, **{**RETURN_TOTALS, name: "17,010.00"})
    assert flagged(fields, "total_mismatch") == {"taxable_value", "total_amount"}


# --- Line items: other layouts -----------------------------------------------

TWO_ROWS = [row("Bolts", "10", "50.00", "500.00"), row("Nuts", "5", "100.00", "500.00")]
TABLE = "Bolts    10    50.00    500.00\nNuts    5    100.00    500.00\n"


@pytest.mark.parametrize(
    ("totals", "proposed"),
    [
        ("Taxable 1,000.00", {"taxable_amount": "1,000.00"}),
        ("Discount 10%  100.00\nTaxable 900.00", {"taxable_amount": "900.00"}),
        ("Less: rebate (100.00)\nTaxable 900.00", {"taxable_amount": "900.00"}),
        ("Credit adjustment -100.00\nTaxable 900.00", {"taxable_amount": "900.00"}),
        ("Discount - 100.00\nTaxable 900.00", {"taxable_amount": "900.00"}),
        ("Discount 100.00\nFreight 50.00\nTaxable 950.00", {"taxable_amount": "950.00"}),
        # The discount is shown, but the rows are already net of it.
        ("Discount 100.00\nTaxable 1,000.00", {"taxable_amount": "1,000.00"}),
        # The rows include the tax.
        (
            "Taxable 847.46\nIGST 18% 152.54\nTotal 1,000.00",
            {"taxable_amount": "847.46", "igst_amount": "152.54", "total_amount": "1,000.00"},
        ),
        # Without a printed taxable value, it is the total less the tax.
        (
            "IGST 18% 180.00\nTotal 1,180.00",
            {"igst_amount": "180.00", "total_amount": "1,180.00"},
        ),
    ],
)
def test_rows_that_add_up_are_not_flagged(totals, proposed):
    fields = check(TABLE + totals, line_items=TWO_ROWS, **proposed)
    assert fields["line_items"].reasons == []
    assert flagged(fields, "line_total_mismatch") == flagged(fields, "total_mismatch") == set()


def test_an_unknown_tax_raises_no_sum_errors():
    # Nothing printed says what the tax is, so a difference proves nothing.
    fields = check(TABLE + "Total 1,180.00", line_items=TWO_ROWS, total_amount="1,180.00")
    assert fields["line_items"].reasons == []
    assert fields["total_amount"].reasons == []
    fields = check(
        TABLE + "Taxable 1,000.00\nTotal 1,180.00",
        line_items=TWO_ROWS,
        taxable_amount="1,000.00",
        total_amount="1,180.00",
    )
    assert fields["line_items"].reasons == fields["total_amount"].reasons == []
    assert fields["tax_amount"].reasons == ["not_found"]


def test_a_total_below_the_taxable_value_is_flagged():
    text = "Taxable 1,000.00\nTotal 900.00"
    proposed = {"taxable_amount": "1,000.00", "total_amount": "900.00"}
    assert check(text, **proposed)["total_amount"].reasons == ["total_mismatch"]
    text = "Taxable 1,000.00\nLess advance 100.00\nTotal 900.00"
    assert check(text, **proposed)["total_amount"].reasons == []


def test_a_confirmed_taxable_value_is_not_blamed_for_a_missing_row():
    fields = check(
        TABLE + "Taxable 1,000.00\nIGST 18% 180.00\nTotal 1,180.00",
        line_items=TWO_ROWS[:1],
        taxable_amount="1,000.00",
        igst_amount="180.00",
        total_amount="1,180.00",
    )
    assert flagged(fields, "line_total_mismatch") == {"line_items"}


def test_a_missed_freight_row_is_not_explained_away():
    text = TABLE + "Freight    1    100.00    100.00\nTaxable 1,100.00"
    fields = check(text, line_items=TWO_ROWS, taxable_amount="1,100.00")
    assert "line_items" in flagged(fields, "line_total_mismatch")


def test_a_row_that_is_printed_twice_is_not_a_duplicate():
    line = "Bolts    10    50.00    500.00\n"
    fields = check(
        line * 2 + "Taxable 1,000.00", line_items=[TWO_ROWS[0]] * 2, taxable_amount="1,000.00"
    )
    assert fields["line_items"].reasons == []


def test_a_duplicate_is_found_without_any_totals():
    assert check(TABLE, line_items=[*TWO_ROWS, TWO_ROWS[1]])["line_items"].reasons == [
        "duplicate_rows"
    ]


@pytest.mark.parametrize(
    ("line", "amount", "reasons"),
    [
        ("Bolts  10  50.00  500.00", "500.00", []),
        ("Bolts  10  50.00  10%  450.00", "450.00", []),
        ("Bolts  10  50.00  25.00  475.00", "475.00", []),
        ("Bolts  10  50.00  18%  590.00", "590.00", []),
        ("Bolts  10  50.00  10%  18%  531.00", "531.00", []),
        ("Bolts  10  50.00  (500.00)", "(500.00)", []),
        ("Bolts  10  50.00  10%  480.00", "480.00", ["row_mismatch"]),
        ("Bolts  10  50.00  480.00", "480.00", ["row_mismatch"]),
    ],
)
def test_a_row_discount_or_tax_explains_its_amount(line, amount, reasons):
    fields = check(line, line_items=[row("Bolts", "10", "50.00", amount)])
    assert fields["line_items"].reasons == reasons


def test_a_lost_sign_in_a_row_is_flagged_and_not_restored():
    rows = [RETURN_ROWS[0], row("Returned: cable gland", "-20 Nos", "50.00", "1,000.00")]
    items = check(RETURNS, line_items=rows)["line_items"]
    assert {"negative_sign", "row_mismatch"} <= set(items.reasons)
    assert str(items.value[1]["amount"]) == "1000.00"


def test_a_negative_total_is_kept_and_sent_to_review():
    field = check("Net credit (1,180.00)", total_amount="(1,180.00)")["total_amount"]
    assert str(field.value) == "-1180.00"
    assert field.reasons == ["negative_sign"]


@pytest.mark.parametrize(
    "text",
    ["Discount    -\n500.00", "Discount 500.00 -\nNext", "Discount 500.00 (-)", "Less (-)\n500.00"],
)
def test_a_sign_that_is_split_from_its_amount_is_noticed(text):
    assert "negative_sign" in check(text, total_amount="500.00")["total_amount"].reasons


def test_printed_totals_keep_their_signs_and_order():
    printed = read_totals([PageText(1, RETURNS, "pdf_text")])
    assert [str(amount) for amount in printed.before_tax] == ["-2000.00"]
    assert [str(amount) for amount in printed.after_tax] == ["-0.50"]
    assert [(name, str(amount)) for name, amount in printed.taxes] == [
        ("cgst_amount", "125.25"),
        ("sgst_amount", "125.25"),
        ("cgst_amount", "900.00"),
        ("sgst_amount", "900.00"),
    ]


# --- Dates -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "value"),
    [
        (SIDE_BY_SIDE, "09/12/2026"),
        (COLUMNS, "03/11/2026"),
        (COLUMNS, "10/12/2026"),
        (SCAN, "18-12-2026"),
    ],
)
def test_missed_wrong_invoice_date_is_flagged_and_kept(text, value):
    field = check(text, invoice_date=value)["document_date"]
    assert field.reasons == ["other_date"]
    assert field.value[8:] == value[:2]


@pytest.mark.parametrize(
    "text",
    [
        "Due on 05-12-2026",
        "Payment due date; 05-12-2026",
        "Pay by 05-12-2026",
        "P.O. Dt. 05-12-2026",
        "PO No. 45 dated 05-12-2026",
        "Buyer's Order Date: 05-12-2026",
        "Delivery Date 05-12-2026",
        "Delivery Note Date: 05-12-2026",
        "Date of supply: 05-12-2026",
        "Despatch date: 05-12-2026",
        "E-way bill date: 05-12-2026",
    ],
)
def test_other_dates_are_not_the_invoice_date(text):
    assert check(text, invoice_date="05-12-2026")["document_date"].reasons == ["other_date"]


@pytest.mark.parametrize(
    "text",
    [
        "Invoice Date: 05-12-2026",
        "Bill dt. 05-12-2026",
        "Date of Issue 05-12-2026",
        "Invoice Date & Time: 05-12-2026",
        "Date: 05-12-2026",
        "Invoice No. 104 dated 05-12-2026",
        "PO No: 45          Date: 05-12-2026",
        "Pune, 05-12-2026",
        "Invoice Date: 05-12-2026\nDelivery Date: 05-12-2026",
        "Due Date: 04-01-2027\n05-12-2026",
        "PO Date      Invoice Date\n01-11-2026   05-12-2026",
        "PO Date\nPune office, second floor, near the market 05-12-2026",
    ],
)
def test_a_right_or_unlabelled_invoice_date_is_not_flagged(text):
    assert check(text, invoice_date="05-12-2026")["document_date"].reasons == []


def test_the_due_date_needs_its_own_label():
    for text, value in ((SIDE_BY_SIDE, "09/12/2026"), (COLUMNS, "12/01/2027")):
        assert check(text, due_date=value)["due_date"].reasons == []
    for text, value in ((SIDE_BY_SIDE, "09/11/2026"), (COLUMNS, "11/12/2026")):
        assert check(text, due_date=value)["due_date"].reasons == ["other_date"]
    assert check("Pay within 30 days, 04-01-2027", due_date="04-01-2027")["due_date"].reasons == []


# --- Invoice number ----------------------------------------------------------


def test_missed_po_number_behind_a_misread_colon_is_flagged():
    field = check(SCAN, invoice_number="OT-5508")["invoice_number"]
    assert field.reasons == ["other_document_number"]
    assert check(SCAN, invoice_number="BE-60815")["invoice_number"].reasons == []
