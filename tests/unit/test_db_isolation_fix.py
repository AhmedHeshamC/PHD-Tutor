"""Regression tests for DB-path isolation (GPT-5.6 review Finding 3)."""

from __future__ import annotations

import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.main import create_app


@pytest.fixture(autouse=True)
def _reset_globals():
    connection._local.conn = None  # type: ignore[attr-defined]
    yield
    connection._local.conn = None  # type: ignore[attr-defined]


def test_create_app_uses_passed_db_path() -> None:
    """An app configured for DB B must write topics to B, not the global DB_PATH."""
    a = str(tempfile.mkstemp(suffix=".db")[1])
    os.remove(a)
    b = str(tempfile.mkstemp(suffix=".db")[1])
    os.remove(b)
    # Global cached settings points to A.
    sa = Settings(openai_api_key="x", db_path=a)
    import ai_tutor.app.config as cfg

    cfg.get_settings.cache_clear()
    cfg.get_settings = lambda: sa  # type: ignore[assignment]
    connection._local.conn = None  # type: ignore[attr-defined]

    sb = Settings(openai_api_key="x", db_path=b)
    app = create_app(sb)
    with TestClient(app) as cl:
        r = cl.post("/api/topics", json={"id": "t", "name": "TopicB"})
        assert r.status_code == 201

    # B must contain the topic; A must remain empty (no topics table populated).
    assert os.path.exists(b) and os.path.getsize(b) > 0
    # A should be effectively empty (no topics written there).
    conn_a = connection.sqlite3_connect(a)
    rows = conn_a.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='topics'"
    ).fetchall()
    conn_a.close()
    assert rows == [], "Global DB_PATH was wrongly written to by create_app(B)"


def test_repositories_respect_explicit_db_path() -> None:
    """Repositories should be constructable against an explicit db path."""
    db = str(tempfile.mkstemp(suffix=".db")[1])
    os.remove(db)
    from ai_tutor.app.db.connection import init_db
    from ai_tutor.app.db.repositories import TopicRepository

    init_db(db)
    repo = TopicRepository(db_path=db)
    repo.create("Isolated", None)
    # The topic must exist in `db`.
    conn = connection.sqlite3_connect(db)
    n = conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0]
    conn.close()
    assert n == 1
