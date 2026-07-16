"""Regression tests for CORS preflight with auth (GPT-5.6 review round 3, Finding 2)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.main import create_app


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    db = str(tmp_path / "cors.db")
    settings = Settings(openai_api_key="x", db_path=db, api_key="DEMOKEY",
                        allowed_origin="https://demo.example.com")
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(db)
    app = create_app(settings)
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_options_preflight_allowed_without_key(client: TestClient) -> None:
    r = client.options(
        "/api/topics",
        headers={
            "Origin": "https://demo.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "X-API-Key, Content-Type",
        },
    )
    # Preflight must NOT be blocked by auth (no key sent).
    assert r.status_code != 401
    # CORS headers should reflect the allowed origin.
    assert r.headers.get("access-control-allow-origin") == "https://demo.example.com"


def test_preflight_from_disallowed_origin_rejected(client: TestClient) -> None:
    r = client.options(
        "/api/topics",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert r.headers.get("access-control-allow-origin") != "https://evil.example.com"
