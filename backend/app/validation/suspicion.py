"""Finds values that really are printed, but are probably the wrong ones.

Each check looks at what stands next to the value on the page. The answer is only a reason
for a person to look: no value is ever changed here.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

from app.processing.pdf_parser import PageText
from app.validation.parsing import MINUS, printed_pattern


@dataclass(frozen=True)
class KnownBuyer:
    """The buyer that the user chose for the transaction."""

    name: str
    gstin: str | None


# --- Seller and buyer --------------------------------------------------------

# "Buyer's Order No" and "Customer Copy" are not headings of an address block.
_BUYER_HEADING = (
    r"(?:(?:bill(?:ed)?|ship(?:ped)?|sold|invoiced?|deliver(?:ed|y)?)[ ]*to\b"
    r"|(?:buyer|customer|consignee|recipient|receiver)"
    r"(?=[ ]*(?:name|details|address|gstin|gst[ ]*no\.?|\([^)\n]*\))*[ ]*(?:[:\-]|[ ]{2}|$)))"
)
_SELLER_HEADING = (
    r"(?:seller|supplier|vendor|sold[ ]+by|issued[ ]+by|from)"
    r"(?=[ ]*(?:name|details|address|gstin|gst[ ]*no\.?|\([^)\n]*\))*[ ]*(?:[:\-]|[ ]{2}|$))"
)
# A heading starts a line or a column.
_HEADING = re.compile(
    rf"(?:^|(?<=[ ]{{2}}))[ ]*(?:(?P<buyer>{_BUYER_HEADING})|(?P<seller>{_SELLER_HEADING}))",
    re.IGNORECASE | re.MULTILINE,
)
_PARTY_PAIRS = (("seller_name", "buyer_name"), ("seller_gstin", "buyer_gstin"))


def swapped_parties(
    printed: dict[str, str],
    pages: list[PageText],
    known_buyer: KnownBuyer | None,
    issuer: str = "seller",
) -> set[str]:
    """Return the names of the party fields that seem to belong to the other party.

    The issuer is "buyer" for a purchase order, because the letterhead is then the buyer's.
    """
    suspicious = set()
    for pair in _PARTY_PAIRS:
        for name, other in (pair, pair[::-1]):
            if name in printed and _sides(printed[name], pages, issuer) == {other.split("_")[0]}:
                suspicious.add(name)
    if known_buyer:
        known = {"seller_name": known_buyer.name, "seller_gstin": known_buyer.gstin}
        for name, value in known.items():
            if value and name in printed and _plain(printed[name]) == _plain(value):
                suspicious.add(name)
    return suspicious


def _sides(value: str, pages: list[PageText], issuer: str) -> set[str]:
    """Return "seller" or "buyer" for each place where the value is printed.

    A place is on the side of the heading before it. Above the first heading of the other party,
    where the letterhead is, it is on the issuer's side.
    """
    pattern = printed_pattern(value)
    receiver = "seller" if issuer == "buyer" else "buyer"
    sides = set()
    for page in pages:
        # A scan has only the text sorted by position, where two columns share their lines.
        text = page.original_order or page.text
        headings = list(_HEADING.finditer(text))
        lines = [text.count("\n", 0, heading.start(heading.lastgroup)) for heading in headings]
        side_by_side = len(set(lines)) < len(lines)
        for match in pattern.finditer(text):
            before = [heading for heading in headings if heading.end() <= match.start()]
            if side_by_side and not page.original_order and before:
                sides.add("unknown")
            elif before:
                sides.add(before[-1].lastgroup)
            elif any(heading.lastgroup == receiver for heading in headings):
                sides.add(issuer)
            else:
                sides.add("unknown")
    return sides


def same_parties(printed: dict[str, str]) -> set[str]:
    return {
        name
        for pair in _PARTY_PAIRS
        if all(name in printed for name in pair)
        and _plain(printed[pair[0]]) == _plain(printed[pair[1]])
        for name in pair
    }


def _plain(text: str) -> str:
    return re.sub(r"[\W_]", "", text).casefold()


# --- Document numbers ----------------------------------------------------------

_NUMBER_LABEL = re.compile(
    r"(?<!\w)(?:"
    r"(?P<po>p\.?[ ]?o\.?(?![a-z])|(?:purchase|buyer'?s?|customer'?s?|work)[ ]+order|order)"
    r"|(?P<challan>(?:delivery[ ]+)?challan|d\.?c\.?(?![a-z]))"
    r"|(?P<other>sales[ ]+order|quotation|e-?[ ]?way[ ]*bill|ack(?![a-z]))"
    r"|(?P<invoice>(?:tax[ ]+)?invoice|inv(?![a-z])|bill))"
    r"(?:[ .]*(?:no|number|num|ref|reference|id|\#)(?![a-z]))?[ .:;,#\-]*",
    re.IGNORECASE,
)
_PO_SHAPE = re.compile(r"P\.?O\.?[\W_\d]", re.IGNORECASE)


def is_other_document_number(
    value: str | None, pages: list[PageText], own: str = "invoice"
) -> bool:
    """True for a number that is labelled only as the number of another kind of document.

    The value's own kind is "invoice", "po" or "challan".
    """
    if value is None:
        return False
    labels = {label for page in pages for label in _number_labels(value, page.text)}
    if own in labels:
        return False
    return bool(labels) or (own != "po" and _PO_SHAPE.match(value) is not None)


def _number_labels(value: str, text: str) -> Iterator[str]:
    for match in printed_pattern(value).finditer(text):
        line_start = text.rfind("\n", 0, match.start()) + 1
        column = match.start() - line_start
        beside = [
            label
            for label in _NUMBER_LABEL.finditer(text[line_start : match.start()])
            if label.end() == column
        ]
        if beside:
            yield beside[-1].lastgroup
            continue
        # Otherwise the label can be a column heading on the line above.
        above = text[:line_start].rstrip().rpartition("\n")[2]
        headings = list(_NUMBER_LABEL.finditer(above))
        if headings:
            yield min(headings, key=lambda label: abs(label.start() - column)).lastgroup


# --- Dates -------------------------------------------------------------------

_DATE = r"[ .]*(?:dated|date|dt)(?![a-z])(?:[ ]*(?:&|and)[ ]*time)?"
_DATE_LABEL = re.compile(
    r"(?<![a-z])(?:"
    rf"(?P<due>(?:payment[ ]+)?(?:due|payable|pay)(?![a-z])(?:{_DATE}|[ ]+(?:by|on|before))*"
    r"|date[ ]+due)"
    rf"|(?P<payment>payment{_DATE})"
    rf"|(?P<order>(?:p\.?[ ]?o\.?|(?:purchase[ ]+|buyer'?s?[ ]+|customer'?s?[ ]+)?order){_DATE}"
    r"|date[ ]+of[ ]+order)"
    r"|(?P<delivery>(?:delivery(?:[ ]+(?:note|challan))?|challan|d\.?c\.?|di?e?spatch|shipment"
    rf"|shipping|supply|e-?[ ]?way[ ]*bill|l\.?r\.?|receipt|quotation|ack){_DATE}"
    r"|date[ ]+of[ ]+(?:supply|delivery|di?e?spatch|shipment|removal))"
    rf"|(?P<invoice>(?:invoice|inv|bill|issue){_DATE}"
    r"|date[ ]+of[ ]+(?:issue|(?:the[ ]+)?invoice))"
    rf"|(?P<plain>{_DATE.removeprefix('[ .]*')})"
    r")[ .:;,\-]*",
    re.IGNORECASE,
)
_DATE_SHAPE = re.compile(
    r"\d{1,4}[ ]?[-/.][ ]?(?:\d{1,2}|[a-z]{3,9})[ ]?[-/.,][ ]?\d{2,4}"
    r"|\d{1,2}(?:st|nd|rd|th)?[ ]+[a-z]{3,9}[ ,]+\d{2,4}",
    re.IGNORECASE,
)
# A date further than this from a column heading does not belong to it.
_MAX_COLUMN_SHIFT = 15


# The labels that fit each date field. A plain "Date" is the date of the document itself.
_OWN_DATE_LABELS = {
    "invoice": {"invoice", "plain"},
    # Invoices also print the due date as "Payment date".
    "due": {"due", "payment"},
    "payment": {"payment", "plain"},
    # "Issue date" is read as an invoice label, and an order has no invoice date of its own.
    "order": {"order", "invoice", "plain"},
    "challan": {"delivery", "plain"},
    "delivery": {"delivery"},
}


def is_other_date(value: str | None, pages: list[PageText], kind: str) -> bool:
    """True if the date is labelled only as another kind of date than its own.

    A date without a label proves nothing.
    """
    if value is None:
        return False
    labels = {label for page in pages for label in _date_labels(value, page.text)}
    return bool(labels) and not labels & _OWN_DATE_LABELS[kind]


def _date_labels(value: str, text: str) -> Iterator[str]:
    for match in printed_pattern(value).finditer(text):
        line_start = text.rfind("\n", 0, match.start()) + 1
        before = text[line_start : match.start()]
        beside = [label for label in _DATE_LABEL.finditer(before) if label.end() == len(before)]
        if beside:
            yield _label_kind(beside[-1], before)
            continue
        # Otherwise the label can be a column heading on the line above.
        above = text[:line_start].rstrip().rpartition("\n")[2]
        if _DATE_SHAPE.search(above):
            continue
        headings = list(_DATE_LABEL.finditer(above))
        if headings:
            nearest = min(headings, key=lambda label: abs(label.start() - len(before)))
            if abs(nearest.start() - len(before)) <= _MAX_COLUMN_SHIFT:
                yield nearest.lastgroup


def _label_kind(label: re.Match[str], line: str) -> str:
    """Read "PO No. 45 dated 03/11/2026" as an order date, unless a wide gap separates the two."""
    if label.lastgroup != "plain":
        return label.lastgroup
    cell = re.split(r"[ ]{3,}", line[: label.start()])[-1]
    numbers = list(_NUMBER_LABEL.finditer(cell))
    if not numbers:
        return "plain"
    kinds = {"invoice": "invoice", "challan": "delivery"}
    return kinds.get(numbers[-1].lastgroup, "order")


# --- Amounts -----------------------------------------------------------------

_CURRENCY = r"(?:(?:₹|rs\.?|inr)[ ]*)?"
_NEGATIVE_BEFORE = re.compile(
    # "-500.00" or "-Rs. 500.00", but not the dash of "A-500.00".
    rf"(?:(?:^|[\s:(₹])[{MINUS}]{_CURRENCY}"
    # "Discount: - 500.00" or a column with "- 500.00", but not "Total - 500.00".
    rf"|(?:^|:[ ]*|[ ]{{2}})[{MINUS}][ ]+{_CURRENCY}"
    # "Rs. -500.00" and "(-) 500.00"
    rf"|(?:₹|rs\.?|inr)[ ]*[{MINUS}][ ]*|\([{MINUS}]\)[ ]*{_CURRENCY})$",
    re.IGNORECASE,
)
_BRACKET_BEFORE = re.compile(rf"\([ ]*{_CURRENCY}$", re.IGNORECASE)
_BRACKET_AFTER = re.compile(r"[ ]*\)")
# "500.00-", "500.00 -" at the end of a line, "500.00 (-)" or "500.00 Cr", but not "500.00/-".
_NEGATIVE_AFTER = re.compile(
    rf"[{MINUS}](?![{MINUS}\w])|[ ][{MINUS}][ ]*$|[ ]*\([{MINUS}]\)|[ ]*cr\b", re.IGNORECASE
)
_LONE_MINUS = re.compile(rf"(?:^|\s)(?:[{MINUS}]|\([{MINUS}]\))[ ]*\n\Z")
_PERCENT_AFTER = re.compile(r"[ ]*(?:%|per[ ]?cent\b|pct\b)", re.IGNORECASE)
# GST rates, whole and split into CGST and SGST.
_GST_RATES = [
    Decimal(rate)
    for rate in ("0.125 0.25 0.5 0.75 1 1.5 2.5 3 5 6 7.5 9 12 14 18 20 28 40".split())
]
_RATE_TOLERANCE = Decimal("0.05")


def _surroundings(value: str, pages: list[PageText]) -> Iterator[tuple[str, str]]:
    """Return what is printed before and after the value on its line, for each place."""
    pattern = printed_pattern(value)
    for page in pages:
        for match in pattern.finditer(page.text):
            start = page.text.rfind("\n", 0, match.start()) + 1
            end = page.text.find("\n", match.end())
            before = page.text[start : match.start()]
            if not before.strip() and _LONE_MINUS.search(page.text[:start]):
                before = "- "  # The sign was left behind at the end of the line above.
            yield (
                before,
                page.text[match.end() : end if end >= 0 else None],
            )


def is_printed_negative(value: str, pages: list[PageText]) -> bool:
    """True if the amount has a minus sign, brackets or "Cr" anywhere it is printed.

    One such place is enough, because it is not known which one the AI meant.
    """
    return any(
        _NEGATIVE_BEFORE.search(before)
        or _NEGATIVE_AFTER.match(after)
        or (_BRACKET_BEFORE.search(before) and _BRACKET_AFTER.match(after))
        for before, after in _surroundings(value, pages)
    )


def is_printed_percentage(value: str, pages: list[PageText]) -> bool:
    """True if the number is a percentage everywhere it is printed."""
    places = [_PERCENT_AFTER.match(after) for _, after in _surroundings(value, pages)]
    return bool(places) and all(places)


def is_probably_tax_rate(amount: Decimal, taxable: Decimal | None) -> bool:
    """True for a tax of exactly 9.00, for example, on an amount where no GST rate gives 9.00."""
    if not taxable or amount not in _GST_RATES:
        return False
    return not any(abs(taxable * rate / 100 - amount) <= _RATE_TOLERANCE for rate in _GST_RATES)
