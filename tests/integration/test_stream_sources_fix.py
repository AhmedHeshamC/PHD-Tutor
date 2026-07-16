"""Regression tests for streaming endpoint emitting sources (GPT-5.6 review Finding 5)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sse_starlette.sse import AppStatus

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.main import create_app
from ai_tutor.app.services import revision as rev_mod
from ai_tutor.app.services import tutor as tutor_mod


class _FakeLLM:
    async def answer_stream(self, *a, **k):
        yield "Answer "

    async def complete(self, system, prompt, context=None, temperature=0.2) -> str:
        return "The answer is 42. [1]"


class _FakeSearch:
    async def search(self, query, max_results=None, timeout_s=None):  # type: ignore[no-untyped-def]
        from ai_tutor.app.schemas import SearchResult

        return [
            SearchResult(title="Src", url="https://e.com/1", snippet="snip", source="google")
        ]


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    db = str(tmp_path / "stream.db")
    settings = Settings(openai_api_key="x", db_path=db)
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(db)
    import ai_tutor.app.main as main_mod
    from ai_tutor.app.search.base import SearchProvider
    from ai_tutor.app.search.orchestrator import SearchOrchestrator

    class _FakeProvider(SearchProvider):
        name = "fake"

        @property
        def available(self) -> bool:
            return True

        async def search(self, query, max_results, timeout_s):  # type: ignore[override]

            return await _FakeSearch().search(query, max_results, timeout_s)

    orch = SearchOrchestrator(settings)
    orch._providers = [_FakeProvider()]
    main_mod.TutorService = lambda *a, **k: tutor_mod.TutorService(  # type: ignore[assignment]
        settings=settings, search=orch, llm=_FakeLLM()
    )
    main_mod.RevisionService = lambda *a, **k: rev_mod.RevisionService(  # type: ignore[assignment]
        settings=settings, llm=_FakeLLM()
    )
    app = create_app(settings)
    # sse-starlette lazily binds a global exit event to the running loop; reset
    # to None so a fresh TestClient loop recreates it (avoids "different loop").
    AppStatus.should_exit_event = None
    with TestClient(app) as c:
        yield c


def test_stream_emits_sources_event(client: TestClient) -> None:
    tid = client.post("/api/topics", json={"name": "T"}).json()["id"]
    r = client.post(f"/api/topics/{tid}/ask/stream", json={"question": "q"})
    assert r.status_code == 200
    body = r.text
    # The SSE stream must include a `sources` event carrying the cited list.
    assert 'event: sources' in body
    assert "https://e.com/1" in body
    # And still stream tokens.
    assert 'event: token' in body
