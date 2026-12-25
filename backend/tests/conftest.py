"""Test setup.

Tests use an in-memory MongoDB substitute by default. Set TEST_MONGODB_URI to run the
same tests against a real server. Each test then gets its own temporary database, which
is dropped afterwards.
"""

import os
import uuid

import mongomock
import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient

from app.core.config import Settings
from app.main import create_app

REAL_URI = os.getenv("TEST_MONGODB_URI")
PASSWORD = "StrongPassword!123"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="development",
        mongodb_db_name=f"invoiceproof_test_{uuid.uuid4().hex[:12]}",
        jwt_secret_key="test-only-secret-that-is-long-enough-for-hs256",
        jwt_access_token_expire_minutes=60,
        storage_root=tmp_path / "storage",
        max_upload_size_mb=1,
        cors_origins="http://localhost:5173",
    )


@pytest.fixture
def mongo(settings):
    if not REAL_URI:
        yield mongomock.MongoClient(tz_aware=True)
        return
    with MongoClient(REAL_URI, tz_aware=True, serverSelectionTimeoutMS=5000) as client:
        yield client
        client.drop_database(settings.mongodb_db_name)


@pytest.fixture
def db(mongo, settings):
    return mongo[settings.mongodb_db_name]


@pytest.fixture
def app(settings, mongo):
    return create_app(settings, mongo)


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


class Account:
    """A registered owner whose requests carry their token."""

    def __init__(self, client: TestClient, name: str) -> None:
        response = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": f"{name} Owner",
                "email": f"{name.lower()}@example.com",
                "password": PASSWORD,
                "organisation_name": f"{name} Pvt Ltd",
            },
        )
        assert response.status_code == 201, response.text
        self.session = response.json()
        self._client = client
        self._headers = {"Authorization": f"Bearer {self.session['access_token']}"}

    def get(self, path: str, **params):
        return self._client.get(f"/api/v1{path}", params=params, headers=self._headers)

    def post(self, path: str, body: dict | None = None):
        return self._client.post(f"/api/v1{path}", json=body, headers=self._headers)

    def patch(self, path: str, body: dict):
        return self._client.patch(f"/api/v1{path}", json=body, headers=self._headers)

    def upload(self, transaction_id: str, name: str, content: bytes, **form):
        return self._client.post(
            f"/api/v1/transactions/{transaction_id}/documents",
            files={"file": (name, content)},
            data=form,
            headers=self._headers,
        )

    def new_buyer(self, **fields) -> dict:
        response = self.post("/buyers", {"name": "ABC Industries", **fields})
        assert response.status_code == 201, response.text
        return response.json()

    def new_transaction(self, buyer_id: str, **fields) -> dict:
        response = self.post("/transactions", {"buyer_id": buyer_id, **fields})
        assert response.status_code == 201, response.text
        return response.json()


@pytest.fixture
def acme(client) -> Account:
    return Account(client, "Acme")


@pytest.fixture
def rival(client) -> Account:
    return Account(client, "Rival")
