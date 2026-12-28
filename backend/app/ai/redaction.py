"""Removes contact, bank and identity details before text leaves the server (NFR-011).

When a number could be either private or harmless, it is removed. The invoice field it might
have been then becomes null and is flagged for review, which is safer than a leak. Values that
the invoice needs are recognised first and protected: GSTINs, amounts, and numbers whose label
says that they identify a document.
"""

import re
from collections.abc import Callable

HIDDEN = "[removed]"

_SEP = r"[ \u00a0.\u2010-\u2015-]"
# What may stand between a label and its value. The value can be on the next line.
_GAP = r"[ \u00a0.:#\u2010-\u2015-]*(?:\r?\n[ \u00a0]*)?"
_NUMBER_WORD = r"(?:[ .]*(?:no|nos|number|num|code|id|#)\b)?"


def _compile(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# Repeats are limited, so that odd text cannot make the search slow.

# --- Never changed -----------------------------------------------------------

_DOCUMENT_WORDS = (
    r"(?:tax[ ]+)?invoice|inv|bill|challan|d\.?c\.?|p\.?[ ]?o\.?|purchase[ ]+order|order|"
    r"e-?[ ]?way[ ]*bill|ewb|ack|acknowledgement"
)
_PROTECTED = [
    # A GSTIN contains a PAN, and scans can put spaces in it.
    _compile(r"(?<!\w)\d{2}[ -]?[A-Z]{5}[ ]?\d{4}[ ]?[A-Z][ -]?[1-9A-Z][ ]?Z[ ]?[0-9A-Z](?!\w)"),
    # "Invoice No: 202612000104". A label is needed, so a bare number is not protected.
    _compile(
        rf"(?<!\w)(?:{_DOCUMENT_WORDS})[ .]*(?:no|nos|number|num|id|#)\b{_GAP}"
        r"(?=[\w/-]{0,60}\d)[\w/-]{1,80}"
    ),
    # "INV-9876543210", where the number itself says what it is.
    _compile(r"(?<!\w)(?:INV|BILL|PO|DC|CN|DN)[/-][\w/-]{0,60}\d[\w/-]{0,60}"),
    # The e-invoice reference (IRN): 64 hexadecimal digits.
    _compile(r"(?<!\w)[0-9a-f]{64}(?!\w)"),
    # An amount with a currency sign or decimals: "Rs. 1234567890", "9876543210.00".
    _compile(r"(?:₹|(?<!\w)(?:rs|inr)\.?)[ ]*\d[\d,]*(?:\.\d{1,2})?(?!\d)"),
    _compile(r"(?<![\w.])\d+\.\d{2}(?![\w.])"),
]

# --- Always removed ----------------------------------------------------------

_PHONE_WORDS = r"phone|mobile|mob|telephone|tel|ph|cell|contact|whatsapp|fax"
_ACCOUNT_WORDS = r"a/c|a\.c\.|ac(?=[ .]*no)|acct|account|bank[ ]+a/c|bank[ ]+account"
_AADHAAR_WORDS = r"aadhaar|aadhar|adhaar|adhar|uidai|uid|vid"

# "name@domain" is an email or a UPI ID. After a tax or a quantity, "@" means "at the rate of":
# "CGST@9%", "10@Rs.250" and "IGST@Nil" have no name after it.
_ADDRESS = _compile(
    r"[\w.+-]{1,64}(?:@|[ ]@[ ]?(?=[a-z][\w-]*\.[a-z]{2})|@[ ](?=[a-z][\w-]*\.[a-z]{2}))"
    r"(?!(?:rs|inr|nil|zero|exempt)(?![a-z]))[a-z][\w-]*(?:\.[\w-]+)*"
)
_LABELLED = [
    # One number, or groups such as "2345 6789".
    _compile(
        rf"((?<![a-z])(?:{_PHONE_WORDS}){_NUMBER_WORD}{_GAP})"
        r"\+?(?:\d{6,18}|\d{2,5}[ -]\d{3,8}(?:[ -]\d{3,5})?)(?!\d)"
    ),
    _compile(
        rf"((?<![a-z])(?:{_ACCOUNT_WORDS}|{_AADHAAR_WORDS}){_NUMBER_WORD}{_GAP})"
        rf"(?:\d{{6,20}}|\d{{3,6}}(?:{_SEP}\d{{3,8}}){{1,5}})(?!\d)"
    ),
    _compile(
        rf"((?<![a-z])(?:ifsc|ifs|rtgs|neft){_NUMBER_WORD}{_GAP})[A-Z]{{4}}[ ]?[0O][ ]?\w{{6}}\b"
    ),
    _compile(rf"((?<![a-z])pan{_NUMBER_WORD}{_GAP})[A-Z]{{5}}[ -]?\d{{4}}[ -]?[A-Z]\b"),
]
_UNLABELLED = [
    # Indian mobile: +91 98765 43210, 098765-43210, 987-654-3210.
    _compile(
        rf"(?<!\d)(?:\(?(?:\+|00)?91\)?{_SEP}?|0)?"
        rf"(?:[6-9]\d{{4}}{_SEP}?\d{{5}}|[6-9]\d{{2}}-\d{{3}}-\d{{4}})(?!\d)"
    ),
    # Landline with its area code: 022-23456789, (022) 2345 6789.
    _compile(rf"(?<!\d)(?:\(0\d{{2,4}}\)|0\d{{2,4}}){_SEP}?[ ]?[2-7]\d{{2,3}}{_SEP}?\d{{4}}(?!\d)"),
    # A number of any other country.
    _compile(r"(?<!\w)\+\d{1,3}(?:[ -]?\d){7,12}(?!\d)"),
    # A bank account or an Aadhaar in one piece. Shorter numbers can be HSN codes.
    _compile(r"(?<!\d)\d{9,20}(?!\d)"),
    _compile(r"(?<!\w)[A-Z]{4}0[A-Z0-9]{6}(?!\w)"),
    # The same IFSC with the letter O, as scans often read it.
    re.compile(r"(?<!\w)[A-Z]{4}O\d{6}(?!\w)"),
    _compile(r"(?<!\w)[A-Z]{5}\d{4}[A-Z](?!\w)"),
]
# An Aadhaar (three groups) or a card or account number (four or five).
_GROUPS_OF_FOUR = _compile(rf"(?<!\d)(?<!\d[.,])\d{{4}}(?:{_SEP}\d{{4}}){{2,4}}(?![.,]?\d)")
_DECIMAL_AMOUNT = re.compile(r"\d\.\d{2}(?!\d)")


def remove_personal_details(text: str) -> str:
    """Return the text without emails, UPI IDs, phone, account, IFSC, PAN and Aadhaar numbers."""
    # Addresses and labelled numbers go first, so that nothing next to them is protected.
    text = _ADDRESS.sub(HIDDEN, text)
    for pattern in _LABELLED:
        text = _outside_protected(pattern, text, lambda match: match[1] + HIDDEN)
    for pattern in _UNLABELLED:
        text = _outside_protected(pattern, text, lambda match: HIDDEN)
    return _outside_protected(_GROUPS_OF_FOUR, text, _hide_groups)


def _outside_protected(
    pattern: re.Pattern[str], text: str, replace: Callable[[re.Match[str]], str]
) -> str:
    protected = [match.span() for rule in _PROTECTED for match in rule.finditer(text)]

    def decide(match: re.Match[str]) -> str:
        start, end = match.span()
        # The label of a labelled number is kept, so only the number itself counts.
        if match.re.groups:
            start = match.end(1)
        if any(start < stop and begin < end for begin, stop in protected):
            return match[0]
        return replace(match)

    return pattern.sub(decide, text)


def _hide_groups(match: re.Match[str]) -> str:
    """Tell "2345 6789 0124" from an HSN code, a quantity and a rate side by side."""
    digits = re.sub(r"\D", "", match[0])
    if len(digits) == 12 and is_aadhaar(digits):
        return HIDDEN
    before = match.string[max(0, match.start() - 200) : match.start()].rpartition("\n")[2]
    after = match.string[match.end() : match.end() + 200].partition("\n")[0]
    return match[0] if _DECIMAL_AMOUNT.search(f"{before} {after}") else HIDDEN


_VERHOEFF_PRODUCT = (
    "0123456789",
    "1234067895",
    "2340178956",
    "3401289567",
    "4012395678",
    "5987604321",
    "6598710432",
    "7659821043",
    "8765932104",
    "9876543210",
)
_VERHOEFF_SHIFT = (
    "0123456789",
    "1576283094",
    "5803796142",
    "8916043527",
    "9453126870",
    "4286573901",
    "2793806415",
    "7046913258",
)


def is_aadhaar(digits: str) -> bool:
    """Check the last digit of an Aadhaar number (the Verhoeff algorithm)."""
    check = 0
    for position, digit in enumerate(reversed(digits)):
        shifted = _VERHOEFF_SHIFT[position % 8][int(digit)]
        check = int(_VERHOEFF_PRODUCT[check][int(shifted)])
    return check == 0
