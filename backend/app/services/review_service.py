"""Confirm and correct extracted fields (API-023 and API-024, WF-008).

The AI's value (extracted_value) and where it came from (source_text, page_number) are never
changed here. A correction is kept beside them in override_value, and every review writes an
audit entry with the old and new values.
"""

import re
from datetime import date
from decimal import Decimal
from typing import Any

from bson import Decimal128, ObjectId
from pymongo.database import Database

from app.core.errors import AppError, ConflictError, NotFoundError
from app.db.repository import TenantRepository, utc_now
from app.schemas.common import GSTIN_PATTERN
from app.schemas.extraction import (
    ConfirmFieldRequest,
    CorrectFieldRequest,
    LineItemIn,
    ProcessingStatus,
    ReviewStatus,
)
from app.services import audit_service, document_service, transaction_service

MAX_TEXT = 500
MAX_ROWS = 300
_AMOUNT = re.compile(r"-?\d{1,13}(\.\d{1,2})?")
# Quantities and rates can have more decimals than money, such as 2.5 kg at 12.3456.
_NUMBER = re.compile(r"-?\d{1,15}(\.\d{1,6})?")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class InvalidValueError(AppError):
    status_code = 422


def _fields(db: Database) -> TenantRepository:
    return TenantRepository(db, "extracted_fields")


def effective_value(item: dict) -> Any:
    corrected = item["review_status"] == ReviewStatus.CORRECTED
    return item["override_value" if corrected else "extracted_value"]


def confirm(db: Database, user: dict, field_id: str, request: ConfirmFieldRequest) -> dict:
    """Accept the AI's value as it is. An empty field means "not printed on this invoice"."""
    item = _reviewable(db, user, field_id, request.extraction_run_id)
    return _save(db, user, item, ReviewStatus.CONFIRMED, None, request.note)


def correct(db: Database, user: dict, field_id: str, request: CorrectFieldRequest) -> dict:
    """Replace the AI's value. A null value rejects it, and then a note is required."""
    item = _reviewable(db, user, field_id, request.extraction_run_id)
    if request.override_value is None and not request.note:
        raise InvalidValueError(
            "REASON_REQUIRED", "Say why the value is rejected.", {"field": "note"}
        )
    value = _checked(item, request.override_value)
    return _save(db, user, item, ReviewStatus.CORRECTED, value, request.note)


def _reviewable(db: Database, user: dict, field_id: str, seen_run_id: str | None) -> dict:
    organisation_id = user["organisation_id"]
    item = None
    if ObjectId.is_valid(field_id):
        item = _fields(db).get(organisation_id, ObjectId(field_id))
    if item is None:
        raise NotFoundError("FIELD_NOT_FOUND", "Extracted field not found.")
    transaction_service.get_editable(db, organisation_id, str(item["transaction_id"]))
    document = document_service.get(db, organisation_id, str(item["document_id"]))
    if document["processing_status"] == ProcessingStatus.PROCESSING:
        raise ConflictError(
            "EXTRACTION_IN_PROGRESS",
            "This document is being extracted. Review its fields when that has finished.",
        )
    if seen_run_id is not None and str(item.get("extraction_run_id")) != seen_run_id:
        raise _changed_error()
    return item


def _changed_error() -> ConflictError:
    return ConflictError(
        "FIELD_CHANGED",
        "This field changed after the page was loaded, for example by a new extraction. "
        "Check the current value and try again.",
    )


def _save(
    db: Database,
    user: dict,
    item: dict,
    status: ReviewStatus,
    value: Any,
    note: str | None,
) -> dict:
    now = utc_now()
    changes = {
        "review_status": status.value,
        "override_value": value,
        "reviewed_by": user["_id"],
        "reviewed_at": now,
        "updated_at": now,
    }
    # Only if nothing changed the field since it was read: not another reviewer, not an
    # extraction. Otherwise one of the two would be lost without anyone noticing.
    updated = _fields(db).update(
        user["organisation_id"],
        item["_id"],
        changes,
        only_if={
            "updated_at": item["updated_at"],
            "extraction_run_id": item.get("extraction_run_id"),
        },
    )
    if updated is None:
        raise _changed_error()
    action = f"extracted_field_{status.value}"
    try:
        audit_service.record(
            db,
            user["organisation_id"],
            user["_id"],
            action,
            "extracted_fields",
            item["_id"],
            transaction_id=item["transaction_id"],
            previous_value=_audit_value(item),
            new_value=_audit_value(updated),
            note=note,
        )
    except Exception:
        # A review without its audit entry must not stay saved.
        _fields(db).update(
            user["organisation_id"],
            item["_id"],
            {key: item.get(key) for key in changes},
            only_if={"updated_at": now},
        )
        raise
    transaction_service.reopen_review(db, user, item["transaction_id"])
    updated["effective_value"] = effective_value(updated)
    return updated


def _audit_value(item: dict) -> dict:
    return {
        "field_name": item["field_name"],
        "review_status": item["review_status"],
        "override_value": _as_text(item.get("override_value")),
        "extracted_value": _as_text(item.get("extracted_value")),
        "extraction_run_id": item.get("extraction_run_id"),
    }


def _as_text(value: Any) -> Any:
    if isinstance(value, Decimal128):
        return format(value.to_decimal(), "f")
    if isinstance(value, list):
        return [{key: _as_text(cell) for key, cell in row.items()} for row in value]
    return value


# --- Checks on typed values, by field type ------------------------------------


def _checked(item: dict, value: str | list[LineItemIn] | None) -> Any:
    if value is None:
        return None
    value_type = item["value_type"]
    if value_type == "line_items":
        if not isinstance(value, list):
            raise _invalid("Send the line items as a list of rows.")
        return _line_items(value)
    if isinstance(value, list):
        raise _invalid("Send this value as text.")
    if value_type == "decimal":
        return Decimal128(_amount(value, "The amount"))
    if value_type == "date":
        return _date(value)
    return _text(value, item["field_name"].endswith("_gstin"))


def _invalid(message: str, field: str = "override_value") -> InvalidValueError:
    return InvalidValueError("INVALID_VALUE", message, {"field": field})


def _text(value: str, is_gstin: bool) -> str:
    text = " ".join(value.split())
    if not text or len(text) > MAX_TEXT:
        raise _invalid(f"Enter between 1 and {MAX_TEXT} characters.")
    if is_gstin:
        text = text.replace(" ", "").upper()
        if not GSTIN_PATTERN.fullmatch(text):
            raise _invalid("GSTIN must be 15 characters, for example 27AABCA1234F1Z5.")
    return text


def _date(value: str) -> str:
    text = value.strip()
    try:
        if not _ISO_DATE.fullmatch(text):
            raise ValueError
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise _invalid("Enter a real date as YYYY-MM-DD, for example 2026-12-05.") from None


def _amount(value: str, label: str, field: str = "override_value") -> Decimal:
    text = value.strip()
    if not _AMOUNT.fullmatch(text):
        raise _invalid(
            f'{label} must be a number with at most 2 decimals, for example "1234.50".', field
        )
    return Decimal(text).quantize(Decimal("0.01"))


def _number(value: str | None, label: str, field: str) -> Decimal128 | None:
    if value is None or not value.strip():
        return None
    text = value.strip()
    if not _NUMBER.fullmatch(text):
        raise _invalid(f'{label} must be a number, for example "12.5".', field)
    return Decimal128(Decimal(text))


def _line_items(rows: list[LineItemIn]) -> list[dict]:
    if not 1 <= len(rows) <= MAX_ROWS:
        raise _invalid(
            f"Send between 1 and {MAX_ROWS} rows. To say there are none, reject the field."
        )
    checked = []
    for index, row in enumerate(rows, start=1):
        where = f"override_value.{index - 1}"
        description = " ".join((row.description or "").split())
        if not description or len(description) > MAX_TEXT:
            raise _invalid(
                f"Row {index}: enter a description of 1 to {MAX_TEXT} characters.",
                f"{where}.description",
            )
        amount = None
        if row.amount is not None and row.amount.strip():
            amount = Decimal128(_amount(row.amount, f"Row {index}: the amount", f"{where}.amount"))
        checked.append(
            {
                "description": description,
                "quantity": _number(row.quantity, f"Row {index}: quantity", f"{where}.quantity"),
                "rate": _number(row.rate, f"Row {index}: rate", f"{where}.rate"),
                "amount": amount,
                "page_number": row.page_number,
            }
        )
    return checked
