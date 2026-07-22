"""TDD for pagination support on list endpoints."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.main import create_app


@pytest.fixture
def paginated_client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    db = str(tmp_path / "pag.db")
    settings = Settings(openai_api_key="x", db_path=db)
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None
    init_db(db)
    app = create_app(settings)
    
    # Initialize redis_client attribute for tests (since lifespan doesn't run)
    app.state.redis_client = None
    
    # Mock rate limiter to avoid triggering limits during tests
    with patch(
        "ai_tutor.app.main._rate_limit"
    ), patch("ai_tutor.app.main._rate_limit_async"), TestClient(app) as c:
        yield c


def test_list_topics_paginated(paginated_client: TestClient) -> None:
    """list_topics should respect skip and limit query parameters."""
    # Create 5 topics
    for i in range(5):
        paginated_client.post("/api/topics", json={"name": f"T{i}"})

    # Default: no params -> all topics
    all_topics = paginated_client.get("/api/topics").json()
    assert len(all_topics) == 5

    # Pagination: skip=2, limit=2 -> topics T[2], T[1]
    # (created order: T0,T1,T2,T3,T4; updated_at DESC: T4,T3,T2,T1,T0; skip T4,T3 -> T2,T1)
    paginated = paginated_client.get("/api/topics", params={"skip": 2, "limit": 2}).json()
    assert len(paginated) == 2
    names = [t["name"] for t in paginated]
    # Topics returned in updated_at DESC order by default
    assert set(names) == {"T1", "T2"}

    # skip beyond count -> empty
    beyond = paginated_client.get("/api/topics", params={"skip": 10}).json()
    assert beyond == []

    # limit=0 -> empty
    zero_limit = paginated_client.get("/api/topics", params={"limit": 0}).json()
    assert zero_limit == []


def test_list_notes_paginated(paginated_client: TestClient) -> None:
    """list_notes should respect skip and limit query parameters."""
    tid = paginated_client.post("/api/topics", json={"name": "Pag"}).json()["id"]
    # Create 5 notes
    for i in range(5):
        paginated_client.post(f"/api/topics/{tid}/notes", json={"title": f"N{i}", "body": "b"})

    # Default: no params -> all notes
    all_notes = paginated_client.get(f"/api/topics/{tid}/notes").json()
    assert len(all_notes) == 5

    # Pagination
    paginated = paginated_client.get(
        f"/api/topics/{tid}/notes", params={"skip": 1, "limit": 2}
    ).json()
    assert len(paginated) == 2

    # skip=limit=0 -> empty
    empty = paginated_client.get(f"/api/topics/{tid}/notes", params={"limit": 0}).json()
    assert empty == []


def test_pagination_accepts_negative_values(paginated_client: TestClient) -> None:
    """Negative skip/limit should be treated as 0 (or rejected)."""
    tid = paginated_client.post("/api/topics", json={"name": "Neg"}).json()["id"]
    paginated_client.post(f"/api/topics/{tid}/notes", json={"title": "N1", "body": "b"})

    # Negative values should either be rejected or clamped to 0
    # For this demo, we'll accept negative and treat as 0.
    neg_skip = paginated_client.get(f"/api/topics/{tid}/notes", params={"skip": -1}).json()
    # skip=-1 is clamped to 0, so we get all notes
    assert len(neg_skip) == 1
    assert neg_skip[0]["title"] == "N1"

    neg_limit = paginated_client.get(f"/api/topics/{tid}/notes", params={"limit": -1}).json()
    # limit=-1 is clamped to 0, so we get empty list
    assert neg_limit == []