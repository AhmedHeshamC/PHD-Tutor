"""TDD for API key timing-attack fix (secrets.compare_digest)."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.main import create_app


@pytest.fixture
def auth_client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    """App with API-key auth enabled."""
    db = str(tmp_path / "auth.db")
    settings = Settings(
        openai_api_key="x",
        db_path=db,
        api_key="super-secret-key-12345",
        allowed_origin="http://localhost:3000",
    )
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(db)
    app = create_app(settings)
    with TestClient(app) as c:
        yield c


def test_auth_rejects_missing_key(auth_client: TestClient) -> None:
    r = auth_client.get("/api/topics")
    assert r.status_code == 401
    assert "API key" in r.json()["detail"]


def test_auth_rejects_wrong_key(auth_client: TestClient) -> None:
    r = auth_client.get("/api/topics", headers={"X-API-Key": "wrong"})
    assert r.status_code == 401


def test_auth_accepts_correct_key(auth_client: TestClient) -> None:
    r = auth_client.get("/api/topics", headers={"X-API-Key": "super-secret-key-12345"})
    assert r.status_code == 200


def test_auth_timing_attack_resistance(auth_client: TestClient) -> None:
    """Two different wrong keys should take ~same time (no early-exit leak)."""
    # We can't reliably measure nanosecond timing in unit tests, but we can
    # verify the implementation uses secrets.compare_digest by inspecting
    # the code path.

    # Instead: monkeypatch secrets.compare_digest to count calls
    call_count = {"n": 0}
    original_compare = __import__("secrets").compare_digest

    def counting_compare(a: str, b: str) -> bool:
        call_count["n"] += 1
        return original_compare(a, b)

    with patch("ai_tutor.app.main.secrets.compare_digest", counting_compare):
        auth_client.get("/api/topics", headers={"X-API-Key": "wrong"})
        assert call_count["n"] == 1

        auth_client.get("/api/topics", headers={"X-API-Key": "also-wrong-but-longer"})
        assert call_count["n"] == 2
