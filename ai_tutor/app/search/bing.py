"""Bing Web Search provider (Strategy)."""

from __future__ import annotations

from typing import List

import httpx

from ai_tutor.app.config import Settings
from ai_tutor.app.schemas import SearchResult
from ai_tutor.app.search.base import SearchProvider

# Connection pooling limits: max 10 concurrent connections, 5 keepalive
_CONNECTION_LIMITS = httpx.Limits(max_connections=10, max_keepalive_connections=5)
_DEFAULT_TIMEOUT = 10.0


class BingProvider(SearchProvider):
    name = "bing"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = httpx.AsyncClient(limits=_CONNECTION_LIMITS, timeout=_DEFAULT_TIMEOUT)

    @property
    def available(self) -> bool:
        return bool(self._settings.bing_api_key)

    async def search(self, query: str, max_results: int, timeout_s: float) -> List[SearchResult]:
        if not self.available:
            return []
        headers = {"Ocp-Apim-Subscription-Key": self._settings.bing_api_key}
        params: dict[str, str] = {
            "q": query,
            "count": str(min(max_results, 50)),
            "textDecorations": "false",
        }
        resp = await self._client.get(
            "https://api.bing.microsoft.com/v7.0/search",
            headers=headers,
            params=params,
            timeout=timeout_s,
        )
        resp.raise_for_status()
        data = resp.json()
        items = data.get("webPages", {}).get("value", [])
        results: List[SearchResult] = []
        for item in items[:max_results]:
            results.append(
                SearchResult(
                    title=item.get("name", ""),
                    url=item.get("url", ""),
                    snippet=item.get("snippet", ""),
                    source=self.name,
                    score=1.0,
                )
            )
        return results
    
    async def close(self) -> None:
        """Clean up the httpx client."""
        await self._client.aclose()
