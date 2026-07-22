"""TDD: revision cache key uses SHA-256 not SHA-1 (rev #24)."""

from __future__ import annotations

import hashlib

from ai_tutor.app.config import Settings
from ai_tutor.app.db.repositories import NoteRepository, TopicRepository
from ai_tutor.app.services.revision import RevisionService


def test_notes_hash_is_sha256_prefix(temp_db: str) -> None:
    topics = TopicRepository()
    notes = NoteRepository()
    topic = topics.create("H", None)
    notes.create(topic.id, "Title", "Body")
    svc = RevisionService(settings=Settings(openai_api_key="x", db_path=temp_db), notes=notes)
    digest = svc._notes_hash(topic.id)
    expected = hashlib.sha256(b"Title::Body").hexdigest()[:16]
    # Length/hex check; must match SHA-256 of the note join, not SHA-1.
    assert len(digest) == 16
    assert all(c in "0123456789abcdef" for c in digest)
    # Direct hash of the single note content must match implementation format.
    raw = "Title::Body"
    assert digest == hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    assert digest != hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]
    assert digest == expected
