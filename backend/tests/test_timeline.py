"""The rules of the timeline (FR-053 to FR-056)."""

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
