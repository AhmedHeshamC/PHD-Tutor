"""TDD: note mutations touch parent topic updated_at (rev #39)."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.main import create_app


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    db = str(tmp_path / "touch.db")
    settings = Settings(openai_api_key="x", db_path=db, rate_limit_per_minute=0)
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(db)
    with TestClient(create_app(settings)) as c:
        yield c


def test_create_note_touches_topic(client: TestClient) -> None:
    t = client.post("/api/topics", json={"name": "T1"}).json()
    before = t["updated_at"]
    time.sleep(0.05)
    r = client.post(
        f"/api/topics/{t['id']}/notes",
        json={"title": "N", "body": "body", "tags": []},
    )
    assert r.status_code == 201
    after = client.get(f"/api/topics/{t['id']}").json()["updated_at"]
    assert after > before
