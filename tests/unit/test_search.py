"""TDD unit tests for search ranking utilities and orchestrator."""
from __future__ import annotations

import asyncio

from ai_tutor.app.config import Settings
from ai_tutor.app.schemas import SearchResult
from ai_tutor.app.search.base import dedupe, top_k
from ai_tutor.app.search.orchestrator import SearchOrchestrator
from ai_tutor.app.search.base import SearchProvider


def _r(title: str, url: str, score: float, source: str = "x") -> SearchResult:
    return SearchResult(title=title, url=url, snippet="", source=source, score=score)


# --------------------------- ranking utils ---------------------------
def test_dedupe_removes_same_url() -> None:
    results = [
        _r("A", "https://example.com/page", 1.0),
        _r("B", "https://example.com/page/", 0.5),
        _r("C", "https://other.com/", 0.9),
    ]
    out = dedupe(results)
    assert len(out) == 2
    # highest score kept
    kept = [r for r in out if "example.com" in r.url][0]
    assert kept.title == "A"


def test_top_k_heap() -> None:
    results = [_r(f"r{i}", f"https://e.com/{i}", float(i)) for i in range(10)]
    out = top_k(results, 3)
    assert len(out) == 3
    scores = sorted([r.score for r in out], reverse=True)
    assert scores == [9.0, 8.0, 7.0]


def test_top_k_zero() -> None:
    assert top_k([_r("a", "u", 1.0)], 0) == []


# --------------------------- orchestrator ---------------------------
class _FakeProvider(SearchProvider):
    name = "fake"

    def __init__(self, results: list[SearchResult], available: bool = True) -> None:
        self._results = results
        self._available = available

    @property
    def available(self) -> bool:
        return self._available

    async def search(self, query: str, max_results: int, timeout_s: float) -> list[SearchResult]:
        return self._results[:max_results]


def test_orchestrator_fanout_and_rank() -> None:
    settings = Settings(openai_api_key="x", google_api_key="", bing_api_key="")
    orch = SearchOrchestrator(settings)
    # Replace providers with fakes to avoid network.
    orch._providers = [
        _FakeProvider([_r("G1", "https://g.com/1", 1.0, "google")]),
        _FakeProvider([_r("B1", "https://b.com/1", 1.0, "bing")], available=False),
        _FakeProvider([_r("P1", "https://p.com/1", 1.0, "pubmed")]),
    ]
    out = asyncio.run(orch.search("causal inference", max_results=5))
    # pubmed weighted 1.2 -> should rank first
    assert len(out) == 2
    assert out[0].source == "pubmed"
    assert out[0].score == 1.2


def test_orchestrator_skips_unavailable() -> None:
    settings = Settings(openai_api_key="x", google_api_key="", bing_api_key="")
    orch = SearchOrchestrator(settings)
    orch._providers = [_FakeProvider([_r("X", "https://x.com", 1.0)], available=False)]
    out = asyncio.run(orch.search("q"))
    assert out == []


def test_orchestrator_handles_provider_error() -> None:
    class _Boom(SearchProvider):
        name = "boom"
        available = True  # type: ignore[assignment]

        async def search(self, query: str, max_results: int, timeout_s: float) -> list[SearchResult]:
            raise RuntimeError("network down")

    settings = Settings(openai_api_key="x")
    orch = SearchOrchestrator(settings)
    orch._providers = [_Boom(), _FakeProvider([_r("OK", "https://ok.com", 1.0)])]
    out = asyncio.run(orch.search("q"))
    assert len(out) == 1
    assert out[0].title == "OK"
