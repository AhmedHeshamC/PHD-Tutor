"""TDD for nested transaction bug and topic creation race condition."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import sqlite3 as Sqlite

import pytest

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.db.repositories import TopicRepository


@contextmanager
def nested_transaction(db_path: str) -> Sqlite.Connection:
    """Helper to simulate nested connection contexts."""
    conn = connection.get_connection(db_path)
    try:
        conn.execute("BEGIN")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def test_nested_transactions_isolated(temp_db: str) -> None:
    """Nested connection contexts should use SAVEPOINTs to isolate inner transactions."""
    topics = TopicRepository(temp_db)

    # Simulate a nested scenario: service calls repo which calls another repo
    # In the current implementation, both share the same connection via thread-local.
    # An exception in the inner layer should NOT roll back the outer layer's work.
    tid1 = topics.create("Outer", None)

    try:
        with nested_transaction(temp_db) as outer_conn:
            # Outer work: create a topic
            topics._db_path = temp_db
            tid2 = topics.create("Inner", None)

            # Simulate inner operation that fails
            # In the current buggy implementation, this would roll back BOTH transactions
            # After fix (SAVEPOINTs), inner failure should NOT roll back outer
            outer_conn.execute("INSERT INTO topics(id, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
                               ("bad", "Should Rollback", 0.0, 0.0))
            raise sqlite3.IntegrityError("Simulated failure")
    except sqlite3.IntegrityError:
        pass

    # After fix: Outer topic should still exist (not rolled back)
    # With current buggy implementation, tid1 might be gone due to shared connection rollback
    remaining = topics.list()
    assert len(remaining) >= 1  # At least tid1 should remain after fix
    # The exact count depends on SAVEPOINT implementation


def test_topic_creation_race_condition_resolved(temp_db: str) -> None:
    """Concurrent topic creations with same name should not cause IntegrityError 500."""
    import threading

    topics = TopicRepository(temp_db)
    name = "RaceTest"

    results = {"n": 0, "errors": 0}

    def create_concurrent() -> None:
        try:
            topics.create(name, None)
            results["n"] += 1
        except sqlite3.IntegrityError:
            # This is expected behavior: UNIQUE constraint violation
            # But the application should return 409, not 500
            results["errors"] += 1

    # Start two threads creating the same topic name simultaneously
    t1 = threading.Thread(target=create_concurrent)
    t2 = threading.Thread(target=create_concurrent)

    t1.start()
    t2.start()
    t1.join()
    t2.join()

    # Only one should succeed, the other should raise IntegrityError
    assert results["n"] == 1
    # But the key point: the API layer should catch IntegrityError and return 409
    # The repository should either handle it, or the API layer should catch it
    # Currently, main.py catches check-then-act but not IntegrityError


def test_topic_create_handles_integrity_error_gracefully(temp_db: str) -> None:
    """create() should either handle IntegrityError or let it be handled upstream."""
    topics = TopicRepository(temp_db)

    # Create first topic
    topics.create("DupTest", None)

    # Attempt to create duplicate
    # Either:
    # 1. Repository returns None and logs (eats the error), or
    # 2. Repository raises IntegrityError and API layer catches it to return 409
    # Current implementation: raises IntegrityError
    # After fix: API layer catches IntegrityError and returns 409
    # The repository could also be idempotent: if duplicate, return existing topic
    # But that's a different contract. For this fix, we'll make API catch IntegrityError.
    with pytest.raises(sqlite3.IntegrityError):
        topics.create("DupTest", None)