"""Tenant-scoped data access.

Every read and write takes organisation_id as a required argument, so a query cannot
be written without it.
"""

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.database import Database


def utc_now() -> datetime:
    """Current UTC time at the millisecond precision MongoDB stores."""
    now = datetime.now(UTC)
    return now.replace(microsecond=now.microsecond // 1000 * 1000)


class TenantRepository:
    def __init__(self, db: Database, collection: str) -> None:
        self._collection = db[collection]

    def insert(self, organisation_id: ObjectId, document: dict[str, Any]) -> dict[str, Any]:
        record = {"_id": ObjectId(), **document, "organisation_id": organisation_id}
        self._collection.insert_one(record)
        return record

    def get(self, organisation_id: ObjectId, record_id: ObjectId) -> dict[str, Any] | None:
        return self._collection.find_one({"_id": record_id, "organisation_id": organisation_id})

    def find_one(self, organisation_id: ObjectId, filters: dict[str, Any]) -> dict | None:
        return self._collection.find_one({**filters, "organisation_id": organisation_id})

    def find_all(
        self, organisation_id: ObjectId, filters: dict[str, Any], sort: list[tuple[str, int]]
    ) -> list[dict[str, Any]]:
        return list(
            self._collection.find({**filters, "organisation_id": organisation_id}).sort(sort)
        )

    def update(
        self,
        organisation_id: ObjectId,
        record_id: ObjectId,
        changes: dict[str, Any],
        only_if: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        return self._collection.find_one_and_update(
            {**(only_if or {}), "_id": record_id, "organisation_id": organisation_id},
            {"$set": changes},
            return_document=ReturnDocument.AFTER,
        )

    def delete(self, organisation_id: ObjectId, record_id: ObjectId) -> None:
        """Only for undoing an insert whose next step failed."""
        self._collection.delete_one({"_id": record_id, "organisation_id": organisation_id})

    def delete_many(self, organisation_id: ObjectId, filters: dict[str, Any]) -> int:
        """Delete matching records within one organisation. Returns the deleted count."""
        result = self._collection.delete_many({**filters, "organisation_id": organisation_id})
        return result.deleted_count

    def count_by(
        self, organisation_id: ObjectId, field: str, filters: dict[str, Any]
    ) -> dict[Any, int]:
        """Count matching records for each value of one field."""
        rows = self._collection.aggregate(
            [
                {"$match": {**filters, "organisation_id": organisation_id}},
                {"$group": {"_id": f"${field}", "count": {"$sum": 1}}},
            ]
        )
        return {row["_id"]: row["count"] for row in rows}

    def list_page(
        self,
        organisation_id: ObjectId,
        filters: dict[str, Any],
        sort: list[tuple[str, int]],
        page: int,
        limit: int,
    ) -> tuple[list[dict[str, Any]], int]:
        query = {**filters, "organisation_id": organisation_id}
        cursor = self._collection.find(query).sort(sort).skip((page - 1) * limit).limit(limit)
        return list(cursor), self._collection.count_documents(query)
