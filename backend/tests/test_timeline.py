"""The rules of the timeline (FR-053 to FR-056)."""

from bson import ObjectId

from app.db.repository import utc_now
from app.services import timeline_service


def document(key, category, status="completed"):
    return {
        "_id": key,
        "original_filename": f"{key}.pdf",
        "category": category,
        "extracted_category": category,
        "file_extension": "pdf",
        "sha256_hash": key,
        "processing_status": status,
    }


def field(name, value, review_status="unverified", override=None):
    return {
        "field_name": name,
        "extracted_value": value,
        "override_value": override,
        "review_status": review_status,
        "page_number": 2,
    }


def dated(events):
    return [(event["event_type"], event["event_date"], event["date_status"]) for event in events]


def conflict(key, day, status="open"):
    value = {"document_id": key, "value": day, "kind": "date"}
    return {"discrepancy_type": "date_conflict", "status": status, "compared_values": [value]}


def test_events_are_sorted_and_missing_dates_are_kept_apart():
    documents = [
        document("inv", "invoice"),
        document("dc", "delivery_challan"),
        document("po", "purchase_order"),
    ]
    fields = {
        "inv": [field("document_date", "2026-12-05"), field("due_date", "2027-01-04")],
        "dc": [field("document_date", "2026-12-05"), field("delivery_date", None)],
        "po": [
            field("document_date", "2026-01-01", "corrected", "2026-11-20"),
            field("po_number", "PO-1"),
        ],
    }
    result = timeline_service.build(documents, fields, [])
    assert dated(result["events"]) == [
        ("order", "2026-11-20", "verified"),
        ("dispatch", "2026-12-05", "unverified"),
        ("invoice", "2026-12-05", "unverified"),
        ("due", "2027-01-04", "unverified"),
    ]
    assert result["events"][0]["number"] == "PO-1"
    assert dated(result["undated_events"]) == [("delivery", None, "missing")]
    assert result["undated_events"][0]["page_number"] is None


def test_a_missing_due_date_is_not_an_event():
    fields = {"inv": [field("document_date", "2026-12-05"), field("due_date", None)]}
    result = timeline_service.build([document("inv", "invoice")], fields, [])
    assert result["undated_events"] == []


def test_only_an_open_date_conflict_marks_the_date():
    fields = {"po": [field("document_date", "2026-12-20", "confirmed")]}

    def status(*discrepancies):
        result = timeline_service.build([document("po", "purchase_order")], fields, discrepancies)
        return result["events"][0]["date_status"]

    assert status(conflict("po", "2026-12-20")) == "conflict"
    assert status(conflict("po", "2026-12-20", "resolved")) == "verified"
    # The date was corrected after the checks found it.
    assert status(conflict("po", "2026-12-25")) == "verified"


def test_fields_that_cannot_be_used_give_no_date():
    unread = document("pay", "payment_proof", "failed")
    moved = {**document("po", "purchase_order"), "extracted_category": "invoice"}
    fields = {key: [field("document_date", "2026-12-05")] for key in ("pay", "po")}
    result = timeline_service.build([unread, moved], fields, [])
    assert result["events"] == []
    assert dated(result["undated_events"]) == [
        ("order", None, "missing"),
        ("payment", None, "missing"),
    ]


def test_the_same_file_twice_is_one_event_and_a_contract_is_none():
    first = document("pay", "payment_proof")
    second = {**first, "_id": "copy"}
    fields = {key: [field("document_date", "2026-12-15")] for key in ("pay", "copy")}
    documents = [first, second, document("contract", "contract")]
    result = timeline_service.build(documents, fields, [])
    assert [event["source_document_id"] for event in result["events"]] == ["pay"]
    assert result["undated_events"] == []


def test_timeline_api_returns_events_and_enforces_tenant_isolation(acme, rival, db):
    buyer = acme.new_buyer()
    transaction = acme.new_transaction(buyer["id"], invoice_reference="INV-201")
    empty = acme.get(f"/transactions/{transaction['id']}/timeline")
    assert empty.status_code == 200
    assert empty.json() == {
        "transaction_id": transaction["id"],
        "events": [],
        "undated_events": [],
    }

    doc = acme.upload(transaction["id"], "po.pdf", b"%PDF-1.7 test", category="purchase_order")
    doc_id = doc.json()["id"]
    org_id = ObjectId(transaction["organisation_id"])
    tx_id = ObjectId(transaction["id"])
    doc_oid = ObjectId(doc_id)
    run_id = ObjectId()
    now = utc_now()
    db.documents.update_one(
        {"_id": doc_oid},
        {"$set": {"processing_status": "completed", "extracted_category": "purchase_order"}},
    )
    db.extracted_fields.insert_many(
        [
            {
                "organisation_id": org_id,
                "transaction_id": tx_id,
                "document_id": doc_oid,
                "field_name": "document_date",
                "extracted_value": "2026-11-20",
                "override_value": None,
                "review_status": "confirmed",
                "page_number": 1,
                "extraction_run_id": run_id,
                "updated_at": now,
            },
            {
                "organisation_id": org_id,
                "transaction_id": tx_id,
                "document_id": doc_oid,
                "field_name": "po_number",
                "extracted_value": "PO-99",
                "override_value": None,
                "review_status": "unverified",
                "page_number": 1,
                "extraction_run_id": run_id,
                "updated_at": now,
            },
        ]
    )

    response = acme.get(f"/transactions/{transaction['id']}/timeline")
    assert response.status_code == 200
    body = response.json()
    assert len(body["events"]) == 1
    assert body["events"][0]["event_type"] == "order"
    assert body["events"][0]["event_date"] == "2026-11-20"
    assert body["events"][0]["date_status"] == "verified"
    assert body["events"][0]["number"] == "PO-99"
    assert body["events"][0]["source_document_id"] == doc_id
    assert body["events"][0]["page_number"] == 1

    assert rival.get(f"/transactions/{transaction['id']}/timeline").status_code == 404
