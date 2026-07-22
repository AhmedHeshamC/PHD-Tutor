"""TDD for audit-logging on security events."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.main import create_app


@pytest.fixture
def logged_auth_client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    db = str(tmp_path / "log_auth.db")
    settings = Settings(
        openai_api_key="x",
        db_path=db,
        api_key="secret-key",
        allowed_origin="http://localhost:3000",
    )
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(db)
    app = create_app(settings)
    with TestClient(app) as c:
        yield c


def test_failed_auth_is_logged(logged_auth_client: TestClient) -> None:
    """A failed API-key attempt must emit a warning log."""
    with patch("ai_tutor.app.main.logger") as mock_logger:
        logged_auth_client.get("/api/topics", headers={"X-API-Key": "bad"})
        assert mock_logger.warning.called, "Failed auth was not logged"


def test_rate_limit_hit_is_logged(logged_auth_client: TestClient) -> None:
    """A 429 response must emit a warning log."""
    with patch("ai_tutor.app.main.logger") as mock_logger:
        # Exhaust rate limit very quickly
        for _ in range(35):
            logged_auth_client.get("/api/topics", headers={"X-API-Key": "secret-key"})
        assert mock_logger.warning.called, "Rate limit hit was not logged"
