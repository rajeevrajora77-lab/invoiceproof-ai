"""Extracts the fields of the documents and stores the result (WF-007).

Every attempt is kept in extraction_runs, with the text that was read and the AI's raw answer.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from typing import Any

from bson import Decimal128, ObjectId
from pydantic import ValidationError
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.ai.document_prompts import user_prompt
from app.ai.provider import AIIncompleteAnswerError, AIProvider, AIUnavailableError
from app.ai.redaction import remove_personal_details
from app.core.config import Settings
from app.core.errors import (
    BusinessRuleError,
    ConflictError,
    ServiceUnavailableError,
    StorageError,
)
from app.db.repository import TenantRepository, utc_now
from app.processing.pdf_parser import (
    READABLE_EXTENSIONS,
    UnreadableDocumentError,
    read_pages,
)
from app.schemas.extraction import ProcessingStatus, ReviewStatus
from app.services import (
    audit_service,
    buyer_service,
    document_service,
    review_service,
    transaction_service,
)
from app.services.document_service import STALE_AFTER
from app.storage.local import LocalStorage
from app.validation import payment_reference
from app.validation.document_fields import KINDS, extracted_as
from app.validation.invoice_fields import CheckedField, check_document
from app.validation.suspicion import KnownBuyer

logger = logging.getLogger("invoiceproof.extraction")

RETRY_DELAYS = (1, 3)  # seconds
FINISHED = {ProcessingStatus.COMPLETED, ProcessingStatus.NEEDS_REVIEW}
SORT = [("_id", 1)]
REVIEWED = [ReviewStatus.CONFIRMED.value, ReviewStatus.CORRECTED.value]


def _documents(db: Database) -> TenantRepository:
    return TenantRepository(db, "documents")


def _fields(db: Database) -> TenantRepository:
    return TenantRepository(db, "extracted_fields")


def _runs(db: Database) -> TenantRepository:
    return TenantRepository(db, "extraction_runs")


def start(
    db: Database, provider: AIProvider | None, user: dict, document_id: str, force: bool
) -> dict:
    """Check the request and mark the document as processing. Returns the new run."""
    organisation_id = user["organisation_id"]
    document = document_service.get(db, organisation_id, document_id)
    transaction_service.get_editable(db, organisation_id, str(document["transaction_id"]))
    if document["category"] not in KINDS:
        raise BusinessRuleError(
            "EXTRACTION_NOT_SUPPORTED",
            "Only invoices, purchase orders, delivery challans and payment proofs can be extracted "
            "for now. Set the category first.",
        )
    if document["file_extension"] not in READABLE_EXTENSIONS:
        raise BusinessRuleError(
            "EXTRACTION_NOT_SUPPORTED", "Only PDF, JPG and PNG files can be extracted for now."
        )
    is_current = extracted_as(document) == document["category"]
    if document["processing_status"] in FINISHED and is_current and not force:
        raise ConflictError("ALREADY_EXTRACTED", "This document was already extracted.")
    if provider is None:
        raise ServiceUnavailableError(
            "AI_PROVIDER_NOT_CONFIGURED",
            "AI extraction is not set up. Add AI_API_KEY and AI_MODEL to the backend's .env file.",
        )

    now = utc_now()
    run_id = ObjectId()
    # One atomic update, so that two clicks cannot start two attempts.
    claimed = _documents(db).update(
        organisation_id,
        document["_id"],
        {
            "processing_status": ProcessingStatus.PROCESSING.value,
            "processing_error": None,
            "processing_started_at": now,
            "extraction_run_id": run_id,
        },
        only_if={
            "$or": [
                {"processing_status": {"$ne": ProcessingStatus.PROCESSING.value}},
                {"processing_started_at": {"$lt": now - STALE_AFTER}},
                {"processing_started_at": None},
            ]
        },
    )
    if claimed is None:
        raise ConflictError("EXTRACTION_IN_PROGRESS", "This document is already being extracted.")
    new_run = {
        "_id": run_id,
        "transaction_id": document["transaction_id"],
        "document_id": document["_id"],
        "category": document["category"],
        "provider": provider.name,
        "model": provider.model,
        "status": ProcessingStatus.PROCESSING.value,
        "error_code": None,
        "pages": [],
        "unread_pages": [],
        "raw_response": None,
        "requested_by": user["_id"],
        "started_at": now,
        "finished_at": None,
    }
    try:
        # Re-check after claiming so an archive that won the race cannot leave the doc stuck.
        transaction_service.get_editable(db, organisation_id, str(document["transaction_id"]))
        if document.get("extraction_run_id"):
            _close_interrupted_run(db, organisation_id, document["extraction_run_id"], now)
        run = _runs(db).insert(organisation_id, new_run)
        transaction_service.reopen_review(db, user, document["transaction_id"])
        _audit(db, user, "extraction_started", document)
    except BusinessRuleError:
        _documents(db).update(
            organisation_id,
            document["_id"],
            {
                "processing_status": getattr(
                    document["processing_status"], "value", document["processing_status"]
                ),
                "processing_error": document.get("processing_error"),
                "processing_started_at": document.get("processing_started_at"),
                "extraction_run_id": document.get("extraction_run_id"),
            },
            only_if={"extraction_run_id": run_id},
        )
        raise
    except PyMongoError:
        # Nothing will run, so do not leave the document waiting for it.
        _finish(
            db,
            user,
            {**new_run, "organisation_id": organisation_id},
            {},
            ProcessingStatus.FAILED,
            "START_FAILED",
            "The extraction could not be started. Try again.",
        )
        raise
    return run


def _close_interrupted_run(
    db: Database, organisation_id: ObjectId, run_id: ObjectId, now: datetime
) -> None:
    """Record that the attempt before this one was cut off. A finished one is left as it is."""
    _runs(db).update(
        organisation_id,
        run_id,
        {"status": ProcessingStatus.FAILED.value, "error_code": "INTERRUPTED", "finished_at": now},
        only_if={"status": ProcessingStatus.PROCESSING.value},
    )


def run(
    db: Database,
    storage: LocalStorage,
    provider: AIProvider,
    settings: Settings,
    user: dict,
    run: dict,
) -> None:
    """Do the extraction. Every outcome, including a failure, is saved on the document."""
    # Filled in step by step, so that a failed attempt keeps what it had.
    details: dict[str, Any] = {}
    try:
        document = _documents(db).get(run["organisation_id"], run["document_id"])
        fields = _extract(
            storage, provider, settings, document, run["category"], _known_buyer(db, run), details
        )
        if not _is_current(db, run):
            return
        outcome = _save(db, run, fields, details["unread_pages"])
    except StorageError as error:
        outcome = (ProcessingStatus.FAILED, error.code, error.message)
    except UnreadableDocumentError as error:
        outcome = (ProcessingStatus(error.status), error.code, str(error))
    except AIUnavailableError as error:
        outcome = (ProcessingStatus.EXTRACTION_DEFERRED, "AI_PROVIDER_UNAVAILABLE", str(error))
    except AIIncompleteAnswerError as error:
        details["raw_response"] = error.partial
        outcome = (
            ProcessingStatus.FAILED,
            "AI_RESPONSE_INCOMPLETE",
            "The AI's answer was cut off before the end, so nothing was saved from it. Try again.",
        )
    except ValidationError as error:
        # Only the count is logged, because the details quote the document.
        logger.warning("ai_answer_invalid run_id=%s errors=%s", run["_id"], error.error_count())
        outcome = (
            ProcessingStatus.FAILED,
            "AI_RESPONSE_INVALID",
            "The AI's answer was not usable, so nothing was saved from it. Try again.",
        )
    except PyMongoError as error:
        logger.error("extraction_save_failed run_id=%s type=%s", run["_id"], type(error).__name__)
        outcome = (
            ProcessingStatus.FAILED,
            "SAVE_FAILED",
            "The result could not be saved completely, so do not rely on it. Try again.",
        )
    except Exception as error:
        logger.error("extraction_failed run_id=%s type=%s", run["_id"], type(error).__name__)
        outcome = (
            ProcessingStatus.FAILED,
            "EXTRACTION_FAILED",
            "Something went wrong during extraction. Try again.",
        )
    _finish(db, user, run, details, *outcome)


def _known_buyer(db: Database, run: dict) -> KnownBuyer:
    organisation_id = run["organisation_id"]
    transaction = transaction_service.get(db, organisation_id, str(run["transaction_id"]))
    buyer = buyer_service.get(db, organisation_id, str(transaction["buyer_id"]))
    return KnownBuyer(buyer["name"], buyer["gstin"])


def _extract(
    storage: LocalStorage,
    provider: AIProvider,
    settings: Settings,
    document: dict,
    category: str,
    known_buyer: KnownBuyer,
    details: dict[str, Any],
) -> list[CheckedField]:
    content = document_service.read_original(storage, document)
    originals, unread = read_pages(content, document["file_extension"], settings.tessdata_dir)
    # Only these pages may be sent to the AI or kept in extraction_runs.
    pages = [
        replace(
            page,
            text=remove_personal_details(page.text),
            original_order=remove_personal_details(page.original_order),
        )
        for page in originals
    ]
    details["pages"] = [
        {"page_number": page.number, "method": page.method, "text": page.text} for page in pages
    ]
    details["unread_pages"] = unread
    kind = KINDS[category]
    details["raw_response"] = provider.complete_json(kind.prompt, user_prompt(pages))
    proposal = kind.proposal.model_validate_json(details["raw_response"])
    fields = check_document(
        kind.rules,
        proposal,
        pages,
        settings.confidence_review_threshold,
        settings.rounding_tolerance_inr,
        known_buyer,
    )
    if payment_reference.FIELD in kind.rules.read_locally:
        fields.append(payment_reference.read_reference(originals))
    return fields


def _is_current(db: Database, run: dict) -> bool:
    """False when this attempt took so long that a newer one replaced it."""
    document = _documents(db).get(run["organisation_id"], run["document_id"])
    return document["extraction_run_id"] == run["_id"]


def _save_fields(db: Database, run: dict, fields: list[CheckedField]) -> None:
    """Insert or replace the document's fields, except those a person has reviewed."""
    organisation_id = run["organisation_id"]
    existing = {
        item["field_name"]: item["_id"]
        for item in _fields(db).find_all(organisation_id, {"document_id": run["document_id"]}, SORT)
    }
    now = utc_now()
    for item in fields:
        status = ReviewStatus.NEEDS_REVIEW if item.reasons else ReviewStatus.UNVERIFIED
        values = {
            "extracted_value": _to_bson(item.value),
            "value_type": item.value_type,
            "source_text": item.source_text,
            "page_number": item.page_number,
            "extraction_method": item.method,
            "confidence_score": item.confidence,
            "review_status": status.value,
            "review_reasons": [reason.value for reason in item.reasons],
            "extraction_run_id": run["_id"],
            "updated_at": now,
        }
        if item.name in existing:
            _fields(db).update(
                organisation_id,
                existing[item.name],
                values,
                only_if={"review_status": {"$nin": REVIEWED}},
            )
        else:
            _fields(db).insert(
                organisation_id,
                {
                    "transaction_id": run["transaction_id"],
                    "document_id": run["document_id"],
                    "field_name": item.name,
                    **values,
                    "override_value": None,
                    "reviewed_by": None,
                    "reviewed_at": None,
                    "created_at": now,
                },
            )
    _fields(db).delete_many(
        organisation_id,
        {
            "document_id": run["document_id"],
            "field_name": {"$nin": [item.name for item in fields]},
            "review_status": {"$nin": REVIEWED},
        },
    )


def _to_bson(value: Any) -> Any:
    if isinstance(value, list):
        return [{key: _to_bson(cell) for key, cell in row.items()} for row in value]
    return Decimal128(value) if isinstance(value, Decimal) else value


def _save(
    db: Database, run: dict, fields: list[CheckedField], unread_pages: list[int]
) -> tuple[ProcessingStatus, str | None, str | None]:
    _save_fields(db, run, fields)
    if unread_pages:
        numbers = ", ".join(str(number) for number in unread_pages)
        return (
            ProcessingStatus.NEEDS_REVIEW,
            "PAGES_NOT_READ",
            f"These pages are scans that could not be read: {numbers}.",
        )
    waiting = _fields(db).find_one(
        run["organisation_id"],
        {
            "document_id": run["document_id"],
            "review_status": ReviewStatus.NEEDS_REVIEW.value,
            "field_name": {"$in": [item.name for item in fields]},
        },
    )
    return (ProcessingStatus.NEEDS_REVIEW if waiting else ProcessingStatus.COMPLETED), None, None


def _finish(
    db: Database,
    user: dict,
    run: dict,
    details: dict[str, Any],
    status: ProcessingStatus,
    error_code: str | None,
    message: str | None,
) -> None:
    """Release the document first. The rest is a record, and must not keep it waiting."""
    organisation_id = run["organisation_id"]
    now = utc_now()
    changes = {"processing_status": status.value, "processing_error": message}
    if status in FINISHED:
        changes["processed_at"] = now
        changes["extracted_category"] = run["category"]

    def release() -> dict | None:
        return _documents(db).update(
            organisation_id, run["document_id"], changes, only_if={"extraction_run_id": run["_id"]}
        )

    try:
        document = _with_retries(release)
        _with_retries(
            lambda: _runs(db).update(
                organisation_id,
                run["_id"],
                {**details, "status": status.value, "error_code": error_code, "finished_at": now},
            )
        )
        if document is None:
            return
        if status in FINISHED:
            transaction_service.mark_in_review(db, user, run["transaction_id"])
        _audit(
            db,
            user,
            "extraction_finished",
            document,
            new_value={"processing_status": status.value, "error_code": error_code},
        )
    except PyMongoError as error:
        # If the document could not be released, it counts as interrupted after STALE_AFTER.
        logger.error("extraction_finish_failed run_id=%s type=%s", run["_id"], type(error).__name__)


def _with_retries(save: Callable[[], Any]) -> Any:
    """Try again after a short wait, because most database outages are brief."""
    for delay in RETRY_DELAYS:
        try:
            return save()
        except PyMongoError:
            time.sleep(delay)
    return save()


def get_status(db: Database, organisation_id: ObjectId, document_id: str) -> dict:
    document = document_service.get(db, organisation_id, document_id)
    return {**document, "document_id": document["_id"]}


def list_fields(db: Database, organisation_id: ObjectId, document_id: str) -> dict:
    document = document_service.get(db, organisation_id, document_id)
    # Fields that were read while the document had another category are left out.
    names = KINDS[extracted_as(document)].rules.field_names
    items = _fields(db).find_all(
        organisation_id, {"document_id": document["_id"], "field_name": {"$in": names}}, SORT
    )
    for item in items:
        item["effective_value"] = review_service.effective_value(item)
    return {"document_id": document["_id"], "items": items}


def _audit(db: Database, user: dict, action: str, document: dict, **values: Any) -> None:
    audit_service.record(
        db,
        user["organisation_id"],
        user["_id"],
        action,
        "documents",
        document["_id"],
        transaction_id=document["transaction_id"],
        **values,
    )
