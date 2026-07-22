"""Google Custom Search provider (Strategy)."""

from __future__ import annotations

from typing import List

import httpx

from ai_tutor.app.config import Settings
from ai_tutor.app.schemas import SearchResult
from ai_tutor.app.search.base import SearchProvider

# Connection pooling limits: max 10 concurrent connections, 5 keepalive
_CONNECTION_LIMITS = httpx.Limits(max_connections=10, max_keepalive_connections=5)
_DEFAULT_TIMEOUT = 10.0


class GoogleProvider(SearchProvider):
    name = "google"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = httpx.AsyncClient(limits=_CONNECTION_LIMITS, timeout=_DEFAULT_TIMEOUT)

    @property
    def available(self) -> bool:
        return bool(self._settings.google_api_key and self._settings.google_cse_id)

    async def search(self, query: str, max_results: int, timeout_s: float) -> List[SearchResult]:
        if not self.available:
            return []
        params: dict[str, str] = {
            "key": self._settings.google_api_key,
            "cx": self._settings.google_cse_id,
            "q": query,
            "num": str(min(max_results, 10)),
        }
        resp = await self._client.get(
            "https://www.googleapis.com/customsearch/v1",
            params=params,
            timeout=timeout_s,
        )
        resp.raise_for_status()
        data = resp.json()
        items = data.get("items", [])
        results: List[SearchResult] = []
        for item in items[:max_results]:
            results.append(
                SearchResult(
                    title=item.get("title", ""),
                    url=item.get("link", ""),
                    snippet=item.get("snippet", ""),
                    source=self.name,
                    score=1.0,
                )
            )
        return results
    
    async def close(self) -> None:
        """Clean up the httpx client."""
        await self._client.aclose()
