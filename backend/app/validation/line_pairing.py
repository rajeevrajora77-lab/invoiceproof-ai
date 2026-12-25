"""Finds which line items of two documents are the same item. No AI and no database."""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

# Share of words that two descriptions must have in common to be a candidate, and how much
# better the best candidate must be than the next one.
_MIN_SCORE = 0.5
_MIN_LEAD = 0.15


@dataclass
class Item:
    """All rows of one item, added up."""

    key: str
    description: str
    # Null when a row has no readable quantity.
    quantity: Decimal | None = Decimal(0)
    rates: set[Decimal] = field(default_factory=set)
    page_number: int | None = None
    # Quantity by document, because goods can arrive with several challans.
    by_document: dict = field(default_factory=dict)
    pages: dict = field(default_factory=dict)


@dataclass
class Pairing:
    # Pairs with the same description.
    exact: list[tuple[Item, Item]] = field(default_factory=list)
    # Pairs with only a similar description. A person has to decide.
    similar: list[tuple[Item, Item]] = field(default_factory=list)
    # Items with several candidates, or without a clear best one, and those candidates.
    unclear: list[tuple[Item, list[Item]]] = field(default_factory=list)
    only_left: list[Item] = field(default_factory=list)
    only_right: list[Item] = field(default_factory=list)


def normalise(description: str | None) -> str:
    """Ignore case, punctuation and spacing: "Hex Nuts, M8" is "hex nuts m8".

    The point of a decimal stays, so that "2.5 mm" is not "25 mm" or "2 5 mm".
    """
    text = (description or "").casefold()
    text = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", text)
    return " ".join(re.sub(r"[^\w.]|_", " ", text).split())


def add_up(rows_by_document: dict) -> list[Item]:
    """Add up repeated rows of the same item. The rows come from one or more documents."""
    items: dict[str, Item] = {}
    for document_id, rows in rows_by_document.items():
        for row in rows:
            key = normalise(row["description"])
            item = items.setdefault(
                key, Item(key, row["description"] or "", page_number=row["page_number"])
            )
            quantity = row["quantity"]
            item.quantity = _add(item.quantity, quantity)
            item.by_document[document_id] = _add(
                item.by_document.get(document_id, Decimal(0)), quantity
            )
            item.pages.setdefault(document_id, row["page_number"])
            if row["rate"] is not None:
                item.rates.add(row["rate"])
    return list(items.values())


def _add(total: Decimal | None, quantity: Decimal | None) -> Decimal | None:
    return None if total is None or quantity is None else total + quantity


def pair(left: list[Item], right: list[Item]) -> Pairing:
    result = Pairing()
    right_by_key = {item.key: item for item in right}
    left_rest = []
    for item in left:
        # A row without a description cannot be recognised.
        other = right_by_key.pop(item.key, None) if item.key else None
        if other:
            result.exact.append((item, other))
        else:
            left_rest.append(item)
    right_rest = list(right_by_key.values())

    left_candidates = {item.key: _candidates(item, right_rest) for item in left_rest}
    right_candidates = {item.key: _candidates(item, left_rest) for item in right_rest}
    settled = defaultdict(set)
    for item in left_rest:
        best = _clear_best(left_candidates[item.key])
        if best and _clear_best(right_candidates[best.key]) is item:
            result.similar.append((item, best))
            settled["left"].add(item.key)
            settled["right"].add(best.key)
    mentioned = set()
    for item in left_rest:
        if item.key in settled["left"]:
            continue
        candidates = [
            other for _, other in left_candidates[item.key] if other.key not in settled["right"]
        ]
        if candidates:
            result.unclear.append((item, candidates))
            mentioned.update(other.key for other in candidates)
        else:
            result.only_left.append(item)
    result.only_right = [
        item for item in right_rest if item.key not in settled["right"] | mentioned
    ]
    return result


def _candidates(item: Item, others: list[Item]) -> list[tuple[float, Item]]:
    scored = [(_score(item.key, other.key), other) for other in others]
    return sorted(
        [entry for entry in scored if entry[0] >= _MIN_SCORE],
        key=lambda entry: (-entry[0], entry[1].key),
    )


def _clear_best(candidates: list[tuple[float, Item]]) -> Item | None:
    if not candidates:
        return None
    if len(candidates) > 1 and candidates[0][0] - candidates[1][0] < _MIN_LEAD:
        return None
    return candidates[0][1]


def _score(left: str, right: str) -> float:
    """Return the share of words in common, or 0 if the sizes or codes contradict each other."""
    words, others = _words(left), _words(right)
    if not words or not others:
        return 0
    codes = {word for word in words if any(char.isdigit() for char in word)}
    other_codes = {word for word in others if any(char.isdigit() for char in word)}
    # "M8" and "M10" are different items, however similar the rest is.
    if not (codes <= other_codes or other_codes <= codes):
        return 0
    return len(words & others) / len(words | others)


def _words(key: str) -> set[str]:
    return {
        word[:-1] if len(word) > 3 and word.endswith("s") and word.isalpha() else word
        for word in key.split()
    }
