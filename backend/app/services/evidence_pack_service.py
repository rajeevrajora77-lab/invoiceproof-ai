"""Builds the Evidence Pack PDF of a transaction and keeps it in private storage (WF-014).

It only reads the transaction. Neither its records nor the original files are changed.
"""

import hashlib
import logging
import re

from bson import ObjectId
from pymongo.database import Database

from app.core.errors import ConflictError, NotFoundError, StorageError
from app.db.repository import TenantRepository, utc_now
from app.export import evidence_pack
from app.export.evidence_pack import PackData, PackDocument
from app.schemas.extraction import ProcessingStatus
from app.services import (
    audit_service,
    checklist_service,
    discrepancy_service,
    document_service,
    match_inputs,
    matching_service,
    review_service,
    timeline_service,
    transaction_service,
)
from app.storage.local import LocalStorage
from app.validation.document_fields import KINDS

logger = logging.getLogger("invoiceproof.export")


def _packs(db: Database) -> TenantRepository:
    return TenantRepository(db, "evidence_packs")


def generate(
    db: Database, storage: LocalStorage, user: dict, organisation: dict, transaction_id: str
) -> dict:
    """Create a new PDF. Any status is allowed, because the PDF says how far the review is."""
    organisation_id = user["organisation_id"]
    transaction = transaction_service.get(db, organisation_id, transaction_id)
    data = _collect(db, user, organisation, transaction)
    try:
        content = evidence_pack.render(data)
        pack = _save(db, storage, user, transaction, data, content)
    except Exception as error:
        # The message can quote stored data, so only its type is logged.
        logger.error(
            "evidence_pack_failed transaction_id=%s type=%s",
            transaction["_id"],
            type(error).__name__,
        )
        raise StorageError(
            "EXPORT_FAILED",
            "The Evidence Pack could not be created. Nothing was changed. Try again.",
        ) from None
    return {
        **pack,
        "download_url": f"/api/v1/transactions/{transaction['_id']}/evidence-pack/download",
    }


def open_latest(
    db: Database, storage: LocalStorage, user: dict, transaction_id: str
) -> tuple[dict, bytes]:
    """Return the newest PDF of the transaction, after logging who asked for it."""
    organisation_id = user["organisation_id"]
    transaction = transaction_service.get(db, organisation_id, transaction_id)
    newest_first = [("generated_at", -1), ("_id", -1)]
    packs, _ = _packs(db).list_page(
        organisation_id, {"transaction_id": transaction["_id"]}, newest_first, page=1, limit=1
    )
    if not packs:
        raise NotFoundError("EVIDENCE_PACK_NOT_FOUND", "No Evidence Pack was created yet.")
    [pack] = packs
    content = document_service.read_original(storage, pack)
    _audit(db, user, "evidence_pack_downloaded", pack)
    return pack, content


def _save(
    db: Database,
    storage: LocalStorage,
    user: dict,
    transaction: dict,
    data: PackData,
    content: bytes,
) -> dict:
    organisation_id = user["organisation_id"]
    key = storage.save(f"{organisation_id}/{transaction['_id']}", "pdf", content)
    pack = {
        "_id": ObjectId(),
        "transaction_id": transaction["_id"],
        "filename": _filename(transaction),
        "storage_key": key,
        "sha256_hash": hashlib.sha256(content).hexdigest(),
        "file_size_bytes": len(content),
        "transaction_status": transaction["status"],
        "generated_by": user["_id"],
        "generated_at": data.generated_at,
    }
    try:
        _packs(db).insert(organisation_id, pack)
        _audit(db, user, "evidence_pack_exported", pack)
    except Exception:
        # An export without its audit entry must not stay available.
        storage.discard(key)
        _packs(db).delete(organisation_id, pack["_id"])
        raise
    return pack


def _filename(transaction: dict) -> str:
    reference = transaction["invoice_reference"] or ""
    name = re.sub(r"[^A-Za-z0-9._]+", "-", reference).strip("-.")[:80]
    return f"evidence-pack-{name or transaction['_id']}.pdf"


def _audit(db: Database, user: dict, action: str, pack: dict) -> None:
    keys = ("filename", "sha256_hash", "transaction_status")
    audit_service.record(
        db,
        user["organisation_id"],
        user["_id"],
        action,
        "evidence_packs",
        pack["_id"],
        transaction_id=pack["transaction_id"],
        new_value={key: pack[key] for key in keys},
    )


# --- What goes into the PDF --------------------------------------------------


def _collect(db: Database, user: dict, organisation: dict, transaction: dict) -> PackData:
    organisation_id = user["organisation_id"]
    inputs = match_inputs.read(db, organisation_id, transaction)
    if any(item["processing_status"] == ProcessingStatus.PROCESSING for item in inputs.documents):
        raise ConflictError(
            "EXTRACTION_IN_PROGRESS",
            "A document is still being extracted. Export again when that has finished.",
        )
    result = match_inputs.last_result(db, organisation_id, transaction["_id"])
    discrepancies = discrepancy_service.list_for_transaction(
        db, organisation_id, str(transaction["_id"]), None, None
    )["items"]
    documents = [_document(item, inputs.fields[item["_id"]]) for item in inputs.documents]
    return PackData(
        generated_at=utc_now(),
        generated_by=user["full_name"],
        organisation=organisation,
        buyer=inputs.buyer,
        transaction=transaction,
        documents=documents,
        checklist=checklist_service.get(db, organisation_id, transaction),
        timeline=timeline_service.build(inputs.documents, inputs.fields, discrepancies),
        discrepancies=discrepancies,
        result=result,
        is_stale=result is not None and result["inputs_fingerprint"] != inputs.fingerprint,
        reviewers=_names(db, organisation_id, [*inputs.all_fields, *discrepancies]),
    )


def _document(document: dict, fields: list[dict]) -> PackDocument:
    category = document["category"]
    # A document whose fields cannot be used is listed with the reason instead.
    problem = matching_service.problem_with(document)
    names = KINDS[category].rules.field_names if category in KINDS and not problem else []
    by_name = {item["field_name"]: item for item in fields}
    return PackDocument(
        record=document,
        fields=[
            {**by_name[name], "effective_value": review_service.effective_value(by_name[name])}
            for name in names
            if name in by_name
        ],
        problem=problem or document["processing_error"],
    )


def _names(db: Database, organisation_id: ObjectId, reviewed: list[dict]) -> dict[ObjectId, str]:
    ids = list({item["reviewed_by"] for item in reviewed if item["reviewed_by"]})
    users = TenantRepository(db, "users").find_all(
        organisation_id, {"_id": {"$in": ids}}, [("_id", 1)]
    )
    return {user["_id"]: user["full_name"] for user in users}
