from enum import StrEnum

from app.schemas.common import IdOutput, RecordModel, RequestModel, UtcTimestamp


class DocumentCategory(StrEnum):
    PURCHASE_ORDER = "purchase_order"
    INVOICE = "invoice"
    DELIVERY_CHALLAN = "delivery_challan"
    CONTRACT = "contract"
    ACCEPTANCE_RECORD = "acceptance_record"
    PAYMENT_PROOF = "payment_proof"
    OTHER = "other"


class Disposition(StrEnum):
    INLINE = "inline"
    ATTACHMENT = "attachment"


class ClassificationUpdate(RequestModel):
    category: DocumentCategory


class DocumentOut(RecordModel):
    """The storage key is left out on purpose. It must never reach a client."""

    transaction_id: IdOutput
    original_filename: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    category: DocumentCategory
    category_source: str
    page_count: int | None
    processing_status: str
    processing_error: str | None
    duplicate_detected: bool
    uploaded_at: UtcTimestamp
    processed_at: UtcTimestamp | None
