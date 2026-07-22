"""TDD for list limits and body truncation in tutor/revision contexts."""

from __future__ import annotations

import pytest

from ai_tutor.app.config import Settings
from ai_tutor.app.db.repositories import NoteRepository, TopicRepository
from ai_tutor.app.services.revision import RevisionService


def test_notes_list_limited_to_prevent_unbounded_memory(
    temp_db: str,
) -> None:
    """list_by_topic should accept a limit parameter to cap returned notes."""
    topics = TopicRepository()
    notes = NoteRepository()
    topic = topics.create("LimitTest", None)

    # Create 100 notes
    for i in range(100):
        notes.create(topic.id, f"N{i}", "body" * 1000)

    # Without limit, all notes returned
    all_notes = notes.list_by_topic(topic.id)
    assert len(all_notes) == 100

    # With limit=10, only 10 returned
    limited = notes.list_by_topic(topic.id, limit=10)
    assert len(limited) == 10

    # Default limit should be reasonable (e.g., 50) or None (all)
    # For this fix, we'll make limit optional with a sensible default.


def test_notes_context_truncates_bodies_to_fit_llm_context(
    temp_db: str,
) -> None:
    """_notes_context in TutorService should truncate note bodies to fit within context."""
    from ai_tutor.app.services.tutor import TutorService

    topics = TopicRepository()
    notes = NoteRepository()
    topic = topics.create("TruncateTest", None)

    # Create 5 notes with very long bodies
    long_body = "x" * 20000
    for i in range(5):
        notes.create(topic.id, f"Note{i}", long_body)

    tutor = TutorService(
        settings=Settings(openai_api_key="x", db_path=temp_db),
        notes=notes,
        topics=topics,
    )
    context = tutor._notes_context(topic.id)

    # Context should be much shorter than 5 * 20000 = 100000 chars
    # With truncation per note (e.g., 500 chars), max ~2500 chars
    assert len(context) < 10000

    # Each note body in the context should be truncated
    lines = context.split("\n")
    # Each line is "- {title}: {truncated_body}"
    for line in lines:
        parts = line.split(": ", 1)
        if len(parts) == 2:
            _, body = parts
            # Body should be truncated to a reasonable length (e.g., 500)
            assert len(body) <= 550  # allow margin


def test_notes_search_does_not_fetch_unbounded_rows(temp_db: str) -> None:
    """NoteRepository.search should respect limit parameter internally."""
    topics = TopicRepository()
    notes = NoteRepository()
    topic = topics.create("SearchLimitTest", None)

    # Create 100 notes with searchable content
    for i in range(100):
        notes.create(topic.id, f"Note{i}", f"content {i}")

    # Default limit (e.g., 20)
    results = notes.search(topic.id, "content")
    assert len(results) <= 30  # implementation-dependent default

    # Explicit limit
    explicit = notes.search(topic.id, "content", limit=5)
    assert len(explicit) == 5