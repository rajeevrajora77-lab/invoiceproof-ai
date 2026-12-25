import pytest
from bson import ObjectId


def test_create_and_get_buyer(acme):
    buyer = acme.new_buyer(gstin="27aabca1234f1z5", contact_email="accounts@abc.example.com")
    assert buyer["gstin"] == "27AABCA1234F1Z5"
    assert buyer["billing_address"] is None
    assert buyer["organisation_id"] == acme.session["organisation"]["id"]
    assert buyer["created_at"].endswith("Z")
    assert acme.get(f"/buyers/{buyer['id']}").json() == buyer


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": " "},
        {"name": "ABC", "gstin": "INVALID"},
        {"name": "ABC", "contact_email": "nope"},
        {"name": "ABC", "organisation_id": str(ObjectId())},
    ],
)
def test_invalid_buyer_is_rejected(acme, body):
    assert acme.post("/buyers", body).status_code == 422


def test_search_and_pagination(acme):
    for name in ("Zeta Traders", "abc industries", "ABC (Pune)"):
        acme.new_buyer(name=name)
    found = acme.get("/buyers", search="abc").json()
    assert found["total"] == 2
    # Special characters are plain text, not a pattern.
    assert acme.get("/buyers", search="(pune)").json()["total"] == 1
    assert acme.get("/buyers", search=".*").json()["total"] == 0

    second = acme.get("/buyers", page=2, limit=2).json()
    assert (second["page"], second["limit"], second["total"]) == (2, 2, 3)
    assert len(second["items"]) == 1
    assert acme.get("/buyers", limit=101).status_code == 422


def test_update_changes_only_sent_fields_and_is_audited(acme, db):
    buyer = acme.new_buyer(contact_person="Priya Nair", notes="Old")
    response = acme.patch(f"/buyers/{buyer['id']}", {"notes": None, "name": "ABC Ltd"})
    assert response.status_code == 200
    updated = response.json()
    assert (updated["name"], updated["notes"]) == ("ABC Ltd", None)
    assert updated["contact_person"] == "Priya Nair"

    entry = db.audit_logs.find_one({"action_type": "buyer_updated"})
    assert entry["previous_value"] == {"notes": "Old", "name": "ABC Industries"}
    assert entry["new_value"] == {"notes": None, "name": "ABC Ltd"}
    assert str(entry["actor_user_id"]) == acme.session["user"]["id"]
    assert acme.patch(f"/buyers/{buyer['id']}", {"name": None}).status_code == 422


def test_other_organisation_cannot_see_or_change_a_buyer(acme, rival):
    buyer = acme.new_buyer()
    path = f"/buyers/{buyer['id']}"
    for response in (rival.get(path), rival.patch(path, {"name": "Taken"})):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "BUYER_NOT_FOUND"
    assert rival.get("/buyers").json()["total"] == 0
    assert acme.get(path).json() == buyer


def test_malformed_id_is_not_found(acme):
    assert acme.get("/buyers/not-an-id").status_code == 404
