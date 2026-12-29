from datetime import timedelta

import pytest
from bson import Decimal128, ObjectId

from app.db.repository import utc_now


@pytest.fixture
def buyer(acme):
    return acme.new_buyer()


def test_create_transaction_with_checklist(acme, buyer, db):
    transaction = acme.new_transaction(
        buyer["id"], invoice_reference="INV-104", expected_amount="240000.00"
    )
    assert transaction["status"] == "draft"
    assert transaction["currency"] == "INR"
    assert transaction["expected_amount"] == "240000.00"
    assert transaction["summary_balance_due"] is None
    assert transaction["owner_user_id"] == acme.session["user"]["id"]

    stored = db.transactions.find_one({"_id": ObjectId(transaction["id"])})
    assert stored["expected_amount"] == Decimal128("240000.00")

    checklist = db.evidence_checklists.find_one({"_id": ObjectId(transaction["checklist_id"])})
    assert checklist["transaction_id"] == stored["_id"]
    assert [item["category"] for item in checklist["items"] if item["required"]] == [
        "purchase_order",
        "invoice",
        "delivery_challan",
    ]
    assert {item["state"] for item in checklist["items"]} == {"missing"}


@pytest.mark.parametrize("amount", [240000.5, 100, "-1.00", "10.999", "NaN", "Infinity", "abc"])
def test_invalid_amounts_are_rejected(acme, buyer, amount):
    body = {"buyer_id": buyer["id"], "expected_amount": amount}
    assert acme.post("/transactions", body).status_code == 422


@pytest.mark.parametrize(
    "change", [{"status": "ready_for_export"}, {"transaction_type": "loan"}, {"currency": "inr"}]
)
def test_invalid_fields_are_rejected(acme, buyer, change):
    assert acme.post("/transactions", {"buyer_id": buyer["id"], **change}).status_code == 422


def test_buyer_must_exist_in_the_same_organisation(acme, rival, buyer, db):
    for account, buyer_id in ((acme, str(ObjectId())), (rival, buyer["id"])):
        response = account.post("/transactions", {"buyer_id": buyer_id})
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "BUYER_NOT_FOUND"
    assert db.transactions.count_documents({}) == 0
    assert db.evidence_checklists.count_documents({}) == 0


def test_detail_includes_buyer_and_counts(acme, buyer, db):
    transaction = acme.new_transaction(buyer["id"])
    ids = {
        "organisation_id": ObjectId(transaction["organisation_id"]),
        "transaction_id": ObjectId(transaction["id"]),
    }
    db.documents.insert_many([dict(ids), dict(ids)])
    db.discrepancies.insert_many(
        [
            {**ids, "match_key": status, "status": status}
            for status in ("open", "under_review", "resolved")
        ]
    )
    detail = acme.get(f"/transactions/{transaction['id']}").json()
    assert detail["buyer"] == buyer
    assert (detail["document_count"], detail["open_discrepancies"]) == (2, 2)
    listed = acme.get("/transactions").json()["items"][0]
    assert (listed["document_count"], listed["open_discrepancies"]) == (2, 2)


def test_list_filters(acme, buyer):
    other = acme.new_buyer(name="Other")
    first = acme.new_transaction(buyer["id"], invoice_reference="INV-104")
    second = acme.new_transaction(other["id"], invoice_reference="INV-105")
    acme.post(f"/transactions/{second['id']}/archive")

    def ids(**params):
        return [item["id"] for item in acme.get("/transactions", **params).json()["items"]]

    assert ids() == [second["id"], first["id"]]
    assert ids(status="archived") == [second["id"]]
    assert ids(buyer_id=buyer["id"]) == [first["id"]]
    assert ids(search="inv-104") == [first["id"]]
    assert acme.get("/transactions", status="unknown").status_code == 422
    assert acme.get("/transactions", buyer_id="bad").status_code == 422


def test_update_is_audited_and_switches_checklist(acme, buyer, db):
    transaction = acme.new_transaction(buyer["id"], expected_amount="10.00")
    query = {"transaction_id": ObjectId(transaction["id"])}
    acme.upload(transaction["id"], "bill.csv", b"item,qty\nbolt,5\n", category="invoice")
    response = acme.patch(
        f"/transactions/{transaction['id']}",
        {"transaction_type": "service_delivery", "expected_amount": "20.50"},
    )
    assert response.status_code == 200
    assert response.json()["expected_amount"] == "20.50"

    checklist = db.evidence_checklists.find_one(query)
    states = {item["category"]: item["state"] for item in checklist["items"]}
    assert states["invoice"] == "available"
    assert states["acceptance_record"] == "missing"
    assert "delivery_challan" not in states

    entry = db.audit_logs.find_one({"action_type": "transaction_updated"})
    assert entry["previous_value"]["expected_amount"] == Decimal128("10.00")
    assert entry["new_value"]["expected_amount"] == Decimal128("20.50")


@pytest.mark.parametrize(
    "body", [{"status": "archived"}, {"buyer_id": str(ObjectId())}, {"transaction_type": None}]
)
def test_protected_fields_cannot_be_updated(acme, buyer, body):
    transaction = acme.new_transaction(buyer["id"])
    assert acme.patch(f"/transactions/{transaction['id']}", body).status_code == 422


def test_archive_keeps_data_and_blocks_changes(acme, buyer, db):
    transaction = acme.new_transaction(buyer["id"], notes="Keep")
    path = f"/transactions/{transaction['id']}"
    first = acme.post(f"{path}/archive")
    assert first.status_code == 200
    assert set(first.json()) == {"id", "status", "updated_at"}
    assert first.json()["status"] == "archived"
    assert acme.post(f"{path}/archive").status_code == 200
    assert db.audit_logs.count_documents({"action_type": "transaction_archived"}) == 1

    blocked = acme.patch(path, {"notes": "Changed"})
    assert blocked.status_code == 400
    assert blocked.json()["error"]["code"] == "TRANSACTION_ARCHIVED"
    assert acme.get(path).json()["notes"] == "Keep"


def test_other_organisation_cannot_reach_a_transaction(acme, rival, buyer):
    transaction = acme.new_transaction(buyer["id"])
    path = f"/transactions/{transaction['id']}"
    responses = [
        rival.get(path),
        rival.patch(path, {"notes": "Taken"}),
        rival.post(f"{path}/archive"),
    ]
    for response in responses:
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "TRANSACTION_NOT_FOUND"
    assert rival.get("/transactions").json()["total"] == 0
    assert acme.get(path).json()["status"] == "draft"


def test_archive_blocked_while_extraction_in_progress(acme, buyer, db):
    transaction = acme.new_transaction(buyer["id"])
    acme.upload(transaction["id"], "bill.csv", b"item,qty\nbolt,5\n", category="invoice")
    db.documents.update_one(
        {"transaction_id": ObjectId(transaction["id"])},
        {"$set": {"processing_status": "processing", "processing_started_at": utc_now()}},
    )
    response = acme.post(f"/transactions/{transaction['id']}/archive")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EXTRACTION_IN_PROGRESS"
    assert acme.get(f"/transactions/{transaction['id']}").json()["status"] == "draft"
    assert db.audit_logs.count_documents({"action_type": "transaction_archived"}) == 0


@pytest.mark.parametrize("started_at", [utc_now() - timedelta(minutes=6), None])
def test_archive_allowed_when_extraction_is_stale_or_missing_timestamp(acme, buyer, db, started_at):
    transaction = acme.new_transaction(buyer["id"])
    acme.upload(transaction["id"], "bill.csv", b"item,qty\nbolt,5\n", category="invoice")
    db.documents.update_one(
        {"transaction_id": ObjectId(transaction["id"])},
        {"$set": {"processing_status": "processing", "processing_started_at": started_at}},
    )
    response = acme.post(f"/transactions/{transaction['id']}/archive")
    assert response.status_code == 200
    assert response.json()["status"] == "archived"
