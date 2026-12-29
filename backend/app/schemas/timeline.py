"""Response models for the transaction timeline (API-031)."""

from typing import Literal

from pydantic import BaseModel

from app.schemas.common import IdOutput, MoneyOutput

EventType = Literal["order", "dispatch", "delivery", "invoice", "due", "acceptance", "payment"]
DateStatus = Literal["verified", "unverified", "conflict", "missing"]


class TimelineEventOut(BaseModel):
    event_type: EventType
    event_date: str | None = None
    date_status: DateStatus
    number: str | None = None
    amount: MoneyOutput | None = None
    source_document_id: IdOutput
    page_number: int | None = None


class TimelineOut(BaseModel):
    transaction_id: IdOutput
    events: list[TimelineEventOut]
    undated_events: list[TimelineEventOut]
