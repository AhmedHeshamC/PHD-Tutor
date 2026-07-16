"""Regression tests for API authorization + CORS (GPT-5.6 review Finding 1)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.main import create_app


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    db = str(tmp_path / "auth.db")
    # Enable auth with a known demo key.
    settings = Settings(openai_api_key="x", db_path=db, api_key="DEMOKEY",
                        allowed_origin="http://localhost:8501")
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(db)
    app = create_app(settings)
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_health_open(client: TestClient) -> None:
    # Health is public (safe to check liveness).
    assert client.get("/health").status_code == 200


def test_missing_key_rejected(client: TestClient) -> None:
    r = client.post("/api/topics", json={"id": "t", "name": "X"})
    assert r.status_code == 401


def test_wrong_key_rejected(client: TestClient) -> None:
    r = client.post("/api/topics", json={"id": "t", "name": "X"}, headers={"X-API-Key": "WRONG"})
    assert r.status_code == 401


def test_valid_key_allows_write_and_read(client: TestClient) -> None:
    h = {"X-API-Key": "DEMOKEY"}
    r = client.post("/api/topics", json={"id": "t", "name": "X"}, headers=h)
    assert r.status_code == 201
    tid = r.json()["id"]
    # Read also requires the key.
    assert client.get(f"/api/topics/{tid}", headers=h).status_code == 200
    assert client.get(f"/api/topics/{tid}").status_code == 401


def test_cors_restricted_to_demo_origin(client: TestClient) -> None:
    # Preflight from an unknown origin should NOT be allowed.
    r = client.options(
        "/api/topics",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert r.headers.get("access-control-allow-origin") != "https://evil.example.com"
