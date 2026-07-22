"""Regression tests for revision cache failure handling (GPT-5.6 review Finding 5)."""

from __future__ import annotations

import asyncio

import pytest

from ai_tutor.app.config import Settings
from ai_tutor.app.db.repositories import NoteRepository, TopicRepository
from ai_tutor.app.services.revision import RevisionService


class _FlakyLLM:
    def __init__(self, fail_times: int = 1) -> None:
        self._fail = fail_times
        self._calls = 0

    async def answer_stream(self, *a, **k):  # pragma: no cover
        yield ""

    async def complete(self, system, prompt, context=None, temperature=0.2) -> str:
        self._calls += 1
        if self._calls <= self._fail:
            raise RuntimeError("LLM down")
        return "Recovered summary.\nKEYPOINTS:\n- p1"


def _make(temp_db: str, llm) -> RevisionService:
    settings = Settings(openai_api_key="x", db_path=temp_db)
    topics = TopicRepository(db_path=temp_db)
    notes = NoteRepository(db_path=temp_db)
    tid = topics.create("R", None).id
    notes.create(tid, "N", "b")
    svc = RevisionService(settings=settings, llm=llm, notes=notes)
    return svc, tid


def test_failed_revision_not_cached(temp_db: str) -> None:
    llm = _FlakyLLM(fail_times=1)
    svc, tid = _make(temp_db, llm)
    # First call fails.
    with pytest.raises(RuntimeError):
        asyncio.run(svc.summarize(tid))
    # Second call should retry (not reuse a failed future) and succeed.
    resp = asyncio.run(svc.summarize(tid))
    assert resp.summary == "Recovered summary."
    assert llm._calls == 2


def test_successful_revision_is_cached(temp_db: str) -> None:
    llm = _FlakyLLM(fail_times=0)
    svc, tid = _make(temp_db, llm)
    asyncio.run(svc.summarize(tid))
    asyncio.run(svc.summarize(tid))  # cached
    assert llm._calls == 1


def test_invalidate_clears_cache(temp_db: str) -> None:
    llm = _FlakyLLM(fail_times=0)
    svc, tid = _make(temp_db, llm)
    asyncio.run(svc.summarize(tid))
    svc.invalidate_sync(tid)
    asyncio.run(svc.summarize(tid))
    assert llm._calls == 2
