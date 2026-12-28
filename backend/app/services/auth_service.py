from bson import ObjectId
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.core.errors import AuthenticationError, ConflictError
from app.core.security import hash_password, verify_password
from app.db.repository import utc_now
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services import audit_service


def register_owner(db: Database, payload: RegisterRequest) -> tuple[dict, dict]:
    """Create an organisation and its owner. Returns (user, organisation)."""
    now = utc_now()
    organisation = {
        "_id": ObjectId(),
        "name": payload.organisation_name,
        "gstin": None,
        "address": None,
        "contact_email": None,
        "contact_phone": None,
        "status": "active",
        "created_at": now,
        "updated_at": now,
    }
    user = {
        "_id": ObjectId(),
        "organisation_id": organisation["_id"],
        "full_name": payload.full_name,
        "email": payload.email,
        "password_hash": hash_password(payload.password.get_secret_value()),
        "role": "owner",
        "is_active": True,
        "created_at": now,
        "updated_at": now,
    }
    db.organisations.insert_one(organisation)
    try:
        db.users.insert_one(user)
    except DuplicateKeyError:
        db.organisations.delete_one({"_id": organisation["_id"]})
        raise ConflictError(
            "EMAIL_ALREADY_EXISTS", "An account with this email already exists."
        ) from None
    audit_service.record(
        db, organisation["_id"], user["_id"], "user_registered", "users", user["_id"]
    )
    return user, organisation


def authenticate(db: Database, payload: LoginRequest) -> tuple[dict, dict]:
    """Return (user, organisation). Every failure gives the same error (EH-001)."""
    user = db.users.find_one({"email": payload.email})
    password_ok = verify_password(
        payload.password.get_secret_value(), user["password_hash"] if user else None
    )
    session = load_session(db, user["_id"], user["organisation_id"]) if password_ok else None
    if session is None:
        raise AuthenticationError("INVALID_CREDENTIALS", "Invalid email or password.")
    return session


def load_session(
    db: Database, user_id: ObjectId, organisation_id: ObjectId
) -> tuple[dict, dict] | None:
    """Return (user, organisation) when both are still active."""
    user = db.users.find_one(
        {"_id": user_id, "organisation_id": organisation_id, "is_active": True}
    )
    organisation = db.organisations.find_one({"_id": organisation_id, "status": "active"})
    return (user, organisation) if user and organisation else None
