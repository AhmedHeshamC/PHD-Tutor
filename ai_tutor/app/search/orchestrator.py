"""Search orchestrator: concurrent fan-out across providers + ranking."""

from __future__ import annotations

import asyncio
import logging
from typing import List

from ai_tutor.app.config import Settings
from ai_tutor.app.schemas import SearchResult
from ai_tutor.app.search.base import SearchProvider, dedupe, top_k
from ai_tutor.app.search.bing import BingProvider
from ai_tutor.app.search.google import GoogleProvider
from ai_tutor.app.search.pubmed import PubMedProvider

# Source weights for blended scoring (academic sources slightly favored).
_SOURCE_WEIGHTS = {"pubmed": 1.2, "google": 1.0, "bing": 1.0}

logger = logging.getLogger("ai_tutor.search")


class SearchOrchestrator:
    """Fan out a query to all available providers concurrently, then rank."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or Settings()
        self._providers: List[SearchProvider] = [
            GoogleProvider(self._settings),
            BingProvider(self._settings),
            PubMedProvider(self._settings),
        ]

    @property
    def available_providers(self) -> List[str]:
        return [p.name for p in self._providers if p.available]

    async def search(
        self, query: str, max_results: int | None = None, timeout_s: float | None = None
    ) -> List[SearchResult]:
        """Run all available providers concurrently, merge, dedup, rank top-k."""
        limit = max_results or self._settings.max_search_results
        to = timeout_s if timeout_s is not None else self._settings.search_timeout_s

        async def _safe(p: SearchProvider) -> List[SearchResult]:
            try:
                return await p.search(query, limit, to)
            except Exception as exc:
                logger.warning("Search provider %s failed: %s", p.name, exc, exc_info=True)
                return []

        tasks = [_safe(p) for p in self._providers if p.available]
        if not tasks:
            return []
        gathered = await asyncio.gather(*tasks)
        flat: List[SearchResult] = [r for sub in gathered for r in sub]
        for r in flat:
            r.score = r.score * _SOURCE_WEIGHTS.get(r.source, 1.0)
        merged = dedupe(flat)
        return top_k(merged, limit)
