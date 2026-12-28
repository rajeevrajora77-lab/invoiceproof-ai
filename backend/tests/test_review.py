"""Confirm and correct extracted fields (API-023 and API-024)."""

import pytest
from bson import Decimal128, ObjectId

from app.db.repository import utc_now
from tests.test_extraction import ANSWER, add, ai, error_code, extract, fields_of, transaction

__all__ = ["ai", "transaction"]  # fixtures shared with the extraction tests


@pytest.fixture
def invoice(acme, ai, transaction):
    document_id = add(acme, transaction)
    extract(acme, document_id)
    return document_id


@pytest.fixture
def fields(acme, invoice):
    return fields_of(acme, invoice)


def confirm(account, item, **body):
    body.setdefault("extraction_run_id", item["extraction_run_id"])
    return account.post(f"/extracted-fields/{item['id']}/confirm", body)


def correct(account, item, value, **body):
    body.setdefault("extraction_run_id", item["extraction_run_id"])
    return account.patch(
        f"/extracted-fields/{item['id']}/correct", {"override_value": value, **body}
    )


def audits(db, action):
    return list(db.audit_logs.find({"action_type": action}))


def test_the_list_shows_who_reviewed_and_the_run(acme, fields):
    item = fields["invoice_number"]
    assert item["reviewed_by"] is None and item["reviewed_at"] is None
    assert ObjectId.is_valid(item["extraction_run_id"])


def test_confirming_keeps_the_value_and_is_audited(acme, fields, db):
    item = fields["invoice_number"]
    response = confirm(acme, item, note="Checked against the PDF")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["review_status"] == "confirmed"
    assert body["effective_value"] == body["extracted_value"] == "SF/2026/104"
    assert body["override_value"] is None
    assert body["reviewed_by"] == acme.session["user"]["id"]
    assert body["reviewed_at"].endswith("Z")
    [entry] = audits(db, "extracted_field_confirmed")
    assert entry["note"] == "Checked against the PDF"
    assert entry["target_entity"] == "extracted_fields"
    assert entry["previous_value"]["review_status"] == "unverified"
    assert entry["new_value"]["review_status"] == "confirmed"
    assert entry["organisation_id"] == db.extracted_fields.find_one()["organisation_id"]


def test_confirm_needs_no_body(acme, fields):
    response = acme.post(f"/extracted-fields/{fields['seller_name']['id']}/confirm")
    assert response.json()["review_status"] == "confirmed"


def test_an_empty_field_can_be_confirmed_as_not_printed(acme, fields):
    response = confirm(acme, fields["igst_amount"])
    assert response.json()["review_status"] == "confirmed"
    assert response.json()["effective_value"] is None


@pytest.mark.parametrize(
    ("name", "typed", "stored"),
    [
        ("buyer_name", "  ABC   Industries Ltd ", "ABC Industries Ltd"),
        ("buyer_gstin", "27pqrst6789k1z3", "27PQRST6789K1Z3"),
        ("document_date", "2026-12-06", "2026-12-06"),
        ("total_amount", "236000.5", "236000.50"),
        ("total_amount", "-1500.00", "-1500.00"),
    ],
)
def test_correcting_each_type(acme, fields, db, name, typed, stored):
    item = fields[name]
    response = correct(acme, item, typed, note="Typo")
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["review_status"], body["effective_value"]) == ("corrected", stored)
    assert body["override_value"] == stored
    # What the AI read and where it read it are kept.
    for key in ("extracted_value", "source_text", "page_number", "confidence_score"):
        assert body[key] == item[key]
    assert body["review_reasons"] == item["review_reasons"]
    saved = db.extracted_fields.find_one({"field_name": name})
    if name == "total_amount":
        assert isinstance(saved["override_value"], Decimal128)
    [entry] = audits(db, "extracted_field_corrected")
    assert entry["previous_value"]["override_value"] is None
    assert entry["new_value"]["override_value"] == stored
    assert entry["new_value"]["extracted_value"] == entry["previous_value"]["extracted_value"]


@pytest.mark.parametrize(
    ("name", "typed", "message"),
    [
        ("buyer_name", "   ", "between 1 and 500"),
        ("buyer_name", "x" * 501, "between 1 and 500"),
        ("seller_gstin", "27ABCDE1234F1Z", "GSTIN must be 15 characters"),
        ("document_date", "05-12-2026", "YYYY-MM-DD"),
        ("document_date", "2026-02-30", "YYYY-MM-DD"),
        ("total_amount", "2,36,000.00", "at most 2 decimals"),
        ("total_amount", "236000.555", "at most 2 decimals"),
        ("total_amount", "10000000000000", "at most 2 decimals"),
        ("total_amount", "1e5", "at most 2 decimals"),
        ("total_amount", [{"description": "x"}], "as text"),
        ("line_items", "12", "list of rows"),
        ("line_items", [], "between 1 and 300 rows"),
        ("line_items", [{"description": " "}], "Row 1: enter a description"),
        ("line_items", [{"description": "Bolts", "quantity": "ten"}], "Row 1: quantity"),
        ("line_items", [{"description": "Bolts", "amount": "1.234"}], "Row 1: the amount"),
    ],
)
def test_wrong_values_are_refused(acme, fields, db, name, typed, message):
    response = correct(acme, fields[name], typed)
    assert response.status_code == 422, response.text
    assert error_code(response) == "INVALID_VALUE"
    assert message in response.json()["error"]["message"]
    assert db.extracted_fields.find_one({"field_name": name})["review_status"] != "corrected"
    assert audits(db, "extracted_field_corrected") == []


def test_a_number_instead_of_a_string_is_refused(acme, fields):
    response = correct(acme, fields["total_amount"], 236000)
    assert (response.status_code, error_code(response)) == (422, "VALIDATION_ERROR")


def test_unknown_keys_are_refused(acme, fields):
    response = correct(acme, fields["buyer_name"], "X", review_status="confirmed")
    assert error_code(response) == "VALIDATION_ERROR"


def test_rejecting_needs_a_reason(acme, fields, db):
    item = fields["due_date"]
    refused = correct(acme, item, None)
    assert (refused.status_code, error_code(refused)) == (422, "REASON_REQUIRED")
    response = correct(acme, item, None, note="Not printed, the AI read the PO date")
    body = response.json()
    assert (body["review_status"], body["effective_value"]) == ("corrected", None)
    assert body["extracted_value"] == "2027-01-04"
    [entry] = audits(db, "extracted_field_corrected")
    assert entry["note"] == "Not printed, the AI read the PO date"


def test_line_items_are_corrected_as_one_table(acme, invoice, fields):
    item = fields["line_items"]
    rows = [
        {"description": "Steel bolts M8", "quantity": "1000", "rate": "120", "amount": "120000"},
        {"description": "Hex nuts M8", "quantity": "", "rate": None, "amount": "-80000.00"},
        {"description": "Washers", "quantity": "2.5", "rate": "12.3456", "page_number": 2},
    ]
    response = correct(acme, item, rows)
    assert response.status_code == 200, response.text
    value = response.json()["effective_value"]
    assert value[0] == {
        "description": "Steel bolts M8",
        "quantity": "1000",
        "rate": "120",
        "amount": "120000.00",
        "page_number": None,
    }
    assert value[1]["quantity"] is None and value[1]["amount"] == "-80000.00"
    assert value[2]["rate"] == "12.3456" and value[2]["page_number"] == 2
    assert response.json()["extracted_value"] == item["extracted_value"]
    assert fields_of(acme, invoice)["line_items"]["effective_value"] == value


def test_too_many_rows_are_refused(acme, fields):
    rows = [{"description": f"Row {number}"} for number in range(301)]
    assert correct(acme, fields["line_items"], rows).status_code == 422


def test_a_reviewed_field_can_be_reviewed_again(acme, fields, db):
    item = fields["buyer_name"]
    first = correct(acme, item, "ABC Industries Ltd").json()
    again = confirm(acme, first)
    assert again.status_code == 200, again.text
    body = again.json()
    assert (body["review_status"], body["override_value"]) == ("confirmed", None)
    assert body["effective_value"] == "ABC Industries"
    [entry] = audits(db, "extracted_field_confirmed")
    assert entry["previous_value"]["override_value"] == "ABC Industries Ltd"


def test_another_organisation_gets_404(acme, rival, fields, db):
    item = fields["buyer_name"]
    for response in (confirm(rival, item), correct(rival, item, "Stolen")):
        assert (response.status_code, error_code(response)) == (404, "FIELD_NOT_FOUND")
    assert db.extracted_fields.find_one({"field_name": "buyer_name"})["review_status"] == (
        "unverified"
    )
    assert audits(db, "extracted_field_corrected") == []


def test_unknown_ids_get_404(acme, fields):
    for field_id in ("not-an-id", str(ObjectId())):
        response = acme.post(f"/extracted-fields/{field_id}/confirm")
        assert error_code(response) == "FIELD_NOT_FOUND"


def test_signing_in_is_required(client, fields):
    response = client.post(f"/api/v1/extracted-fields/{fields['buyer_name']['id']}/confirm")
    assert response.status_code == 401


def test_an_archived_transaction_is_read_only(acme, transaction, fields):
    acme.post(f"/transactions/{transaction['id']}/archive")
    response = correct(acme, fields["buyer_name"], "X")
    assert (response.status_code, error_code(response)) == (400, "TRANSACTION_ARCHIVED")
    assert error_code(confirm(acme, fields["buyer_name"])) == "TRANSACTION_ARCHIVED"


def test_a_document_being_extracted_is_refused(acme, fields, db):
    db.documents.update_one(
        {}, {"$set": {"processing_status": "processing", "processing_started_at": utc_now()}}
    )
    response = confirm(acme, fields["buyer_name"])
    assert (response.status_code, error_code(response)) == (409, "EXTRACTION_IN_PROGRESS")


def test_a_value_replaced_by_a_newer_extraction_is_refused(acme, ai, invoice, fields, db):
    ai.answer = {**ANSWER, "buyer_name": {"text": "ABC Industries", "page": 1, "confidence": 0.5}}
    extract(acme, invoice, force_reextract=True)
    stale = fields["buyer_name"]
    for response in (confirm(acme, stale), correct(acme, stale, "X")):
        assert (response.status_code, error_code(response)) == (409, "FIELD_CHANGED")
    fresh = fields_of(acme, invoice)["buyer_name"]
    assert confirm(acme, fresh).status_code == 200


def test_a_change_between_reading_and_saving_is_refused(acme, fields, db, monkeypatch):
    from app.services import review_service

    item = fields["buyer_name"]
    real = review_service._reviewable

    def changed_meanwhile(*args):
        found = real(*args)
        db.extracted_fields.update_one({"_id": found["_id"]}, {"$set": {"updated_at": utc_now()}})
        found["updated_at"] = found["updated_at"].replace(year=2000)
        return found

    monkeypatch.setattr(review_service, "_reviewable", changed_meanwhile)
    response = correct(acme, item, "X")
    assert (response.status_code, error_code(response)) == (409, "FIELD_CHANGED")
    assert db.extracted_fields.find_one({"_id": ObjectId(item["id"])})["override_value"] is None


def test_a_review_is_undone_when_its_audit_entry_fails(acme, fields, db, monkeypatch):
    from app.services import audit_service

    def broken(*args, **kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr(audit_service, "record", broken)
    response = correct(acme, fields["buyer_name"], "ABC Industries Ltd")
    assert response.status_code == 500
    saved = db.extracted_fields.find_one({"field_name": "buyer_name"})
    assert (saved["review_status"], saved["override_value"]) == ("unverified", None)


def test_extracting_again_keeps_reviews_and_their_values(acme, ai, invoice, fields, db):
    correct(acme, fields["buyer_name"], "ABC Industries Ltd")
    confirm(acme, fields["seller_name"])
    rows = [{"description": "Only row", "amount": "200000.00"}]
    correct(acme, fields["line_items"], rows)
    ai.answer = {**ANSWER, "buyer_name": None, "seller_name": None, "line_items": None}
    extract(acme, invoice, force_reextract=True)
    after = fields_of(acme, invoice)
    assert after["buyer_name"]["effective_value"] == "ABC Industries Ltd"
    assert after["buyer_name"]["extracted_value"] == "ABC Industries"
    assert after["seller_name"]["review_status"] == "confirmed"
    assert after["seller_name"]["effective_value"] == "Sharma Fasteners Pvt Ltd"
    assert after["line_items"]["effective_value"][0]["description"] == "Only row"
    assert after["buyer_name"]["reviewed_by"] == acme.session["user"]["id"]
    # Unreviewed fields did move to the new run.
    assert (
        after["invoice_number"]["extraction_run_id"]
        != fields["invoice_number"]["extraction_run_id"]
    )
    assert db.extracted_fields.count_documents({}) == 15
