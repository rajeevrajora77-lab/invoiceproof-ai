"""Evidence checklist templates (FR-049 to FR-052).

"available" means a document of that category was uploaded. Comparing the documents, and the
"mismatch" and "needs_review" states, belong to the matching feature.
"""

from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo.database import Database

from app.db.repository import TenantRepository, utc_now
from app.schemas.transaction import TransactionType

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
    existing: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    items = []
    for category, required in TEMPLATES[transaction_type]:
        document_ids = [doc["_id"] for doc in documents if doc["category"] == category]
        previous = existing.get(category, {})
        discrepancy_ids = previous.get("discrepancy_ids", [])
        state = "available" if document_ids else "missing"
        if document_ids and discrepancy_ids:
            # Only the matching feature may clear a state that has discrepancies behind it.
            state = previous["state"]
        items.append(
            {
                "category": category,
                "required": required,
                "state": state,
                "document_ids": document_ids,
                "discrepancy_ids": discrepancy_ids,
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
            "items": _items(transaction_type, [], {}),
            "disclaimer": DISCLAIMER,
            "last_evaluated_at": now,
        },
    )


def refresh(db: Database, transaction: dict) -> None:
    """Rebuild the checklist from the transaction's type and its documents."""
    organisation_id = transaction["organisation_id"]
    in_transaction = {"transaction_id": transaction["_id"]}
    checklists = TenantRepository(db, "evidence_checklists")
    checklist = checklists.find_one(organisation_id, in_transaction)
    documents = TenantRepository(db, "documents").find_all(
        organisation_id, in_transaction, [("uploaded_at", 1), ("_id", 1)]
    )
    existing = {item["category"]: item for item in checklist["items"]}
    checklists.update(
        organisation_id,
        checklist["_id"],
        {
            "transaction_type": transaction["transaction_type"],
            "items": _items(TransactionType(transaction["transaction_type"]), documents, existing),
            "last_evaluated_at": utc_now(),
        },
    )
