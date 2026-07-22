"""TDD for event-loop-blocking fix (sync DB in async handlers)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

import pytest

from ai_tutor.app.config import Settings
from ai_tutor.app.db.repositories import NoteRepository, TopicRepository
from ai_tutor.app.schemas import SearchResult
from ai_tutor.app.services.revision import RevisionService
from ai_tutor.app.services.tutor import TutorService


class _FakeLLM:
    async def answer_stream(self, system, prompt, context=None) -> AsyncIterator[str]:
        yield "tok "

    async def complete(self, system, prompt, context=None, temperature=0.2) -> str:
        return "Summary.\nKEYPOINTS:\n- p"


class _FakeSearch:
    async def search(self, query, max_results=None, timeout_s=None) -> list[SearchResult]:
        return []


def test_tutor_ask_does_not_block_event_loop(temp_db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """touch() must run in a thread pool, not on the event loop thread."""
    settings = Settings(openai_api_key="x", db_path=temp_db)
    topics = TopicRepository()
    notes = NoteRepository()
    tutor = TutorService(
        settings=settings,
        search=_FakeSearch(),
        llm=_FakeLLM(),
        topics=topics,
        notes=notes,
    )
    topic = topics.create("Async", None)

    loop_calls: list[str] = []
    original_to_thread = asyncio.to_thread

    async def capturing_to_thread(func, *args, **kwargs):  # type: ignore[no-untyped-def]
        loop_calls.append(func.__name__)
        return await original_to_thread(func, *args, **kwargs)

    monkeypatch.setattr("asyncio.to_thread", capturing_to_thread)
    asyncio.run(tutor.ask(topic.id, "q"))
    assert "touch" in loop_calls, "touch() was not offloaded to thread pool"


def test_tutor_ask_stream_does_not_block_event_loop(
    temp_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ask_stream's touch() must also be offloaded."""
    settings = Settings(openai_api_key="x", db_path=temp_db)
    topics = TopicRepository()
    tutor = TutorService(
        settings=settings,
        search=_FakeSearch(),
        llm=_FakeLLM(),
        topics=topics,
        notes=NoteRepository(),
    )
    topic = topics.create("Async2", None)

    loop_calls: list[str] = []
    original_to_thread = asyncio.to_thread

    async def capturing_to_thread(func, *args, **kwargs):  # type: ignore[no-untyped-def]
        loop_calls.append(func.__name__)
        return await original_to_thread(func, *args, **kwargs)

    monkeypatch.setattr("asyncio.to_thread", capturing_to_thread)

    async def _collect() -> str:
        return "".join([t async for t in tutor.ask_stream(topic.id, "q")])

    asyncio.run(_collect())
    assert "touch" in loop_calls, "ask_stream touch() was not offloaded to thread pool"


def test_revision_summarize_does_not_block_event_loop(
    temp_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RevisionService DB calls inside async summarize() must be in thread pool."""
    settings = Settings(openai_api_key="x", db_path=temp_db)
    topics = TopicRepository()
    notes = NoteRepository()
    topic = topics.create("Rev", None)
    notes.create(topic.id, "N", "body")

    svc = RevisionService(settings=settings, llm=_FakeLLM(), notes=notes)

    loop_calls: list[str] = []
    original_to_thread = asyncio.to_thread

    async def capturing_to_thread(func, *args, **kwargs):  # type: ignore[no-untyped-def]
        loop_calls.append(func.__name__)
        return await original_to_thread(func, *args, **kwargs)

    monkeypatch.setattr("asyncio.to_thread", capturing_to_thread)
    asyncio.run(svc.summarize(topic.id))
    # At minimum count_by_topic should be offloaded
    assert (
        "count_by_topic" in loop_calls or "list_by_topic" in loop_calls
    ), "DB calls were not offloaded to thread pool"
