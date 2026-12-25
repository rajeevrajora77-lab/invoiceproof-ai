"""Append-only audit trail. Nothing in the application updates or deletes these records."""

from typing import Any

from bson import ObjectId
from pymongo.database import Database

from app.db.repository import TenantRepository, utc_now


def record(
    db: Database,
    organisation_id: ObjectId,
    actor_user_id: ObjectId,
    action_type: str,
    target_entity: str,
    target_id: ObjectId,
    *,
    transaction_id: ObjectId | None = None,
    previous_value: dict[str, Any] | None = None,
    new_value: dict[str, Any] | None = None,
    note: str | None = None,
) -> None:
    TenantRepository(db, "audit_logs").insert(
        organisation_id,
        {
            "transaction_id": transaction_id,
            "actor_user_id": actor_user_id,
            "action_type": action_type,
            "target_entity": target_entity,
            "target_id": target_id,
            "previous_value": previous_value,
            "new_value": new_value,
            "note": note,
            "created_at": utc_now(),
        },
    )
