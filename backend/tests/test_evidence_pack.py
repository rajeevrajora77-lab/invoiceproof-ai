"""The Evidence Pack PDF (API-033 and API-034). The PDF is read back to check what it says."""

import hashlib
import re
import time
from decimal import Decimal
from pathlib import Path

import pymupdf
import pytest

from app.db.repository import utc_now
from app.export import evidence_pack
from app.services import audit_service
from tests.test_extraction import add, ai, error_code, fields_of
from tests.test_matching import (
    PART_PAYMENT,
    UNMATCHED,
    actions,
    add_payment,
    by_rule,
    clean,
    decide,
    discrepancies,
    match,
    mismatch,
    transaction,
)
from tests.test_review import confirm, correct

__all__ = ["ai", "clean", "mismatch", "transaction"]  # shared fixtures


def path_of(transaction) -> str:
    return f"/transactions/{transaction['id']}/evidence-pack"


def export(account, transaction) -> dict:
    response = account.post(path_of(transaction))
    assert response.status_code == 200, response.text
    return response.json()


def read(content: bytes) -> str:
    """The text of all pages. Cells wrap, so line breaks count as spaces."""
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        return re.sub(r"\s+", " ", " ".join(page.get_text() for page in pdf))


def exported_text(account, transaction) -> str:
    export(account, transaction)
    response = account.get(f"{path_of(transaction)}/download")
    assert response.status_code == 200, response.text
    return read(response.content)


def stored_files(settings) -> dict[Path, str]:
    files = [path for path in settings.storage_root.rglob("*") if path.is_file()]
    return {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in files}


def test_the_pack_has_every_required_section(acme, ai, transaction, clean, db):
    acme.patch(f"/transactions/{transaction['id']}", {"invoice_reference": "INV/104"})
    add_payment(acme, ai, transaction, "3-part-payment", PART_PAYMENT)
    match(acme, transaction)
    body = export(acme, transaction)
    assert body["filename"] == "evidence-pack-INV-104.pdf"
    assert body["download_url"] == f"/api/v1{path_of(transaction)}/download"
    assert "storage_key" not in body

    response = acme.get(f"{path_of(transaction)}/download")
    assert response.headers["content-type"] == "application/pdf"
    disposition = response.headers["content-disposition"]
    assert disposition == 'attachment; filename="evidence-pack-INV-104.pdf"'
    text = read(response.content)
    for heading in (
        "Transaction summary",
        "Seller and buyer",
        "Invoice details",
        "Payment summary",
        "Evidence checklist",
        "Document index",
        "Evidence timeline",
        "Discrepancy report",
        "Extracted information",
        "Disclaimer",
    ):
        assert heading in text
    assert "Acme Pvt Ltd" in text and "ABC Industries" in text
    # The account and the invoice name different sellers, so their details are not mixed.
    assert "Sharma Fasteners Pvt Ltd (not reviewed) GSTIN 27ABCDE1234F1Z5 (not reviewed)" in text
    assert "the invoice names Sharma Fasteners Pvt Ltd, not Acme Pvt Ltd." in text
    assert "Check the buyer" not in text
    assert "Invoice total ₹1,18,000.00 Paid ₹58,000.00 Still due ₹60,000.00" in text
    assert "Open problems: 1" in text and "Discrepancies open" in text
    assert "ABCDN52026121500" in text
    assert "It is not legal, tax or accounting advice" in text
    for document in db.documents.find():
        assert document["original_filename"] in text
        assert document["sha256_hash"] in text.replace(" ", "")
    timeline = text[text.index("Evidence timeline") : text.index("Discrepancy report")]
    order = ["20 Nov 2026", "5 Dec 2026", "15 Dec 2026", "4 Jan 2027", "Undated, needs review"]
    assert [timeline.index(part) for part in order] == sorted(map(timeline.index, order))
    assert "Payment of ₹58,000.00 for invoice INV-104" in timeline


def test_a_doubtful_payment_is_never_shown_as_an_amount(acme, ai, transaction, clean):
    add_payment(acme, ai, transaction, "4-unmatched-payment", UNMATCHED)
    match(acme, transaction)
    text = exported_text(acme, transaction)
    assert "Paid Not known Still due Not known" in text


def test_corrected_rejected_and_reviewed_values(acme, transaction, clean):
    fields = fields_of(acme, clean["invoice"])
    correct(acme, fields["total_amount"], "118500.00", note="Typo")
    correct(acme, fields["due_date"], None, note="Wrong label")
    confirm(acme, fields["invoice_number"])
    text = exported_text(acme, transaction)
    assert "₹1,18,500.00 Read by AI: ₹1,18,000.00" in text
    assert "Rejected by the reviewer Read by AI: 4 Jan 2027" in text
    assert "Confirmed Acme Owner" in text
    timeline = text[text.index("Evidence timeline") : text.index("Discrepancy report")]
    assert "4 Jan 2027" not in timeline


def test_the_label_follows_the_review(acme, transaction, clean):
    assert "The checks have not been run" in exported_text(acme, transaction)
    match(acme, transaction)
    text = exported_text(acme, transaction)
    assert "Checks done, no open problems" in text and "Ready for export" in text
    assert "No problems were found." in text

    confirm(acme, fields_of(acme, clean["invoice"])["total_amount"])
    text = exported_text(acme, transaction)
    assert "Something changed after the last checks" in text
    assert "₹1,18,000.00 (out of date)" in text
    assert "Checks done" not in text


def test_a_decision_is_shown_with_its_note(acme, transaction, mismatch):
    match(acme, transaction)
    count = len(discrepancies(acme, transaction))
    entry = by_rule(acme, transaction)["PO_INV_QTY_MISMATCH"]
    decide(acme, entry, "resolved", "Buyer agreed <by mail> & phone")
    text = exported_text(acme, transaction)
    assert f"Open problems: {count - 1}" in text
    assert "Resolved by Acme Owner" in text
    assert "Note: Buyer agreed <by mail> & phone" in text


def test_an_empty_and_an_archived_transaction(acme, transaction):
    text = exported_text(acme, transaction)
    assert "No documents were uploaded." in text and "No invoice was read." in text
    acme.post(f"/transactions/{transaction['id']}/archive")
    assert "Status: Archived" in exported_text(acme, transaction)
    name = export(acme, transaction)["filename"]
    assert name == f"evidence-pack-{transaction['id']}.pdf"


def test_two_invoices_are_not_mixed(acme, transaction, clean):
    path = f"/documents/{clean['purchase_order']}"
    acme.patch(f"{path}/classification", {"category": "invoice"})
    text = exported_text(acme, transaction)
    assert "Extract it again" in text  # Its old fields are not used.
    assert "INV-104" in text


def test_unusual_text_does_not_break_the_layout(acme, ai, db):
    buyer = acme.new_buyer(name="A" * 200, billing_address="<b>Plot & 7\n" + "long " * 90)
    transaction = acme.new_transaction(buyer["id"], notes="x", invoice_reference="शर्मा")
    add(acme, transaction, name=f"<i>&{'n' * 180}.pdf", category="other")
    text = exported_text(acme, transaction)
    assert "<b>Plot & 7" in text and "<i>&n" in text
    assert "appear as empty boxes" in text


def test_every_page_is_numbered(acme, transaction, mismatch):
    match(acme, transaction)
    export(acme, transaction)
    content = acme.get(f"{path_of(transaction)}/download").content
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        assert len(pdf) > 1
        for number, page in enumerate(pdf, 1):
            assert f"Page {number} of {len(pdf)}" in page.get_text()


def test_exports_and_downloads_are_audited(acme, transaction, db):
    export(acme, transaction)
    acme.get(f"{path_of(transaction)}/download")
    [pack] = db.evidence_packs.find()
    for name in ("evidence_pack_exported", "evidence_pack_downloaded"):
        [entry] = actions(db, name)
        assert str(entry["actor_user_id"]) == acme.session["user"]["id"]
        assert str(entry["organisation_id"]) == acme.session["organisation"]["id"]
        assert str(entry["transaction_id"]) == transaction["id"]
        assert entry["target_id"] == pack["_id"] and entry["created_at"]
        assert entry["new_value"]["sha256_hash"] == pack["sha256_hash"]


def test_an_export_changes_nothing_else(acme, transaction, clean, db, settings):
    match(acme, transaction)
    names = ("documents", "extracted_fields", "transactions", "discrepancies", "validation_results")
    before = {name: list(db[name].find()) for name in names}
    files = stored_files(settings)
    export(acme, transaction)
    export(acme, transaction)
    assert {name: list(db[name].find()) for name in names} == before
    after = stored_files(settings)
    assert after.items() >= files.items() and len(after) == len(files) + 2


def test_the_newest_pack_is_downloaded_and_checked(acme, transaction, db, settings):
    export(acme, transaction)
    acme.patch(f"/transactions/{transaction['id']}", {"invoice_reference": "INV-2"})
    export(acme, transaction)
    response = acme.get(f"{path_of(transaction)}/download")
    assert "evidence-pack-INV-2.pdf" in response.headers["content-disposition"]
    pack = db.evidence_packs.find_one({"filename": "evidence-pack-INV-2.pdf"})
    (settings.storage_root / pack["storage_key"]).write_bytes(b"changed")
    response = acme.get(f"{path_of(transaction)}/download")
    assert (response.status_code, error_code(response)) == (500, "DOCUMENT_INTEGRITY_ERROR")


@pytest.mark.parametrize("target", ["render", "audit"])
def test_a_failed_export_leaves_nothing_behind(
    acme, transaction, db, settings, monkeypatch, target
):
    def fail(*args, **kwargs):
        raise RuntimeError("private text")

    module, name = (evidence_pack, "render") if target == "render" else (audit_service, "record")
    with monkeypatch.context() as patch:
        patch.setattr(module, name, fail)
        response = acme.post(path_of(transaction))
    assert (response.status_code, error_code(response)) == (500, "EXPORT_FAILED")
    assert "private" not in response.text
    assert stored_files(settings) == {}
    assert db.evidence_packs.count_documents({}) == 0
    export(acme, transaction)


def test_an_export_waits_for_a_running_extraction(acme, transaction, db):
    add(acme, transaction)
    changes = {"processing_status": "processing", "processing_started_at": utc_now()}
    db.documents.update_one({}, {"$set": changes})
    response = acme.post(path_of(transaction))
    assert (response.status_code, error_code(response)) == (409, "EXTRACTION_IN_PROGRESS")


def test_who_may_export(acme, rival, client, transaction, db):
    path = path_of(transaction)
    response = acme.get(f"{path}/download")
    assert (response.status_code, error_code(response)) == (404, "EVIDENCE_PACK_NOT_FOUND")
    export(acme, transaction)
    assert rival.post(path).status_code == 404
    assert rival.get(f"{path}/download").status_code == 404
    assert client.post(f"/api/v1{path}").status_code == 401
    assert client.get(f"/api/v1{path}/download").status_code == 401
    assert db.evidence_packs.count_documents({}) == 1
    assert len(actions(db, "evidence_pack_downloaded")) == 0


def test_a_large_transaction_is_fast(acme, transaction, clean, db):
    """NFR-023: 25 documents and 100 fields within 10 seconds."""
    for number in range(22):
        add(acme, transaction, b"%PDF-1.4 " + str(number).encode(), f"{number}.pdf", "other")
    source = db.documents.find_one({"category": "invoice"})
    fields = list(db.extracted_fields.find({"document_id": source["_id"]}))
    others = db.documents.find({"category": "other"}).limit(5)
    for document in list(others):
        changes = {"category": "invoice", "processing_status": "completed"}
        db.documents.update_one({"_id": document["_id"]}, {"$set": changes})
        for item in fields:
            copy = {key: value for key, value in item.items() if key != "_id"}
            db.extracted_fields.insert_one({**copy, "document_id": document["_id"]})
    assert db.documents.count_documents({}) == 25
    assert db.extracted_fields.count_documents({}) >= 100
    started = time.monotonic()
    text = exported_text(acme, transaction)
    assert time.monotonic() - started < 10
    assert "There are 6 different invoices." in text


@pytest.mark.parametrize(
    ("amount", "currency", "shown"),
    [
        ("0", "INR", "₹0.00"),
        ("999.5", "INR", "₹999.50"),
        ("58000", "INR", "₹58,000.00"),
        ("123456789.01", "INR", "₹12,34,56,789.01"),
        ("-1500", "INR", "-₹1,500.00"),
        ("2000", "USD", "USD 2,000.00"),
    ],
)
def test_money_is_grouped_the_indian_way(amount, currency, shown):
    assert evidence_pack.format_money(Decimal(amount), currency) == shown
