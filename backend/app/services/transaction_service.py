import re
from typing import Any

from bson import Decimal128, ObjectId
from pymongo.database import Database

from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.db.repository import TenantRepository, utc_now
from app.schemas.extraction import ProcessingStatus
from app.schemas.transaction import (
    TransactionCreate,
    TransactionStatus,
    TransactionUpdate,
)
from app.services import audit_service, buyer_service, checklist_service

ARCHIVED = TransactionStatus.ARCHIVED.value
OPEN_DISCREPANCY = {"status": {"$in": checklist_service.OPEN_STATUSES}}


def _transactions(db: Database) -> TenantRepository:
    return TenantRepository(db, "transactions")


def _to_bson(values: dict[str, Any]) -> dict[str, Any]:
    """Store money as Decimal128 and enums as plain strings."""
    stored = dict(values)
    if stored.get("expected_amount") is not None:
        stored["expected_amount"] = Decimal128(stored["expected_amount"])
    if "transaction_type" in stored:
        stored["transaction_type"] = stored["transaction_type"].value
    return stored


def create(db: Database, user: dict, payload: TransactionCreate) -> dict:
    organisation_id = user["organisation_id"]
    buyer = buyer_service.get(db, organisation_id, payload.buyer_id)
    now = utc_now()
    transaction_id = ObjectId()
    # The checklist goes first: if the next write fails, an unused checklist is harmless,
    # but a transaction without a checklist would be broken.
    checklist = checklist_service.create(
        db, organisation_id, transaction_id, payload.transaction_type, now
    )
    transaction = _transactions(db).insert(
        organisation_id,
        {
            **_to_bson(payload.model_dump()),
            "_id": transaction_id,
            "buyer_id": buyer["_id"],
            "summary_invoice_total": None,
            "summary_total_paid": None,
            "summary_balance_due": None,
            "status": TransactionStatus.DRAFT.value,
            "owner_user_id": user["_id"],
            "created_at": now,
            "updated_at": now,
        },
    )
    _audit(db, user, "transaction_created", transaction_id)
    return {**transaction, "checklist_id": checklist["_id"]}


def get(db: Database, organisation_id: ObjectId, transaction_id: str) -> dict:
    transaction = None
    if ObjectId.is_valid(transaction_id):
        transaction = _transactions(db).get(organisation_id, ObjectId(transaction_id))
    if transaction is None:
        raise NotFoundError("TRANSACTION_NOT_FOUND", "Transaction not found.")
    return transaction


def get_editable(db: Database, organisation_id: ObjectId, transaction_id: str) -> dict:
    transaction = get(db, organisation_id, transaction_id)
    if transaction["status"] == ARCHIVED:
        raise _archived_error()
    return transaction


def _archived_error() -> BusinessRuleError:
    return BusinessRuleError("TRANSACTION_ARCHIVED", "An archived transaction cannot be changed.")


def get_detail(db: Database, organisation_id: ObjectId, transaction_id: str) -> dict:
    transaction = get(db, organisation_id, transaction_id)
    buyer = buyer_service.get(db, organisation_id, str(transaction["buyer_id"]))
    return {**_with_counts(db, organisation_id, [transaction])[0], "buyer": buyer}


def list_transactions(
    db: Database,
    organisation_id: ObjectId,
    *,
    status: TransactionStatus | None,
    buyer_id: str | None,
    search: str | None,
    page: int,
    limit: int,
) -> tuple[list[dict], int]:
    filters: dict[str, Any] = {}
    if status:
        filters["status"] = status.value
    if buyer_id:
        filters["buyer_id"] = ObjectId(buyer_id)
    if search:
        filters["invoice_reference"] = {"$regex": re.escape(search), "$options": "i"}
    sort = [("created_at", -1), ("_id", -1)]
    items, total = _transactions(db).list_page(organisation_id, filters, sort, page, limit)
    return _with_counts(db, organisation_id, items), total


def update(db: Database, user: dict, transaction_id: str, payload: TransactionUpdate) -> dict:
    organisation_id = user["organisation_id"]
    current = get(db, organisation_id, transaction_id)
    requested = _to_bson(payload.model_dump(exclude_unset=True))
    changes = {key: value for key, value in requested.items() if current[key] != value}
    if not changes and current["status"] != ARCHIVED:
        return current
    updated = _transactions(db).update(
        organisation_id,
        current["_id"],
        {**changes, "updated_at": utc_now()},
        only_if={"status": {"$ne": ARCHIVED}},
    )
    if updated is None:
        raise _archived_error()
    if "transaction_type" in changes:
        checklist_service.refresh(db, updated)
        reopen_review(db, user, current["_id"])
        updated = get(db, organisation_id, transaction_id)
    _audit(
        db,
        user,
        "transaction_updated",
        current["_id"],
        previous_value={key: current[key] for key in changes},
        new_value=changes,
    )
    return updated


def mark_in_review(db: Database, user: dict, transaction_id: ObjectId) -> None:
    """Move a draft on once a document was extracted. Any other status stays as it is."""
    _move_to_review(db, user, transaction_id, TransactionStatus.DRAFT)


def reopen_review(db: Database, user: dict, transaction_id: ObjectId) -> None:
    """Take "ready_for_export" back, because a document or field changed after the checks."""
    _move_to_review(db, user, transaction_id, TransactionStatus.READY_FOR_EXPORT)


def _move_to_review(
    db: Database, user: dict, transaction_id: ObjectId, before: TransactionStatus
) -> None:
    changes = {"status": TransactionStatus.IN_REVIEW.value}
    previous = {"status": before.value}
    updated = _transactions(db).update(
        user["organisation_id"],
        transaction_id,
        {**changes, "updated_at": utc_now()},
        only_if=previous,
    )
    if updated is not None:
        _audit(
            db,
            user,
            "transaction_updated",
            transaction_id,
            previous_value=previous,
            new_value=changes,
        )


def apply_discrepancies(
    db: Database,
    user: dict,
    transaction_id: ObjectId,
    *,
    is_current: bool,
    summary: dict[str, Any] | None = None,
) -> dict:
    """Set the status from the open discrepancies, and save new summary amounts if given.

    Without open ones it is ready for export, but only while the last run is_current.
    """
    organisation_id = user["organisation_id"]
    in_transaction = {"transaction_id": transaction_id}
    is_open = TenantRepository(db, "discrepancies").find_one(
        organisation_id, {**in_transaction, **OPEN_DISCREPANCY}
    )
    if is_open:
        status = TransactionStatus.DISCREPANCIES_OPEN
    else:
        status = TransactionStatus.READY_FOR_EXPORT if is_current else TransactionStatus.IN_REVIEW
    current = get(db, organisation_id, str(transaction_id))
    changes = {"status": status.value, **(summary or {})}
    changes = {key: value for key, value in changes.items() if current[key] != value}
    if not changes:
        return current
    updated = _transactions(db).update(
        organisation_id,
        transaction_id,
        {**changes, "updated_at": utc_now()},
        only_if={"status": {"$ne": ARCHIVED}},
    )
    if updated is None:
        raise _archived_error()
    _audit(
        db,
        user,
        "transaction_updated",
        transaction_id,
        previous_value={key: current[key] for key in changes},
        new_value=changes,
    )
    return updated


def archive(db: Database, user: dict, transaction_id: str) -> dict:
    """Archive without deleting anything. Archiving twice changes nothing."""
    organisation_id = user["organisation_id"]
    current = get(db, organisation_id, transaction_id)
    if current["status"] == ARCHIVED:
        return current
    # Imported here because document_service imports this module at the top level.
    from app.services.document_service import STALE_AFTER

    in_progress = TenantRepository(db, "documents").find_one(
        organisation_id,
        {
            "transaction_id": current["_id"],
            "processing_status": ProcessingStatus.PROCESSING.value,
            "processing_started_at": {"$gte": utc_now() - STALE_AFTER},
        },
    )
    if in_progress is not None:
        raise ConflictError(
            "EXTRACTION_IN_PROGRESS",
            "A document is still being extracted. Archive the transaction when that has finished.",
        )
    updated = _transactions(db).update(
        organisation_id,
        current["_id"],
        {"status": ARCHIVED, "updated_at": utc_now()},
        only_if={"status": {"$ne": ARCHIVED}},
    )
    if updated is None:
        return get(db, organisation_id, transaction_id)
    _audit(
        db,
        user,
        "transaction_archived",
        current["_id"],
        previous_value={"status": current["status"]},
        new_value={"status": ARCHIVED},
    )
    return updated


def _with_counts(db: Database, organisation_id: ObjectId, transactions: list[dict]) -> list[dict]:
    in_page = {"transaction_id": {"$in": [item["_id"] for item in transactions]}}
    documents = TenantRepository(db, "documents").count_by(
        organisation_id, "transaction_id", in_page
    )
    discrepancies = TenantRepository(db, "discrepancies").count_by(
        organisation_id, "transaction_id", {**in_page, **OPEN_DISCREPANCY}
    )
    return [
        {
            **item,
            "document_count": documents.get(item["_id"], 0),
            "open_discrepancies": discrepancies.get(item["_id"], 0),
        }
        for item in transactions
    ]


def _audit(db: Database, user: dict, action: str, transaction_id: ObjectId, **values: Any) -> None:
    audit_service.record(
        db,
        user["organisation_id"],
        user["_id"],
        action,
        "transactions",
        transaction_id,
        transaction_id=transaction_id,
        **values,
    )
