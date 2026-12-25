"""Reads the discount, charge and tax lines around an invoice's totals, and checks the sums.

These lines are used only to decide whether a difference has a printed explanation. They never
become the value of a field.
"""

import re
from collections import Counter
from decimal import Decimal
from itertools import combinations
from typing import Any, NamedTuple

from app.processing.pdf_parser import PageText
from app.validation.parsing import amount_pattern, parse_money, printed_pattern

# Every combination of these lines is tried, so their number has to stay small.
_MAX_LINES = 10

_DEDUCTION = re.compile(r"\b(?:less|discount|disc|rebate|allowance|credit|deductions?)\b", re.I)
_CHARGE = re.compile(
    r"\b(?:freight|packing|forwarding|insurance|handling|loading|transport(?:ation)?"
    r"|shipping|delivery|courier|cartage|p[ ]?&[ ]?f)\b",
    re.I,
)
_SIGNED = re.compile(r"\b(?:round(?:ed|ing)?[ -]?off|rounding|adjustments?)\b", re.I)
_TAX = re.compile(r"(?<!\w)(?P<kind>[csi]|ut)\.?g\.?s\.?t\b\.?|\b(?:cess|tcs)\b", re.I)
_TAX_FIELDS = {"c": "cgst_amount", "s": "sgst_amount", "ut": "sgst_amount", "i": "igst_amount"}
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?(?![\d%]|[ ]*%)")
_ROW_NUMBER = re.compile(r"[ ]*(\d{1,3})[.)]?[ ]+(?=.*[a-z]).*\d\.\d{2}\)?[ ]*$", re.I)


class PrintedTotals(NamedTuple):
    before_tax: list[Decimal]  # discounts and charges above the first tax line
    after_tax: list[Decimal]
    taxes: list[tuple[str | None, Decimal]]  # the field that the tax belongs to, and its amount

    @property
    def adjustments(self) -> list[Decimal]:
        return self.before_tax + self.after_tax


def read_totals(pages: list[PageText]) -> PrintedTotals:
    totals = PrintedTotals([], [], [])
    for line in (line for page in pages for line in page.text.splitlines()):
        amount = _last_amount(line)
        if not amount:
            continue
        taxes = list(_TAX.finditer(line))
        if taxes:
            # A line with several taxes is a table, where the last amount could be any of them.
            if len(taxes) == 1:
                kind = (taxes[0]["kind"] or "").lower()
                totals.taxes.append((_TAX_FIELDS.get(kind), amount))
            continue
        if _SIGNED.search(line):
            adjustment = amount
        elif _DEDUCTION.search(line):
            adjustment = -abs(amount)
        # A charge with a quantity or a row number is a billed row, not an addition to the total.
        elif _CHARGE.search(line) and len(_NUMBER.findall(line)) == 1:
            adjustment = amount
        else:
            continue
        (totals.after_tax if totals.taxes else totals.before_tax).append(adjustment)
    return totals


def _last_amount(line: str) -> Decimal | None:
    """Return the amount that ends the line, with its sign."""
    words = line.split()
    # The longest ending comes first, so that "(-) 2,000.00" keeps its sign.
    for start in range(max(0, len(words) - 4), len(words)):
        amount = parse_money(" ".join(words[start:]))
        if amount is not None:
            return amount
    return None


def explains(difference: Decimal, amounts: list[Decimal], tolerance: Decimal) -> bool:
    """True if there is no difference, or if some of the printed amounts add up to it."""
    if abs(difference) <= tolerance:
        return True
    return len(amounts) <= _MAX_LINES and any(
        abs(sum(chosen) - difference) <= tolerance
        for size in range(1, len(amounts) + 1)
        for chosen in combinations(amounts, size)
    )


def total_contradicts_taxes(
    taxable: Decimal, total: Decimal, printed: PrintedTotals, tolerance: Decimal
) -> bool:
    """Check the total when the tax itself is not known. When in doubt, the answer is False."""
    difference = total - taxable
    taxes = [amount for _, amount in printed.taxes]
    if not taxes:
        # A total can equal the taxable value, or exceed it by a tax that could not be read.
        return 0 < total < taxable and not explains(difference, printed.adjustments, tolerance)
    if len(taxes) + len(printed.after_tax) > _MAX_LINES:
        return False
    return abs(difference) <= tolerance or not explains(
        difference, taxes + printed.after_tax, tolerance
    )


def is_row_consistent(
    row: dict[str, Any], amount_text: str, pages: list[PageText], tolerance: Decimal
) -> bool:
    """Compare quantity × rate with the amount, allowing for a discount or tax on the same line."""
    amount = row["amount"]
    product = row["quantity"] * row["rate"]
    # A returned item is often printed with a minus sign on its amount only.
    if amount < 0 < product:
        product = -product
    if abs(product - amount) <= tolerance:
        return True
    pattern = amount_pattern(amount_text)
    lines = [line for page in pages for line in page.text.splitlines() if pattern.search(line)]
    return any(_explained_on_line(product, amount, line, row, tolerance) for line in lines)


def _explained_on_line(
    product: Decimal, amount: Decimal, line: str, row: dict[str, Any], tolerance: Decimal
) -> bool:
    percentages = [Decimal(text) / 100 for text in re.findall(r"(\d{1,2}(?:\.\d+)?)[ ]*%", line)]
    others = Counter(Decimal(text.replace(",", "")) for text in _NUMBER.findall(line))
    others -= Counter(abs(row[name]) for name in ("quantity", "rate", "amount"))
    sign = -1 if product < 0 else 1
    discounted = [product, *(product * (1 - share) for share in percentages)]
    discounted += [product - sign * number for number in others if number < abs(product)]
    return any(
        abs(net * (1 + share) - amount) <= tolerance
        for net in discounted
        for share in (0, *percentages)
    )


def has_repeated_row(rows: list[tuple[str | None, ...]], pages: list[PageText]) -> bool:
    """True if the same row was extracted more often than it is printed.

    Each row is its description, quantity, rate and amount, as printed.
    """
    for (description, *_, amount), times in Counter(rows).items():
        if times == 1 or description is None or amount is None:
            continue
        printed = min(
            _times_printed(printed_pattern(description), pages),
            _times_printed(amount_pattern(amount), pages),
        )
        if 0 < printed < times:
            return True
    return False


def _times_printed(pattern: re.Pattern[str], pages: list[PageText]) -> int:
    in_rows = sum(len(pattern.findall(page.text)) for page in pages)
    return max(in_rows, sum(len(pattern.findall(page.original_order)) for page in pages))


def count_numbered_rows(pages: list[PageText]) -> int:
    """Return how far the table's own row numbers go: 1, 2, 3 and so on. 0 without them."""
    highest = current = 0
    for line in (line for page in pages for line in page.text.splitlines()):
        match = _ROW_NUMBER.match(line)
        if not match:
            continue
        number = int(match[1])
        if number == current + 1:
            current = number
        elif number == 1:
            current = 1
        highest = max(highest, current)
    return highest
