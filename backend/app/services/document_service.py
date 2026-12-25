import hashlib
import logging
import re
from datetime import timedelta
from typing import BinaryIO

from bson import ObjectId
from pymongo.database import Database

from app.core.errors import BusinessRuleError, NotFoundError, StorageError
from app.core.limits import file_too_large
from app.db.repository import TenantRepository, utc_now
from app.processing.file_validator import MIME_TYPES, content_matches, count_pdf_pages
from app.schemas.document import Disposition, DocumentCategory
from app.schemas.extraction import ProcessingStatus
from app.services import audit_service, checklist_service, transaction_service
from app.storage.local import LocalStorage

logger = logging.getLogger("invoiceproof.documents")

MAX_FILENAME_LENGTH = 200
# An extraction that takes longer than this was cut off, for example by a server restart.
STALE_AFTER = timedelta(minutes=5)


def _documents(db: Database) -> TenantRepository:
    return TenantRepository(db, "documents")


def upload(
    db: Database,
    storage: LocalStorage,
    user: dict,
    transaction_id: str,
    filename: str,
    file: BinaryIO,
    category: DocumentCategory,
    max_bytes: int,
) -> dict:
    organisation_id = user["organisation_id"]
    transaction = transaction_service.get_editable(db, organisation_id, transaction_id)
    filename, extension = _clean_filename(filename)
    content = file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise file_too_large(max_bytes)
    if not content:
        raise BusinessRuleError("EMPTY_FILE", "The file is empty.")
    if not content_matches(extension, content):
        raise BusinessRuleError(
            "INVALID_FILE_TYPE", f"The file's content is not a valid {extension.upper()} file."
        )

    try:
        key = storage.save(f"{organisation_id}/{transaction['_id']}", extension, content)
    except OSError as error:
        logger.error("document_write_failed type=%s", type(error).__name__)
        raise StorageError("STORAGE_ERROR", "The file could not be saved. Try again.") from None
    try:
        document = _documents(db).insert(
            organisation_id,
            {
                "transaction_id": transaction["_id"],
                "original_filename": filename,
                "storage_key": key,
                "mime_type": MIME_TYPES[extension],
                "file_extension": extension,
                "file_size_bytes": len(content),
                "sha256_hash": hashlib.sha256(content).hexdigest(),
                "category": category.value,
                "category_source": "manual",
                "page_count": count_pdf_pages(content) if extension == "pdf" else None,
                "processing_status": "uploaded",
                "processing_error": None,
                "uploaded_by": user["_id"],
                "uploaded_at": utc_now(),
                "processed_at": None,
            },
        )
    except Exception:
        storage.discard(key)
        raise
    _audit(db, user, "document_uploaded", document)
    transaction_service.reopen_review(db, user, transaction["_id"])
    checklist_service.refresh(db, transaction)
    return _with_duplicate_flag(db, organisation_id, [document])[0]


def list_documents(db: Database, organisation_id: ObjectId, transaction_id: str) -> list[dict]:
    transaction = transaction_service.get(db, organisation_id, transaction_id)
    documents = _documents(db).find_all(
        organisation_id,
        {"transaction_id": transaction["_id"]},
        [("uploaded_at", -1), ("_id", -1)],
    )
    return _with_duplicate_flag(db, organisation_id, documents)


def get(db: Database, organisation_id: ObjectId, document_id: str) -> dict:
    return _with_duplicate_flag(db, organisation_id, [_find(db, organisation_id, document_id)])[0]


def open_file(
    db: Database, storage: LocalStorage, user: dict, document_id: str, disposition: Disposition
) -> tuple[dict, bytes]:
    """Return a document and its original bytes, after logging who asked for it."""
    document = _find(db, user["organisation_id"], document_id)
    content = read_original(storage, document)
    viewed = disposition is Disposition.INLINE
    _audit(db, user, "document_viewed" if viewed else "document_downloaded", document)
    return document, content


def read_original(storage: LocalStorage, document: dict) -> bytes:
    """Return the stored bytes, only if they are still the ones that were uploaded."""
    try:
        content = storage.read(document["storage_key"])
    except OSError:
        content = None
    if content is None or hashlib.sha256(content).hexdigest() != document["sha256_hash"]:
        logger.error("document_integrity_failed document_id=%s", document["_id"])
        raise StorageError("DOCUMENT_INTEGRITY_ERROR", "The stored file is missing or was changed.")
    return content


def update_category(db: Database, user: dict, document_id: str, category: DocumentCategory) -> dict:
    organisation_id = user["organisation_id"]
    current = _find(db, organisation_id, document_id)
    transaction = transaction_service.get_editable(
        db, organisation_id, str(current["transaction_id"])
    )
    changes = {"category": category.value, "category_source": "manual"}
    previous = {key: current[key] for key in changes}
    if previous != changes:
        current = _documents(db).update(organisation_id, current["_id"], changes)
        _audit(db, user, "category_updated", current, previous_value=previous, new_value=changes)
        transaction_service.reopen_review(db, user, transaction["_id"])
        checklist_service.refresh(db, transaction)
    return _with_duplicate_flag(db, organisation_id, [current])[0]


def _find(db: Database, organisation_id: ObjectId, document_id: str) -> dict:
    document = None
    if ObjectId.is_valid(document_id):
        document = _documents(db).get(organisation_id, ObjectId(document_id))
    if document is None:
        raise NotFoundError("DOCUMENT_NOT_FOUND", "Document not found.")
    return document


def _clean_filename(filename: str) -> tuple[str, str]:
    """Return a name that is safe to display, and its extension in lower case."""
    name = re.split(r"[\\/]", filename)[-1]
    name = "".join(char for char in name if char.isprintable()).strip()
    stem, dot, suffix = name.rpartition(".")
    extension = suffix.lower()
    if not dot or extension not in MIME_TYPES:
        raise BusinessRuleError(
            "INVALID_FILE_TYPE",
            "Unsupported file type. Allowed formats: PDF, JPG, JPEG, PNG, XLSX, CSV.",
            {"received_extension": f".{extension[:20]}" if dot else None},
        )
    stem = stem[: MAX_FILENAME_LENGTH - len(extension) - 1] or "document"
    return f"{stem}.{suffix}", extension


def _with_duplicate_flag(
    db: Database, organisation_id: ObjectId, documents: list[dict]
) -> list[dict]:
    """Mark files whose exact bytes appear more than once in the organisation."""
    hashes = [document["sha256_hash"] for document in documents]
    copies = _documents(db).count_by(
        organisation_id, "sha256_hash", {"sha256_hash": {"$in": hashes}}
    )
    return [
        {
            **_with_real_status(document),
            "duplicate_detected": copies.get(document["sha256_hash"], 0) > 1,
        }
        for document in documents
    ]


def _with_real_status(document: dict) -> dict:
    """Report an extraction that was cut off as failed, so that it can be tried again.

    Nobody was left to save that outcome, so it is worked out each time the document is read.
    """
    if document["processing_status"] != ProcessingStatus.PROCESSING:
        return document
    started_at = document.get("processing_started_at")
    if started_at is not None and started_at >= utc_now() - STALE_AFTER:
        return document
    return {
        **document,
        "processing_status": ProcessingStatus.FAILED.value,
        "processing_error": "The extraction was interrupted. Try again.",
    }


def _audit(db: Database, user: dict, action: str, document: dict, **values: dict) -> None:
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
