"""The matching rules on their own: no database and no AI."""

from decimal import Decimal

import pytest

from app.schemas.matching import DiscrepancyType, Outcome, Severity
from app.validation import line_pairing
from app.validation.matching import Buyer, Document, State, Value, run_checks

SELLER_GSTIN = "27ABCDE1234F1Z5"
BUYER_GSTIN = "27PQRST6789K1Z3"
REQUIRED = ["purchase_order", "invoice", "delivery_challan"]


def row(description="Steel bolts M8", quantity="100", rate="1000", amount="100000") -> dict:
    def number(text):
        return None if text is None else Decimal(text)

    return {
        "description": description,
        "quantity": number(quantity),
        "rate": number(rate),
        "amount": number(amount),
        "page_number": 1,
    }


COMMON = {
    "seller_name": "Sharma Fasteners Pvt Ltd",
    "seller_gstin": SELLER_GSTIN,
    "buyer_name": "ABC Industries",
    "buyer_gstin": BUYER_GSTIN,
    "po_number": "PO-2026-045",
}
AMOUNTS = {
    "taxable_value": Decimal("100000"),
    "cgst_amount": Decimal("9000"),
    "sgst_amount": Decimal("9000"),
    "igst_amount": None,
    "tax_amount": Decimal("18000"),
    "total_amount": Decimal("118000"),
}


def document(category, values, problem=None, content=None, **changes) -> Document:
    """Build a document. A change is a plain value, or a Value to set its state."""
    fields = {
        name: value if isinstance(value, Value) else Value(value, State.REVIEWED, 1)
        for name, value in {**values, **changes}.items()
    }
    name = f"{category}.pdf"
    return Document(content or category, category, name, content or category, fields, problem)


def order(**changes):
    values = {**COMMON, **AMOUNTS, "document_date": "2026-11-20", "line_items": [row()]}
    return document("purchase_order", values, **changes)


def invoice(**changes):
    values = {
        **COMMON,
        **AMOUNTS,
        "invoice_number": "INV-104",
        "document_date": "2026-12-05",
        "due_date": "2027-01-04",
        "line_items": [row()],
    }
    return document("invoice", values, **changes)


def challan(**changes):
    values = {
        **COMMON,
        "challan_number": "DC-88",
        "invoice_number": "INV-104",
        "document_date": "2026-12-05",
        "delivery_date": None,
        "line_items": [row(rate=None, amount=None)],
    }
    return document("delivery_challan", values, **changes)


BUYER = Buyer("ABC Industries", BUYER_GSTIN)


def check_all(*documents, required=REQUIRED, buyer=BUYER):
    return run_checks(list(documents), required, buyer, Decimal("1.00"))


def problems(*documents, **options) -> dict:
    """Return the outcome and severity of every check that a person has to act on, by rule."""
    checks = check_all(*documents, **options).checks
    return {
        item.rule_code: (item.outcome.value, item.severity.value)
        for item in checks
        if item.discrepancy_type
    }


def only(rule, *documents):
    [check] = [item for item in check_all(*documents).checks if item.rule_code == rule]
    return check


HIGH, MEDIUM, LOW = (("conflicting", level) for level in ("high", "medium", "low"))


def test_a_pack_that_agrees_has_only_matching_checks():
    result = check_all(order(), invoice(), challan())
    assert {item.outcome for item in result.checks} == {Outcome.MATCHING}
    assert all(item.is_reviewed and item.explanation for item in result.checks)
    assert len({item.key for item in result.checks}) == len(result.checks)
    assert result.invoice_total == Decimal("118000")


def test_an_unreviewed_value_matches_but_is_marked():
    total = Value(Decimal("118000"), State.UNREVIEWED, 1)
    check = only("PO_INV_TOTAL_MISMATCH", order(), invoice(total_amount=total))
    assert (check.outcome, check.is_reviewed) == (Outcome.MATCHING, False)


@pytest.mark.parametrize(
    ("ordered", "billed", "expected"),
    [
        ("100", "120", HIGH),
        ("100", "80", MEDIUM),
        ("100", "100.00", None),
        ("100", "100.001", HIGH),
    ],
)
def test_billed_quantity(ordered, billed, expected):
    found = problems(
        order(line_items=[row(quantity=ordered)]), invoice(line_items=[row(quantity=billed)])
    )
    assert found.get("PO_INV_QTY_MISMATCH") == expected


def test_the_explanation_names_both_quantities():
    check = only("PO_INV_QTY_MISMATCH", order(), invoice(line_items=[row(quantity="120")]))
    assert check.explanation == (
        'Invoice quantity (120) of "Steel bolts M8" exceeds purchase order quantity (100) by 20.'
    )
    assert [(item["label"], item["value"]) for item in check.values] == [
        ("PO quantity", "100"),
        ("Invoice quantity", "120"),
    ]
    assert check.discrepancy_type is DiscrepancyType.MISMATCH


@pytest.mark.parametrize(("delivered", "expected"), [("80", HIGH), ("120", MEDIUM), ("100", None)])
def test_delivered_quantity(delivered, expected):
    found = problems(order(), invoice(), challan(line_items=[row(quantity=delivered)]))
    assert found.get("INV_DC_QTY_MISMATCH") == expected


def test_part_deliveries_are_added_up():
    first = challan(content="a", line_items=[row(quantity="60")])
    second = challan(content="b", challan_number="DC-89", line_items=[row(quantity="40")])
    assert problems(order(), invoice(), first, second) == {}


def test_two_files_with_one_challan_number_are_not_added_up():
    parts = [challan(content=name, line_items=[row(quantity="50")]) for name in "ab"]
    found = problems(order(), invoice(), *parts)
    assert found == {"SAME_CHALLAN_NUMBER": ("uncertain", "high")}


def test_an_unread_challan_leaves_the_delivery_open():
    found = check_all(order(), invoice(), challan(), challan(content="b", problem="Not read."))
    [items] = [item for item in found.checks if item.rule_code == "INV_DC_ITEMS"]
    assert items.outcome is Outcome.UNCERTAIN
    assert not [item for item in found.checks if item.rule_code == "INV_DC_QTY_MISMATCH"]


@pytest.mark.parametrize(
    ("rate", "expected"), [("1000.01", None), ("1000.02", HIGH), ("990", HIGH), (None, None)]
)
def test_unit_price(rate, expected):
    found = problems(order(), invoice(line_items=[row(rate=rate)]))
    assert found.get("PO_INV_RATE_MISMATCH") == expected


@pytest.mark.parametrize(
    ("total", "expected"), [("118001.00", None), ("118001.01", HIGH), ("117998", HIGH)]
)
def test_total_tolerance(total, expected):
    found = problems(order(), invoice(total_amount=Decimal(total)))
    assert found.get("PO_INV_TOTAL_MISMATCH") == expected
    assert found.get("TOTAL_ARITHMETIC") == expected


def test_a_total_that_an_item_explains_is_medium():
    changed = invoice(
        line_items=[row(quantity="120", amount="120000")],
        taxable_value=Decimal("120000"),
        cgst_amount=Decimal("10800"),
        sgst_amount=Decimal("10800"),
        total_amount=Decimal("141600"),
    )
    assert problems(order(), changed) | {"MISSING_DOCUMENT": None} == {
        "MISSING_DOCUMENT": None,
        "PO_INV_QTY_MISMATCH": HIGH,
        "PO_INV_TAXABLE_MISMATCH": MEDIUM,
        "PO_INV_TAX_MISMATCH": MEDIUM,
        "PO_INV_TOTAL_MISMATCH": MEDIUM,
    }


def test_a_po_total_before_tax_is_compared_with_the_taxable_value():
    none = dict.fromkeys(("taxable_value", "cgst_amount", "sgst_amount", "tax_amount"))
    net = order(**none, total_amount=Decimal("100000"))
    assert problems(net, invoice(), challan()) == {}
    wrong = order(**none, total_amount=Decimal("90000"))
    assert problems(wrong, invoice(), challan()) == {"PO_INV_TOTAL_MISMATCH": HIGH}


def test_corrected_tax_parts_replace_the_computed_tax():
    tax = Value(Decimal("18000"), State.UNREVIEWED, 1, is_computed=True)
    cgst = Value(Decimal("8000"), State.REVIEWED, 1, is_corrected=True)
    found = problems(order(), invoice(tax_amount=tax, cgst_amount=cgst), challan())
    assert found == {"TOTAL_ARITHMETIC": HIGH, "PO_INV_TAX_MISMATCH": HIGH}


@pytest.mark.parametrize(
    ("amount", "expected"), [("100001", None), ("100500", HIGH), ("95000", MEDIUM)]
)
def test_rows_are_worked_out_again_after_a_correction(amount, expected):
    rows = [row(amount=amount)]
    corrected = Value(rows, State.REVIEWED, 1, is_corrected=True)
    assert problems(order(), invoice(line_items=corrected)).get("ROW_ARITHMETIC") == expected
    # The extraction allowed for a printed discount, so its own rows are not judged again.
    assert "ROW_ARITHMETIC" not in problems(order(), invoice(line_items=rows))


@pytest.mark.parametrize("number", ["PO-2026-045", "po 2026/045", "PO2026045"])
def test_the_same_number_can_be_written_differently(number):
    assert "PO_INV_NUMBER" not in problems(order(), invoice(po_number=number))


def test_wrong_references():
    found = problems(
        order(), invoice(po_number="PO-2026-054"), challan(invoice_number="INV-140", po_number="X1")
    )
    assert found == {"PO_INV_NUMBER": HIGH, "INV_DC_NUMBER": HIGH, "PO_DC_NUMBER": HIGH}


def test_a_reference_that_is_not_printed_is_missing_and_not_a_problem():
    check = only("PO_INV_NUMBER", order(), invoice(po_number=None))
    assert (check.outcome, check.discrepancy_type) == (Outcome.MISSING, None)


def test_an_old_extraction_without_a_po_number_asks_for_a_new_one():
    old = invoice()
    del old.fields["po_number"]
    check = only("PO_INV_NUMBER", order(), old)
    assert check.outcome is Outcome.UNCERTAIN
    assert "Extract the document again" in check.explanation


@pytest.mark.parametrize(
    ("name", "gstin", "expected"),
    [
        ("M/s. Sharma Fasteners Private Limited", SELLER_GSTIN, None),
        ("Sharma Traders", SELLER_GSTIN, ("uncertain", "low")),
        ("Sharma Fasteners Pvt Ltd", "27ZZZZZ1234F1Z5", HIGH),
        ("Sharma Traders", None, ("uncertain", "medium")),
        ("SHARMA FASTENERS PVT. LTD.", None, None),
    ],
)
def test_sellers(name, gstin, expected):
    found = problems(order(), invoice(seller_name=name, seller_gstin=gstin))
    assert found.get("PO_INV_SELLER") == expected


def test_the_buyer_is_compared_with_the_transaction():
    other = Buyer("XYZ Traders", "27XYZXY6789K1Z3")
    assert problems(order(), invoice(), challan(), buyer=other) == {"TRANSACTION_BUYER": HIGH}


@pytest.mark.parametrize(
    ("ordered", "expected"), [("2026-12-05", None), ("2026-12-06", MEDIUM), (None, None)]
)
def test_a_po_must_not_be_later_than_the_invoice(ordered, expected):
    assert problems(order(document_date=ordered), invoice()).get("PO_DATE_ORDER") == expected


def test_a_challan_after_the_invoice_is_not_flagged():
    assert problems(order(), invoice(), challan(document_date="2026-12-20")) == {}


def test_items_on_one_document_only():
    extra = [row(), row("Copper wire")]
    assert problems(order(), invoice(line_items=extra), challan()) == {
        "PO_INV_ITEM_NOT_ORDERED": HIGH,
        "INV_DC_ITEM_NOT_DELIVERED": HIGH,
    }
    assert problems(order(line_items=extra), invoice(), challan(line_items=extra)) == {
        "PO_INV_ITEM_NOT_BILLED": MEDIUM,
        "INV_DC_ITEM_NOT_BILLED": MEDIUM,
    }


def test_a_similar_description_is_never_counted_as_matching():
    result = check_all(order(), invoice(line_items=[row("Steel bolts M8 zinc plated")]))
    [check] = [item for item in result.checks if item.rule_code == "PO_INV_ITEM_UNCLEAR"]
    assert (check.outcome, check.severity) == (Outcome.UNCERTAIN, Severity.MEDIUM)
    assert "may be the same item" in check.explanation
    assert not [item for item in result.checks if item.rule_code == "PO_INV_QTY_MISMATCH"]


def test_a_missing_quantity_is_uncertain():
    found = problems(order(), invoice(line_items=[row(quantity=None)]))
    assert found["PO_INV_QTY_MISMATCH"] == ("uncertain", "medium")


@pytest.mark.parametrize("field", ["total_amount", "line_items", "po_number", "seller_gstin"])
def test_a_value_that_needs_review_never_matches(field):
    value = invoice().fields[field].value
    doubtful = invoice(**{field: Value(value, State.DOUBTFUL, 1)})
    result = check_all(order(), doubtful, challan())
    clean = {item.key for item in check_all(order(), invoice(), challan()).checks}
    matching = {item.key for item in result.checks if item.outcome is Outcome.MATCHING}
    assert matching < clean
    assert "FIELDS_NEED_REVIEW" in {item.rule_code for item in result.checks}
    assert (result.invoice_total is None) == (field == "total_amount")


def test_a_doubtful_due_date_is_not_a_matching_problem():
    late = Value("2027-01-04", State.DOUBTFUL, 1)
    assert problems(order(), invoice(due_date=late), challan()) == {}


def test_missing_documents():
    assert problems(invoice()) == {"MISSING_DOCUMENT": ("missing", "high")}
    assert [item.subject for item in check_all(invoice()).checks if item.discrepancy_type] == [
        "purchase_order",
        "delivery_challan",
    ]
    assert problems(invoice(), required=["invoice"]) == {}


def test_a_copy_is_counted_once():
    copies = [
        Document(name, "delivery_challan", name, "same", challan().fields) for name in ("a", "b")
    ]
    assert problems(order(), invoice(), *copies) == {"DUPLICATE_FILE": ("duplicate", "medium")}


def test_two_different_invoices_are_not_compared():
    result = check_all(order(), invoice(content="a"), invoice(content="b"), challan())
    rules = {item.rule_code for item in result.checks}
    assert "SEVERAL_INVOICES" in rules
    assert not [rule for rule in rules if rule.startswith(("PO_INV", "INV_DC"))]
    assert result.invoice_total is None


def test_a_document_that_was_not_read_is_uncertain():
    found = problems(order(problem="Extract the fields first."), invoice(), challan())
    assert found == {"DOCUMENT_NOT_READ": ("uncertain", "medium")}


# --- Pairing -----------------------------------------------------------------


def pair(left: list[str], right: list[str]):
    sides = [line_pairing.add_up({1: [row(name) for name in names]}) for names in (left, right)]
    result = line_pairing.pair(*sides)

    def names(items):
        return [item.description for item in items]

    return {
        "exact": [(a.description, b.description) for a, b in result.exact],
        "similar": [(a.description, b.description) for a, b in result.similar],
        "unclear": [(item.description, sorted(names(others))) for item, others in result.unclear],
        "left": names(result.only_left),
        "right": names(result.only_right),
    }


NOTHING = {"exact": [], "similar": [], "unclear": [], "left": [], "right": []}


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        (["Hex Nuts, M8"], ["hex nuts  m8"], {"exact": [("Hex Nuts, M8", "hex nuts  m8")]}),
        (["Steel bolt M8"], ["Steel bolts M8"], {"similar": [("Steel bolt M8", "Steel bolts M8")]}),
        # Another size is another item.
        (["Bolts M8"], ["Bolts M10"], {"left": ["Bolts M8"], "right": ["Bolts M10"]}),
        (["Wire 2.5 mm"], ["Wire 25 mm"], {"left": ["Wire 2.5 mm"], "right": ["Wire 25 mm"]}),
        (["Copper wire"], ["Steel pipe"], {"left": ["Copper wire"], "right": ["Steel pipe"]}),
        # Two equally good candidates: nothing is chosen.
        (
            ["Steel bolts"],
            ["Steel bolts red", "Steel bolts blue"],
            {"unclear": [("Steel bolts", ["Steel bolts blue", "Steel bolts red"])]},
        ),
        ([None], ["Steel bolts"], {"left": [""], "right": ["Steel bolts"]}),
        ([None], [None], {"left": [""], "right": [""]}),
    ],
)  # fmt: skip
def test_pairing(left, right, expected):
    assert pair(left, right) == {**NOTHING, **expected}


def test_repeated_rows_are_added_up():
    [item] = line_pairing.add_up({1: [row(quantity="60")], 2: [row(quantity="40", rate="900")]})
    assert item.quantity == 100
    assert item.by_document == {1: 60, 2: 40}
    assert item.rates == {Decimal("1000"), Decimal("900")}
