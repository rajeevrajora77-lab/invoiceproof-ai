"""MongoDB client creation and indexes (docs/technical/database-design.md, section 8)."""

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database

from app.core.config import Settings


def create_client(settings: Settings) -> MongoClient:
    return MongoClient(
        settings.mongodb_uri.get_secret_value(), tz_aware=True, serverSelectionTimeoutMS=5000
    )


def ensure_indexes(db: Database) -> None:
    """Create the indexes for the collections in use. Safe to run repeatedly."""
    org = ("organisation_id", ASCENDING)
    db.users.create_index([("email", ASCENDING)], unique=True)
    db.users.create_index([org, ("role", ASCENDING)])
    db.buyers.create_index([org, ("name", ASCENDING)])
    db.buyers.create_index([org, ("gstin", ASCENDING)], sparse=True)
    db.transactions.create_index([org, ("created_at", DESCENDING)])
    db.transactions.create_index([org, ("status", ASCENDING), ("updated_at", DESCENDING)])
    db.transactions.create_index([org, ("buyer_id", ASCENDING)])
    transaction = ("transaction_id", ASCENDING)
    db.documents.create_index([org, transaction, ("uploaded_at", DESCENDING)])
    db.documents.create_index([org, ("sha256_hash", ASCENDING)])
    db.documents.create_index([org, transaction, ("category", ASCENDING)])
    db.extracted_fields.create_index([org, ("document_id", ASCENDING), ("field_name", ASCENDING)])
    db.extracted_fields.create_index([org, transaction, ("review_status", ASCENDING)])
    db.extraction_runs.create_index([org, ("document_id", ASCENDING), ("started_at", DESCENDING)])
    db.evidence_checklists.create_index([org, ("transaction_id", ASCENDING)], unique=True)
    # One record for each check, even when two runs overlap.
    db.discrepancies.create_index([org, transaction, ("match_key", ASCENDING)], unique=True)
    db.discrepancies.create_index(
        [org, transaction, ("status", ASCENDING), ("severity", ASCENDING)]
    )
    db.validation_results.create_index([org, transaction], unique=True)
    db.evidence_packs.create_index([org, transaction, ("generated_at", DESCENDING)])
    db.audit_logs.create_index([org, ("transaction_id", ASCENDING), ("created_at", DESCENDING)])
