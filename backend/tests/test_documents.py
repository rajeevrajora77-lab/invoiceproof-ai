import hashlib
import io
import zipfile
from pathlib import Path

import pymupdf
import pytest
from bson import ObjectId
from pymongo.errors import AutoReconnect


def make_pdf(pages: int = 1, **options) -> bytes:
    pdf = pymupdf.open()
    for number in range(pages):
        pdf.new_page().insert_text((72, 72), f"Synthetic page {number + 1}")
    return pdf.tobytes(**options)


def make_zip(name: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, "<xml/>")
    return buffer.getvalue()


PDF = make_pdf(2)
JPG = b"\xff\xd8\xff\xe0 synthetic"
PNG = b"\x89PNG\r\n\x1a\n synthetic"
XLSX = make_zip("xl/workbook.xml")
CSV = "item,qty\nबोल्ट,5\n".encode()


@pytest.fixture
def transaction(acme):
    return acme.new_transaction(acme.new_buyer()["id"])


def stored_files(settings) -> list[Path]:
    return [path for path in settings.storage_root.rglob("*") if path.is_file()]


def checklist_states(db) -> dict[str, str]:
    return {item["category"]: item["state"] for item in db.evidence_checklists.find_one()["items"]}


@pytest.mark.parametrize(
    ("name", "content", "mime_type", "pages"),
    [
        ("po.pdf", PDF, "application/pdf", 2),
        ("scan.JPG", JPG, "image/jpeg", None),
        ("scan.jpeg", JPG, "image/jpeg", None),
        ("proof.png", PNG, "image/png", None),
        (
            "items.xlsx",
            XLSX,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            None,
        ),
        ("items.csv", CSV, "text/csv", None),
    ],
)
def test_supported_files_round_trip_unchanged(
    acme, transaction, settings, name, content, mime_type, pages
):
    response = acme.upload(transaction["id"], name, content)
    assert response.status_code == 201, response.text
    document = response.json()
    assert document["mime_type"] == mime_type
    assert document["page_count"] == pages
    assert document["category"] == "other"
    assert document["processing_status"] == "uploaded"
    assert document["sha256_hash"] == hashlib.sha256(content).hexdigest()
    assert "storage" not in response.text

    download = acme.get(f"/documents/{document['id']}/download")
    assert download.content == content
    assert download.headers["content-type"].split(";")[0] == mime_type
    assert download.headers["content-disposition"] == f"attachment; filename*=UTF-8''{name}"
    assert download.headers["x-content-type-options"] == "nosniff"

    [path] = stored_files(settings)
    assert name not in str(path)
    assert path.parent.name == transaction["id"]


@pytest.mark.parametrize(
    ("name", "content", "code"),
    [
        ("virus.exe", b"MZ", "INVALID_FILE_TYPE"),
        ("noextension", PDF, "INVALID_FILE_TYPE"),
        ("page.pdf", b"<html></html>", "INVALID_FILE_TYPE"),
        ("photo.png", JPG, "INVALID_FILE_TYPE"),
        ("letter.xlsx", make_zip("word/document.xml"), "INVALID_FILE_TYPE"),
        ("broken.xlsx", b"PK\x03\x04", "INVALID_FILE_TYPE"),
        ("program.csv", b"MZ\x00\x01", "INVALID_FILE_TYPE"),
        ("empty.csv", b"", "EMPTY_FILE"),
    ],
)
def test_bad_files_are_rejected_and_not_kept(acme, transaction, db, settings, name, content, code):
    response = acme.upload(transaction["id"], name, content)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == code
    assert db.documents.count_documents({}) == 0
    assert stored_files(settings) == []


def test_size_limit(acme, transaction, db):
    limit = 1024 * 1024
    assert acme.upload(transaction["id"], "fits.csv", b"a" * limit).status_code == 201
    # The first is caught by the exact check, the second before its body is read.
    for size in (limit + 1, 2 * limit):
        response = acme.upload(transaction["id"], "big.csv", b"a" * size)
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "FILE_TOO_LARGE"
    assert db.documents.count_documents({}) == 1


def test_body_without_a_declared_length_is_refused(client):
    response = client.post("/api/v1/auth/login", content=iter([b"{", b"}"]))
    assert response.status_code == 411
    assert response.json()["error"]["code"] == "LENGTH_REQUIRED"


def test_chunked_document_upload_returns_411(acme, transaction, db):
    response = acme._client.post(
        f"/api/v1/transactions/{transaction['id']}/documents",
        headers={
            **acme._headers,
            "Transfer-Encoding": "chunked",
        },
        content=b"--boundary--",
    )
    assert response.status_code == 411
    assert response.json()["error"]["code"] == "LENGTH_REQUIRED"
    assert db.documents.count_documents({}) == 0


@pytest.mark.parametrize("bad_length", ["abc", "-1", "10.5"])
def test_invalid_content_length_header_is_refused(acme, transaction, bad_length):
    response = acme._client.post(
        f"/api/v1/transactions/{transaction['id']}/documents",
        headers={
            **acme._headers,
            "Content-Length": bad_length,
        },
        content=b"",
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


@pytest.mark.parametrize("content", [b"%PDF-1.7 cut off", make_pdf(encryption=4, user_pw="x")])
def test_unreadable_pdf_is_kept_without_a_page_count(acme, transaction, content):
    response = acme.upload(transaction["id"], "damaged.pdf", content)
    assert response.status_code == 201
    assert response.json()["page_count"] is None


def test_file_name_is_cleaned_for_display(acme, transaction):
    response = acme.upload(transaction["id"], "..\\..\\etc\\चालान 1.csv", CSV)
    document = response.json()
    assert document["original_filename"] == "चालान 1.csv"
    header = acme.get(f"/documents/{document['id']}/download").headers["content-disposition"]
    assert header.isascii()
    long_name = acme.upload(transaction["id"], "a" * 240 + ".csv", CSV).json()
    assert len(long_name["original_filename"]) == 200


def test_every_access_is_logged(acme, transaction, db):
    document = acme.upload(transaction["id"], "po.pdf", PDF).json()
    acme.get(f"/documents/{document['id']}/download", disposition="inline")
    acme.get(f"/documents/{document['id']}/download")
    entries = list(db.audit_logs.find({"target_entity": "documents"}).sort("_id", 1))
    assert [entry["action_type"] for entry in entries] == [
        "document_uploaded",
        "document_viewed",
        "document_downloaded",
    ]
    for entry in entries:
        assert str(entry["actor_user_id"]) == acme.session["user"]["id"]
        assert str(entry["target_id"]) == document["id"]
        assert str(entry["transaction_id"]) == transaction["id"]


@pytest.mark.parametrize("damage", [lambda path: path.write_bytes(b"x"), Path.unlink])
def test_changed_or_missing_original_is_not_served(acme, transaction, settings, damage):
    document = acme.upload(transaction["id"], "po.pdf", PDF).json()
    damage(stored_files(settings)[0])
    response = acme.get(f"/documents/{document['id']}/download")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "DOCUMENT_INTEGRITY_ERROR"


def test_file_is_removed_when_the_record_cannot_be_saved(acme, transaction, settings, monkeypatch):
    def fail(*args):
        raise AutoReconnect("down")

    monkeypatch.setattr("app.services.document_service.TenantRepository.insert", fail)
    assert acme.upload(transaction["id"], "po.pdf", PDF).status_code == 500
    assert stored_files(settings) == []


def test_duplicates_are_flagged_only_within_the_organisation(acme, rival, transaction):
    first = acme.upload(transaction["id"], "po.pdf", PDF).json()
    assert first["duplicate_detected"] is False
    theirs = rival.new_transaction(rival.new_buyer()["id"])
    assert rival.upload(theirs["id"], "po.pdf", PDF).json()["duplicate_detected"] is False
    assert acme.upload(transaction["id"], "copy.pdf", PDF).json()["duplicate_detected"] is True
    listed = acme.get(f"/transactions/{transaction['id']}/documents").json()
    assert [item["original_filename"] for item in listed] == ["copy.pdf", "po.pdf"]
    assert all(item["duplicate_detected"] for item in listed)


def test_category_drives_the_checklist_and_is_audited(acme, transaction, db):
    document = acme.upload(transaction["id"], "a.pdf", PDF, category="invoice").json()
    assert checklist_states(db)["invoice"] == "available"
    assert acme.get(f"/transactions/{transaction['id']}").json()["document_count"] == 1

    path = f"/documents/{document['id']}/classification"
    changed = acme.patch(path, {"category": "purchase_order"})
    assert changed.json()["category"] == "purchase_order"
    states = checklist_states(db)
    assert (states["invoice"], states["purchase_order"]) == ("missing", "available")
    entry = db.audit_logs.find_one({"action_type": "category_updated"})
    assert entry["previous_value"]["category"] == "invoice"

    assert acme.patch(path, {"category": "receipt"}).status_code == 422
    assert acme.upload(transaction["id"], "b.pdf", PDF, category="x").status_code == 422


def test_archived_transaction_is_read_only(acme, transaction):
    document = acme.upload(transaction["id"], "po.pdf", PDF).json()
    acme.post(f"/transactions/{transaction['id']}/archive")
    blocked = [
        acme.upload(transaction["id"], "new.pdf", PDF),
        acme.patch(f"/documents/{document['id']}/classification", {"category": "invoice"}),
    ]
    for response in blocked:
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "TRANSACTION_ARCHIVED"
    assert acme.get(f"/documents/{document['id']}/download").status_code == 200


def test_other_organisation_cannot_reach_documents(acme, rival, transaction, settings, db):
    document = acme.upload(transaction["id"], "po.pdf", PDF).json()
    path = f"/documents/{document['id']}"
    responses = [
        rival.get(path),
        rival.get(f"{path}/download"),
        rival.patch(f"{path}/classification", {"category": "invoice"}),
        rival.get(f"/transactions/{transaction['id']}/documents"),
        rival.upload(transaction["id"], "theirs.pdf", PDF),
        acme.get(f"/documents/{ObjectId()}"),
    ]
    assert [response.status_code for response in responses] == [404] * 6
    assert len(stored_files(settings)) == 1
    assert db.audit_logs.count_documents({"action_type": "document_downloaded"}) == 0
