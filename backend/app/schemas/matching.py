"""Results of the deterministic checks and the discrepancies they find (API-025 to API-030)."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.common import IdOutput, MoneyOutput, RecordModel, RequestModel, UtcTimestamp
from app.schemas.document import DocumentCategory
from app.schemas.transaction import TransactionStatus, TransactionType


class Outcome(StrEnum):
    MATCHING = "matching"
    MISSING = "missing"
    CONFLICTING = "conflicting"
    DUPLICATE = "duplicate"
    UNCERTAIN = "uncertain"


class DiscrepancyType(StrEnum):
    MISSING = "missing"
    MISMATCH = "mismatch"
    ARITHMETIC_ERROR = "arithmetic_error"
    DATE_CONFLICT = "date_conflict"
    DUPLICATE = "duplicate"
    LOW_CONFIDENCE = "low_confidence"


class Severity(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class DiscrepancyStatus(StrEnum):
    OPEN = "open"
    UNDER_REVIEW = "under_review"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class ComparedValue(BaseModel):
    label: str
    document_id: IdOutput | None
    # Null means "not found".
    value: str | None
    page_number: int | None
    kind: Literal["text", "money", "date"]


class CheckOut(BaseModel):
    key: str
    rule_code: str
    label: str
    outcome: Outcome
    explanation: str
    compared_values: list[ComparedValue]
    # False while a compared value was only read by the AI and not seen by a person.
    is_reviewed: bool
    # True when a person has to act on it, so that a discrepancy was saved for it.
    needs_decision: bool


class MatchOut(BaseModel):
    transaction_id: IdOutput
    transaction_status: TransactionStatus
    checks_executed: int
    discrepancies_open: int
    summary_invoice_total: MoneyOutput | None
    summary_total_paid: MoneyOutput | None
    summary_balance_due: MoneyOutput | None
    matched_at: UtcTimestamp


class ValidationSummaryOut(BaseModel):
    transaction_id: IdOutput
    # Null when the checks have never been run.
    matched_at: UtcTimestamp | None
    # True when a document, a field or the transaction changed after the last run.
    is_stale: bool
    counts: dict[Outcome, int]
    checks: list[CheckOut]
    discrepancies_open: int
    summary_invoice_total: MoneyOutput | None
    summary_total_paid: MoneyOutput | None
    summary_balance_due: MoneyOutput | None


class DiscrepancyOut(RecordModel):
    transaction_id: IdOutput
    rule_code: str
    label: str
    discrepancy_type: DiscrepancyType
    severity: Severity
    source_document_ids: list[IdOutput]
    compared_values: list[ComparedValue]
    explanation: str
    status: DiscrepancyStatus
    # False when the last run no longer found it. It stays open until a person closes it.
    found_in_last_run: bool
    version: int
    resolution_note: str | None
    reviewed_by: IdOutput | None
    reviewed_at: UtcTimestamp | None
    created_at: UtcTimestamp
    updated_at: UtcTimestamp


class DiscrepancyList(BaseModel):
    items: list[DiscrepancyOut]


class DiscrepancyUpdate(RequestModel):
    status: DiscrepancyStatus
    resolution_note: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None
    ) = None
    # The version the reviewer saw. A newer one is refused.
    version: Annotated[int, Field(ge=1)] | None = None


class ChecklistItemOut(BaseModel):
    category: DocumentCategory
    required: bool
    state: Literal["available", "missing", "mismatch", "needs_review"]
    document_ids: list[IdOutput]
    discrepancy_ids: list[IdOutput]


class ChecklistOut(BaseModel):
    transaction_id: IdOutput
    transaction_type: TransactionType
    items: list[ChecklistItemOut]
    disclaimer: str
    last_evaluated_at: UtcTimestamp
