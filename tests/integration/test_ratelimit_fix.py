"""Regression tests for rate limiting coverage (GPT-5.6 review Finding 4)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.main import _RATE_BUCKETS, create_app
from ai_tutor.app.services import revision as rev_mod
from ai_tutor.app.services import tutor as tutor_mod


class _FakeLLM:
    async def answer_stream(self, *a, **k):
        yield "A "

    async def complete(self, system, prompt, context=None, temperature=0.2) -> str:
        return "The answer is 42. [1]"


class _FakeSearch:
    async def search(self, query, max_results=None, timeout_s=None):  # type: ignore[no-untyped-def]
        from ai_tutor.app.schemas import SearchResult

        return [SearchResult(title="S", url="https://e.com/1", snippet="s", source="google")]


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    db = str(tmp_path / "rl.db")
    # Tight rate limit to force 429 quickly.
    settings = Settings(openai_api_key="x", db_path=db, rate_limit_per_minute=2)
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(db)
    # Inject fakes BEFORE create_app so the app uses them.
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
    import ai_tutor.app.main as main_mod

    main_mod.TutorService = lambda *a, **k: tutor_mod.TutorService(  # type: ignore[assignment]
        settings=settings, search=orch, llm=_FakeLLM()
    )
    main_mod.RevisionService = lambda *a, **k: rev_mod.RevisionService(  # type: ignore[assignment]
        settings=settings, llm=_FakeLLM()
    )
    app = create_app(settings)
    _RATE_BUCKETS.clear()  # isolate limiter state per test
    with TestClient(app) as c:
        yield c


def test_delete_is_rate_limited(client: TestClient) -> None:
    # Create one topic (within limit), then hammer delete to trip the limiter.
    r = client.post("/api/topics", json={"name": "X"})
    assert r.status_code == 201
    tid = r.json()["id"]
    # Re-create the same topic after each delete so we never hit 404.
    statuses = []
    for _ in range(15):
        statuses.append(client.delete(f"/api/topics/{tid}").status_code)
        # recreate for next iteration (may be 429 too, that's fine)
        client.post("/api/topics", json={"name": "X"})
    # Given limit=10, deletes must eventually be rate-limited (429).
    assert 429 in statuses


def test_ask_is_rate_limited(client: TestClient) -> None:
    r = client.post("/api/topics", json={"name": "Y"})
    tid = r.json()["id"]
    statuses = [
        client.post(f"/api/topics/{tid}/ask", json={"question": "q"}).status_code
        for _ in range(15)
    ]
    assert 429 in statuses
