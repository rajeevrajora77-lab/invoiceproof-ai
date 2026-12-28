"""Password hashing (Argon2) and JWT access tokens."""

from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from bson import ObjectId

from app.core.config import Settings

ALGORITHM = "HS256"

_hasher = PasswordHasher()
# Checked when the email is unknown, so both login failures take a similar time.
_DUMMY_HASH = _hasher.hash("no-account-uses-this-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        matches = _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return matches and password_hash is not None


def create_access_token(settings: Settings, user: dict) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user["_id"]),
        "org_id": str(user["organisation_id"]),
        "role": user["role"],
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_access_token_expire_minutes),
    }
    return jwt.encode(claims, settings.jwt_secret_key.get_secret_value(), algorithm=ALGORITHM)


def read_access_token(settings: Settings, token: str) -> tuple[ObjectId, ObjectId] | None:
    """Return (user_id, organisation_id), or None when the token cannot be trusted."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[ALGORITHM],
            options={"require": ["sub", "org_id", "iat", "exp"]},
        )
    except jwt.InvalidTokenError:
        return None
    if not ObjectId.is_valid(claims["sub"]) or not ObjectId.is_valid(claims["org_id"]):
        return None
    return ObjectId(claims["sub"]), ObjectId(claims["org_id"])
