"""Evidence checklist templates (FR-049 to FR-052).

"available" means a document of that category was uploaded. "mismatch" and "needs_review" come from
the open discrepancies that the matching found for it.
"""

from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo.database import Database

from app.db.repository import TenantRepository, utc_now
from app.schemas.matching import DiscrepancyStatus, Outcome
from app.schemas.transaction import TransactionType

OPEN_STATUSES = [DiscrepancyStatus.OPEN.value, DiscrepancyStatus.UNDER_REVIEW.value]

DISCLAIMER = (
    "Checklist completeness reflects organisational readiness only and is not a guarantee "
    "of legal sufficiency or dispute outcome."
)

# (category, required)
TEMPLATES: dict[TransactionType, list[tuple[str, bool]]] = {
    TransactionType.GOODS_SUPPLY: [
        ("purchase_order", True),
        ("invoice", True),
        ("delivery_challan", True),
        ("payment_proof", False),
    ],
    TransactionType.SERVICE_DELIVERY: [
        ("contract", True),
        ("invoice", True),
        ("acceptance_record", True),
        ("purchase_order", False),
        ("payment_proof", False),
    ],
    TransactionType.OTHER: [
        ("invoice", True),
        ("payment_proof", False),
    ],
}


def _items(
    transaction_type: TransactionType,
    documents: list[dict[str, Any]],
    discrepancies: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    items = []
    for category, required in TEMPLATES[transaction_type]:
        document_ids = [doc["_id"] for doc in documents if doc["category"] == category]
        about = [
            item for item in discrepancies if set(item["source_document_ids"]) & set(document_ids)
        ]
        if not document_ids:
            state = "missing"
        elif any(item["outcome"] != Outcome.UNCERTAIN for item in about):
            state = "mismatch"
        else:
            state = "needs_review" if about else "available"
        items.append(
            {
                "category": category,
                "required": required,
                "state": state,
                "document_ids": document_ids,
                "discrepancy_ids": [item["_id"] for item in about],
            }
        )
    return items


def create(
    db: Database,
    organisation_id: ObjectId,
    transaction_id: ObjectId,
    transaction_type: TransactionType,
    now: datetime,
) -> dict:
    return TenantRepository(db, "evidence_checklists").insert(
        organisation_id,
        {
            "transaction_id": transaction_id,
            "transaction_type": transaction_type.value,
            "items": _items(transaction_type, [], []),
            "disclaimer": DISCLAIMER,
            "last_evaluated_at": now,
        },
    )


def refresh(db: Database, transaction: dict) -> None:
    """Rebuild the checklist from the transaction's type, documents and open discrepancies."""
    organisation_id = transaction["organisation_id"]
    in_transaction = {"transaction_id": transaction["_id"]}
    checklists = TenantRepository(db, "evidence_checklists")
    checklist = checklists.find_one(organisation_id, in_transaction)
    documents = TenantRepository(db, "documents").find_all(
        organisation_id, in_transaction, [("uploaded_at", 1), ("_id", 1)]
    )
    discrepancies = TenantRepository(db, "discrepancies").find_all(
        organisation_id, {**in_transaction, "status": {"$in": OPEN_STATUSES}}, [("_id", 1)]
    )
    checklists.update(
        organisation_id,
        checklist["_id"],
        {
            "transaction_type": transaction["transaction_type"],
            "items": _items(
                TransactionType(transaction["transaction_type"]), documents, discrepancies
            ),
            "last_evaluated_at": utc_now(),
        },
    )


def get(db: Database, organisation_id: ObjectId, transaction: dict) -> dict:
    return TenantRepository(db, "evidence_checklists").find_one(
        organisation_id, {"transaction_id": transaction["_id"]}
    )


def required_categories(transaction_type: str) -> list[str]:
    template = TEMPLATES[TransactionType(transaction_type)]
    return [category for category, required in template if required]
