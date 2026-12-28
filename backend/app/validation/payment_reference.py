"""Reads the reference number of a payment, such as its UTR, without the AI.

A reference looks like a bank account number, so redaction.py removes it from the text that is sent
to the AI service. It is read here instead, on the server, and only next to a label that names it.
"""

import re

from app.processing.pdf_parser import PageText
from app.schemas.extraction import ReviewReason
from app.validation.invoice_fields import CheckedField
from app.validation.parsing import is_gstin, parse_date

FIELD = "reference_number"
MIN_DIGITS = 4

_NUMBER_WORD = r"(?:no|nos|number|num|id|#)(?![a-z])"
# From the best label to the weakest. A slip can print a UTR beside the bank's own number.
_LABELS = (
    rf"(?:utr|rrn)(?![a-z])(?:[ ./]{{0,3}}(?:{_NUMBER_WORD}|ref(?:erence)?(?![a-z])))*",
    rf"(?:ref(?:erence)?|transaction|txn|payment)[ .]{{0,3}}{_NUMBER_WORD}",
    rf"(?:cheque|chq|dd)[ .]{{0,3}}{_NUMBER_WORD}",
)
_VALUE = r"(?P<value>[a-z0-9](?:[a-z0-9]|[/-](?=[a-z0-9])){5,39})(?![\w@]|[/.,-]\w)"
# "UTR No. (NEFT): N339...", or the number alone on the next line.
_GAP = r"[ .]{0,3}(?:\([^)\n]{1,20}\))?[ \u00a0.:#-]{0,40}"
_PATTERNS = [
    re.compile(
        rf"(?<![a-z]){label}{_GAP}(?:{_VALUE}|\n[ ]{{0,40}}{_VALUE.replace('value', 'below')}"
        r"[ ]*(?=\n|\Z))",
        re.IGNORECASE,
    )
    for label in _LABELS
]
# "Invoice Ref No" and "Customer Reference No" name something else.
_OTHER_OWNER = re.compile(
    r"(?<![a-z])(?:invoice|inv|bill|p\.?o\.?|order|challan|customer|your|our)[ .:'/-]{0,3}\Z",
    re.IGNORECASE,
)
_IFSC = re.compile(r"[A-Z]{4}[0O][A-Z0-9]{6}", re.IGNORECASE)


def read_reference(pages: list[PageText]) -> CheckedField:
    """Return the field. With several candidates the first is shown, and a person has to check."""
    result = CheckedField(FIELD, "string", method="pdf_text")
    for pattern in _PATTERNS:
        found: dict[str, tuple[str, PageText]] = {}
        for page in pages:
            for text in (page.text, page.original_order):
                for value in _candidates(pattern, text):
                    found.setdefault(re.sub(r"\W", "", value).casefold(), (value, page))
        if found:
            value, page = next(iter(found.values()))
            result.value = result.source_text = value
            result.page_number, result.method = page.number, page.method
            if len(found) > 1:
                result.flag(ReviewReason.SEVERAL_REFERENCES)
            return result
    result.flag(ReviewReason.NOT_FOUND)
    return result


def _candidates(pattern: re.Pattern[str], text: str) -> list[str]:
    values = []
    for match in pattern.finditer(text):
        if _OTHER_OWNER.search(text[max(0, match.start() - 20) : match.start()]):
            continue
        value = match["value"] or match["below"]
        is_other = parse_date(value) or is_gstin(value.upper()) or _IFSC.fullmatch(value)
        if sum(char.isdigit() for char in value) >= MIN_DIGITS and not is_other:
            values.append(value)
    return values
