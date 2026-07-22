"""TDD: nested connection() uses SAVEPOINTs (rev #6)."""

from __future__ import annotations

from ai_tutor.app.db.connection import connection
from ai_tutor.app.db.repositories import TopicRepository


def test_inner_rollback_does_not_undo_outer_work(temp_db: str) -> None:
    """Exception inside nested connection must not wipe outer transaction."""
    repo = TopicRepository()
    with connection(temp_db) as outer:
        outer.execute(
            "INSERT INTO topics(id, name, description, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            ("outer1", "OuterTopic", None, 1.0, 1.0),
        )
        try:
            with connection(temp_db) as inner:
                inner.execute(
                    "INSERT INTO topics(id, name, description, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    ("inner1", "InnerTopic", None, 1.0, 1.0),
                )
                raise RuntimeError("boom")
        except RuntimeError:
            pass
        # Outer work must still be visible after outer commit.
    got = repo.get("outer1")
    assert got is not None
    assert got.name == "OuterTopic"
    # Inner insert was rolled back via SAVEPOINT.
    assert repo.get("inner1") is None
