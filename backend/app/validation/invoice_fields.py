"""Turns the AI's proposal into checked fields. document_fields.py adds the other documents.

The AI only points at printed text. This module keeps a value only if that text really is in
the document, converts it, does all the arithmetic, and lists what a person should review.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

from app.processing.pdf_parser import PageText
from app.schemas.extraction import (
    DeliveryChallanProposal,
    InvoiceProposal,
    PaymentProofProposal,
    ProposedField,
    ProposedLineItem,
    PurchaseOrderProposal,
    ReviewReason,
)
from app.validation import printed_totals, suspicion
from app.validation.parsing import (
    amount_pattern,
    find_page,
    is_gstin,
    parse_date,
    parse_money,
    parse_quantity,
    printed_pattern,
)
from app.validation.printed_totals import PrintedTotals
from app.validation.suspicion import KnownBuyer

Proposal = InvoiceProposal | PurchaseOrderProposal | DeliveryChallanProposal | PaymentProofProposal


@dataclass
class CheckedField:
    name: str
    value_type: str
    value: Any = None
    source_text: str | None = None
    page_number: int | None = None
    method: str = "llm_structured"
    confidence: float | None = None
    reasons: list[ReviewReason] = field(default_factory=list)

    def flag(self, reason: ReviewReason) -> None:
        if reason not in self.reasons:
            self.reasons.append(reason)


def _parse_text(text: str) -> str:
    return " ".join(text.split())


def _parse_gstin(text: str) -> str:
    return "".join(text.split()).upper()


def _parse_iso_date(text: str) -> str | None:
    parsed = parse_date(text)
    return parsed.isoformat() if parsed else None


# (name in the proposal, name in the database, value type, parser)
Scalar = tuple[str, str, str, Callable[[str], Any]]


def text_field(name: str) -> Scalar:
    return (name, name, "string", _parse_text)


def date_field(proposed: str, name: str) -> Scalar:
    return (proposed, name, "date", _parse_iso_date)


def money_field(name: str) -> Scalar:
    return (name, name, "decimal", parse_money)


PARTIES: list[Scalar] = [
    ("seller_name", "seller_name", "string", _parse_text),
    ("seller_gstin", "seller_gstin", "string", _parse_gstin),
    ("buyer_name", "buyer_name", "string", _parse_text),
    ("buyer_gstin", "buyer_gstin", "string", _parse_gstin),
]
AMOUNTS: list[Scalar] = [
    ("taxable_amount", "taxable_value", "decimal", parse_money),
    ("cgst_amount", "cgst_amount", "decimal", parse_money),
    ("sgst_amount", "sgst_amount", "decimal", parse_money),
    ("igst_amount", "igst_amount", "decimal", parse_money),
    ("tax_amount", "tax_amount", "decimal", parse_money),
    ("total_amount", "total_amount", "decimal", parse_money),
]
# An invoice has either CGST and SGST, or IGST, so a missing one is not a problem by itself.
TAX_PARTS = ("cgst_amount", "sgst_amount", "igst_amount")


@dataclass(frozen=True)
class DocumentRules:
    """What differs between the kinds of documents."""

    scalars: list[Scalar]
    # Field and kind, as suspicion.py names them.
    numbers: dict[str, str]
    dates: dict[str, str]
    # An absent one is not a problem by itself.
    optional: frozenset[str]
    issuer: str = "seller"
    has_prices: bool = True
    has_rows: bool = True
    # Fields that are read on the server and never by the AI.
    read_locally: tuple[str, ...] = ()

    @property
    def field_names(self) -> list[str]:
        names = [name for _, name, _, _ in self.scalars]
        return [*names, *self.read_locally, *(["line_items"] if self.has_rows else [])]


INVOICE = DocumentRules(
    scalars=[
        text_field("invoice_number"),
        text_field("po_number"),
        date_field("invoice_date", "document_date"),
        date_field("due_date", "due_date"),
        *PARTIES,
        *AMOUNTS,
    ],
    numbers={"invoice_number": "invoice", "po_number": "po"},
    dates={"document_date": "invoice", "due_date": "due"},
    optional=frozenset({"po_number", *TAX_PARTS}),
)


def check_invoice(
    proposal: InvoiceProposal,
    pages: list[PageText],
    threshold: float,
    tolerance: Decimal,
    known_buyer: KnownBuyer | None = None,
) -> list[CheckedField]:
    return check_document(INVOICE, proposal, pages, threshold, tolerance, known_buyer)


def check_document(
    rules: DocumentRules,
    proposal: Proposal,
    pages: list[PageText],
    threshold: float,
    tolerance: Decimal,
    known_buyer: KnownBuyer | None = None,
) -> list[CheckedField]:
    fields = {
        name: _check_scalar(
            getattr(proposal, proposed), pages, name, value_type, parse, name in rules.optional
        )
        for proposed, name, value_type, parse in rules.scalars
    }
    if rules.has_rows:
        fields["line_items"] = _check_line_items(proposal, pages, tolerance, rules.has_prices)
    # Before the tax is added up, so that a suspicious part is never added.
    _flag_suspicious(fields, pages, known_buyer, rules)
    for name in ("seller_gstin", "buyer_gstin"):
        if name in fields and fields[name].value and not is_gstin(fields[name].value):
            fields[name].flag(ReviewReason.INVALID_GSTIN)
    if rules.has_prices:
        _check_amounts(fields, pages, tolerance)
    issued, due = fields["document_date"], fields.get("due_date")
    if due and issued.value and due.value and due.value < issued.value:
        issued.flag(ReviewReason.DATE_ORDER)
        due.flag(ReviewReason.DATE_ORDER)
    for item in fields.values():
        if item.value is not None and (item.confidence is None or item.confidence < threshold):
            item.flag(ReviewReason.LOW_CONFIDENCE)
    return list(fields.values())


def _check_amounts(
    fields: dict[str, CheckedField], pages: list[PageText], tolerance: Decimal
) -> None:
    tax = fields["tax_amount"]
    if tax.value is None and set(tax.reasons) <= {ReviewReason.NOT_FOUND}:
        fields["tax_amount"] = _add_up_tax(fields) or tax
    _check_totals(fields, tolerance)
    printed = printed_totals.read_totals(pages)
    _check_split_taxes(fields, printed)
    _check_against_printed_totals(fields, pages, printed, tolerance)


def _check_scalar(
    proposed: ProposedField,
    pages: list[PageText],
    name: str,
    value_type: str,
    parse: Callable[[str], Any],
    is_optional: bool,
) -> CheckedField:
    result = CheckedField(name, value_type)
    if proposed.text is None:
        if not is_optional:
            result.flag(ReviewReason.NOT_FOUND)
        return result
    page_number = find_page(proposed.text, pages, proposed.page, value_type == "decimal")
    if page_number is None:
        result.flag(ReviewReason.NOT_IN_DOCUMENT)
        return result
    result.source_text = proposed.text
    result.page_number = page_number
    result.value = parse(proposed.text)
    if result.value is None:
        result.flag(ReviewReason.UNREADABLE)
    else:
        result.confidence = proposed.confidence
    return result


def _flag_suspicious(
    fields: dict[str, CheckedField],
    pages: list[PageText],
    known_buyer: KnownBuyer | None,
    rules: DocumentRules,
) -> None:
    """Flag values that are printed but look like the wrong ones. No value is changed."""
    printed = {name: item.source_text for name, item in fields.items() if item.value is not None}
    for name in suspicion.swapped_parties(printed, pages, known_buyer, rules.issuer):
        fields[name].flag(ReviewReason.PARTY_SWAP)
    for name in suspicion.same_parties(printed):
        fields[name].flag(ReviewReason.SAME_PARTY)
    for name, kind in rules.numbers.items():
        if suspicion.is_other_document_number(printed.get(name), pages, kind):
            fields[name].flag(ReviewReason.OTHER_DOCUMENT_NUMBER)
    for name, kind in rules.dates.items():
        if suspicion.is_other_date(printed.get(name), pages, kind):
            fields[name].flag(ReviewReason.OTHER_DATE)
    taxable = fields["taxable_value"].value if rules.has_prices else None
    for name, item in fields.items():
        if item.value_type != "decimal" or item.value is None:
            continue
        # A total below zero can be right, but only on a credit note.
        if item.value < 0 or suspicion.is_printed_negative(item.source_text, pages):
            item.flag(ReviewReason.NEGATIVE_SIGN)
        is_tax = name in (*TAX_PARTS, "tax_amount")
        if suspicion.is_printed_percentage(item.source_text, pages) or (
            is_tax and suspicion.is_probably_tax_rate(item.value, taxable)
        ):
            item.flag(ReviewReason.PERCENTAGE)


def _check_line_items(
    proposal: Proposal, pages: list[PageText], tolerance: Decimal, has_prices: bool
) -> CheckedField:
    result = CheckedField("line_items", "line_items")
    rows = []
    printed_rows = []
    for proposed in proposal.line_items.items:
        row: dict[str, Any] = {}
        found_on = None
        row_pages = _lines_of_row(proposed, pages)
        for name, parse in (
            ("description", _parse_text),
            ("quantity", parse_quantity),
            ("rate", parse_quantity),
            ("amount", parse_money),
        ):
            text = getattr(proposed, name)
            page_number = (
                find_page(text, pages, proposed.page, name != "description") if text else None
            )
            found_on = found_on or page_number
            row[name] = parse(text) if page_number else None
            if text is None:
                if has_prices or name in ("description", "quantity"):
                    result.flag(ReviewReason.INCOMPLETE_ROWS)
            elif page_number is None:
                result.flag(ReviewReason.NOT_IN_DOCUMENT)
            elif row[name] is None:
                result.flag(ReviewReason.UNREADABLE)
            elif name != "description":
                if row[name] >= 0 and suspicion.is_printed_negative(text, row_pages):
                    result.flag(ReviewReason.NEGATIVE_SIGN)
                if suspicion.is_printed_percentage(text, row_pages):
                    result.flag(ReviewReason.PERCENTAGE)
        if all(value is None for value in row.values()):
            continue
        rows.append({**row, "page_number": found_on})
        printed_rows.append(
            (proposed.description, proposed.quantity, proposed.rate, proposed.amount)
        )
        if None not in (
            row["quantity"],
            row["rate"],
            row["amount"],
        ) and not printed_totals.is_row_consistent(row, proposed.amount, pages, tolerance):
            result.flag(ReviewReason.ROW_MISMATCH)
    if printed_totals.has_repeated_row(printed_rows, pages):
        result.flag(ReviewReason.DUPLICATE_ROWS)
    if rows:
        result.value = rows
        result.page_number = rows[0]["page_number"]
        result.confidence = proposal.line_items.confidence
    elif not result.reasons:
        result.flag(ReviewReason.NOT_FOUND)
    return result


def _lines_of_row(row: ProposedLineItem, pages: list[PageText]) -> list[PageText]:
    """Return only the lines where the row is printed, or all pages if they cannot be told apart.

    A rate of 100.00 has nothing to do with a discount of -100.00 further down.
    """
    if not row.amount:
        return pages
    amount = amount_pattern(row.amount)
    others = [amount_pattern(text) for text in (row.quantity, row.rate) if text]
    if row.description:
        others.append(printed_pattern(row.description))
    found = []
    for page in pages:
        lines = [
            line
            for line in page.text.splitlines()
            if amount.search(line) and any(other.search(line) for other in others)
        ]
        if lines:
            found.append(replace(page, text="\n".join(lines)))
    return found or pages


def _add_up_tax(fields: dict[str, CheckedField]) -> CheckedField | None:
    """Add the printed taxes, only when they form a complete set: CGST and SGST, or IGST."""
    cgst, sgst, igst = (fields[name] for name in TAX_PARTS)
    if any(part.reasons for part in (cgst, sgst, igst)):
        return None
    if cgst.value is not None and sgst.value is not None and not igst.value:
        parts = [cgst, sgst]
    elif igst.value is not None and not cgst.value and not sgst.value:
        parts = [igst]
    else:
        return None
    confidences = [part.confidence for part in parts]
    return CheckedField(
        "tax_amount",
        "decimal",
        value=sum(part.value for part in parts),
        source_text=" + ".join(part.source_text for part in parts),
        page_number=parts[0].page_number,
        method="computed",
        confidence=None if None in confidences else min(confidences),
    )


def _check_totals(fields: dict[str, CheckedField], tolerance: Decimal) -> None:
    taxable, tax, total = (fields[name] for name in ("taxable_value", "tax_amount", "total_amount"))
    if None not in (taxable.value, tax.value, total.value) and not _close(
        taxable.value + tax.value, total.value, tolerance
    ):
        for item in (taxable, tax, total):
            item.flag(ReviewReason.TOTAL_MISMATCH)
    parts = [fields[name] for name in TAX_PARTS if fields[name].value is not None]
    if (
        parts
        and tax.value is not None
        and not _close(sum(part.value for part in parts), tax.value, tolerance)
    ):
        for item in (tax, *parts):
            item.flag(ReviewReason.TAX_MISMATCH)


def _check_split_taxes(fields: dict[str, CheckedField], printed: PrintedTotals) -> None:
    """Ask for a tax that is printed but was left empty, such as CGST at two rates."""
    for name in {name for name, _ in printed.taxes if name}:
        if fields[name].value is None and not fields[name].reasons:
            fields[name].flag(ReviewReason.NOT_FOUND)


def _check_against_printed_totals(
    fields: dict[str, CheckedField],
    pages: list[PageText],
    printed: PrintedTotals,
    tolerance: Decimal,
) -> None:
    items, taxable, tax, total = (
        fields[name] for name in ("line_items", "taxable_value", "tax_amount", "total_amount")
    )
    if (
        tax.value is None
        and None not in (taxable.value, total.value)
        and printed_totals.total_contradicts_taxes(taxable.value, total.value, printed, tolerance)
    ):
        taxable.flag(ReviewReason.TOTAL_MISMATCH)
        total.flag(ReviewReason.TOTAL_MISMATCH)

    if not items.value:
        return
    before_tax = taxable.value
    if before_tax is None and None not in (tax.value, total.value):
        before_tax = total.value - tax.value
    amounts = [row["amount"] for row in items.value]
    adds_up = False
    if before_tax is not None and None not in amounts:
        rows_total = sum(amounts)
        # Rows can be printed without tax, or with it.
        adds_up = printed_totals.explains(
            before_tax - rows_total, printed.before_tax, tolerance
        ) or (
            total.value is not None
            and printed_totals.explains(total.value - rows_total, printed.adjustments, tolerance)
        )
        if not adds_up:
            items.flag(ReviewReason.LINE_TOTAL_MISMATCH)
            # The taxable value is in doubt too, unless the tax and the total confirm it.
            if taxable.value is not None and (
                None in (tax.value, total.value) or ReviewReason.TOTAL_MISMATCH in taxable.reasons
            ):
                taxable.flag(ReviewReason.LINE_TOTAL_MISMATCH)
    if not adds_up and printed_totals.count_numbered_rows(pages) > len(items.value):
        items.flag(ReviewReason.MISSING_ROWS)


def _close(left: Decimal, right: Decimal, tolerance: Decimal) -> bool:
    return abs(left - right) <= tolerance
