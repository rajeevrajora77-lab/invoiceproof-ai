import re

from bson import ObjectId
from pymongo.database import Database

from app.core.errors import NotFoundError
from app.db.repository import TenantRepository, utc_now
from app.schemas.buyer import BuyerCreate, BuyerUpdate
from app.services import audit_service


def _buyers(db: Database) -> TenantRepository:
    return TenantRepository(db, "buyers")


def create(db: Database, user: dict, payload: BuyerCreate) -> dict:
    now = utc_now()
    buyer = _buyers(db).insert(
        user["organisation_id"],
        {
            **payload.model_dump(),
            "created_by": user["_id"],
            "updated_by": user["_id"],
            "created_at": now,
            "updated_at": now,
        },
    )
    audit_service.record(
        db, user["organisation_id"], user["_id"], "buyer_created", "buyers", buyer["_id"]
    )
    return buyer


def get(db: Database, organisation_id: ObjectId, buyer_id: str) -> dict:
    buyer = None
    if ObjectId.is_valid(buyer_id):
        buyer = _buyers(db).get(organisation_id, ObjectId(buyer_id))
    if buyer is None:
        raise NotFoundError("BUYER_NOT_FOUND", "Buyer not found.")
    return buyer


def list_buyers(
    db: Database, organisation_id: ObjectId, search: str | None, page: int, limit: int
) -> tuple[list[dict], int]:
    filters = {}
    if search:
        pattern = {"$regex": re.escape(search), "$options": "i"}
        filters["$or"] = [{"name": pattern}, {"gstin": pattern}]
    sort = [("name", 1), ("_id", 1)]
    return _buyers(db).list_page(organisation_id, filters, sort, page, limit)


def update(db: Database, user: dict, buyer_id: str, payload: BuyerUpdate) -> dict:
    organisation_id = user["organisation_id"]
    current = get(db, organisation_id, buyer_id)
    requested = payload.model_dump(exclude_unset=True)
    changes = {key: value for key, value in requested.items() if current[key] != value}
    if not changes:
        return current
    updated = _buyers(db).update(
        organisation_id,
        current["_id"],
        {**changes, "updated_by": user["_id"], "updated_at": utc_now()},
    )
    audit_service.record(
        db,
        organisation_id,
        user["_id"],
        "buyer_updated",
        "buyers",
        current["_id"],
        previous_value={key: current[key] for key in changes},
        new_value=changes,
    )
    return updated
