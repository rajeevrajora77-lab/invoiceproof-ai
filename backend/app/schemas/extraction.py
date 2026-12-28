from enum import StrEnum
from typing import Annotated, Any

from bson import Decimal128
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.schemas.common import (
    IdOutput,
    ObjectIdInput,
    RecordModel,
    RequestModel,
    UtcTimestamp,
)

# --- What the AI must return -------------------------------------------------


class _Proposal(BaseModel):
    # Numbers become text because the value is compared with the printed text anyway.
    model_config = ConfigDict(extra="forbid", coerce_numbers_to_str=True)


def _blank_to_null(value: Any) -> Any:
    return None if isinstance(value, str) and not value.strip() else value


PrintedText = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None,
    BeforeValidator(_blank_to_null),
]
Confidence = Annotated[float, Field(ge=0, le=1)]


class ProposedField(_Proposal):
    text: PrintedText = None
    page: int | None = None
    confidence: Confidence | None = None


class ProposedLineItem(_Proposal):
    description: PrintedText = None
    quantity: PrintedText = None
    rate: PrintedText = None
    amount: PrintedText = None
    page: int | None = None


class ProposedLineItems(_Proposal):
    items: list[ProposedLineItem] = Field(default=[], max_length=300)
    confidence: Confidence | None = None


# Models often write null for a whole field that is absent.
_NullAsEmpty = BeforeValidator(lambda value: {} if value is None else value)
_Field = Annotated[ProposedField, _NullAsEmpty]
_LineItems = Annotated[ProposedLineItems, _NullAsEmpty]


class InvoiceProposal(_Proposal):
    """Strict shape of the AI's answer. An answer that does not fit is rejected whole."""

    invoice_number: _Field = ProposedField()
    po_number: _Field = ProposedField()
    invoice_date: _Field = ProposedField()
    due_date: _Field = ProposedField()
    seller_name: _Field = ProposedField()
    seller_gstin: _Field = ProposedField()
    buyer_name: _Field = ProposedField()
    buyer_gstin: _Field = ProposedField()
    taxable_amount: _Field = ProposedField()
    cgst_amount: _Field = ProposedField()
    sgst_amount: _Field = ProposedField()
    igst_amount: _Field = ProposedField()
    tax_amount: _Field = ProposedField()
    total_amount: _Field = ProposedField()
    line_items: _LineItems = ProposedLineItems()


class PurchaseOrderProposal(_Proposal):
    po_number: _Field = ProposedField()
    po_date: _Field = ProposedField()
    seller_name: _Field = ProposedField()
    seller_gstin: _Field = ProposedField()
    buyer_name: _Field = ProposedField()
    buyer_gstin: _Field = ProposedField()
    taxable_amount: _Field = ProposedField()
    cgst_amount: _Field = ProposedField()
    sgst_amount: _Field = ProposedField()
    igst_amount: _Field = ProposedField()
    tax_amount: _Field = ProposedField()
    total_amount: _Field = ProposedField()
    line_items: _LineItems = ProposedLineItems()


class DeliveryChallanProposal(_Proposal):
    challan_number: _Field = ProposedField()
    challan_date: _Field = ProposedField()
    delivery_date: _Field = ProposedField()
    po_number: _Field = ProposedField()
    invoice_number: _Field = ProposedField()
    seller_name: _Field = ProposedField()
    seller_gstin: _Field = ProposedField()
    buyer_name: _Field = ProposedField()
    buyer_gstin: _Field = ProposedField()
    line_items: _LineItems = ProposedLineItems()


class PaymentProofProposal(_Proposal):
    """Has no reference number: it is never sent to the AI (see payment_reference.py)."""

    payment_date: _Field = ProposedField()
    amount_paid: _Field = ProposedField()
    payment_method: _Field = ProposedField()
    invoice_number: _Field = ProposedField()


# --- What the API returns ----------------------------------------------------


class ProcessingStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    COMPLETED = "completed"
    NEEDS_REVIEW = "needs_review"
    EXTRACTION_DEFERRED = "extraction_deferred"
    OCR_FAILED = "ocr_failed"
    FAILED = "failed"


class ReviewStatus(StrEnum):
    UNVERIFIED = "unverified"
    NEEDS_REVIEW = "needs_review"
    CONFIRMED = "confirmed"
    CORRECTED = "corrected"


class ReviewReason(StrEnum):
    """Why a person should look at a field."""

    NOT_FOUND = "not_found"
    NOT_IN_DOCUMENT = "not_in_document"
    UNREADABLE = "unreadable"
    LOW_CONFIDENCE = "low_confidence"
    INVALID_GSTIN = "invalid_gstin"
    TOTAL_MISMATCH = "total_mismatch"
    TAX_MISMATCH = "tax_mismatch"
    ROW_MISMATCH = "row_mismatch"
    INCOMPLETE_ROWS = "incomplete_rows"
    LINE_TOTAL_MISMATCH = "line_total_mismatch"
    MISSING_ROWS = "missing_rows"
    DUPLICATE_ROWS = "duplicate_rows"
    DATE_ORDER = "date_order"
    # The value is printed, but it looks like the wrong one.
    PARTY_SWAP = "party_swap"
    SAME_PARTY = "same_party"
    OTHER_DOCUMENT_NUMBER = "other_document_number"
    OTHER_DATE = "other_date"
    NEGATIVE_SIGN = "negative_sign"
    PERCENTAGE = "percentage"
    SEVERAL_REFERENCES = "several_references"


class ExtractionRequest(RequestModel):
    force_reextract: bool = False


class ExtractionStarted(BaseModel):
    document_id: IdOutput
    processing_status: ProcessingStatus
    message: str


class ExtractionStatusOut(BaseModel):
    document_id: IdOutput
    processing_status: ProcessingStatus
    processing_error: str | None
    processed_at: UtcTimestamp | None


def _decimals_to_text(value: Any) -> Any:
    if isinstance(value, Decimal128):
        return format(value.to_decimal(), "f")
    if isinstance(value, list):
        return [{key: _decimals_to_text(cell) for key, cell in row.items()} for row in value]
    return value


class LineItemOut(BaseModel):
    description: str | None
    quantity: str | None
    rate: str | None
    amount: str | None
    page_number: int | None


FieldValue = Annotated[str | list[LineItemOut] | None, BeforeValidator(_decimals_to_text)]


class ExtractedFieldOut(RecordModel):
    field_name: str
    extracted_value: FieldValue
    override_value: FieldValue
    effective_value: FieldValue
    value_type: str
    source_text: str | None
    page_number: int | None
    extraction_method: str
    confidence_score: float | None
    review_status: ReviewStatus
    review_reasons: list[ReviewReason]
    extraction_run_id: IdOutput | None = None
    reviewed_by: IdOutput | None = None
    reviewed_at: UtcTimestamp | None = None


class ExtractedFieldsOut(BaseModel):
    document_id: IdOutput
    items: list[ExtractedFieldOut]


# --- Confirm and correct (API-023 and API-024) --------------------------------

ReviewNote = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None


class LineItemIn(RequestModel):
    """One corrected row. The values are checked by review_service, by field type."""

    description: str | None = None
    quantity: str | None = None
    rate: str | None = None
    amount: str | None = None
    page_number: Annotated[int, Field(ge=1, le=10_000)] | None = None


class ConfirmFieldRequest(RequestModel):
    note: ReviewNote = None
    # The run the reviewer saw. A newer extraction since then is refused.
    extraction_run_id: ObjectIdInput | None = None


class CorrectFieldRequest(RequestModel):
    # Required, but may be null: null rejects the value ("this is not on the invoice").
    override_value: str | list[LineItemIn] | None
    note: ReviewNote = None
    extraction_run_id: ObjectIdInput | None = None
