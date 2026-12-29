"""Works out the timeline of a transaction from its documents (FR-053 to FR-056).

A date is never guessed. An event without one goes to the undated list.
"""

from typing import Any

from bson import ObjectId
from pymongo.database import Database

from app.schemas.document import DocumentCategory
from app.schemas.extraction import ReviewStatus
from app.schemas.matching import DiscrepancyType
from app.services import (
    checklist_service,
    discrepancy_service,
    match_inputs,
    matching_service,
    review_service,
    transaction_service,
)

# Events of the same day are shown in this order.
EVENT_TYPES = ("order", "dispatch", "delivery", "invoice", "due", "acceptance", "payment")
# For each category: the event, the field with its date, and the field with its number.
_EVENTS = {
    DocumentCategory.PURCHASE_ORDER: [("order", "document_date", "po_number")],
    DocumentCategory.DELIVERY_CHALLAN: [
        ("dispatch", "document_date", "challan_number"),
        ("delivery", "delivery_date", "challan_number"),
    ],
    DocumentCategory.INVOICE: [
        ("invoice", "document_date", "invoice_number"),
        ("due", "due_date", "invoice_number"),
    ],
    DocumentCategory.ACCEPTANCE_RECORD: [("acceptance", None, None)],
    DocumentCategory.PAYMENT_PROOF: [("payment", "document_date", "invoice_number")],
}
_REVIEWED = {ReviewStatus.CONFIRMED, ReviewStatus.CORRECTED}


def build(documents: list[dict], fields: dict[Any, list[dict]], discrepancies: list[dict]) -> dict:
    """Return the dated events in order, and the undated ones.

    The arguments are the documents, their fields by document id, and all discrepancies.
    """
    conflicts = {
        (value["document_id"], value["value"])
        for item in discrepancies
        if item["discrepancy_type"] == DiscrepancyType.DATE_CONFLICT
        and item["status"] in checklist_service.OPEN_STATUSES
        for value in item["compared_values"]
        if value["kind"] == "date"
    }
    events = []
    seen = set()
    for document in documents:
        # The same file uploaded twice is one event, as in the checks.
        copy = (document["category"], document["sha256_hash"])
        if copy not in seen:
            seen.add(copy)
            events += _events_of(document, fields.get(document["_id"], []), conflicts)
    events.sort(key=lambda event: (event["event_date"] or "", _order(event)))
    return {
        "events": [event for event in events if event["event_date"]],
        "undated_events": [event for event in events if not event["event_date"]],
    }


def get_for_transaction(db: Database, organisation_id: ObjectId, transaction_id: str) -> dict:
    """Load the transaction, its documents, fields and discrepancies, and build its timeline."""
    transaction = transaction_service.get(db, organisation_id, transaction_id)
    inputs = match_inputs.read(db, organisation_id, transaction)
    discrepancies = discrepancy_service.list_for_transaction(
        db, organisation_id, str(transaction["_id"]), None, None
    )["items"]
    return {
        "transaction_id": transaction["_id"],
        **build(inputs.documents, inputs.fields, discrepancies),
    }


def _order(event: dict) -> int:
    return EVENT_TYPES.index(event["event_type"])


def _events_of(document: dict, fields: list[dict], conflicts: set[tuple]) -> list[dict]:
    # Fields that were read while the document had another category are not used.
    is_usable = matching_service.problem_with(document) is None
    by_name = {item["field_name"]: item for item in fields} if is_usable else {}
    events = []
    for event_type, date_name, number_name in _EVENTS.get(document["category"], []):
        field = by_name.get(date_name)
        date = review_service.effective_value(field) if field else None
        if event_type == "due" and not date:
            # Many invoices have no due date, so nothing is missing.
            continue
        if not date:
            status = "missing"
        elif (document["_id"], date) in conflicts:
            status = "conflict"
        else:
            status = "verified" if field["review_status"] in _REVIEWED else "unverified"
        number = by_name.get(number_name)
        amount = by_name.get("amount_paid")
        events.append(
            {
                "event_type": event_type,
                "event_date": date,
                "date_status": status,
                "number": review_service.effective_value(number) if number else None,
                "amount": review_service.effective_value(amount) if amount else None,
                "source_document_id": document["_id"],
                "page_number": field["page_number"] if date else None,
            }
        )
    return events
