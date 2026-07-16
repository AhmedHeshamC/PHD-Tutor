"""Regression tests for revision in-flight coalescing (GPT-5.6 review Finding 3)."""
from __future__ import annotations

import asyncio
from typing import Optional

import pytest

from ai_tutor.app.config import Settings
from ai_tutor.app.db.repositories import NoteRepository, TopicRepository
from ai_tutor.app.services.revision import RevisionService


class _CountingLLM:
    def __init__(self) -> None:
        self._calls = 0

    async def answer_stream(self, *a, **k):  # pragma: no cover
        yield ""

    async def complete(self, system, prompt, context=None, temperature=0.2) -> str:
        self._calls += 1
        await asyncio.sleep(0.05)  # simulate latency so concurrent calls overlap
        return f"Summary {self._calls}.\nKEYPOINTS:\n- p"


def _make(temp_db: str, llm) -> RevisionService:
    settings = Settings(openai_api_key="x", db_path=temp_db)
    topics = TopicRepository(db_path=temp_db)
    notes = NoteRepository(db_path=temp_db)
    tid = topics.create("R", None).id
    notes.create(tid, "N", "b")
    svc = RevisionService(settings=settings, llm=llm, notes=notes)
    return svc, tid


def test_concurrent_requests_coalesce(temp_db: str) -> None:
    llm = _CountingLLM()
    svc, tid = _make(temp_db, llm)
    # Fire several simultaneous first requests for the same unchanged notes.
    async def _run() -> list:
        return list(await asyncio.gather(*[svc.summarize(tid) for _ in range(5)]))

    results = asyncio.run(_run())
    # All should succeed and return the same summary.
    assert all(r.summary == "Summary 1." for r in results)
    # The LLM must have been called exactly ONCE (coalesced).
    assert llm._calls == 1


def test_failed_inflight_evicted(temp_db: str) -> None:
    class _Flaky:
        def __init__(self) -> None:
            self._calls = 0

        async def answer_stream(self, *a, **k):  # pragma: no cover
            yield ""

        async def complete(self, system, prompt, context=None, temperature=0.2) -> str:
            self._calls += 1
            raise RuntimeError("down")

    llm = _Flaky()
    svc, tid = _make(temp_db, llm)
    with pytest.raises(RuntimeError):
        asyncio.run(svc.summarize(tid))
    # A later request must retry (not reuse a failed in-flight task).
    with pytest.raises(RuntimeError):
        asyncio.run(svc.summarize(tid))
    assert llm._calls == 2
