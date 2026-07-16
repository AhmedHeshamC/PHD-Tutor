"""Integration tests for the FastAPI app (mocked LLM + search)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from fastapi.testclient import TestClient

from ai_tutor.app.config import Settings
from ai_tutor.app.db import connection
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.main import create_app
from ai_tutor.app.schemas import SearchResult


class _FakeLLM:
    async def answer_stream(self, *a, **k) -> AsyncIterator[str]:
        yield "Answer "

    async def complete(self, system, prompt, context=None, temperature=0.2) -> str:
        return "The answer is 42. [1]"


class _FakeSearch:
    def __init__(self, results=None) -> None:
        self._results = (
            results
            if results is not None
            else [SearchResult(title="Src", url="https://e.com/1", snippet="snip", source="google")]
        )

    async def search(self, query, max_results=None, timeout_s=None) -> list[SearchResult]:
        return self._results


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    db = str(tmp_path / "it.db")
    settings = Settings(openai_api_key="x", db_path=db)
    monkeypatch.setattr("ai_tutor.app.config.get_settings", lambda: settings)
    connection._local.conn = None  # type: ignore[attr-defined]
    init_db(db)
    # Inject fakes into the service singletons used by the app.
    import ai_tutor.app.main as main_mod
    from ai_tutor.app.search.base import SearchProvider
    from ai_tutor.app.search.orchestrator import SearchOrchestrator
    from ai_tutor.app.services import revision as rev_mod
    from ai_tutor.app.services import tutor as tutor_mod

    class _FakeProvider(SearchProvider):
        name = "fake"

        @property
        def available(self) -> bool:
            return True

        async def search(self, query, max_results, timeout_s):  # type: ignore[override]
            return _FakeSearch()._results[:max_results]

    orch = SearchOrchestrator(settings)
    orch._providers = [_FakeProvider()]
    tutor = tutor_mod.TutorService(settings=settings, search=orch, llm=_FakeLLM())
    rev = rev_mod.RevisionService(settings=settings, llm=_FakeLLM())
    main_mod.TutorService = lambda *a, **k: tutor  # type: ignore[assignment]
    main_mod.RevisionService = lambda *a, **k: rev  # type: ignore[assignment]
    app2 = create_app(settings)
    # Reset sse-starlette's global exit event so a fresh TestClient loop recreates it.
    from sse_starlette.sse import AppStatus

    AppStatus.should_exit_event = None
    with TestClient(app2) as c:
        yield c


def test_health(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_topic_crud_flow(client: TestClient) -> None:
    r = client.post("/api/topics", json={"id": "x", "name": "TopicA", "description": "d"})
    assert r.status_code == 201
    tid = r.json()["id"]
    # duplicate name -> 409
    dup = client.post("/api/topics", json={"id": "y", "name": "TopicA"})
    assert dup.status_code == 409
    # list
    lst = client.get("/api/topics")
    assert lst.status_code == 200 and len(lst.json()) == 1
    # get
    assert client.get(f"/api/topics/{tid}").status_code == 200
    # delete
    assert client.delete(f"/api/topics/{tid}").status_code == 204
    assert client.get(f"/api/topics/{tid}").status_code == 404


def test_note_flow_and_search(client: TestClient) -> None:
    tid = client.post("/api/topics", json={"id": "t", "name": "T"}).json()["id"]
    n = client.post(
        f"/api/topics/{tid}/notes",
        json={"title": "Note1", "body": "instrumental variables", "tags": ["iv"]},
    )
    assert n.status_code == 201
    nid = n.json()["id"]
    # list
    lst = client.get(f"/api/topics/{tid}/notes")
    assert len(lst.json()) == 1
    # search
    s = client.get(f"/api/topics/{tid}/notes", params={"q": "instrumental"})
    assert len(s.json()) == 1
    # update
    u = client.put(f"/api/notes/{nid}", json={"body": "updated body"})
    assert u.status_code == 200 and u.json()["body"] == "updated body"
    # delete
    assert client.delete(f"/api/notes/{nid}").status_code == 204


def test_ask_returns_cited_answer(client: TestClient) -> None:
    tid = client.post("/api/topics", json={"id": "t", "name": "T"}).json()["id"]
    r = client.post(f"/api/topics/{tid}/ask", json={"question": "What is 42?"})
    assert r.status_code == 200
    body = r.json()
    assert "42" in body["answer"]
    assert body["used_web"] is True
    assert body["sources"][0]["url"].endswith("/1")


def test_ask_stream(client: TestClient) -> None:
    tid = client.post("/api/topics", json={"id": "t", "name": "T"}).json()["id"]
    r = client.post(f"/api/topics/{tid}/ask/stream", json={"question": "q"})
    assert r.status_code == 200
    assert "Answer" in r.text


def test_revision(client: TestClient) -> None:
    tid = client.post("/api/topics", json={"id": "t", "name": "T"}).json()["id"]
    client.post(f"/api/topics/{tid}/notes", json={"title": "N", "body": "b"})
    r = client.get(f"/api/topics/{tid}/revision")
    assert r.status_code == 200
    assert r.json()["note_count"] == 1


def test_ask_unknown_topic_404(client: TestClient) -> None:
    r = client.post("/api/topics/nope/ask", json={"question": "q"})
    assert r.status_code == 404
