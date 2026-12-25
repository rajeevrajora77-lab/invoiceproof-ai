"""Pure functions that check and convert printed text. No AI and no database."""

import re
from datetime import date, datetime
from decimal import Decimal

from app.processing.pdf_parser import PageText
from app.schemas.common import GSTIN_PATTERN

# Indian (2,40,000.00) and international (240,000.00) digit groups. "1.234,56" does not match.
_NUMBER = r"(?P<number>\d{1,3}(?:,\d{2,3})*,\d{3}(?:\.\d+)?|\d+(?:\.\d+)?)"
MINUS = "-\u2010\u2011\u2012\u2013\u2014\u2212"
_SIGN = rf"(?:[{MINUS}]|\([{MINUS}]\))"
_CURRENCY = r"(?:₹|rs\.?|inr)?"
# "-500", "- Rs. 500", "Rs. -500", "(-) 500" and "(500)", with or without spaces.
_START = (
    rf"{_CURRENCY}\s*(?P<open>\()?\s*(?P<sign>{_SIGN})?\s*{_CURRENCY}\s*(?P<late_sign>{_SIGN})?\s*"
)
_MONEY = re.compile(
    rf"{_START}{_NUMBER}\s*(?P<end_sign>{_SIGN}(?!/)|cr\b\.?)?\s*(?:/-|only)?\s*(?P<close>\))?",
    re.IGNORECASE,
)
_QUANTITY = re.compile(
    rf"{_START}{_NUMBER}(?!.*\bcr\b)\s*(?P<end_sign>{_SIGN})?\s*[a-z.]*\s*(?P<close>\))?\s*[a-z.]*",
    re.IGNORECASE,
)
# Separators become spaces first. Numeric dates are read day first, as printed in India.
_DATE_FORMATS = (
    "%d %m %Y",
    "%d %m %y",
    "%Y %m %d",
    "%d %b %Y",
    "%d %b %y",
    "%d %B %Y",
    "%d %B %y",
    "%b %d %Y",
    "%B %d %Y",
)


def printed_pattern(text: str) -> re.Pattern[str] | None:
    """Match the text wherever it is printed, whatever the spacing between its words."""
    words = r"\s+".join(re.escape(word) for word in text.split())
    if not words:
        return None
    # Not inside a longer word or number: "500.00" must not match "2,500.00".
    return re.compile(rf"(?<!\w)(?<!\d[.,]){words}(?!\w)(?![.,]\d)", re.IGNORECASE)


def amount_pattern(text: str) -> re.Pattern[str] | None:
    """Like printed_pattern, but the spaces around a minus sign or brackets do not matter.

    The sign itself does: "-500.00" is not found where only "500.00" is printed.
    """
    parts = re.findall(rf"[{MINUS}()]|[^{MINUS}\s()]+", text)
    if not parts:
        return None
    signed = r"\s*".join(f"[{MINUS}]" if part in MINUS else re.escape(part) for part in parts)
    return re.compile(rf"(?<!\w)(?<!\d[.,]){signed}(?!\w)(?![.,]\d)", re.IGNORECASE)


def find_page(
    text: str, pages: list[PageText], claimed: int | None, is_amount: bool = False
) -> int | None:
    """Return the page where the text is really printed, trying the claimed page first."""
    pattern = amount_pattern(text) if is_amount else printed_pattern(text)
    if pattern is None:
        return None
    for page in sorted(pages, key=lambda page: page.number != claimed):
        if pattern.search(page.text) or pattern.search(page.original_order):
            return page.number
    return None


def _signed(match: re.Match[str]) -> Decimal | None:
    """Apply the printed sign. Two signs, or half a pair of brackets, are not guessed at."""
    signs = [match["sign"], match["late_sign"], match["end_sign"]]
    if bool(match["open"]) != bool(match["close"]) or sum(map(bool, signs)) > 1:
        return None
    number = Decimal(match["number"].replace(",", ""))
    is_negative = bool(match["open"]) or any(signs)
    return -number if is_negative and number else number


def parse_money(text: str) -> Decimal | None:
    match = _MONEY.fullmatch(" ".join(text.split()))
    amount = _signed(match) if match else None
    # More than two decimals or 13 digits before the point is not an invoice amount.
    if (
        amount is None
        or abs(amount) >= Decimal(10) ** 13
        or amount != amount.quantize(Decimal("0.01"))
    ):
        return None
    return amount.quantize(Decimal("0.01"))


def parse_quantity(text: str) -> Decimal | None:
    """Read a number that may be followed by its unit, such as "10 Nos". Also used for rates."""
    match = _QUANTITY.fullmatch(" ".join(text.split()))
    if not match or len(match["number"]) > 20:
        return None
    return _signed(match)


def parse_date(text: str) -> date | None:
    words = re.sub(r"[\s,./-]+", " ", text).strip()
    words = re.sub(r"^(\d{1,2}|[a-z]+ \d{1,2})(st|nd|rd|th)\b", r"\1", words, flags=re.IGNORECASE)
    for date_format in _DATE_FORMATS:
        try:
            return datetime.strptime(words, date_format).date()
        except ValueError:
            continue
    return None


def is_gstin(text: str) -> bool:
    return GSTIN_PATTERN.fullmatch(text) is not None
