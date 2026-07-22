"""TDD: security response headers middleware (rev #26)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.main import create_app


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    db = str(tmp_path / "headers.db")
    settings = Settings(openai_api_key="x", db_path=db, rate_limit_per_minute=0)
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(db)
    with TestClient(create_app(settings)) as c:
        yield c


def test_security_headers_present(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert "default-src" in (r.headers.get("Content-Security-Policy") or "")
