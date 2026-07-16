"""Regression tests for single-search streaming (GPT-5.6 review round 3, Finding 3)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from ai_tutor.app.config import Settings
from ai_tutor.app.db.repositories import NoteRepository, TopicRepository
from ai_tutor.app.schemas import AskResponse, SearchResult
from ai_tutor.app.services.tutor import TutorService

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


class _CountingSearch:
    def __init__(self, results: list[SearchResult] | None = None) -> None:
        self._results = results or [
            SearchResult(title="S", url="https://e.com/1", snippet="s", source="google")
        ]
        self.calls = 0

    async def search(self, query, max_results=None, timeout_s=None) -> list[SearchResult]:
        self.calls += 1
        return self._results


class _FakeLLM:
    async def answer_stream(self, system, prompt, context=None) -> AsyncIterator[str]:
        for tok in ["A", " ", "B"]:
            yield tok

    async def complete(self, system, prompt, context=None, temperature=0.2) -> str:
        return "complete"


def _svc(temp_db: str, search: _CountingSearch) -> TutorService:
    settings = Settings(openai_api_key="x", db_path=temp_db)
    topics = TopicRepository(db_path=temp_db)
    notes = NoteRepository(db_path=temp_db)
    topics.create("T", None)
    return TutorService(
        settings=settings, search=search, llm=_FakeLLM(), topics=topics, notes=notes
    )


def test_ask_stream_with_sources_searches_once(temp_db: str) -> None:
    search = _CountingSearch()
    svc = _svc(temp_db, search)
    sources: list[SearchResult] = []
    tokens: list[str] = []

    async def _run() -> None:
        async for kind, payload in svc.ask_stream_with_sources("tid", "q"):
            if kind == "sources":
                sources.extend(payload)
            else:
                tokens.append(payload)

    asyncio.run(_run())
    # Search must happen exactly once (not twice), and sources are returned.
    assert search.calls == 1
    assert len(sources) == 1
    assert "".join(tokens) == "A B"


def test_ask_stream_with_sources_matches_non_stream_sources(temp_db: str) -> None:
    # The sources shown in streaming must be the same the model cites.
    search = _CountingSearch()
    svc = _svc(temp_db, search)
    resp: AskResponse = asyncio.run(svc.ask("tid", "q"))
    streamed: list[SearchResult] = []

    async def _run() -> None:
        async for kind, payload in svc.ask_stream_with_sources("tid", "q"):
            if kind == "sources":
                streamed.extend(payload)

    asyncio.run(_run())
    assert {s.url for s in streamed} == {s.url for s in resp.sources}
