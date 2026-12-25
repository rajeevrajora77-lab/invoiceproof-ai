from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field, SecretStr

from app.schemas.common import IdOutput, RecordModel, RequestModel, text


def _check_strength(value: SecretStr) -> SecretStr:
    password = value.get_secret_value()
    if not 10 <= len(password) <= 128:
        raise ValueError("Password must be 10 to 128 characters")
    if not any(char.isalpha() for char in password) or password.isalpha():
        raise ValueError("Password must contain a letter and a number or symbol")
    return value


NormalisedEmail = Annotated[EmailStr, AfterValidator(str.lower)]


class RegisterRequest(RequestModel):
    full_name: Annotated[str, text(120)]
    email: NormalisedEmail
    password: Annotated[SecretStr, AfterValidator(_check_strength)]
    organisation_name: Annotated[str, text(200)]


class LoginRequest(RequestModel):
    email: NormalisedEmail
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class UserOut(RecordModel):
    full_name: str
    email: str
    role: Literal["owner", "staff", "admin"]
    organisation_id: IdOutput


class OrganisationOut(RecordModel):
    name: str


class SessionOut(BaseModel):
    user: UserOut
    organisation: OrganisationOut


class TokenOut(SessionOut):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


class MessageOut(BaseModel):
    message: str
