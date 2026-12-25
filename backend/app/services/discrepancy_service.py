"""Keeps the discrepancies that the checks find, and what people decided about them (WF-010).

A run never closes a discrepancy. It only marks one that it no longer finds.
"""

from typing import Any

from bson import ObjectId
from pymongo.database import Database

from app.core.errors import AppError, ConflictError, NotFoundError
from app.db.repository import TenantRepository, utc_now
from app.schemas.matching import DiscrepancyStatus, DiscrepancyUpdate, Severity
from app.services import audit_service, checklist_service, match_inputs, transaction_service
from app.validation.matching import Check

CLOSED = {DiscrepancyStatus.RESOLVED, DiscrepancyStatus.DISMISSED}
SEVERITY_ORDER = {severity.value: index for index, severity in enumerate(Severity)}


class NoteRequiredError(AppError):
    status_code = 422


def _discrepancies(db: Database) -> TenantRepository:
    return TenantRepository(db, "discrepancies")


# --- Called by a run of the checks -------------------------------------------


def save_found(db: Database, user: dict, transaction_id: ObjectId, found: list[Check]) -> None:
    organisation_id = user["organisation_id"]
    existing = {
        item["match_key"]: item
        for item in _discrepancies(db).find_all(
            organisation_id, {"transaction_id": transaction_id}, [("_id", 1)]
        )
    }
    for check in found:
        current = existing.pop(check.key, None)
        if current is None:
            _create(db, organisation_id, transaction_id, check)
        else:
            _update_found(db, user, current, check)
    for current in existing.values():
        if current["found_in_last_run"]:
            _change(db, organisation_id, current, {"found_in_last_run": False})


def _found_values(check: Check) -> dict[str, Any]:
    return {
        "label": check.label,
        "outcome": check.outcome.value,
        "discrepancy_type": check.discrepancy_type.value,
        "severity": check.severity.value,
        "source_document_ids": check.documents,
        "compared_values": check.values,
        "explanation": check.explanation,
        "found_in_last_run": True,
    }


def _create(db: Database, organisation_id: ObjectId, transaction_id: ObjectId, check: Check):
    now = utc_now()
    _discrepancies(db).insert(
        organisation_id,
        {
            "transaction_id": transaction_id,
            "match_key": check.key,
            "rule_code": check.rule_code,
            **_found_values(check),
            "status": DiscrepancyStatus.OPEN.value,
            "version": 1,
            "resolution_note": None,
            "reviewed_by": None,
            "reviewed_at": None,
            "created_at": now,
            "updated_at": now,
        },
    )


def _update_found(db: Database, user: dict, current: dict, check: Check) -> None:
    organisation_id = user["organisation_id"]
    changes = {key: value for key, value in _found_values(check).items() if current[key] != value}
    if not changes:
        return
    is_new = _has_new_values(current, check)
    if current["status"] not in CLOSED:
        _change(db, organisation_id, current, changes)
    elif not is_new:
        # The person decided about these values already.
        if not current["found_in_last_run"]:
            _change(db, organisation_id, current, {"found_in_last_run": True})
    else:
        # The note and the reviewer stay, so that the earlier decision can be read.
        changes["status"] = DiscrepancyStatus.OPEN.value
        updated = _change(db, organisation_id, current, changes)
        _audit(db, user, "discrepancy_reopened", current, updated, "The compared values changed.")


def _has_new_values(current: dict, check: Check) -> bool:
    def plain(values: list[dict]) -> set[tuple]:
        return {(item["label"], item["document_id"], item["value"]) for item in values}

    return not plain(check.values) <= plain(current["compared_values"])


def _change(db: Database, organisation_id: ObjectId, current: dict, changes: dict) -> dict:
    """Save only if nobody changed the record since it was read."""
    updated = _discrepancies(db).update(
        organisation_id,
        current["_id"],
        {**changes, "version": current["version"] + 1, "updated_at": utc_now()},
        only_if={"version": current["version"]},
    )
    if updated is None:
        raise _changed_error()
    return updated


def _changed_error() -> ConflictError:
    return ConflictError(
        "DISCREPANCY_CHANGED",
        "This discrepancy changed after the page was loaded. Check it again and retry.",
    )


# --- Called by people --------------------------------------------------------


def list_for_transaction(
    db: Database,
    organisation_id: ObjectId,
    transaction_id: str,
    status: DiscrepancyStatus | None,
    severity: Severity | None,
) -> dict:
    transaction = transaction_service.get(db, organisation_id, transaction_id)
    filters = {"transaction_id": transaction["_id"]}
    if status:
        filters["status"] = status.value
    if severity:
        filters["severity"] = severity.value
    items = _discrepancies(db).find_all(organisation_id, filters, [("_id", 1)])
    items.sort(key=lambda item: (item["status"] in CLOSED, SEVERITY_ORDER[item["severity"]]))
    return {"items": items}


def get(db: Database, organisation_id: ObjectId, discrepancy_id: str) -> dict:
    item = None
    if ObjectId.is_valid(discrepancy_id):
        item = _discrepancies(db).get(organisation_id, ObjectId(discrepancy_id))
    if item is None:
        raise NotFoundError("DISCREPANCY_NOT_FOUND", "Discrepancy not found.")
    return item


def count_open(db: Database, organisation_id: ObjectId, transaction_id: ObjectId) -> int:
    filters = {"transaction_id": transaction_id, **transaction_service.OPEN_DISCREPANCY}
    counts = _discrepancies(db).count_by(organisation_id, "transaction_id", filters)
    return counts.get(transaction_id, 0)


def update(db: Database, user: dict, discrepancy_id: str, request: DiscrepancyUpdate) -> dict:
    organisation_id = user["organisation_id"]
    current = get(db, organisation_id, discrepancy_id)
    transaction = transaction_service.get_editable(
        db, organisation_id, str(current["transaction_id"])
    )
    if request.version is not None and request.version != current["version"]:
        raise _changed_error()
    if request.status in CLOSED and not request.resolution_note:
        raise NoteRequiredError(
            "NOTE_REQUIRED",
            "Write a note that explains the decision.",
            {"field": "resolution_note"},
        )
    changes = {
        "status": request.status.value,
        "resolution_note": request.resolution_note or current["resolution_note"],
        "reviewed_by": user["_id"],
        "reviewed_at": utc_now(),
    }
    updated = _change(db, organisation_id, current, changes)
    try:
        _audit(db, user, "discrepancy_updated", current, updated, request.resolution_note)
    except Exception:
        # A decision without its audit entry must not stay saved.
        restored = {key: current[key] for key in (*changes, "version", "updated_at")}
        _discrepancies(db).update(
            organisation_id, current["_id"], restored, only_if={"version": updated["version"]}
        )
        raise
    is_current = match_inputs.is_current(db, organisation_id, transaction)
    transaction_service.apply_discrepancies(db, user, transaction["_id"], is_current=is_current)
    checklist_service.refresh(db, transaction)
    return updated


def _audit(
    db: Database, user: dict, action: str, before: dict, after: dict, note: str | None
) -> None:
    def snapshot(item: dict) -> dict:
        keys = ("rule_code", "status", "severity", "explanation", "resolution_note")
        return {key: item[key] for key in keys}

    audit_service.record(
        db,
        user["organisation_id"],
        user["_id"],
        action,
        "discrepancies",
        before["_id"],
        transaction_id=before["transaction_id"],
        previous_value=snapshot(before),
        new_value=snapshot(after),
        note=note,
    )
