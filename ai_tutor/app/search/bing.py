"""Bing Web Search provider (Strategy)."""

from __future__ import annotations

from typing import List

import httpx

from ai_tutor.app.config import Settings
from ai_tutor.app.schemas import SearchResult
from ai_tutor.app.search.base import SearchProvider


class BingProvider(SearchProvider):
    name = "bing"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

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
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            resp = await client.get(
                "https://api.bing.microsoft.com/v7.0/search", headers=headers, params=params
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
