"""Regression tests for safe FTS5 query building (GPT-5.6 review Finding 4)."""
from __future__ import annotations

import pytest

from ai_tutor.app.db.search_util import build_fts_query, is_safe_fts


@pytest.mark.parametrize(
    "raw",
    [
        "instrumental",
        "causal inference",
        "IV OR RDD",
        "term1 term2 term3",
    ],
)
def test_safe_queries_accepted(raw: str) -> None:
    assert is_safe_fts(raw) is True
    q = build_fts_query(raw)
    assert q  # non-empty


@pytest.mark.parametrize(
    "raw",
    [
        '"',           # unterminated quote
        "AND",         # bare boolean operator
        "NOT",
        "OR",
        "term AND",    # dangling operator
        "()",          # empty parens
        "term OR",
    ],
)
def test_unsafe_queries_rejected(raw: str) -> None:
    assert is_safe_fts(raw) is False


def test_build_fts_wraps_phrase() -> None:
    # A normal multi-word query becomes an AND-joined phrase set.
    q = build_fts_query("causal inference")
    assert "AND" in q
    assert "causal" in q and "inference" in q


def test_build_fts_escapes_quote() -> None:
    # An unterminated quote is balanced, not raised.
    q = build_fts_query('he said "hello')
    assert q.endswith('"')
    assert q.count('"') % 2 == 0


def test_repository_search_handles_unsafe_query_gracefully() -> None:
    """Repo should not raise sqlite3.OperationalError on a malformed query."""
    import os
    import tempfile

    from ai_tutor.app.db.connection import init_db
    from ai_tutor.app.db.repositories import NoteRepository, TopicRepository

    db = str(tempfile.mkstemp(suffix=".db")[1])
    os.remove(db)
    init_db(db)
    topics = TopicRepository(db_path=db)
    notes = NoteRepository(db_path=db)
    tid = topics.create("T", None).id
    notes.create(tid, "N", "instrumental variables")
    # A single quote previously raised OperationalError (unterminated string).
    result = notes.search(tid, '"')
    assert isinstance(result, list)
    # A valid query still works.
    assert len(notes.search(tid, "instrumental")) == 1
