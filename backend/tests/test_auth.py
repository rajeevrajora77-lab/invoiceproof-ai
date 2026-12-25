from datetime import UTC, datetime, timedelta

import jwt
import pytest
from bson import ObjectId

from tests.conftest import PASSWORD

REGISTRATION = {
    "full_name": "Aarav Sharma",
    "email": "Aarav@Example.com",
    "password": PASSWORD,
    "organisation_name": "Acme Components Pvt Ltd",
}


def test_register_creates_owner_and_organisation(client, db):
    response = client.post("/api/v1/auth/register", json=REGISTRATION)
    body = response.json()
    assert response.status_code == 201
    assert body["token_type"] == "bearer"
    assert body["user"]["role"] == "owner"
    assert body["user"]["email"] == "aarav@example.com"
    assert body["user"]["organisation_id"] == body["organisation"]["id"]
    assert "password" not in response.text

    stored = db.users.find_one({"email": "aarav@example.com"})
    assert stored["password_hash"].startswith("$argon2")
    assert db.audit_logs.count_documents({"action_type": "user_registered"}) == 1


def test_duplicate_email_is_rejected_and_leaves_no_organisation(client, db):
    client.post("/api/v1/auth/register", json=REGISTRATION)
    response = client.post(
        "/api/v1/auth/register", json={**REGISTRATION, "email": "aarav@example.com"}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"
    assert db.organisations.count_documents({}) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"password": "short1!"},
        {"password": "onlyletters"},
        {"password": "1234567890"},
        {"email": "not-an-email"},
        {"full_name": "   "},
        {"role": "admin"},
    ],
)
def test_invalid_registration_is_rejected_without_echoing_input(client, db, change):
    response = client.post("/api/v1/auth/register", json={**REGISTRATION, **change})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert {**REGISTRATION, **change}["password"] not in response.text
    assert db.users.count_documents({}) == 0


def test_login_returns_a_working_token(client, acme):
    response = client.post(
        "/api/v1/auth/login", json={"email": "ACME@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200
    token = response.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json() == {key: acme.session[key] for key in ("user", "organisation")}


def test_wrong_password_and_unknown_email_look_the_same(client, acme):
    wrong = client.post(
        "/api/v1/auth/login", json={"email": "acme@example.com", "password": "wrong"}
    )
    unknown = client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
    )
    assert wrong.status_code == unknown.status_code == 401
    for response in (wrong, unknown):
        error = response.json()["error"]
        assert (error["code"], error["message"]) == (
            "INVALID_CREDENTIALS",
            "Invalid email or password.",
        )


def test_deactivated_user_loses_access_at_once(client, acme, db):
    db.users.update_one({"email": "acme@example.com"}, {"$set": {"is_active": False}})
    login = client.post(
        "/api/v1/auth/login", json={"email": "acme@example.com", "password": PASSWORD}
    )
    assert login.status_code == 401
    assert acme.get("/auth/me").status_code == 401


def test_logout_acknowledges(acme):
    assert acme.post("/auth/logout").status_code == 200


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/auth/me"),
        ("POST", "/auth/logout"),
        ("GET", "/buyers"),
        ("POST", "/buyers"),
        ("GET", f"/buyers/{ObjectId()}"),
        ("PATCH", f"/buyers/{ObjectId()}"),
        ("GET", "/transactions"),
        ("POST", "/transactions"),
        ("GET", f"/transactions/{ObjectId()}"),
        ("PATCH", f"/transactions/{ObjectId()}"),
        ("POST", f"/transactions/{ObjectId()}/archive"),
        ("POST", f"/transactions/{ObjectId()}/documents"),
        ("GET", f"/transactions/{ObjectId()}/documents"),
        ("GET", f"/documents/{ObjectId()}"),
        ("GET", f"/documents/{ObjectId()}/download"),
        ("PATCH", f"/documents/{ObjectId()}/classification"),
    ],
)
def test_protected_routes_need_a_token(client, method, path):
    response = client.request(method, f"/api/v1{path}")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "TOKEN_INVALID_OR_EXPIRED"


def _token(settings, user, *, key=None, algorithm="HS256", **changes):
    now = datetime.now(UTC)
    claims = {
        "sub": user["id"],
        "org_id": user["organisation_id"],
        "role": "owner",
        "iat": now,
        "exp": now + timedelta(minutes=5),
        **changes,
    }
    claims = {name: value for name, value in claims.items() if value is not None}
    if key is None:
        key = settings.jwt_secret_key.get_secret_value()
    return jwt.encode(claims, key, algorithm=algorithm)


def test_untrusted_tokens_are_rejected(client, settings, acme, rival):
    user = acme.session["user"]
    past = datetime.now(UTC) - timedelta(minutes=1)
    tokens = {
        "expired": _token(settings, user, exp=past),
        "no expiry": _token(settings, user, exp=None),
        "wrong key": _token(settings, user, key="another-secret-that-is-also-long-enough"),
        "unsigned": _token(settings, user, key="", algorithm="none"),
        "bad id": _token(settings, user, sub="not-an-id"),
        "other organisation": _token(settings, user, org_id=rival.session["organisation"]["id"]),
        "garbage": "abc.def.ghi",
    }
    valid = {"Authorization": f"Bearer {_token(settings, user)}"}
    assert client.get("/api/v1/auth/me", headers=valid).status_code == 200
    for name, token in tokens.items():
        response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401, name
