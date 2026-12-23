from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, StringConstraints

from app.schemas.buyer import BuyerOut
from app.schemas.common import (
    IdOutput,
    MoneyInput,
    MoneyOutput,
    ObjectIdInput,
    RecordModel,
    RequestModel,
    UtcTimestamp,
    reject_null,
    text,
)


class TransactionType(StrEnum):
    GOODS_SUPPLY = "goods_supply"
    SERVICE_DELIVERY = "service_delivery"
    OTHER = "other"


class TransactionStatus(StrEnum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    DISCREPANCIES_OPEN = "discrepancies_open"
    READY_FOR_EXPORT = "ready_for_export"
    ARCHIVED = "archived"


class TransactionCreate(RequestModel):
    buyer_id: ObjectIdInput
    invoice_reference: Annotated[str, text(100)] | None = None
    transaction_type: TransactionType = TransactionType.GOODS_SUPPLY
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] = "INR"
    expected_amount: MoneyInput | None = None
    notes: Annotated[str, text(2000)] | None = None


class TransactionUpdate(RequestModel):
    invoice_reference: Annotated[str, text(100)] | None = None
    transaction_type: Annotated[TransactionType | None, BeforeValidator(reject_null)] = None
    expected_amount: MoneyInput | None = None
    notes: Annotated[str, text(2000)] | None = None


class TransactionOut(RecordModel):
    organisation_id: IdOutput
    buyer_id: IdOutput
    invoice_reference: str | None
    transaction_type: TransactionType
    currency: str
    expected_amount: MoneyOutput | None
    summary_invoice_total: MoneyOutput | None
    summary_total_paid: MoneyOutput | None
    summary_balance_due: MoneyOutput | None
    status: TransactionStatus
    notes: str | None
    owner_user_id: IdOutput
    created_at: UtcTimestamp
    updated_at: UtcTimestamp


class TransactionCreated(TransactionOut):
    checklist_id: IdOutput


class TransactionListItem(TransactionOut):
    document_count: int
    open_discrepancies: int


class TransactionDetail(TransactionListItem):
    buyer: BuyerOut


class TransactionPage(BaseModel):
    items: list[TransactionListItem]
    page: int
    limit: int
    total: int


class ArchiveOut(RecordModel):
    status: TransactionStatus
    updated_at: UtcTimestamp
