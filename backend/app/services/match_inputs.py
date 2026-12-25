"""What the checks of a transaction depend on, and whether the last run is still up to date."""

import hashlib
import json
from collections import defaultdict

from bson import ObjectId
from pymongo.database import Database

from app.db.repository import TenantRepository
from app.services import buyer_service, document_service
from app.validation.document_fields import extracted_as

# Raise it when the rules change, so that the results of the old ones count as out of date.
# 2: payments are checked too.
RULES_VERSION = 2


class Inputs:
    """Everything the checks depend on, read once."""

    def __init__(self, transaction: dict, buyer: dict, documents: list, fields: list) -> None:
        self.buyer = buyer
        self.documents = documents
        self.all_fields = fields
        self.fields = defaultdict(list)
        for item in fields:
            self.fields[item["document_id"]].append(item)
        # Changes whenever a result could change, so an old result can be recognised.
        parts = [
            RULES_VERSION,
            transaction["transaction_type"],
            [buyer["_id"], buyer["name"], buyer["gstin"]],
            [
                [
                    item["_id"],
                    item["category"],
                    extracted_as(item),
                    item["processing_status"],
                    item["processing_error"],
                ]
                for item in documents
            ],
            [
                [item["_id"], item["updated_at"], item["review_status"], item["extraction_run_id"]]
                for item in fields
            ],
        ]
        self.fingerprint = hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()


def read(db: Database, organisation_id: ObjectId, transaction: dict) -> Inputs:
    in_transaction = {"transaction_id": transaction["_id"]}
    newest_first = document_service.list_documents(db, organisation_id, str(transaction["_id"]))
    fields = TenantRepository(db, "extracted_fields").find_all(
        organisation_id, in_transaction, [("_id", 1)]
    )
    buyer = buyer_service.get(db, organisation_id, str(transaction["buyer_id"]))
    return Inputs(transaction, buyer, newest_first[::-1], fields)


def last_result(db: Database, organisation_id: ObjectId, transaction_id: ObjectId) -> dict | None:
    return TenantRepository(db, "validation_results").find_one(
        organisation_id, {"transaction_id": transaction_id}
    )


def is_current(db: Database, organisation_id: ObjectId, transaction: dict) -> bool:
    """True if the checks were run and nothing that they depend on changed since."""
    result = last_result(db, organisation_id, transaction["_id"])
    if result is None:
        return False
    return read(db, organisation_id, transaction).fingerprint == result["inputs_fingerprint"]
