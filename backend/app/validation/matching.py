"""Compares the documents of one transaction (WF-009). Pure Python: no AI and no database.

A value that still needs review never counts as matching, even when it is equal.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from enum import IntEnum
from itertools import combinations
from typing import Any

from app.schemas.document import DocumentCategory
from app.schemas.matching import DiscrepancyType, Outcome, Severity
from app.validation import line_pairing
from app.validation.line_pairing import Item

RATE_TOLERANCE = Decimal("0.01")
PO = DocumentCategory.PURCHASE_ORDER.value
INVOICE = DocumentCategory.INVOICE.value
CHALLAN = DocumentCategory.DELIVERY_CHALLAN.value
PAYMENT = DocumentCategory.PAYMENT_PROOF.value
NAMES = {
    PO: "purchase order",
    INVOICE: "invoice",
    CHALLAN: "delivery challan",
    "contract": "contract",
    "acceptance_record": "acceptance record",
    PAYMENT: "payment proof",
    "other": "document",
}
# Fields that no check uses. A doubt about them is shown with the document only.
UNUSED_FIELDS = {"due_date", "payment_method"}
FIELD_LABELS = {
    "document_date": "Document date",
    "po_number": "PO number",
    "seller_gstin": "Seller GSTIN",
    "buyer_gstin": "Buyer GSTIN",
    "cgst_amount": "CGST",
    "sgst_amount": "SGST",
    "igst_amount": "IGST",
}


class State(IntEnum):
    """How far a value can be trusted, from best to worst."""

    REVIEWED = 0
    UNREVIEWED = 1
    DOUBTFUL = 2
    # The document was extracted before this field existed.
    NOT_READ = 3


@dataclass(frozen=True)
class Value:
    value: Any = None
    state: State = State.NOT_READ
    page_number: int | None = None
    is_corrected: bool = False
    is_computed: bool = False
    has_row_mismatch: bool = False


@dataclass(frozen=True)
class Document:
    id: Any
    category: str
    name: str
    sha256_hash: str
    fields: dict[str, Value]
    # Why the document cannot be compared, or null if it can.
    problem: str | None = None

    def get(self, name: str) -> Value:
        return self.fields.get(name, Value())


@dataclass(frozen=True)
class Buyer:
    name: str
    gstin: str | None


@dataclass
class Check:
    rule_code: str
    subject: str
    label: str
    outcome: Outcome
    explanation: str
    values: list[dict] = field(default_factory=list)
    is_reviewed: bool = True
    # Set when a person has to act on it. Then it becomes a discrepancy.
    discrepancy_type: DiscrepancyType | None = None
    severity: Severity | None = None
    documents: list[Any] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.rule_code}:{self.subject}"


@dataclass
class Result:
    checks: list[Check]
    # Null when the amount is not known for certain.
    invoice_total: Decimal | None
    total_paid: Decimal | None = None
    balance_due: Decimal | None = None


def run_checks(
    documents: list[Document], required: Iterable[str], buyer: Buyer, tolerance: Decimal
) -> Result:
    """Run every check. The documents are expected in the order of their upload."""
    checks, unique = _duplicates(documents)
    by_category = defaultdict(list)
    for document in unique:
        by_category[document.category].append(document)
    checks += _missing_documents(by_category, required)

    comparable = [item for item in unique if item.category in (PO, INVOICE, CHALLAN, PAYMENT)]
    for document in comparable:
        checks += _document_checks(document, buyer, tolerance)

    order = _only_one(by_category[PO], checks)
    invoice = _only_one(by_category[INVOICE], checks)
    challans = by_category[CHALLAN]
    if order and invoice:
        checks += _order_and_invoice(order, invoice, tolerance)
    for challan in (item for item in challans if item.problem is None):
        checks += _challan_references(challan, order, invoice)
    if invoice and challans:
        checks += _invoice_and_challans(invoice, challans)

    total = invoice.get("total_amount") if invoice else Value()
    result = Result(checks, total.value if total.state <= State.UNREVIEWED else None)
    if invoice:
        _invoice_and_payments(result, invoice, by_category[PAYMENT], tolerance)
    return result


# --- Which documents can be compared -----------------------------------------


def _duplicates(documents: list[Document]) -> tuple[list[Document], list[Check]]:
    copies = defaultdict(list)
    for document in documents:
        copies[document.sha256_hash].append(document)
    checks = []
    unique = []
    for content_hash, group in copies.items():
        if len(group) > 1:
            names = ", ".join(document.name for document in group)
            checks.append(
                Check(
                    "DUPLICATE_FILE",
                    content_hash,
                    "Duplicate file",
                    Outcome.DUPLICATE,
                    f"The same file was uploaded {len(group)} times: {names}. "
                    "It is counted once for each category.",
                    [_shown("File", document, document.name) for document in group],
                    discrepancy_type=DiscrepancyType.DUPLICATE,
                    severity=Severity.MEDIUM,
                    documents=[document.id for document in group],
                )
            )
        by_category = defaultdict(list)
        for document in group:
            by_category[document.category].append(document)
        # Keep the copy that was extracted, or else the first one.
        for same in by_category.values():
            unique.append(min(same, key=lambda document: document.problem is not None))
    order = {document.id: index for index, document in enumerate(documents)}
    return checks, sorted(unique, key=lambda document: order[document.id])


def _missing_documents(by_category: dict, required: Iterable[str]) -> list[Check]:
    return [
        Check(
            "MISSING_DOCUMENT",
            category,
            f"{_title(category)} uploaded",
            Outcome.MISSING,
            f"No {NAMES[category]} was uploaded, so nothing can be compared with it.",
            discrepancy_type=DiscrepancyType.MISSING,
            severity=Severity.HIGH,
        )
        for category in required
        if not by_category[category]
    ]


def _only_one(documents: list[Document], checks: list[Check]) -> Document | None:
    """Return the one document that can be compared. Nothing is chosen among several."""
    if len(documents) > 1:
        category = documents[0].category
        checks.append(
            Check(
                f"SEVERAL_{category.upper()}S",
                "all",
                f"One {NAMES[category]}",
                Outcome.UNCERTAIN,
                f"There are {len(documents)} different {NAMES[category]}s, so none was compared. "
                "Keep the right one and change the category of the others.",
                [_shown("File", document, document.name) for document in documents],
                discrepancy_type=DiscrepancyType.LOW_CONFIDENCE,
                severity=Severity.HIGH,
                documents=[document.id for document in documents],
            )
        )
        return None
    if not documents or documents[0].problem:
        return None
    return documents[0]


# --- One document on its own -------------------------------------------------


def _document_checks(document: Document, buyer: Buyer, tolerance: Decimal) -> list[Check]:
    subject = str(document.id)
    if document.problem:
        return [
            Check(
                "DOCUMENT_NOT_READ",
                subject,
                f"{document.name} can be compared",
                Outcome.UNCERTAIN,
                document.problem,
                [_shown("File", document, document.name)],
                discrepancy_type=DiscrepancyType.LOW_CONFIDENCE,
                severity=Severity.MEDIUM,
                documents=[document.id],
            )
        ]
    checks = []
    doubtful = {
        name: value
        for name, value in document.fields.items()
        if value.state is State.DOUBTFUL and name not in UNUSED_FIELDS
    }
    if doubtful:
        labels = [_field_label(name) for name in doubtful]
        checks.append(
            Check(
                "FIELDS_NEED_REVIEW",
                subject,
                f"Fields of {document.name}",
                Outcome.UNCERTAIN,
                f"Confirm or correct these fields of {document.name} first: "
                f"{', '.join(labels)}. Until then they are not counted as matching.",
                [
                    _shown(label, document, value.value, value.page_number)
                    for label, value in zip(labels, doubtful.values(), strict=True)
                ],
                is_reviewed=False,
                discrepancy_type=DiscrepancyType.LOW_CONFIDENCE,
                severity=Severity.MEDIUM,
                documents=[document.id],
            )
        )
    if document.category == PAYMENT:
        return checks
    known = {
        "buyer_name": Value(buyer.name, State.REVIEWED),
        "buyer_gstin": Value(buyer.gstin, State.REVIEWED),
    }
    checks.append(
        _party(
            "TRANSACTION_BUYER",
            subject,
            "buyer",
            (document, document.fields),
            (None, known),
        )
    )
    if document.category != CHALLAN:
        checks += [_rows_add_up(document, tolerance), _total_adds_up(document, tolerance)]
    return checks


def _rows_add_up(document: Document, tolerance: Decimal) -> Check:
    rows = document.get("line_items")
    label = f"Quantity × price on the {NAMES[document.category]}"
    check = _new("ROW_ARITHMETIC", str(document.id), label, [document], [rows])
    if _is_open(check, [rows]):
        return check
    # The extraction allowed for a discount or tax printed on the row. It only has to be worked
    # out again when a person changed the rows, or accepted rows that did not add up.
    wrong = []
    if rows.is_corrected or rows.has_row_mismatch:
        for number, row in enumerate(rows.value, start=1):
            if None in (row["quantity"], row["rate"], row["amount"]):
                continue
            product = row["quantity"] * row["rate"]
            if abs(product - row["amount"]) > tolerance:
                wrong.append((number, row, product))
    if not wrong:
        check.explanation = "Every row with a quantity, price and amount adds up."
        return check
    check.values = [
        _shown(f"Row {number} amount", document, row["amount"], row["page_number"], "money")
        for number, row, _ in wrong
    ]
    details = "; ".join(
        f"row {number}: {_number(row['quantity'])} × {_money(row['rate'])} is {_money(product)}, "
        f"not {_money(row['amount'])}"
        for number, row, product in wrong
    )
    # An amount below the product can come from a discount.
    too_high = any(abs(row["amount"]) > abs(product) for _, row, product in wrong)
    hint = "" if too_high else " If a discount explains it, dismiss this with a note."
    return _conflict(
        check,
        DiscrepancyType.ARITHMETIC_ERROR,
        Severity.HIGH if too_high else Severity.MEDIUM,
        f"On {document.name}, {details}.{hint}",
    )


def _total_adds_up(document: Document, tolerance: Decimal) -> Check:
    taxable, tax, total = (
        document.get("taxable_value"),
        tax_of(document),
        document.get("total_amount"),
    )
    label = f"Taxable value + tax on the {NAMES[document.category]}"
    check = _new("TOTAL_ARITHMETIC", str(document.id), label, [document], [taxable, tax, total])
    check.values = [
        _shown("Taxable value", document, taxable.value, taxable.page_number, "money"),
        _shown("Tax", document, tax.value, tax.page_number, "money"),
        _shown("Total", document, total.value, total.page_number, "money"),
    ]
    if _is_open(check, [taxable, tax, total]):
        return check
    expected = taxable.value + tax.value
    if abs(expected - total.value) <= tolerance:
        check.explanation = "Taxable value and tax add up to the total."
        return check
    return _conflict(
        check,
        DiscrepancyType.ARITHMETIC_ERROR,
        Severity.HIGH,
        f"On {document.name}, taxable value and tax add up to {_money(expected)}, "
        f"but the total is {_money(total.value)}.",
    )


def tax_of(document: Document) -> Value:
    """Return the tax from the current CGST and SGST, or IGST, so that corrections count."""
    printed = document.get("tax_amount")
    if printed.is_corrected:
        return printed
    cgst, sgst, igst = (
        document.get(name) for name in ("cgst_amount", "sgst_amount", "igst_amount")
    )
    if cgst.value is not None and sgst.value is not None and not igst.value:
        parts = [cgst, sgst]
    elif igst.value is not None and not cgst.value and not sgst.value:
        parts = [igst]
    elif printed.is_computed:
        # It was added up from taxes that a person has changed since.
        return Value(None, State.DOUBTFUL)
    else:
        return printed
    return Value(
        sum(part.value for part in parts),
        max(part.state for part in parts),
        parts[0].page_number,
        is_computed=True,
    )


# --- Purchase order and invoice ----------------------------------------------


def _order_and_invoice(order: Document, invoice: Document, tolerance: Decimal) -> list[Check]:
    checks = [
        _reference("PO_INV_NUMBER", "PO number", order, invoice, "po_number", "po_number"),
        _party("PO_INV_SELLER", "all", "seller", (order, order.fields), (invoice, invoice.fields)),
        _party("PO_INV_BUYER", "all", "buyer", (order, order.fields), (invoice, invoice.fields)),
    ]
    lines = _order_lines(order, invoice)
    line_differs = any(check.outcome is Outcome.CONFLICTING for check in lines)
    checks += lines
    checks += _amounts(order, invoice, tolerance, line_differs)
    checks.append(_date_order(order, invoice))
    return checks


def _order_lines(order: Document, invoice: Document) -> list[Check]:
    compared = _compare_lines("PO_INV", "Items of the PO and invoice", [order], [invoice])
    if isinstance(compared, Check):
        return [compared]
    pairing, make = compared
    checks = _unclear_items("PO_INV", pairing, make)
    for ordered, billed in pairing.exact:
        checks.append(_billed_quantity(make, ordered, billed))
        checks.append(_rate(make, order, invoice, ordered, billed))
    for item in pairing.only_right:
        check = make("PO_INV_ITEM_NOT_ORDERED", item, "On the PO", None, item)
        checks.append(
            _conflict(
                check,
                DiscrepancyType.MISMATCH,
                Severity.HIGH,
                f"{_quoted(item)} is on the invoice but not on the purchase order.",
            )
        )
    for item in pairing.only_left:
        check = make("PO_INV_ITEM_NOT_BILLED", item, "On the invoice", item, None)
        checks.append(
            _conflict(
                check,
                DiscrepancyType.MISMATCH,
                Severity.MEDIUM,
                f"{_quoted(item)} was ordered but is not on the invoice. This can be part billing.",
            )
        )
    return checks


def _billed_quantity(make: "_ItemChecks", ordered: Item, billed: Item) -> Check:
    check = make("PO_INV_QTY_MISMATCH", ordered, "Quantity", ordered, billed)
    if None in (ordered.quantity, billed.quantity):
        return _unreadable_quantity(check, ordered)
    difference = billed.quantity - ordered.quantity
    if not difference:
        check.explanation = f"The quantity of {_quoted(ordered)} is equal. Units are not compared."
        return check
    word = "exceeds" if difference > 0 else "is below"
    text = (
        f"Invoice quantity ({_number(billed.quantity)}) of {_quoted(ordered)} {word} "
        f"purchase order quantity ({_number(ordered.quantity)}) by {_number(abs(difference))}."
    )
    if difference < 0:
        text += " This can be part billing."
    return _conflict(
        check,
        DiscrepancyType.MISMATCH,
        Severity.HIGH if difference > 0 else Severity.MEDIUM,
        text,
    )


def _rate(
    make: "_ItemChecks", order: Document, invoice: Document, ordered: Item, billed: Item
) -> Check:
    check = make("PO_INV_RATE_MISMATCH", ordered, "Unit price", ordered, billed)
    check.values = [
        _shown(
            f"{label} unit price",
            document,
            ", ".join(str(rate) for rate in sorted(item.rates)) or None,
            item.page_number,
            "money" if len(item.rates) == 1 else "text",
        )
        for label, document, item in (("PO", order, ordered), ("Invoice", invoice, billed))
    ]
    if not ordered.rates or not billed.rates:
        check.outcome = Outcome.MISSING
        check.explanation = f"The unit price of {_quoted(ordered)} is not on both documents."
        return check
    if ordered.rates == billed.rates:
        check.explanation = f"The unit price of {_quoted(ordered)} is equal."
        return check
    if len(ordered.rates) > 1 or len(billed.rates) > 1:
        return _doubt(
            check,
            Severity.MEDIUM,
            f"{_quoted(ordered)} has several unit prices, and they differ between the documents.",
        )
    [agreed], [charged] = ordered.rates, billed.rates
    if abs(agreed - charged) <= RATE_TOLERANCE:
        check.explanation = f"The unit price of {_quoted(ordered)} is equal."
        return check
    return _conflict(
        check,
        DiscrepancyType.MISMATCH,
        Severity.HIGH,
        f"The invoice charges {_money(charged)} for one unit of {_quoted(ordered)}, "
        f"but the purchase order says {_money(agreed)}.",
    )


def _amounts(
    order: Document, invoice: Document, tolerance: Decimal, line_differs: bool
) -> list[Check]:
    checks = []
    invoice_values = {
        "taxable value": invoice.get("taxable_value"),
        "tax": tax_of(invoice),
        "total": invoice.get("total_amount"),
    }
    order_values = {
        "taxable value": order.get("taxable_value"),
        "tax": tax_of(order),
        "total": order.get("total_amount"),
    }
    # An order without any tax has a total before tax.
    before_tax = order_values["tax"].value is None and order_values["tax"].state <= State.UNREVIEWED
    for name, rule in (
        ("taxable value", "PO_INV_TAXABLE_MISMATCH"),
        ("tax", "PO_INV_TAX_MISMATCH"),
        ("total", "PO_INV_TOTAL_MISMATCH"),
    ):
        agreed, billed = order_values[name], invoice_values[name]
        what = name
        if name == "total" and before_tax and not _same_amount(agreed, billed, tolerance):
            net = invoice_values["taxable value"]
            if net.value is not None:
                billed, what = net, "total before tax"
        check = _new(rule, "all", what.capitalize(), [order, invoice], [agreed, billed])
        check.values = [
            _shown(f"PO {what}", order, agreed.value, agreed.page_number, "money"),
            _shown(f"Invoice {what}", invoice, billed.value, billed.page_number, "money"),
        ]
        checks.append(check)
        if _is_open(check, [agreed, billed]):
            continue
        difference = billed.value - agreed.value
        if abs(difference) <= tolerance:
            check.explanation = f"The {what} is the same on both documents."
            continue
        word = "above" if difference > 0 else "below"
        _conflict(
            check,
            DiscrepancyType.MISMATCH,
            Severity.MEDIUM if line_differs else Severity.HIGH,
            f"The invoice {what} ({_money(billed.value)}) is {_money(abs(difference))} {word} "
            f"the purchase order ({_money(agreed.value)})."
            + (" The differences in the items may explain it." if line_differs else ""),
        )
    return checks


def _same_amount(left: Value, right: Value, tolerance: Decimal) -> bool:
    return None not in (left.value, right.value) and abs(left.value - right.value) <= tolerance


# --- Invoice and delivery challans -------------------------------------------


def _challan_references(
    challan: Document, order: Document | None, invoice: Document | None
) -> list[Check]:
    checks = []
    subject = str(challan.id)
    if order:
        checks.append(
            _reference(
                "PO_DC_NUMBER", "PO number", order, challan, "po_number", "po_number", subject
            )
        )
        checks.append(_date_order(order, challan))
    if invoice:
        checks.append(
            _reference(
                "INV_DC_NUMBER",
                "Invoice number",
                invoice,
                challan,
                "invoice_number",
                "invoice_number",
                subject,
            )
        )
        for role in ("seller", "buyer"):
            checks.append(
                _party(
                    f"INV_DC_{role.upper()}",
                    subject,
                    role,
                    (invoice, invoice.fields),
                    (challan, challan.fields),
                )
            )
    return checks


def _invoice_and_challans(invoice: Document, challans: list[Document]) -> list[Check]:
    label = "Items of the invoice and challans"
    unread = [challan.name for challan in challans if challan.problem]
    if unread:
        check = _new("INV_DC_ITEMS", "all", label, [invoice, *challans], [])
        check.outcome = Outcome.UNCERTAIN
        check.explanation = (
            f"The delivered quantities are not known until every challan is read: "
            f"{', '.join(unread)}."
        )
        return [check]
    repeated = _same_number(challans)
    if repeated:
        return [repeated]
    compared = _compare_lines("INV_DC", label, [invoice], challans)
    if isinstance(compared, Check):
        return [compared]
    pairing, make = compared
    checks = _unclear_items("INV_DC", pairing, make)
    for billed, delivered in pairing.exact:
        checks.append(_delivered_quantity(make, billed, delivered))
    for item in pairing.only_left:
        check = make("INV_DC_ITEM_NOT_DELIVERED", item, "On a challan", item, None)
        checks.append(
            _conflict(
                check,
                DiscrepancyType.MISMATCH,
                Severity.HIGH,
                f"{_quoted(item)} was billed but is not on any delivery challan.",
            )
        )
    for item in pairing.only_right:
        check = make("INV_DC_ITEM_NOT_BILLED", item, "On the invoice", None, item)
        checks.append(
            _conflict(
                check,
                DiscrepancyType.MISMATCH,
                Severity.MEDIUM,
                f"{_quoted(item)} was delivered but is not on the invoice.",
            )
        )
    return checks


def _same_number(challans: list[Document]) -> Check | None:
    """Two different files with one challan number may be the same delivery."""
    numbers = Counter(
        _code(challan.get("challan_number").value)
        for challan in challans
        if challan.get("challan_number").value
    )
    repeated = {number for number, times in numbers.items() if times > 1}
    if not repeated:
        return None
    same = [
        challan
        for challan in challans
        if challan.get("challan_number").value
        and _code(challan.get("challan_number").value) in repeated
    ]
    check = _new(
        "SAME_CHALLAN_NUMBER",
        "all",
        "One file for each challan",
        same,
        [challan.get("challan_number") for challan in same],
    )
    check.values = [
        _shown(
            "Challan number",
            challan,
            challan.get("challan_number").value,
            challan.get("challan_number").page_number,
        )
        for challan in same
    ]
    return _doubt(
        check,
        Severity.HIGH,
        "Different files have the same challan number, so the delivered quantities were not added "
        "up. Correct the number, or change the category of the file that should not count.",
    )


def _delivered_quantity(make: "_ItemChecks", billed: Item, delivered: Item) -> Check:
    check = make("INV_DC_QTY_MISMATCH", billed, "Delivered quantity", billed, delivered)
    if None in (billed.quantity, delivered.quantity):
        return _unreadable_quantity(check, billed)
    difference = delivered.quantity - billed.quantity
    if not difference:
        check.explanation = (
            f"The delivered quantity of {_quoted(billed)} is equal. Units are not compared."
        )
        return check
    word = "exceeds" if difference > 0 else "is below"
    return _conflict(
        check,
        DiscrepancyType.MISMATCH,
        Severity.MEDIUM if difference > 0 else Severity.HIGH,
        f"Delivered quantity ({_number(delivered.quantity)}) of {_quoted(billed)} {word} "
        f"invoice quantity ({_number(billed.quantity)}) by {_number(abs(difference))}.",
    )


# --- Invoice and payment proofs ----------------------------------------------


def _invoice_and_payments(
    result: Result, invoice: Document, payments: list[Document], tolerance: Decimal
) -> None:
    """Add the checks, and the paid and due amounts if every payment is settled."""
    readable = [payment for payment in payments if payment.problem is None]
    links = {payment.id: _payment_link(invoice, payment) for payment in readable}
    result.checks += links.values()
    # A payment for another invoice is reported and left out. Any other one may still count.
    own = [
        payment
        for payment in payments
        if payment.problem or links[payment.id].outcome is not Outcome.CONFLICTING
    ]
    linked = [
        payment
        for payment in own
        if payment.problem is None and links[payment.id].outcome is Outcome.MATCHING
    ]
    result.checks += [_payment_date(invoice, payment) for payment in linked]
    repeated = _same_payment([payment for payment in own if payment.problem is None])
    if repeated:
        result.checks.append(repeated)

    total = invoice.get("total_amount")
    amounts = [payment.get("amount_paid") for payment in linked]
    numbers = [document.get("invoice_number") for document in (invoice, *linked)]
    check = _new(
        "INV_PAY_BALANCE",
        "all",
        "Payments and the invoice total",
        [invoice, *linked],
        [total, *amounts, *numbers],
    )
    check.values = [
        _shown("Invoice total", invoice, total.value, total.page_number, "money"),
        *(
            _shown(f"Paid: {payment.name}", payment, amount.value, amount.page_number, "money")
            for payment, amount in zip(linked, amounts, strict=True)
        ),
    ]
    result.checks.append(check)
    if not own:
        which = "for this invoice " if payments else ""
        check.outcome = Outcome.MISSING
        check.explanation = (
            f"No payment proof {which}was uploaded, so it is not known what is paid."
        )
        return
    unsettled = [payment.name for payment in own if payment not in linked]
    # Without its reference number, one payment could be counted twice.
    if len(linked) > 1:
        unsettled += [
            payment.name
            for payment in linked
            if payment.get("reference_number").state >= State.DOUBTFUL
        ]
    if repeated or unsettled:
        check.outcome = Outcome.UNCERTAIN
        check.explanation = "The payments were not added up, because some may be the same payment."
        if unsettled:
            check.explanation = (
                f"The paid amount is not known until these are settled: {', '.join(unsettled)}."
            )
        return
    if _is_open(check, [total, *amounts]):
        return
    paid = sum(amount.value for amount in amounts)
    due = total.value - paid
    result.total_paid, result.balance_due = paid, due
    if abs(due) <= tolerance:
        check.explanation = "The payments add up to the invoice total."
    elif due > 0:
        _conflict(
            check,
            DiscrepancyType.MISMATCH,
            Severity.MEDIUM,
            f"{_money(paid)} of {_money(total.value)} is paid, so {_money(due)} is still due. "
            "This can be part payment, or a deduction such as TDS.",
        )
    else:
        _conflict(
            check,
            DiscrepancyType.MISMATCH,
            Severity.HIGH,
            f"The payments ({_money(paid)}) are {_money(-due)} above the invoice total "
            f"({_money(total.value)}).",
        )


def _payment_link(invoice: Document, payment: Document) -> Check:
    """Tell whether the payment is for this invoice. An equal amount alone proves nothing."""
    own, mentioned = invoice.get("invoice_number"), payment.get("invoice_number")
    check = _new(
        "INV_PAY_NUMBER",
        str(payment.id),
        f"Invoice paid by {payment.name}",
        [invoice, payment],
        [own, mentioned],
    )
    check.values = [
        _shown(f"{_short(document)}: Invoice number", document, value.value, value.page_number)
        for document, value in ((invoice, own), (payment, mentioned))
    ]
    if mentioned.value is None and mentioned.state <= State.UNREVIEWED and own.value is not None:
        return _doubt(
            check,
            Severity.MEDIUM,
            f"{payment.name} does not say which invoice it paid, so it is not counted. If it paid "
            "this invoice, enter the invoice number in its fields. If not, change its category.",
        )
    if _is_open(check, [own, mentioned]):
        return check
    if _code(own.value) == _code(mentioned.value):
        check.explanation = "The payment is for this invoice."
        return check
    return _conflict(
        check,
        DiscrepancyType.MISMATCH,
        Severity.HIGH,
        f"Unmatched payment: {payment.name} is for invoice {mentioned.value}, but this invoice is "
        f"{own.value}. It is not counted as paid.",
    )


def _payment_date(invoice: Document, payment: Document) -> Check:
    issued, paid = invoice.get("document_date"), payment.get("document_date")
    check = _new(
        "PAYMENT_DATE_ORDER",
        str(payment.id),
        f"Payment date of {payment.name}",
        [invoice, payment],
        [issued, paid],
    )
    check.values = [
        _shown("Invoice date", invoice, issued.value, issued.page_number, "date"),
        _shown("Payment date", payment, paid.value, paid.page_number, "date"),
    ]
    if _is_open(check, [issued, paid]):
        return check
    if issued.value <= paid.value:
        check.explanation = "The payment is not earlier than the invoice."
        return check
    return _conflict(
        check,
        DiscrepancyType.DATE_CONFLICT,
        Severity.LOW,
        f"The payment is dated {paid.value}, before the invoice of {issued.value}. "
        "This can be an advance.",
    )


def _same_payment(payments: list[Document]) -> Check | None:
    """Two different files can prove one payment, which must not be counted twice."""
    same_reference, look_alike = {}, {}
    for left, right in combinations(payments, 2):
        codes = [_code(item.get("reference_number").value or "") for item in (left, right)]
        if all(codes):
            if codes[0] == codes[1]:
                same_reference |= {left.id: left, right.id: right}
        elif all(
            left.get(name).value is not None and left.get(name).value == right.get(name).value
            for name in ("amount_paid", "document_date")
        ):
            look_alike |= {left.id: left, right.id: right}
    same = list((same_reference or look_alike).values())
    if not same:
        return None
    references = [payment.get("reference_number") for payment in same]
    check = _new("SAME_PAYMENT", "all", "One file for each payment", same, references)
    check.values = [
        _shown(f"Reference: {payment.name}", payment, value.value, value.page_number)
        for payment, value in zip(same, references, strict=True)
    ]
    advice = "Correct the number, or change the category of the file that should not count."
    if same_reference:
        _doubt(
            check,
            Severity.HIGH,
            "Different files have the same payment reference, so the payments were not added up. "
            + advice,
            DiscrepancyType.DUPLICATE,
        )
        check.outcome = Outcome.DUPLICATE
        return check
    return _doubt(
        check,
        Severity.MEDIUM,
        "These payments have the same amount and date, and a reference number is missing. They may "
        f"be one payment, so they were not added up. {advice}",
    )


# --- Shared by the comparisons -----------------------------------------------


@dataclass
class _ItemChecks:
    """Creates the checks for one item, with the quantities of both sides."""

    left: list[Document]
    right: list[Document]
    is_reviewed: bool

    def __call__(
        self, rule: str, subject: Item, label: str, left: Item | None, right: Item | None
    ) -> Check:
        values = []
        for documents, item in ((self.left, left), (self.right, right)):
            for document in documents:
                if item is not None and document.id not in item.by_document:
                    continue
                values.append(
                    _shown(
                        f"{_short(document)} quantity",
                        document,
                        _number(item.by_document[document.id]) if item else None,
                        item.pages[document.id] if item else None,
                    )
                )
        return Check(
            rule,
            subject.key or "no description",
            f"{label}: {subject.description or 'row without a description'}",
            Outcome.MATCHING,
            "",
            values,
            self.is_reviewed,
            documents=[document.id for document in (*self.left, *self.right)],
        )


def _compare_lines(
    prefix: str, label: str, left: list[Document], right: list[Document]
) -> Check | tuple[line_pairing.Pairing, _ItemChecks]:
    """Pair the items of both sides, or return why they cannot be compared."""
    documents = [*left, *right]
    values = [document.get("line_items") for document in documents]
    check = _new(f"{prefix}_ITEMS", "all", label, documents, values)
    if _is_open(check, values):
        return check
    sides = [
        line_pairing.add_up({document.id: document.get("line_items").value for document in side})
        for side in (left, right)
    ]
    return line_pairing.pair(*sides), _ItemChecks(left, right, check.is_reviewed)


def _unclear_items(prefix: str, pairing: line_pairing.Pairing, make: _ItemChecks) -> list[Check]:
    advice = "If they are the same item, correct one description. If not, close this with a note."
    checks = []
    for item, other in pairing.similar:
        same = item.quantity is not None and item.quantity == other.quantity
        quantities = "are equal" if same else "differ or are not readable"
        checks.append(
            _doubt(
                make(f"{prefix}_ITEM_UNCLEAR", item, "Same item", item, other),
                Severity.MEDIUM,
                f"{_quoted(item)} and {_quoted(other)} may be the same item. "
                f"Their quantities {quantities}. {advice}",
            )
        )
    for item, others in pairing.unclear:
        names = " or ".join(_quoted(other) for other in others)
        checks.append(
            _doubt(
                make(f"{prefix}_ITEM_UNCLEAR", item, "Same item", item, others[0]),
                Severity.MEDIUM,
                f"{_quoted(item)} may be the same item as {names}, so it was not paired. {advice}",
            )
        )
        if len(others) > 1:
            # The quantity of only one candidate would suggest that it was chosen.
            left_ids = {document.id for document in make.left}
            checks[-1].values = [
                value for value in checks[-1].values if value["document_id"] in left_ids
            ]
    return checks


def _unreadable_quantity(check: Check, item: Item) -> Check:
    return _doubt(
        check,
        Severity.MEDIUM,
        f"A row of {_quoted(item)} has no quantity, so the quantities cannot be compared.",
    )


def _reference(
    rule: str,
    label: str,
    source: Document,
    other: Document,
    source_field: str,
    other_field: str,
    subject: str = "all",
) -> Check:
    """Compare a document's own number with the number that another document mentions."""
    own, mentioned = source.get(source_field), other.get(other_field)
    check = _new(rule, subject, label, [source, other], [own, mentioned])
    check.label = f"{label} on the {NAMES[other.category]}"
    check.values = [
        _shown(f"{_short(document)}: {label}", document, value.value, value.page_number)
        for document, value in ((source, own), (other, mentioned))
    ]
    if _is_open(check, [own, mentioned]):
        return check
    if _code(own.value) == _code(mentioned.value):
        check.explanation = f"The {label} is the same."
        return check
    return _conflict(
        check,
        DiscrepancyType.MISMATCH,
        Severity.HIGH,
        f"{other.name} mentions {label} {mentioned.value}, "
        f"but the {NAMES[source.category]} has {own.value}.",
    )


def _party(
    rule: str,
    subject: str,
    role: str,
    left: tuple[Document | None, dict[str, Value]],
    right: tuple[Document | None, dict[str, Value]],
) -> Check:
    """Compare by GSTIN, and by name when a GSTIN is not printed."""
    sides = [left, right]
    documents = [document for document, _ in sides if document]
    names = [fields.get(f"{role}_name", Value()) for _, fields in sides]
    gstins = [fields.get(f"{role}_gstin", Value()) for _, fields in sides]
    places = [NAMES[document.category] if document else "transaction" for document, _ in sides]
    check = _new(rule, subject, f"{role.capitalize()} on the {' and '.join(places)}", documents, [])
    check.values = [
        _shown(
            f"{_short(document) if document else 'Transaction'} {role} {kind}",
            document,
            values[index].value,
            values[index].page_number,
        )
        for index, (document, _) in enumerate(sides)
        for kind, values in (("name", names), ("GSTIN", gstins))
    ]
    has_gstins = all(value.value for value in gstins)
    used = [*gstins, *names] if has_gstins else [*names, *gstins]
    check.is_reviewed = all(value.state is State.REVIEWED for value in used)
    if any(value.state >= State.DOUBTFUL for value in used):
        _is_open(check, used)
        check.outcome = Outcome.UNCERTAIN
        return check
    same_name = (
        _plain_name(names[0].value) == _plain_name(names[1].value)
        if all(value.value for value in names)
        else None
    )
    if has_gstins and gstins[0].value != gstins[1].value:
        return _conflict(
            check,
            DiscrepancyType.MISMATCH,
            Severity.HIGH,
            f"The {role}'s GSTIN is {gstins[0].value} on the {places[0]} "
            f"and {gstins[1].value} on the {places[1]}.",
        )
    if same_name is False:
        note = "but the GSTIN is the same" if has_gstins else "and no GSTIN proves who it is"
        return _doubt(
            check,
            Severity.LOW if has_gstins else Severity.MEDIUM,
            f'The {role} is "{names[0].value}" on the {places[0]} and "{names[1].value}" '
            f"on the {places[1]}, {note}.",
            DiscrepancyType.MISMATCH,
        )
    if same_name is None and not has_gstins:
        check.outcome = Outcome.MISSING
        check.explanation = f"The {role} is not printed on both documents."
        return check
    check.explanation = f"The {role} is the same."
    return check


def _date_order(order: Document, later: Document) -> Check:
    ordered, issued = order.get("document_date"), later.get("document_date")
    name = NAMES[later.category]
    check = _new(
        "PO_DATE_ORDER",
        str(later.id),
        f"PO date before the {name}",
        [order, later],
        [ordered, issued],
    )
    check.values = [
        _shown("PO date", order, ordered.value, ordered.page_number, "date"),
        _shown(f"{_short(later)} date", later, issued.value, issued.page_number, "date"),
    ]
    if _is_open(check, [ordered, issued]):
        return check
    # ISO dates sort as text.
    if ordered.value <= issued.value:
        check.explanation = f"The purchase order is not later than the {name}."
        return check
    return _conflict(
        check,
        DiscrepancyType.DATE_CONFLICT,
        Severity.MEDIUM,
        f"The purchase order is dated {ordered.value}, after the {name} of {issued.value}.",
    )


def _new(
    rule: str, subject: str, label: str, documents: list[Document], values: list[Value]
) -> Check:
    return Check(
        rule,
        subject,
        label,
        Outcome.MATCHING,
        "",
        is_reviewed=all(value.state is State.REVIEWED for value in values),
        documents=[document.id for document in documents],
    )


def _is_open(check: Check, values: list[Value]) -> bool:
    """Set the outcome when the values cannot be compared. Doubt comes before absence."""
    if any(value.state is State.NOT_READ for value in values):
        check.outcome = Outcome.UNCERTAIN
        check.explanation = "A value was not read yet. Extract the document again."
    elif any(value.state is State.DOUBTFUL for value in values):
        check.outcome = Outcome.UNCERTAIN
        check.explanation = "A value still needs review, so this is not counted as matching."
    elif any(value.value is None for value in values):
        check.outcome = Outcome.MISSING
        check.explanation = "A value is not on the document, so there is nothing to compare."
    else:
        return False
    return True


def _conflict(check: Check, kind: DiscrepancyType, severity: Severity, explanation: str) -> Check:
    check.outcome = Outcome.CONFLICTING
    check.discrepancy_type, check.severity, check.explanation = kind, severity, explanation
    return check


def _doubt(
    check: Check,
    severity: Severity,
    explanation: str,
    kind: DiscrepancyType = DiscrepancyType.LOW_CONFIDENCE,
) -> Check:
    check.outcome = Outcome.UNCERTAIN
    check.discrepancy_type, check.severity, check.explanation = kind, severity, explanation
    return check


# --- Text --------------------------------------------------------------------

_LEGAL_WORDS = {"private": "pvt", "limited": "ltd", "company": "co", "corporation": "corp"}


def _plain_name(name: str) -> str:
    """ "M/s. ABC Industries Private Limited" and "ABC Industries Pvt. Ltd." are the same."""
    text = re.sub(r"^\s*m/s\b\.?", " ", name.casefold()).replace("&", " and ")
    words = re.sub(r"[^\w\s]|_", " ", text).split()
    words = [_LEGAL_WORDS.get(word, word) for word in words]
    return " ".join(word for word in words if word not in ("pvt", "ltd"))


def _code(text: str) -> str:
    """ "PO-2026/045" and "po 2026 045" are the same number."""
    return re.sub(r"[\W_]", "", text).casefold()


def _title(category: str) -> str:
    return NAMES[category].capitalize()


def _short(document: Document) -> str:
    return {PO: "PO", INVOICE: "Invoice", CHALLAN: "Challan", PAYMENT: "Payment"}[document.category]


def _field_label(name: str) -> str:
    return FIELD_LABELS.get(name) or name.replace("_", " ").capitalize()


def _quoted(item: Item) -> str:
    return f'"{item.description}"' if item.description else "a row without a description"


def _shown(
    label: str, document: Document | None, value: Any, page: int | None = None, kind: str = "text"
) -> dict:
    if isinstance(value, list):
        value = f"{len(value)} rows"
    elif isinstance(value, Decimal):
        value = format(value, "f")
    return {
        "label": label,
        "document_id": document.id if document else None,
        "value": value,
        "page_number": page,
        "kind": kind,
    }


def _number(value: Decimal | None) -> str | None:
    if value is None:
        return None
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _money(value: Decimal) -> str:
    """Write 240000 as 2,40,000.00, with Indian digit groups."""
    whole, _, decimals = format(abs(value).quantize(Decimal("0.01")), "f").partition(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return f"{'-' if value < 0 else ''}{','.join([*groups, tail])}.{decimals}"
