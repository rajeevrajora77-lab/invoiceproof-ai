"""Field types shared by the request and response models."""

import re
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from bson import Decimal128, ObjectId
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
)

GSTIN_PATTERN = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")


def _check_gstin(value: str) -> str:
    value = value.upper()
    if not GSTIN_PATTERN.fullmatch(value):
        raise ValueError("GSTIN must be 15 characters, for example 27AABCA1234F1Z5")
    return value


def _money_from_string(value: Any) -> Any:
    if not isinstance(value, str):
        raise ValueError('Send the amount as a decimal string, for example "240000.00"')
    return value


ObjectIdInput = Annotated[str, StringConstraints(pattern=r"^[0-9a-fA-F]{24}$")]
Gstin = Annotated[str, AfterValidator(_check_gstin)]
MoneyInput = Annotated[
    Decimal, Field(ge=0, max_digits=15, decimal_places=2), BeforeValidator(_money_from_string)
]


def text(max_length: int) -> StringConstraints:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)


IdOutput = Annotated[
    str, BeforeValidator(lambda value: str(value) if isinstance(value, ObjectId) else value)
]
MoneyOutput = Annotated[
    Decimal,
    BeforeValidator(lambda value: value.to_decimal() if isinstance(value, Decimal128) else value),
    PlainSerializer(lambda value: f"{value:.2f}", return_type=str),
]
UtcTimestamp = Annotated[
    datetime,
    PlainSerializer(lambda value: value.strftime("%Y-%m-%dT%H:%M:%SZ"), return_type=str),
]


class RequestModel(BaseModel):
    """Rejects unknown fields, so a client cannot set organisation_id, status or role."""

    model_config = ConfigDict(extra="forbid")


class RecordModel(BaseModel):
    """Reads a MongoDB record and exposes its _id as id."""

    model_config = ConfigDict(populate_by_name=True)

    id: IdOutput = Field(validation_alias="_id")


def reject_null(value: Any) -> Any:
    if value is None:
        raise ValueError("This field cannot be null")
    return value
