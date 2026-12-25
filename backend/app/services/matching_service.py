"""Runs the checks on a transaction and saves what they find (WF-009, API-025 and API-026).

A run can be repeated at any time. It updates the same records, so a run that stopped half way
is repaired by the next one.
"""

import hashlib
import json
from collections import defaultdict
from decimal import Decimal
from typing import Any

from bson import Decimal128, ObjectId
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.core.errors import ConflictError
from app.db.repository import TenantRepository, utc_now
from app.schemas.document import DocumentCategory
from app.schemas.extraction import ProcessingStatus, ReviewReason, ReviewStatus
from app.schemas.matching import Outcome
from app.services import (
    audit_service,
    buyer_service,
    checklist_service,
    discrepancy_service,
    document_service,
    review_service,
    transaction_service,
)
from app.validation import matching
from app.validation.document_fields import KINDS, extracted_as
from app.validation.matching import Buyer, Check, Document, State, Value

FINISHED = {ProcessingStatus.COMPLETED, ProcessingStatus.NEEDS_REVIEW}
REVIEWED = {ReviewStatus.CONFIRMED, ReviewStatus.CORRECTED}


def _results(db: Database) -> TenantRepository:
    return TenantRepository(db, "validation_results")


def run(db: Database, user: dict, transaction_id: str, tolerance: Decimal) -> dict:
    organisation_id = user["organisation_id"]
    transaction = transaction_service.get_editable(db, organisation_id, transaction_id)
    inputs = _read_inputs(db, organisation_id, transaction)
    if any(item["processing_status"] == ProcessingStatus.PROCESSING for item in inputs.documents):
        raise ConflictError(
            "EXTRACTION_IN_PROGRESS",
            "A document is still being extracted. Run the checks when that has finished.",
        )
    result = matching.run_checks(
        [_document(item, inputs.fields[item["_id"]]) for item in inputs.documents],
        checklist_service.required_categories(transaction["transaction_type"]),
        Buyer(inputs.buyer["name"], inputs.buyer["gstin"]),
        tolerance,
    )
    try:
        discrepancy_service.save_found(
            db, user, transaction["_id"], [item for item in result.checks if item.discrepancy_type]
        )
        saved = _save_result(db, user, transaction["_id"], result.checks, inputs.fingerprint)
    except DuplicateKeyError:
        raise ConflictError(
            "MATCHING_IN_PROGRESS", "Another run of the checks is being saved. Try again."
        ) from None
    total = result.invoice_total
    # Payments are not matched yet, so the paid and due amounts stay unknown, not zero.
    transaction = transaction_service.apply_discrepancies(
        db,
        user,
        transaction["_id"],
        {"summary_invoice_total": Decimal128(total) if total is not None else None},
    )
    checklist_service.refresh(db, transaction)
    audit_service.record(
        db,
        organisation_id,
        user["_id"],
        "matching_run",
        "transactions",
        transaction["_id"],
        transaction_id=transaction["_id"],
        new_value={"counts": saved["counts"]},
    )
    return {
        **transaction,
        "transaction_id": transaction["_id"],
        "transaction_status": transaction["status"],
        "checks_executed": len(saved["checks"]),
        "discrepancies_open": discrepancy_service.count_open(
            db, organisation_id, transaction["_id"]
        ),
        "matched_at": saved["matched_at"],
    }


def get_summary(db: Database, organisation_id: ObjectId, transaction_id: str) -> dict:
    transaction = transaction_service.get(db, organisation_id, transaction_id)
    result = _results(db).find_one(organisation_id, {"transaction_id": transaction["_id"]})
    if result is None:
        result = {"matched_at": None, "counts": _counts([]), "checks": []}
        is_stale = False
    else:
        inputs = _read_inputs(db, organisation_id, transaction)
        is_stale = inputs.fingerprint != result["inputs_fingerprint"]
    return {
        **transaction,
        **result,
        "transaction_id": transaction["_id"],
        "is_stale": is_stale,
        "discrepancies_open": discrepancy_service.count_open(
            db, organisation_id, transaction["_id"]
        ),
    }


class _Inputs:
    """Everything the checks depend on, read once."""

    def __init__(self, transaction: dict, buyer: dict, documents: list, fields: list) -> None:
        self.buyer = buyer
        self.documents = documents
        self.fields = defaultdict(list)
        for item in fields:
            self.fields[item["document_id"]].append(item)
        # Changes whenever a result could change, so an old result can be recognised.
        parts = [
            transaction["transaction_type"],
            [buyer["_id"], buyer["name"], buyer["gstin"]],
            [
                [
                    item["_id"],
                    item["category"],
                    extracted_as(item),
                    item["processing_status"],
                    item["processing_error"],
                ]
                for item in documents
            ],
            [
                [item["_id"], item["updated_at"], item["review_status"], item["extraction_run_id"]]
                for item in fields
            ],
        ]
        self.fingerprint = hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()


def _read_inputs(db: Database, organisation_id: ObjectId, transaction: dict) -> _Inputs:
    in_transaction = {"transaction_id": transaction["_id"]}
    newest_first = document_service.list_documents(db, organisation_id, str(transaction["_id"]))
    fields = TenantRepository(db, "extracted_fields").find_all(
        organisation_id, in_transaction, [("_id", 1)]
    )
    buyer = buyer_service.get(db, organisation_id, str(transaction["buyer_id"]))
    return _Inputs(transaction, buyer, newest_first[::-1], fields)


def _document(document: dict, fields: list[dict]) -> Document:
    category = document["category"]
    problem = _problem(document)
    names = KINDS[category].rules.field_names if category in KINDS and not problem else []
    # Pages that could not be read may hold more rows or another total.
    is_partial = bool(document["processing_error"])
    return Document(
        id=document["_id"],
        category=category,
        name=document["original_filename"],
        sha256_hash=document["sha256_hash"],
        fields={
            item["field_name"]: _value(item, is_partial)
            for item in fields
            if item["field_name"] in names
        },
        problem=problem,
    )


def _problem(document: dict) -> str | None:
    if document["category"] not in KINDS:
        return None
    name = document["original_filename"]
    if document["file_extension"] in ("xlsx", "csv"):
        return f"{name} is a spreadsheet, which cannot be read yet. Upload a PDF or a picture."
    if document["processing_status"] == ProcessingStatus.UPLOADED:
        return f"Extract the fields of {name} first."
    if document["processing_status"] not in FINISHED:
        return f"The last extraction of {name} did not finish. Try it again first."
    if extracted_as(document) != document["category"]:
        kind = DocumentCategory(document["category"]).value.replace("_", " ")
        return f"{name} was extracted before its category changed to {kind}. Extract it again."
    return None


def _value(item: dict, is_partial: bool) -> Value:
    status = item["review_status"]
    if status in REVIEWED:
        state = State.REVIEWED
    elif status == ReviewStatus.NEEDS_REVIEW or is_partial:
        state = State.DOUBTFUL
    else:
        state = State.UNREVIEWED
    return Value(
        value=_to_python(review_service.effective_value(item)),
        state=state,
        page_number=item["page_number"],
        is_corrected=status == ReviewStatus.CORRECTED,
        is_computed=item["extraction_method"] == "computed",
        has_row_mismatch=ReviewReason.ROW_MISMATCH in item["review_reasons"],
    )


def _to_python(value: Any) -> Any:
    if isinstance(value, Decimal128):
        return value.to_decimal()
    if isinstance(value, list):
        return [{key: _to_python(cell) for key, cell in row.items()} for row in value]
    return value


def _save_result(
    db: Database, user: dict, transaction_id: ObjectId, checks: list[Check], fingerprint: str
) -> dict:
    organisation_id = user["organisation_id"]
    values = {
        "checks": [
            {
                "key": item.key,
                "rule_code": item.rule_code,
                "label": item.label,
                "outcome": item.outcome.value,
                "explanation": item.explanation,
                "compared_values": item.values,
                "is_reviewed": item.is_reviewed,
                "needs_decision": item.discrepancy_type is not None,
            }
            for item in checks
        ],
        "counts": _counts(checks),
        "inputs_fingerprint": fingerprint,
        "matched_by": user["_id"],
        "matched_at": utc_now(),
    }
    current = _results(db).find_one(organisation_id, {"transaction_id": transaction_id})
    if current is None:
        return _results(db).insert(organisation_id, {"transaction_id": transaction_id, **values})
    return _results(db).update(organisation_id, current["_id"], values)


def _counts(checks: list[Check]) -> dict[str, int]:
    return {outcome.value: sum(item.outcome is outcome for item in checks) for outcome in Outcome}
