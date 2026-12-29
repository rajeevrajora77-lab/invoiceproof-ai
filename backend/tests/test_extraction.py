"""Extraction through the API, with synthetic invoices and a stand-in for the AI service."""

import hashlib
import json
import os
from datetime import timedelta
from pathlib import Path

import httpx
import pymupdf
import pytest
from bson import Decimal128, ObjectId
from pymongo.errors import AutoReconnect

from app.ai.provider import AIUnavailableError, ChatCompletionsProvider
from app.db.repository import TenantRepository, utc_now
from app.services import extraction_service
from scripts.make_sample_invoices import INTER_STATE, INTRA_STATE, make_invoice, make_scan


def found(text: str, page: int = 1, confidence: float = 0.95) -> dict:
    return {"text": text, "page": page, "confidence": confidence}


ANSWER = {
    "invoice_number": found("SF/2026/104"),
    "invoice_date": found("05-12-2026"),
    "due_date": found("04-01-2027"),
    "seller_name": found("Sharma Fasteners Pvt Ltd"),
    "seller_gstin": found("27ABCDE1234F1Z5"),
    "buyer_name": found("ABC Industries"),
    "buyer_gstin": found("27PQRST6789K1Z3"),
    "taxable_amount": found("2,00,000.00"),
    "cgst_amount": found("18,000.00"),
    "sgst_amount": found("18,000.00", confidence=0.9),
    "igst_amount": None,
    "tax_amount": None,
    "total_amount": found("Rs. 2,36,000.00"),
    "line_items": {
        "items": [
            {
                "description": "Steel bolts M8",
                "quantity": "1,000 Nos",
                "rate": "120.00",
                "amount": "1,20,000.00",
                "page": 1,
            },
            {
                "description": "Hex nuts M8",
                "quantity": "500 Nos",
                "rate": "160.00",
                "amount": "80,000.00",
                "page": 1,
            },
        ],
        "confidence": 0.9,
    },
}


class FakeProvider:
    name = "fake"
    model = "fake-1"

    def __init__(self) -> None:
        self.answer: object = ANSWER
        self.prompts: list[str] = []

    def complete_json(self, system: str, user: str) -> str:
        self.prompts.append(user)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer if isinstance(self.answer, str) else json.dumps(self.answer)


@pytest.fixture
def ai(app, client) -> FakeProvider:
    app.state.ai_provider = FakeProvider()
    return app.state.ai_provider


@pytest.fixture
def transaction(acme):
    return acme.new_transaction(acme.new_buyer()["id"])


def add(account, transaction, content=None, name="invoice.pdf", category="invoice") -> str:
    content = make_invoice(INTRA_STATE) if content is None else content
    response = account.upload(transaction["id"], name, content, category=category)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def extract(account, document_id: str, **body) -> dict:
    """Start an extraction and return the final status. Test requests wait for the background."""
    response = account.post(f"/documents/{document_id}/extract", body or None)
    assert response.status_code == 202, response.text
    assert response.json()["processing_status"] == "processing"
    return account.get(f"/documents/{document_id}/extraction-status").json()


def fields_of(account, document_id: str) -> dict[str, dict]:
    response = account.get(f"/documents/{document_id}/extracted-fields")
    assert response.status_code == 200, response.text
    return {item["field_name"]: item for item in response.json()["items"]}


def error_code(response) -> str:
    return response.json()["error"]["code"]


def test_a_complete_invoice(acme, ai, transaction, db):
    content = make_invoice(INTRA_STATE)
    document_id = add(acme, transaction, content)
    status = extract(acme, document_id)
    assert status["processing_status"] == "completed"
    assert status["processing_error"] is None
    assert status["processed_at"]

    fields = fields_of(acme, document_id)
    assert {name: item["effective_value"] for name, item in fields.items()} == {
        "invoice_number": "SF/2026/104",
        "po_number": None,
        "document_date": "2026-12-05",
        "due_date": "2027-01-04",
        "seller_name": "Sharma Fasteners Pvt Ltd",
        "seller_gstin": "27ABCDE1234F1Z5",
        "buyer_name": "ABC Industries",
        "buyer_gstin": "27PQRST6789K1Z3",
        "taxable_value": "200000.00",
        "cgst_amount": "18000.00",
        "sgst_amount": "18000.00",
        "igst_amount": None,
        "tax_amount": "36000.00",
        "total_amount": "236000.00",
        "line_items": [
            {
                "description": "Steel bolts M8",
                "quantity": "1000",
                "rate": "120.00",
                "amount": "120000.00",
                "page_number": 1,
            },
            {
                "description": "Hex nuts M8",
                "quantity": "500",
                "rate": "160.00",
                "amount": "80000.00",
                "page_number": 1,
            },
        ],
    }
    total = fields["total_amount"]
    assert total["source_text"] == "Rs. 2,36,000.00"
    assert (total["page_number"], total["confidence_score"]) == (1, 0.95)
    assert (total["review_status"], total["review_reasons"]) == ("unverified", [])
    assert fields["tax_amount"]["extraction_method"] == "computed"
    assert fields["tax_amount"]["confidence_score"] == 0.9
    assert db.extracted_fields.find_one({"field_name": "total_amount"})[
        "extracted_value"
    ] == Decimal128("236000.00")

    assert acme.get(f"/documents/{document_id}/download").content == content
    assert acme.get(f"/transactions/{transaction['id']}").json()["status"] == "in_review"
    actions = [entry["action_type"] for entry in db.audit_logs.find()]
    assert {"extraction_started", "extraction_finished"} <= set(actions)
    run = db.extraction_runs.find_one()
    assert (run["status"], run["provider"], run["model"]) == ("completed", "fake", "fake-1")
    assert json.loads(run["raw_response"]) == ANSWER


def test_contact_details_are_not_sent_to_the_ai(acme, ai, transaction):
    extract(acme, add(acme, transaction))
    assert "--- PAGE 1 ---" in ai.prompts[0]
    assert "SF/2026/104" in ai.prompts[0]
    assert "27ABCDE1234F1Z5" in ai.prompts[0]
    assert "98765" not in ai.prompts[0]
    assert "accounts@" not in ai.prompts[0]


def test_unlabelled_private_numbers_never_reach_the_ai(acme, ai, transaction, db):
    private = [
        "Ramesh 9876543210",
        "Example Bank 50100234567890 ABCD0123456",
        "Proprietor ABCDE1234F 2345 6789 0124",
    ]
    content = {**INTRA_STATE, "header": [*INTRA_STATE["header"], *private, "CGST@9% SGST@9%"]}
    document_id = add(acme, transaction, make_invoice(content))
    assert extract(acme, document_id)["processing_status"] == "completed"
    stored = db.extraction_runs.find_one()["pages"][0]["text"]
    for text in (ai.prompts[0], stored):
        for number in ("9876543210", "50100234567890", "ABCD0123456", " ABCDE1234F", "6789 0124"):
            assert number not in text
        assert "CGST@9% SGST@9%" in text


def test_nothing_is_sent_when_redaction_fails(acme, ai, transaction, monkeypatch):
    def broken(text):
        raise RuntimeError("bug")

    monkeypatch.setattr(extraction_service, "remove_personal_details", broken)
    assert extract(acme, add(acme, transaction))["processing_status"] == "failed"
    assert ai.prompts == []


def test_missing_and_invented_values_become_null(acme, ai, transaction):
    ai.answer = {
        "invoice_number": found("VT-88", confidence=0.5),
        "invoice_date": found("12 Dec 2026"),
        "due_date": None,
        "seller_gstin": found("29ZZZZZ9999Z1Z9", confidence=0.99),
        "igst_amount": found("1,800.00"),
        "total_amount": found("99,999.00", confidence=0.99),
    }
    document_id = add(acme, transaction, make_invoice(INTER_STATE))
    assert extract(acme, document_id)["processing_status"] == "needs_review"
    fields = fields_of(acme, document_id)

    def result(name):
        item = fields[name]
        return item["extracted_value"], item["review_status"], item["review_reasons"]

    assert result("due_date") == (None, "needs_review", ["not_found"])
    assert result("line_items") == (None, "needs_review", ["not_found"])
    assert result("seller_gstin") == (None, "needs_review", ["not_in_document"])
    assert result("total_amount") == (None, "needs_review", ["not_in_document"])
    assert result("invoice_number") == ("VT-88", "needs_review", ["low_confidence"])
    assert result("tax_amount") == ("1800.00", "unverified", [])
    assert fields["total_amount"]["confidence_score"] is None
    assert fields["total_amount"]["page_number"] is None


def test_the_page_number_is_checked(acme, ai, transaction):
    # The AI says page 1, but the totals are printed on page 2.
    document_id = add(acme, transaction, make_invoice(INTRA_STATE, totals_on_new_page=True))
    extract(acme, document_id)
    fields = fields_of(acme, document_id)
    assert fields["total_amount"]["page_number"] == 2
    assert fields["invoice_number"]["page_number"] == 1


def test_an_unusable_answer_saves_no_fields(acme, ai, transaction, db):
    ai.answer = '{"total_amount": "236000.00"}'
    document_id = add(acme, transaction)
    status = extract(acme, document_id)
    assert status["processing_status"] == "failed"
    assert "not usable" in status["processing_error"]
    assert status["processed_at"] is None
    assert fields_of(acme, document_id) == {}
    run = db.extraction_runs.find_one()
    assert (run["error_code"], run["raw_response"]) == ("AI_RESPONSE_INVALID", ai.answer)
    assert acme.get(f"/transactions/{transaction['id']}").json()["status"] == "draft"


def test_an_outage_can_be_retried(acme, ai, transaction, db):
    ai.answer = AIUnavailableError("The AI service did not respond. Try again.")
    document_id = add(acme, transaction)
    status = extract(acme, document_id)
    assert status["processing_status"] == "extraction_deferred"
    assert status["processing_error"] == "The AI service did not respond. Try again."
    assert "SF/2026/104" in db.extraction_runs.find_one()["pages"][0]["text"]

    ai.answer = ANSWER
    assert extract(acme, document_id)["processing_status"] == "completed"
    assert db.extraction_runs.count_documents({}) == 2


def test_an_unexpected_error_is_reported(acme, ai, transaction):
    ai.answer = KeyError("private detail")
    status = extract(acme, add(acme, transaction))
    assert status["processing_status"] == "failed"
    assert "private" not in status["processing_error"]


def test_extracting_again_keeps_reviewed_fields(acme, ai, transaction, db):
    document_id = add(acme, transaction)
    extract(acme, document_id)
    again = acme.post(f"/documents/{document_id}/extract")
    assert (again.status_code, error_code(again)) == (409, "ALREADY_EXTRACTED")

    db.extracted_fields.update_one(
        {"field_name": "buyer_name"},
        {"$set": {"review_status": "corrected", "override_value": "ABC Industries Ltd"}},
    )
    ai.answer = {**ANSWER, "buyer_name": None, "seller_name": None}
    extract(acme, document_id, force_reextract=True)
    fields = fields_of(acme, document_id)
    assert len(fields) == db.extracted_fields.count_documents({}) == 15
    assert fields["buyer_name"]["extracted_value"] == "ABC Industries"
    assert fields["buyer_name"]["effective_value"] == "ABC Industries Ltd"
    assert fields["seller_name"]["extracted_value"] is None


def test_reextract_deletes_stale_unreviewed_fields_and_keeps_reviewed_ones(
    acme, ai, transaction, db
):
    document_id = add(acme, transaction)
    extract(acme, document_id)
    doc_oid = ObjectId(document_id)
    org_oid = ObjectId(transaction["organisation_id"])
    tx_oid = ObjectId(transaction["id"])
    reviewer_id = ObjectId(acme.session["user"]["id"])
    reviewed_at = utc_now()
    other_org_id = ObjectId()
    other_doc_id = ObjectId()

    base = {
        "organisation_id": org_oid,
        "transaction_id": tx_oid,
        "document_id": doc_oid,
        "value_type": "string",
        "source_text": "old",
        "page_number": 1,
        "extraction_method": "llm",
        "confidence_score": 0.5,
        "review_reasons": [],
        "extraction_run_id": ObjectId(),
        "override_value": None,
        "reviewed_by": None,
        "reviewed_at": None,
        "created_at": reviewed_at,
        "updated_at": reviewed_at,
    }
    db.extracted_fields.insert_many(
        [
            {
                **base,
                "field_name": "stale_unverified",
                "extracted_value": "u",
                "review_status": "unverified",
            },
            {
                **base,
                "field_name": "stale_needs_review",
                "extracted_value": "n",
                "review_status": "needs_review",
            },
            {
                **base,
                "field_name": "stale_confirmed",
                "extracted_value": "c",
                "review_status": "confirmed",
                "reviewed_by": reviewer_id,
                "reviewed_at": reviewed_at,
            },
            {
                **base,
                "field_name": "stale_corrected",
                "extracted_value": "orig",
                "override_value": "fixed",
                "review_status": "corrected",
                "reviewed_by": reviewer_id,
                "reviewed_at": reviewed_at,
            },
            {
                **base,
                "organisation_id": other_org_id,
                "document_id": other_doc_id,
                "field_name": "stale_other_org",
                "extracted_value": "keep",
                "review_status": "unverified",
            },
        ]
    )

    extract(acme, document_id, force_reextract=True)

    remaining = {
        item["field_name"]: item
        for item in db.extracted_fields.find({"document_id": doc_oid, "organisation_id": org_oid})
    }
    assert "stale_unverified" not in remaining
    assert "stale_needs_review" not in remaining
    assert remaining["stale_confirmed"]["review_status"] == "confirmed"
    assert remaining["stale_confirmed"]["reviewed_by"] == reviewer_id
    assert remaining["stale_confirmed"]["reviewed_at"] == reviewed_at
    assert remaining["stale_corrected"]["review_status"] == "corrected"
    assert remaining["stale_corrected"]["override_value"] == "fixed"
    assert remaining["stale_corrected"]["reviewed_by"] == reviewer_id
    assert (
        db.extracted_fields.count_documents(
            {"organisation_id": other_org_id, "document_id": other_doc_id}
        )
        == 1
    )


def test_start_extraction_handles_concurrent_archive(acme, ai, transaction, monkeypatch, db):
    document_id = add(acme, transaction)
    original_get_editable = extraction_service.transaction_service.get_editable
    calls = 0

    def archive_between_checks(db_arg, org_id, tx_id):
        nonlocal calls
        calls += 1
        result = original_get_editable(db_arg, org_id, tx_id)
        if calls == 2:
            db_arg.transactions.update_one(
                {"_id": ObjectId(tx_id)}, {"$set": {"status": "archived"}}
            )
            return original_get_editable(db_arg, org_id, tx_id)
        return result

    monkeypatch.setattr(
        extraction_service.transaction_service, "get_editable", archive_between_checks
    )
    response = acme.post(f"/documents/{document_id}/extract")
    assert (response.status_code, error_code(response)) == (400, "TRANSACTION_ARCHIVED")
    assert db.extraction_runs.count_documents({}) == 0
    stored = db.documents.find_one({"_id": ObjectId(document_id)})
    assert stored["processing_status"] == "uploaded"
    assert stored.get("extraction_run_id") is None


def test_only_one_attempt_runs_at_a_time(acme, ai, transaction, db):
    document_id = add(acme, transaction)
    busy = {"processing_status": "processing", "processing_started_at": utc_now()}
    db.documents.update_one({}, {"$set": busy})
    response = acme.post(f"/documents/{document_id}/extract")
    assert (response.status_code, error_code(response)) == (409, "EXTRACTION_IN_PROGRESS")


def test_a_restart_during_extraction_can_be_retried(acme, ai, transaction, monkeypatch, db):
    document_id = add(acme, transaction)
    with monkeypatch.context() as patch:
        # The server stops before the background work is done, so nothing more is saved.
        patch.setattr(extraction_service, "run", lambda *args: None)
        assert acme.post(f"/documents/{document_id}/extract").status_code == 202
    path = f"/documents/{document_id}"
    assert acme.get(f"{path}/extraction-status").json()["processing_status"] == "processing"

    earlier = utc_now() - timedelta(minutes=6)
    db.documents.update_one({}, {"$set": {"processing_started_at": earlier}})
    listed = acme.get(f"/transactions/{transaction['id']}/documents").json()[0]
    for reported in (acme.get(f"{path}/extraction-status").json(), acme.get(path).json(), listed):
        assert reported["processing_status"] == "failed"
        assert "interrupted" in reported["processing_error"]

    assert extract(acme, document_id)["processing_status"] == "completed"
    runs = list(db.extraction_runs.find().sort("started_at", 1))
    assert [run["error_code"] for run in runs] == ["INTERRUPTED", None]


def fail_writes(monkeypatch, collection, method, times=None):
    """Make the repository's method fail for one collection, a number of times or always."""
    real = getattr(TenantRepository, method)
    failures = iter(range(times)) if times is not None else None

    def write(self, *args, **kwargs):
        if self._collection.name == collection and (
            failures is None or next(failures, None) is not None
        ):
            raise AutoReconnect("database is down")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(TenantRepository, method, write)
    monkeypatch.setattr(extraction_service, "RETRY_DELAYS", (0, 0))


def test_a_failed_save_can_be_retried(acme, ai, transaction, monkeypatch, db):
    document_id = add(acme, transaction)
    with monkeypatch.context() as patch:
        fail_writes(patch, "extracted_fields", "insert")
        status = extract(acme, document_id)
    assert status["processing_status"] == "failed"
    assert "could not be saved" in status["processing_error"]
    assert status["processed_at"] is None
    run = db.extraction_runs.find_one()
    assert (run["error_code"], json.loads(run["raw_response"])) == ("SAVE_FAILED", ANSWER)

    assert extract(acme, document_id)["processing_status"] == "completed"
    assert db.extracted_fields.count_documents({}) == 15


def test_a_save_that_stops_half_way_leaves_no_duplicates(acme, ai, transaction, monkeypatch, db):
    document_id = add(acme, transaction)
    real, saved = TenantRepository.insert, []
    with monkeypatch.context() as patch:

        def insert(self, organisation_id, document):
            if self._collection.name == "extracted_fields":
                if len(saved) == 5:
                    raise AutoReconnect("database is down")
                saved.append(document)
            return real(self, organisation_id, document)

        patch.setattr(TenantRepository, "insert", insert)
        assert extract(acme, document_id)["processing_status"] == "failed"
    assert db.extracted_fields.count_documents({}) == 5
    assert extract(acme, document_id)["processing_status"] == "completed"
    assert db.extracted_fields.count_documents({}) == len(fields_of(acme, document_id)) == 15


def test_a_short_outage_at_the_end_is_waited_out(acme, ai, transaction, monkeypatch):
    document_id = add(acme, transaction)
    fail_writes(monkeypatch, "extraction_runs", "update", times=2)
    assert extract(acme, document_id)["processing_status"] == "completed"


def test_a_long_outage_at_the_end_does_not_block_the_document(
    acme, ai, transaction, monkeypatch, db
):
    document_id = add(acme, transaction)
    real = TenantRepository.update
    with monkeypatch.context() as patch:
        # The first update marks the document as processing. All later ones fail.
        def update(self, organisation_id, record_id, changes, only_if=None):
            if changes.get("processing_status", "processing") != "processing":
                raise AutoReconnect("database is down")
            return real(self, organisation_id, record_id, changes, only_if)

        patch.setattr(TenantRepository, "update", update)
        patch.setattr(extraction_service, "RETRY_DELAYS", (0, 0))
        assert extract(acme, document_id)["processing_status"] == "processing"

    earlier = utc_now() - timedelta(minutes=6)
    db.documents.update_one({}, {"$set": {"processing_started_at": earlier}})
    assert acme.get(f"/documents/{document_id}").json()["processing_status"] == "failed"
    assert extract(acme, document_id)["processing_status"] == "completed"


def test_an_extraction_that_cannot_start_releases_the_document(acme, ai, transaction, monkeypatch):
    document_id = add(acme, transaction)
    with monkeypatch.context() as patch:
        fail_writes(patch, "extraction_runs", "insert")
        response = acme.post(f"/documents/{document_id}/extract")
        assert (response.status_code, error_code(response)) == (500, "DATABASE_ERROR")
    status = acme.get(f"/documents/{document_id}/extraction-status").json()
    assert status["processing_status"] == "failed"
    assert "could not be started" in status["processing_error"]
    assert extract(acme, document_id)["processing_status"] == "completed"


def test_a_failed_second_attempt_keeps_reviewed_values(acme, ai, transaction, monkeypatch, db):
    document_id = add(acme, transaction)
    extract(acme, document_id)
    db.extracted_fields.update_one(
        {"field_name": "buyer_name"}, {"$set": {"review_status": "confirmed"}}
    )
    ai.answer = {**ANSWER, "buyer_name": None}
    with monkeypatch.context() as patch:
        fail_writes(patch, "extracted_fields", "update")
        assert extract(acme, document_id, force_reextract=True)["processing_status"] == "failed"
    assert extract(acme, document_id)["processing_status"] == "completed"
    assert fields_of(acme, document_id)["buyer_name"]["effective_value"] == "ABC Industries"


def test_suspicious_values_are_kept_and_sent_to_review(acme, ai, db):
    buyer = acme.new_buyer(gstin="27PQRST6789K1Z3")
    transaction = acme.new_transaction(buyer["id"])
    ai.answer = {
        **ANSWER,
        "seller_name": ANSWER["buyer_name"],
        "seller_gstin": ANSWER["buyer_gstin"],
        "cgst_amount": found("9", confidence=0.99),
    }
    content = make_invoice(INTRA_STATE)
    document_id = add(acme, transaction, content)
    assert extract(acme, document_id)["processing_status"] == "needs_review"
    fields = fields_of(acme, document_id)
    assert fields["seller_gstin"]["extracted_value"] == "27PQRST6789K1Z3"
    assert set(fields["seller_gstin"]["review_reasons"]) == {"party_swap", "same_party"}
    assert fields["cgst_amount"]["extracted_value"] == "9.00"
    assert fields["cgst_amount"]["review_reasons"] == ["percentage"]
    assert fields["tax_amount"]["extracted_value"] is None
    assert acme.get(f"/documents/{document_id}/download").content == content


def test_negative_rows_keep_their_sign_in_the_database_and_the_api(acme, ai, transaction, db):
    page = pymupdf.open()
    page.new_page().insert_text(
        (50, 80),
        "Bolts    10 Nos    50.00    500.00\nReturned nuts    -2 Nos    50.00    (100.00)\n"
        "Taxable Value    400.00",
    )
    ai.answer = {
        "taxable_amount": found("400.00"),
        "line_items": {
            "items": [
                {"description": "Bolts", "quantity": "10 Nos", "rate": "50.00", "amount": "500.00"},
                {
                    "description": "Returned nuts",
                    "quantity": "-2 Nos",
                    "rate": "50.00",
                    "amount": "(100.00)",
                },
            ],
            "confidence": 0.9,
        },
    }
    document_id = add(acme, transaction, page.tobytes())
    extract(acme, document_id)
    items = fields_of(acme, document_id)["line_items"]
    assert items["review_reasons"] == []
    assert items["effective_value"][1] == {
        "description": "Returned nuts",
        "quantity": "-2",
        "rate": "50.00",
        "amount": "-100.00",
        "page_number": 1,
    }
    saved = db.extracted_fields.find_one({"field_name": "line_items"})["extracted_value"]
    assert saved[1]["amount"] == Decimal128("-100.00")


# --- The invoice with 45 rows, whose answer was cut off in the live test ------

STRESS_TEST = Path(__file__).parents[2] / "sample-data" / "stress-test"
LONG_INVOICE = "stress-3-multi-page.pdf"


def long_answer(rows: int) -> dict:
    truth = json.loads((STRESS_TEST / "ground-truth.json").read_text(encoding="utf-8"))
    items = truth["invoices"][LONG_INVOICE]["line_items"]
    assert len(items) == 45
    return {
        "invoice_number": found("TC/88/2026"),
        "invoice_date": found("21-Nov-2026"),
        "taxable_amount": found("2,22,922.50", page=3),
        "cgst_amount": found("20,063.02", page=3),
        "sgst_amount": found("20,063.02", page=3),
        "total_amount": found("2,63,048.54", page=3),
        "line_items": {
            "items": [
                {
                    "description": item["description"],
                    "quantity": f"{item['quantity']} Nos",
                    "rate": item["rate"],
                    "amount": f"{float(item['amount']):,.2f}",
                    "page": index // 15 + 1,
                }
                for index, item in enumerate(items[:rows])
            ],
            "confidence": 1.0,
        },
    }


@pytest.fixture
def groq(app, client):
    """The real adapter with a stand-in for Groq's server, which gives these answers in turn."""
    answers: list[tuple[int, str]] = []
    requests: list[dict] = []

    def handle(request):
        requests.append(json.loads(request.content))
        rows, ending = answers.pop(0)
        message = {"content": json.dumps(long_answer(rows))}
        return httpx.Response(
            200, json={"choices": [{"message": message, "finish_reason": ending}]}
        )

    app.state.ai_provider = ChatCompletionsProvider(
        "groq", "openai/gpt-oss-120b", "k", httpx.MockTransport(handle), sleep=lambda _: None
    )
    return answers, requests


def test_a_cut_off_long_invoice_is_asked_again_and_saved_whole(acme, groq, transaction):
    answers, requests = groq
    answers += [(27, "length"), (45, "stop")]
    document_id = add(acme, transaction, (STRESS_TEST / LONG_INVOICE).read_bytes())
    extract(acme, document_id)
    items = fields_of(acme, document_id)["line_items"]
    assert len(items["effective_value"]) == 45
    assert items["review_reasons"] == []
    assert len(requests) == 2
    assert requests[0]["max_completion_tokens"] > 4_700


def test_a_long_invoice_that_stays_cut_off_saves_nothing(acme, groq, transaction, db):
    answers, _ = groq
    answers += [(27, "length"), (32, "length")]
    content = (STRESS_TEST / LONG_INVOICE).read_bytes()
    document_id = add(acme, transaction, content)
    status = extract(acme, document_id)
    assert status["processing_status"] == "failed"
    assert "cut off" in status["processing_error"]
    assert status["processed_at"] is None
    assert fields_of(acme, document_id) == {}
    run = db.extraction_runs.find_one()
    assert run["error_code"] == "AI_RESPONSE_INCOMPLETE"
    assert len(json.loads(run["raw_response"])["line_items"]["items"]) == 32
    assert acme.get(f"/documents/{document_id}/download").content == content

    # The user can simply try again.
    answers.append((45, "stop"))
    assert extract(acme, document_id)["processing_status"] == "needs_review"
    assert len(fields_of(acme, document_id)["line_items"]["effective_value"]) == 45

    # A later answer that is cut off does not replace the complete rows.
    answers += [(27, "length"), (27, "length")]
    assert extract(acme, document_id, force_reextract=True)["processing_status"] == "failed"
    assert len(fields_of(acme, document_id)["line_items"]["effective_value"]) == 45


def test_a_short_answer_that_claims_to_be_complete_goes_to_review(acme, groq, transaction):
    answers, _ = groq
    answers.append((27, "stop"))
    document_id = add(acme, transaction, (STRESS_TEST / LONG_INVOICE).read_bytes())
    assert extract(acme, document_id)["processing_status"] == "needs_review"
    reasons = fields_of(acme, document_id)["line_items"]["review_reasons"]
    assert {"line_total_mismatch", "missing_rows"} <= set(reasons)


def test_half_a_json_answer_saves_nothing(acme, ai, transaction):
    ai.answer = json.dumps(ANSWER)[:-200]
    document_id = add(acme, transaction)
    assert extract(acme, document_id)["processing_status"] == "failed"
    assert fields_of(acme, document_id) == {}


def test_a_replaced_attempt_saves_nothing(acme, ai, transaction, db):
    document_id = add(acme, transaction)

    def replaced(system, user):
        db.documents.update_one({}, {"$set": {"extraction_run_id": "newer"}})
        return json.dumps(ANSWER)

    ai.complete_json = replaced
    assert extract(acme, document_id)["processing_status"] == "processing"
    assert fields_of(acme, document_id) == {}


@pytest.mark.parametrize(
    ("name", "content", "category"),
    [("contract.pdf", None, "contract"), ("invoice.csv", b"item,qty\nbolt,5\n", "invoice")],
)
def test_unsupported_documents_are_refused(acme, ai, transaction, name, content, category):
    document_id = add(acme, transaction, content, name, category)
    response = acme.post(f"/documents/{document_id}/extract")
    assert (response.status_code, error_code(response)) == (400, "EXTRACTION_NOT_SUPPORTED")
    assert ai.prompts == []


def test_an_archived_transaction_is_read_only(acme, ai, transaction):
    document_id = add(acme, transaction)
    acme.post(f"/transactions/{transaction['id']}/archive")
    response = acme.post(f"/documents/{document_id}/extract")
    assert error_code(response) == "TRANSACTION_ARCHIVED"


def test_without_an_ai_key_the_document_is_untouched(acme, transaction):
    document_id = add(acme, transaction)
    response = acme.post(f"/documents/{document_id}/extract")
    assert (response.status_code, error_code(response)) == (503, "AI_PROVIDER_NOT_CONFIGURED")
    assert acme.get(f"/documents/{document_id}").json()["processing_status"] == "uploaded"


def test_other_organisations_see_nothing(acme, rival, ai, transaction, client):
    document_id = add(acme, transaction)
    extract(acme, document_id)
    path = f"/documents/{document_id}"
    for response in (
        rival.post(f"{path}/extract", {"force_reextract": True}),
        rival.get(f"{path}/extraction-status"),
        rival.get(f"{path}/extracted-fields"),
    ):
        assert (response.status_code, error_code(response)) == (404, "DOCUMENT_NOT_FOUND")
    assert len(ai.prompts) == 1
    assert client.get(f"/api/v1{path}/extracted-fields").status_code == 401


def blank_pdf() -> bytes:
    pdf = pymupdf.open()
    pdf.new_page()
    return pdf.tobytes()


def locked_pdf() -> bytes:
    with pymupdf.open(stream=make_invoice(INTRA_STATE), filetype="pdf") as pdf:
        return pdf.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")


@pytest.mark.parametrize(
    ("name", "content", "status", "message"),
    [
        ("locked.pdf", locked_pdf(), "failed", "password"),
        ("broken.pdf", b"%PDF-1.7 broken", "failed", "damaged"),
        ("broken.png", b"\x89PNG\r\n\x1a\n broken", "failed", "damaged"),
        ("scan.png", make_scan(INTRA_STATE), "ocr_failed", "scan"),
        ("blank.pdf", blank_pdf(), "ocr_failed", "No text"),
    ],
)
def test_unreadable_files_are_reported(acme, ai, transaction, name, content, status, message):
    document_id = add(acme, transaction, content, name)
    result = extract(acme, document_id)
    assert result["processing_status"] == status
    assert message in result["processing_error"]
    assert ai.prompts == []
    assert acme.get(f"/documents/{document_id}/download").content == content


def test_an_unread_page_is_reported(acme, ai, transaction):
    with pymupdf.open(stream=make_invoice(INTRA_STATE), filetype="pdf") as pdf:
        pdf.new_page().insert_image(pymupdf.Rect(0, 0, 500, 700), stream=make_scan(INTER_STATE))
        document_id = add(acme, transaction, pdf.tobytes(deflate=True))
    status = extract(acme, document_id)
    assert status["processing_status"] == "needs_review"
    assert status["processing_error"].endswith("could not be read: 2.")


def test_a_changed_original_is_not_extracted(acme, ai, transaction, settings):
    document_id = add(acme, transaction)
    [path] = [path for path in settings.storage_root.rglob("*") if path.is_file()]
    path.write_bytes(make_invoice(INTER_STATE))
    assert extract(acme, document_id)["processing_status"] == "failed"
    assert ai.prompts == []


@pytest.mark.skipif(not os.getenv("TEST_TESSDATA_DIR"), reason="TEST_TESSDATA_DIR is not set")
def test_a_scan_is_read_with_ocr(acme, ai, transaction, settings, db):
    settings.tessdata_dir = Path(os.environ["TEST_TESSDATA_DIR"])
    content = make_scan(INTRA_STATE)
    document_id = add(acme, transaction, content, "scan.png")
    extract(acme, document_id)
    fields = fields_of(acme, document_id)
    assert fields["total_amount"]["extracted_value"] == "236000.00"
    assert fields["seller_gstin"]["extracted_value"] == "27ABCDE1234F1Z5"
    assert db.extraction_runs.find_one()["pages"][0]["method"] == "ocr"
    stored = db.documents.find_one()["sha256_hash"]
    assert stored == hashlib.sha256(content).hexdigest()
