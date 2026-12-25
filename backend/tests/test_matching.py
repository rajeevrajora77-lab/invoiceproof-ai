"""Matching through the API (API-025 to API-030), with synthetic documents and a stand-in AI."""

import copy

import pytest

from app.services import audit_service, discrepancy_service, match_inputs
from scripts.make_sample_packs import PACKS
from tests.test_extraction import add, ai, error_code, extract, fields_of, found
from tests.test_review import confirm, correct

__all__ = ["ai"]  # fixture shared with the extraction tests

PARTIES = {
    "seller_name": found("Sharma Fasteners Pvt Ltd"),
    "seller_gstin": found("27ABCDE1234F1Z5"),
    "buyer_name": found("ABC Industries"),
    "buyer_gstin": found("27PQRST6789K1Z3"),
}


def item(quantity, amount=None):
    rate = "1,000.00" if amount else None
    cells = {"description": "Steel bolts M8", "quantity": quantity, "rate": rate, "amount": amount}
    return {"items": [{**cells, "page": 1}], "confidence": 0.9}


def amounts(taxable, tax, total):
    return {
        "taxable_amount": found(taxable),
        "cgst_amount": found(tax),
        "sgst_amount": found(tax),
        "igst_amount": None,
        "tax_amount": None,
        "total_amount": found(total),
    }


ORDER = {
    **PARTIES,
    "po_number": found("PO-2026-045"),
    "po_date": found("20-11-2026"),
    **amounts("1,00,000.00", "9,000.00", "1,18,000.00"),
    "line_items": item("100", "1,00,000.00"),
}
INVOICE = {
    **PARTIES,
    "invoice_number": found("INV-104"),
    "po_number": found("PO-2026-045"),
    "invoice_date": found("05-12-2026"),
    "due_date": found("04-01-2027"),
    **amounts("1,00,000.00", "9,000.00", "1,18,000.00"),
    "line_items": item("100", "1,00,000.00"),
}
OVERBILLED = {
    **INVOICE,
    **amounts("1,20,000.00", "10,800.00", "1,41,600.00"),
    "line_items": item("120", "1,20,000.00"),
}
CHALLAN = {
    **PARTIES,
    "challan_number": found("DC-88"),
    "challan_date": found("05-12-2026"),
    "delivery_date": None,
    "po_number": found("PO-2026-045"),
    "invoice_number": found("INV-104"),
    "line_items": item("100"),
}


@pytest.fixture
def transaction(acme):
    buyer = acme.new_buyer(name="ABC Industries", gstin="27PQRST6789K1Z3")
    return acme.new_transaction(buyer["id"])


def upload_pack(account, ai, transaction, pack, billed) -> dict[str, str]:
    ids = {}
    for category, name, answer in (
        ("purchase_order", "purchase-order.pdf", ORDER),
        ("invoice", "invoice.pdf", billed),
        ("delivery_challan", "delivery-challan.pdf", CHALLAN),
    ):
        ids[category] = add(account, transaction, PACKS[pack][name], name, category)
        ai.answer = answer
        status = extract(account, ids[category])
        assert status["processing_status"] == "completed", status
    return ids


@pytest.fixture
def clean(acme, ai, transaction):
    return upload_pack(acme, ai, transaction, "1-clean", INVOICE)


@pytest.fixture
def mismatch(acme, ai, transaction):
    return upload_pack(acme, ai, transaction, "2-quantity-mismatch", OVERBILLED)


def match(account, transaction) -> dict:
    response = account.post(f"/transactions/{transaction['id']}/match")
    assert response.status_code == 200, response.text
    return response.json()


def summary(account, transaction) -> dict:
    return account.get(f"/transactions/{transaction['id']}/validation-summary").json()


def discrepancies(account, transaction, **filters) -> list[dict]:
    response = account.get(f"/transactions/{transaction['id']}/discrepancies", **filters)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def by_rule(account, transaction) -> dict[str, dict]:
    return {entry["rule_code"]: entry for entry in discrepancies(account, transaction)}


def states(account, transaction) -> dict[str, str]:
    body = account.get(f"/transactions/{transaction['id']}/checklist").json()
    return {entry["category"]: entry["state"] for entry in body["items"]}


def decide(account, entry, status, note=None, **body):
    return account.patch(
        f"/discrepancies/{entry['id']}", {"status": status, "resolution_note": note, **body}
    )


def actions(db, name):
    return list(db.audit_logs.find({"action_type": name}))


def test_a_clean_pack(acme, transaction, clean, db):
    result = match(acme, transaction)
    assert discrepancies(acme, transaction) == []
    assert result["transaction_status"] == "ready_for_export"
    assert result["summary_invoice_total"] == "118000.00"
    # Without a payment proof nothing is claimed about the payment, not even zero.
    assert result["summary_total_paid"] is None and result["summary_balance_due"] is None
    body = summary(acme, transaction)
    assert body["counts"] == {
        "matching": result["checks_executed"] - 1,
        "missing": 1,
        "conflicting": 0,
        "duplicate": 0,
        "uncertain": 0,
    }
    assert body["is_stale"] is False
    # Nobody confirmed the values yet, and the result says so.
    assert not any(check["is_reviewed"] for check in body["checks"])
    assert states(acme, transaction) == {
        "purchase_order": "available",
        "invoice": "available",
        "delivery_challan": "available",
        "payment_proof": "missing",
    }
    assert len(actions(db, "matching_run")) == 1


def test_the_quantity_mismatch_pack(acme, transaction, mismatch):
    result = match(acme, transaction)
    found_now = by_rule(acme, transaction)
    assert set(found_now) == {
        "PO_INV_QTY_MISMATCH",
        "INV_DC_QTY_MISMATCH",
        "PO_INV_TAXABLE_MISMATCH",
        "PO_INV_TAX_MISMATCH",
        "PO_INV_TOTAL_MISMATCH",
    }
    assert result["discrepancies_open"] == len(found_now)
    assert result["transaction_status"] == "discrepancies_open"
    quantity = found_now["PO_INV_QTY_MISMATCH"]
    assert (quantity["status"], quantity["severity"]) == ("open", "high")
    assert quantity["source_document_ids"] == [mismatch["purchase_order"], mismatch["invoice"]]
    assert [(value["value"], value["page_number"]) for value in quantity["compared_values"]] == [
        ("100", 1),
        ("120", 1),
    ]
    assert discrepancies(acme, transaction)[0]["severity"] == "high"
    assert states(acme, transaction)["invoice"] == "mismatch"
    detail = acme.get(f"/transactions/{transaction['id']}").json()
    assert detail["open_discrepancies"] == len(found_now)


def test_before_the_first_run(acme, transaction):
    body = summary(acme, transaction)
    assert (body["matched_at"], body["checks"], body["is_stale"]) == (None, [], False)
    assert set(body["counts"].values()) == {0}


def test_filters(acme, transaction, mismatch):
    match(acme, transaction)
    high = discrepancies(acme, transaction, severity="high")
    assert {entry["rule_code"] for entry in high} == {"PO_INV_QTY_MISMATCH", "INV_DC_QTY_MISMATCH"}
    assert discrepancies(acme, transaction, status="resolved") == []
    path = f"/transactions/{transaction['id']}/discrepancies"
    assert acme.get(path, status="nonsense").status_code == 422


def test_missing_documents_and_documents_that_were_not_read(acme, transaction):
    add(acme, transaction)
    match(acme, transaction)
    rules = sorted(entry["rule_code"] for entry in discrepancies(acme, transaction))
    assert rules == ["DOCUMENT_NOT_READ", "MISSING_DOCUMENT", "MISSING_DOCUMENT"]
    assert states(acme, transaction)["invoice"] == "needs_review"


def test_a_new_category_makes_the_old_fields_unusable(acme, transaction, clean):
    acme.patch(f"/documents/{clean['purchase_order']}/classification", {"category": "invoice"})
    match(acme, transaction)
    found_now = by_rule(acme, transaction)
    assert "Extract it again" in found_now["DOCUMENT_NOT_READ"]["explanation"]
    assert "SEVERAL_INVOICES" in found_now


def test_a_correction_is_used_and_an_old_result_is_marked(acme, transaction, mismatch, db):
    match(acme, transaction)
    fields = fields_of(acme, mismatch["invoice"])
    rows = copy.deepcopy(fields["line_items"]["effective_value"])
    rows[0]["quantity"] = "100"
    assert correct(acme, fields["line_items"], rows).status_code == 200
    assert summary(acme, transaction)["is_stale"] is True

    match(acme, transaction)
    assert summary(acme, transaction)["is_stale"] is False
    quantity = by_rule(acme, transaction)["PO_INV_QTY_MISMATCH"]
    # A person closes it. The run only says that it is gone.
    assert (quantity["status"], quantity["found_in_last_run"]) == ("open", False)
    # 100 × 1,000 is not 1,20,000.
    assert "ROW_ARITHMETIC" in by_rule(acme, transaction)


def test_confirming_fields_makes_a_check_reviewed(acme, transaction, clean):
    for document_id in (clean["purchase_order"], clean["invoice"]):
        confirm(acme, fields_of(acme, document_id)["total_amount"])
    match(acme, transaction)
    reviewed = [entry for entry in summary(acme, transaction)["checks"] if entry["is_reviewed"]]
    assert [entry["rule_code"] for entry in reviewed] == ["PO_INV_TOTAL_MISMATCH"]


def test_running_again_adds_nothing(acme, transaction, mismatch, db):
    match(acme, transaction)
    first = discrepancies(acme, transaction)
    match(acme, transaction)
    assert discrepancies(acme, transaction) == first
    assert db.validation_results.count_documents({}) == 1


def test_a_decision(acme, transaction, mismatch, db):
    match(acme, transaction)
    entry = by_rule(acme, transaction)["PO_INV_QTY_MISMATCH"]
    for status in ("resolved", "dismissed"):
        response = decide(acme, entry, status, "  ")
        assert (response.status_code, error_code(response)) == (422, "NOTE_REQUIRED")
    body = decide(acme, entry, "resolved", "Buyer agreed by mail", version=entry["version"]).json()
    assert (body["status"], body["resolution_note"]) == ("resolved", "Buyer agreed by mail")
    assert body["reviewed_by"] == acme.session["user"]["id"] and body["reviewed_at"]
    [audit] = actions(db, "discrepancy_updated")
    assert (audit["previous_value"]["status"], audit["new_value"]["status"]) == ("open", "resolved")
    # The version that the first reviewer saw is old now.
    response = decide(acme, entry, "dismissed", "Late", version=entry["version"])
    assert (response.status_code, error_code(response)) == (409, "DISCREPANCY_CHANGED")
    assert acme.get(f"/discrepancies/{entry['id']}").json() == body


def test_closing_everything_updates_the_status_and_the_checklist(acme, transaction, mismatch):
    match(acme, transaction)
    path = f"/transactions/{transaction['id']}"
    for entry in discrepancies(acme, transaction):
        assert acme.get(path).json()["status"] == "discrepancies_open"
        assert decide(acme, entry, "dismissed", "Agreed").status_code == 200
    assert acme.get(path).json()["status"] == "ready_for_export"
    assert states(acme, transaction)["invoice"] == "available"
    decide(acme, entry, "under_review")
    assert acme.get(path).json()["status"] == "discrepancies_open"


def test_a_closed_discrepancy_only_opens_again_for_new_values(acme, transaction, mismatch, db):
    match(acme, transaction)
    entry = by_rule(acme, transaction)["PO_INV_QTY_MISMATCH"]
    decide(acme, entry, "dismissed", "Agreed")
    match(acme, transaction)
    assert by_rule(acme, transaction)["PO_INV_QTY_MISMATCH"]["status"] == "dismissed"

    fields = fields_of(acme, mismatch["invoice"])
    rows = copy.deepcopy(fields["line_items"]["effective_value"])
    rows[0]["quantity"] = "150"
    correct(acme, fields["line_items"], rows)
    match(acme, transaction)
    again = by_rule(acme, transaction)["PO_INV_QTY_MISMATCH"]
    assert (again["status"], again["resolution_note"]) == ("open", "Agreed")
    assert len(actions(db, "discrepancy_reopened")) == 1


def test_a_decision_without_an_audit_entry_is_not_kept(
    acme, transaction, mismatch, monkeypatch, app
):
    match(acme, transaction)
    entry = by_rule(acme, transaction)["PO_INV_QTY_MISMATCH"]

    def fail(*args, **kwargs):
        raise RuntimeError("audit is down")

    with monkeypatch.context() as patch:
        patch.setattr(audit_service, "record", fail)
        assert decide(acme, entry, "resolved", "Agreed").status_code == 500
    assert acme.get(f"/discrepancies/{entry['id']}").json() == entry


def test_a_run_waits_for_a_running_extraction(acme, transaction, clean, db):
    db.documents.update_one({}, {"$set": {"processing_status": "processing"}})
    response = acme.post(f"/transactions/{transaction['id']}/match")
    assert (response.status_code, error_code(response)) == (409, "EXTRACTION_IN_PROGRESS")


def test_an_archived_transaction_is_read_only(acme, transaction, mismatch):
    match(acme, transaction)
    [entry, *_] = discrepancies(acme, transaction)
    acme.post(f"/transactions/{transaction['id']}/archive")
    assert acme.post(f"/transactions/{transaction['id']}/match").status_code == 400
    assert decide(acme, entry, "dismissed", "Late").status_code == 400
    assert summary(acme, transaction)["discrepancies_open"] > 0


def test_another_organisation_sees_nothing(acme, rival, transaction, mismatch):
    match(acme, transaction)
    [entry, *_] = discrepancies(acme, transaction)
    path = f"/transactions/{transaction['id']}"
    responses = [
        rival.post(f"{path}/match"),
        rival.get(f"{path}/validation-summary"),
        rival.get(f"{path}/discrepancies"),
        rival.get(f"{path}/checklist"),
        rival.get(f"/discrepancies/{entry['id']}"),
        decide(rival, entry, "dismissed", "Not mine"),
    ]
    assert [response.status_code for response in responses] == [404] * 6
    assert acme.get(f"/discrepancies/{entry['id']}").json() == entry
    assert acme.get("/discrepancies/nonsense").status_code == 404


def test_one_record_for_each_check(acme, transaction, mismatch, db, monkeypatch):
    """Two runs at once: the second finds that the first already saved the record."""
    match(acme, transaction)
    monkeypatch.setattr(discrepancy_service.TenantRepository, "find_all", _without_discrepancies())
    response = acme.post(f"/transactions/{transaction['id']}/match")
    assert (response.status_code, error_code(response)) == (409, "MATCHING_IN_PROGRESS")


def _without_discrepancies():
    original = discrepancy_service.TenantRepository.find_all

    def find_all(self, organisation_id, filters, sort):
        if self._collection.name == "discrepancies":
            return []
        return original(self, organisation_id, filters, sort)

    return find_all


# --- Extraction of the other documents ---------------------------------------


def test_a_purchase_order_is_extracted(acme, clean):
    fields = fields_of(acme, clean["purchase_order"])
    assert fields["po_number"]["effective_value"] == "PO-2026-045"
    assert fields["document_date"]["effective_value"] == "2026-11-20"
    # The buyer issues a purchase order, so its name at the top is not a swap.
    assert fields["buyer_name"]["review_reasons"] == []
    assert "invoice_number" not in fields and "due_date" not in fields


def test_a_delivery_challan_is_extracted(acme, clean):
    fields = fields_of(acme, clean["delivery_challan"])
    assert fields["challan_number"]["effective_value"] == "DC-88"
    assert fields["invoice_number"]["effective_value"] == "INV-104"
    # A challan has no prices and often no delivery date. That is not a problem.
    assert fields["line_items"]["review_status"] == "unverified"
    assert fields["delivery_date"]["review_status"] == "unverified"
    assert "total_amount" not in fields


def test_a_new_category_is_extracted_without_force(acme, ai, clean):
    document_id = clean["purchase_order"]
    response = acme.post(f"/documents/{document_id}/extract")
    assert (response.status_code, error_code(response)) == (409, "ALREADY_EXTRACTED")
    acme.patch(f"/documents/{document_id}/classification", {"category": "delivery_challan"})
    ai.answer = CHALLAN
    extract(acme, document_id)
    assert "challan_number" in fields_of(acme, document_id)


# --- Payments ----------------------------------------------------------------

PART_PAYMENT = {
    "payment_date": found("15-12-2026"),
    "amount_paid": found("Rs. 58,000.00"),
    "payment_method": found("NEFT"),
    "invoice_number": found("INV-104"),
}
UNMATCHED = {
    **PART_PAYMENT,
    "payment_date": found("16-12-2026"),
    "amount_paid": found("Rs. 1,18,000.00"),
    "invoice_number": found("INV-140"),
}


def add_payment(account, ai, transaction, pack, answer) -> str:
    content = PACKS[pack]["payment-proof.pdf"]
    document_id = add(account, transaction, content, "payment-proof.pdf", "payment_proof")
    ai.answer = answer
    status = extract(account, document_id)
    assert status["processing_status"] in ("completed", "needs_review"), status
    return document_id


def test_a_payment_proof_is_extracted(acme, ai, transaction, db):
    document_id = add_payment(acme, ai, transaction, "3-part-payment", PART_PAYMENT)
    fields = fields_of(acme, document_id)
    assert {name: item["effective_value"] for name, item in fields.items()} == {
        "document_date": "2026-12-15",
        "amount_paid": "58000.00",
        "payment_method": "NEFT",
        "invoice_number": "INV-104",
        "reference_number": "ABCDN52026121500",
    }
    assert {item["review_status"] for item in fields.values()} == {"unverified"}
    # The reference was read here. Neither the AI nor the kept run has it, nor the bank details.
    run = db.extraction_runs.find_one({})
    for text in (ai.prompts[-1], run["pages"][0]["text"], run["raw_response"]):
        for private in ("2026121500", "123456789012", "ABCD0123456"):
            assert private not in text


def test_a_part_payment(acme, ai, transaction, clean):
    payment = add_payment(acme, ai, transaction, "3-part-payment", PART_PAYMENT)
    result = match(acme, transaction)
    assert result["summary_total_paid"] == "58000.00"
    assert result["summary_balance_due"] == "60000.00"
    [entry] = discrepancies(acme, transaction)
    assert (entry["rule_code"], entry["severity"]) == ("INV_PAY_BALANCE", "medium")
    assert entry["source_document_ids"] == [clean["invoice"], payment]
    assert summary(acme, transaction)["summary_balance_due"] == "60000.00"


def test_an_unmatched_payment_until_a_person_corrects_it(acme, ai, transaction, clean):
    payment = add_payment(acme, ai, transaction, "4-unmatched-payment", UNMATCHED)
    result = match(acme, transaction)
    assert result["summary_total_paid"] is None and result["summary_balance_due"] is None
    [entry] = discrepancies(acme, transaction)
    assert (entry["rule_code"], entry["severity"]) == ("INV_PAY_NUMBER", "high")
    assert states(acme, transaction)["payment_proof"] == "mismatch"

    correct(acme, fields_of(acme, payment)["invoice_number"], "INV-104")
    result = match(acme, transaction)
    assert result["summary_total_paid"] == "118000.00"
    assert result["summary_balance_due"] == "0.00"


def test_ready_for_export_is_taken_back_when_something_changes(acme, ai, transaction, clean):
    path = f"/transactions/{transaction['id']}"

    def status():
        return acme.get(path).json()["status"]

    def ready():
        match(acme, transaction)
        return status() == "ready_for_export"

    assert ready()
    confirm(acme, fields_of(acme, clean["invoice"])["total_amount"])
    assert status() == "in_review"
    assert ready()
    document_id = add(acme, transaction, b"%PDF-1.4 note", "note.pdf", "other")
    assert status() == "in_review"
    assert ready()
    acme.patch(f"/documents/{document_id}/classification", {"category": "contract"})
    assert status() == "in_review"
    assert ready()
    response = acme.patch(path, {"transaction_type": "other"})
    assert response.json()["status"] == status() == "in_review"
    assert ready()
    extract(acme, clean["purchase_order"], force_reextract=True)
    assert status() == "in_review"


def test_closing_the_last_problem_after_a_change_is_not_ready(acme, transaction, mismatch):
    match(acme, transaction)
    confirm(acme, fields_of(acme, mismatch["invoice"])["total_amount"])
    for entry in discrepancies(acme, transaction):
        decide(acme, entry, "dismissed", "Agreed")
    assert acme.get(f"/transactions/{transaction['id']}").json()["status"] == "in_review"


def test_results_of_the_older_rules_are_out_of_date(acme, transaction, clean, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(match_inputs, "RULES_VERSION", 1)
        match(acme, transaction)
    assert summary(acme, transaction)["is_stale"] is True
