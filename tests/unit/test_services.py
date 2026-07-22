"""TDD unit tests for tutor + revision services (mocked LLM/search)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

from ai_tutor.app.config import Settings
from ai_tutor.app.db.repositories import NoteRepository, TopicRepository
from ai_tutor.app.schemas import AskResponse, SearchResult
from ai_tutor.app.services.revision import RevisionService
from ai_tutor.app.services.tutor import TutorService


class _FakeLLM:
    def __init__(self, answer: str = "Paris is the capital of France. [1]") -> None:
        self._answer = answer

    async def answer_stream(self, system, prompt, context=None) -> AsyncIterator[str]:
        for tok in self._answer.split(" "):
            yield tok + " "

    async def complete(self, system, prompt, context=None, temperature=0.2) -> str:
        return self._answer


class _FakeSearch:
    def __init__(self, results: list[SearchResult] | None = None) -> None:
        self._results = (
            results
            if results is not None
            else [
                SearchResult(
                    title="Capital",
                    url="https://e.com/paris",
                    snippet="Paris",
                    source="google",
                )
            ]
        )

    async def search(self, query, max_results=None, timeout_s=None) -> list[SearchResult]:
        return self._results


def _build(temp_db, llm=_FakeLLM(), search=_FakeSearch()):
    settings = Settings(openai_api_key="x", db_path=temp_db)
    topics = TopicRepository()
    notes = NoteRepository()
    tutor = TutorService(
        settings=settings, search=_FakeSearch(), llm=llm, topics=topics, notes=notes
    )
    return tutor, topics, notes


def test_tutor_ask_returns_cited_answer(temp_db: str) -> None:
    tutor, topics, _ = _build(temp_db)
    topic = topics.create("Geo", None)
    resp = asyncio.run(tutor.ask(topic.id, "What is the capital of France?"))
    assert isinstance(resp, AskResponse)
    assert "France" in resp.answer
    assert resp.used_web is True
    assert resp.sources[0].url.endswith("paris")


def test_tutor_ask_no_sources(temp_db: str) -> None:
    settings = Settings(openai_api_key="x", db_path=temp_db)
    topics = TopicRepository()
    tutor = TutorService(
        settings=settings,
        search=_FakeSearch(results=[]),
        llm=_FakeLLM("No web. [knowledge]"),
        topics=topics,
        notes=NoteRepository(),
    )
    topic = topics.create("X", None)
    resp = asyncio.run(tutor.ask(topic.id, "q"))
    assert resp.used_web is False


async def _collect(stream: AsyncIterator[str]) -> str:
    return "".join([tok async for tok in stream])


def test_tutor_ask_stream(temp_db: str) -> None:
    tutor, topics, _ = _build(temp_db)
    topic = topics.create("S", None)
    out = asyncio.run(_collect(tutor.ask_stream(topic.id, "q")))
    assert "France" in out


def test_revision_empty(temp_db: str) -> None:
    settings = Settings(openai_api_key="x", db_path=temp_db)
    topics = TopicRepository()
    notes = NoteRepository()
    svc = RevisionService(settings=settings, llm=_FakeLLM(), notes=notes)
    topic = topics.create("R", None)
    resp = asyncio.run(svc.summarize(topic.id))
    assert resp.note_count == 0
    assert "No notes" in resp.summary


def test_revision_parses_summary_and_points(temp_db: str) -> None:
    class _FakeLLM2:
        async def answer_stream(self, *a, **k):  # pragma: no cover
            yield ""

        async def complete(self, system, prompt, context=None, temperature=0.2) -> str:
            return "Summary line.\nKEYPOINTS:\n- point one\n- point two"

    settings = Settings(openai_api_key="x", db_path=temp_db)
    topics = TopicRepository()
    notes = NoteRepository()
    topic = topics.create("R2", None)
    notes.create(topic.id, "N1", "body one")
    svc = RevisionService(settings=settings, llm=_FakeLLM2(), notes=notes)
    resp = asyncio.run(svc.summarize(topic.id))
    assert resp.note_count == 1
    assert resp.summary == "Summary line."
    assert resp.key_points == ["point one", "point two"]


def test_revision_cache_invalidates(temp_db: str) -> None:
    calls = {"n": 0}

    class _CountingLLM:
        async def answer_stream(self, *a, **k):  # pragma: no cover
            yield ""

        async def complete(self, system, prompt, context=None, temperature=0.2) -> str:
            calls["n"] += 1
            return f"Summary {calls['n']}.\nKEYPOINTS:\n- p"

    settings = Settings(openai_api_key="x", db_path=temp_db)
    topics = TopicRepository()
    notes = NoteRepository()
    topic = topics.create("R3", None)
    notes.create(topic.id, "N", "b")
    svc = RevisionService(settings=settings, llm=_CountingLLM(), notes=notes)
    asyncio.run(svc.summarize(topic.id))
    asyncio.run(svc.summarize(topic.id))  # cached, no new LLM call
    assert calls["n"] == 1
    notes.create(topic.id, "N2", "b2")
    svc.invalidate_sync(topic.id)
    asyncio.run(svc.summarize(topic.id))  # invalidated -> new call
    assert calls["n"] == 2
