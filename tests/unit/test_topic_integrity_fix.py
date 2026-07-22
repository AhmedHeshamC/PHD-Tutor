"""TDD: topic uniqueness race + blank-name validation (rev #10/#40/#48)."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.db.repositories import TopicRepository
from ai_tutor.app.main import create_app
from ai_tutor.app.schemas import TopicCreate


def test_topic_create_rejects_whitespace_only_name() -> None:
    with pytest.raises(ValidationError):
        TopicCreate(name="   ")


def test_topic_create_strips_name() -> None:
    t = TopicCreate(name="  Causal  ")
    assert t.name == "Causal"


def test_topic_repo_create_raises_integrity_error_on_dup(temp_db: str) -> None:
    repo = TopicRepository()
    repo.create("DupName", None)
    with pytest.raises(sqlite3.IntegrityError):
        repo.create("DupName", None)


@pytest.fixture
def api_client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    db = str(tmp_path / "integrity.db")
    settings = Settings(openai_api_key="x", db_path=db, rate_limit_per_minute=0)
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(db)
    app = create_app(settings)
    with TestClient(app) as c:
        yield c


def test_create_topic_integrity_error_returns_409(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If UNIQUE fires (TOCTOU race), API must return 409 not 500."""
    from ai_tutor.app.db.repositories import TopicRepository

    # First create succeeds via normal path.
    r1 = api_client.post("/api/topics", json={"name": "Race"})
    assert r1.status_code == 201

    # Force IntegrityError on the next create regardless of get_by_name check.
    original_create = TopicRepository.create

    def boom(self, name, description=None):  # type: ignore[no-untyped-def]
        raise sqlite3.IntegrityError("UNIQUE constraint failed: topics.name")

    monkeypatch.setattr(TopicRepository, "create", boom)
    r2 = api_client.post("/api/topics", json={"name": "Other"})
    assert r2.status_code == 409
    assert "already exists" in r2.json()["detail"].lower()
    monkeypatch.setattr(TopicRepository, "create", original_create)
