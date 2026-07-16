"""TDD unit tests for DB repositories (SQLite, isolated temp DB)."""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from ai_tutor.app.config import Settings, get_settings
from ai_tutor.app.db import connection, repositories
from ai_tutor.app.db.connection import init_db


@pytest.fixture
def temp_db(monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point settings at a temp DB and (re)initialize schema."""
    fd, path = tempfile.mkstemp(suffix=".db")
    import os

    os.close(fd)
    os.remove(path)
    p = Path(path)
    settings = Settings(
        openai_api_key="test", db_path=str(p),
        google_api_key="", bing_api_key="",
    )
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    # Reset thread-local connection so it picks up new db_path.
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(str(p))
    yield p
    for suffix in ("", "-wal", "-shm"):
        try:
            Path(str(p) + suffix).unlink()
        except FileNotFoundError:
            pass


def test_topic_create_and_get(temp_db: Path) -> None:
    repo = repositories.TopicRepository()
    topic = repo.create("Causal Inference", "Methods")
    assert topic.name == "Causal Inference"
    fetched = repo.get(topic.id)
    assert fetched is not None
    assert fetched.id == topic.id


def test_topic_unique_name(temp_db: Path) -> None:
    repo = repositories.TopicRepository()
    repo.create("Dup", None)
    with pytest.raises(Exception):
        repo.create("Dup", None)


def test_topic_list_and_delete(temp_db: Path) -> None:
    repo = repositories.TopicRepository()
    t1 = repo.create("A", None)
    t2 = repo.create("B", None)
    assert len(repo.list()) == 2
    assert repo.delete(t1.id) is True
    ids = {t.id for t in repo.list()}
    assert t1.id not in ids and t2.id in ids


def test_note_crud(temp_db: Path) -> None:
    topics = repositories.TopicRepository()
    notes = repositories.NoteRepository()
    topic = topics.create("Topic", None)
    note = notes.create(topic.id, "Title", "Body text", tags=["x", "y"])
    assert note.topic_id == topic.id
    assert note.tags == ["x", "y"]

    updated = notes.update(note.id, body="New body", tags=["z"])
    assert updated is not None
    assert updated.body == "New body"
    assert updated.tags == ["z"]

    assert notes.delete(note.id) is True
    assert notes.get(note.id) is None


def test_note_list_and_count(temp_db: Path) -> None:
    topics = repositories.TopicRepository()
    notes = repositories.NoteRepository()
    topic = topics.create("T", None)
    notes.create(topic.id, "n1", "alpha beta")
    notes.create(topic.id, "n2", "gamma delta")
    assert notes.count_by_topic(topic.id) == 2
    assert len(notes.list_by_topic(topic.id)) == 2


def test_note_fts_search(temp_db: Path) -> None:
    topics = repositories.TopicRepository()
    notes = repositories.NoteRepository()
    topic = topics.create("T", None)
    notes.create(topic.id, "Causal", "instrumental variable estimation")
    notes.create(topic.id, "Bayes", "posterior distribution sampling")
    results = notes.search(topic.id, "instrumental")
    assert len(results) == 1
    assert results[0].title == "Causal"


def test_note_search_scoped_to_topic(temp_db: Path) -> None:
    topics = repositories.TopicRepository()
    notes = repositories.NoteRepository()
    t1 = topics.create("T1", None)
    t2 = topics.create("T2", None)
    notes.create(t1.id, "Shared", "common phrase here")
    notes.create(t2.id, "Other", "common phrase here")
    res_t1 = notes.search(t1.id, "common")
    assert len(res_t1) == 1 and res_t1[0].topic_id == t1.id
