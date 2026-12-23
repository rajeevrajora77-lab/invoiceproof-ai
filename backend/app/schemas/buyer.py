from typing import Annotated

from pydantic import BaseModel, BeforeValidator, EmailStr

from app.schemas.common import (
    Gstin,
    IdOutput,
    RecordModel,
    RequestModel,
    UtcTimestamp,
    reject_null,
    text,
)


class _BuyerDetails(RequestModel):
    gstin: Gstin | None = None
    billing_address: Annotated[str, text(500)] | None = None
    contact_person: Annotated[str, text(120)] | None = None
    contact_email: EmailStr | None = None
    contact_phone: Annotated[str, text(30)] | None = None
    notes: Annotated[str, text(2000)] | None = None


class BuyerCreate(_BuyerDetails):
    name: Annotated[str, text(200)]


class BuyerUpdate(_BuyerDetails):
    name: Annotated[str | None, text(200), BeforeValidator(reject_null)] = None


class BuyerOut(RecordModel):
    organisation_id: IdOutput
    name: str
    gstin: str | None
    billing_address: str | None
    contact_person: str | None
    contact_email: str | None
    contact_phone: str | None
    notes: str | None
    created_at: UtcTimestamp
    updated_at: UtcTimestamp


class BuyerPage(BaseModel):
    items: list[BuyerOut]
    page: int
    limit: int
    total: int
