"""TDD: search orchestrator logs provider failures (rev #17/#23)."""

from __future__ import annotations

import asyncio
import logging

from ai_tutor.app.config import Settings
from ai_tutor.app.schemas import SearchResult
from ai_tutor.app.search.base import SearchProvider
from ai_tutor.app.search.orchestrator import SearchOrchestrator
from ai_tutor.app.search.pubmed import PubMedProvider


class _Boom(SearchProvider):
    name = "boom"

    @property
    def available(self) -> bool:
        return True

    async def search(self, query: str, max_results: int, timeout_s: float) -> list[SearchResult]:
        raise RuntimeError("network down")


def test_orchestrator_logs_provider_failure(caplog) -> None:
    settings = Settings(openai_api_key="x")
    orch = SearchOrchestrator(settings)
    orch._providers = [_Boom()]
    with caplog.at_level(logging.WARNING, logger="ai_tutor.search"):
        out = asyncio.run(orch.search("q"))
    assert out == []
    assert any("boom" in r.message.lower() or "failed" in r.message.lower() for r in caplog.records)


def test_pubmed_parse_logs_on_malformed_xml(caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="ai_tutor.search.pubmed"):
        results = PubMedProvider._parse("<not>valid xml", ["1"])
    assert results == []
    assert any("xml" in r.message.lower() or "parse" in r.message.lower() for r in caplog.records)
