import pytest
from pydantic import ValidationError
from pymongo.errors import ServerSelectionTimeoutError

from app.core.config import Settings


def test_health_reports_ok(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_errors_use_the_standard_envelope(client):
    response = client.get("/api/v1/unknown")
    error = response.json()["error"]
    assert response.status_code == 404
    assert set(error) == {"code", "message", "details", "request_id"}
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_database_failure_is_generic(client, app, monkeypatch):
    def fail(*args, **kwargs):
        raise ServerSelectionTimeoutError("secret-host.internal:27017 refused")

    monkeypatch.setattr(app.state.db, "command", fail)
    response = client.get("/api/v1/health")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "DATABASE_ERROR"
    assert "secret-host" not in response.text


def test_unexpected_failure_does_not_leak_details(client, app, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("internal path C:/secret")

    monkeypatch.setattr(app.state.db, "command", fail)
    response = client.get("/api/v1/health")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret" not in response.text


@pytest.mark.parametrize(
    "bad", [{"jwt_secret_key": "short"}, {"jwt_secret_key": "x" * 40, "cors_origins": "*"}]
)
def test_unsafe_settings_are_refused(bad):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **bad)


def test_cors_allows_only_the_configured_origin(client):
    allowed = client.get("/api/v1/health", headers={"Origin": "http://localhost:5173"})
    blocked = client.get("/api/v1/health", headers={"Origin": "http://evil.example"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in blocked.headers
