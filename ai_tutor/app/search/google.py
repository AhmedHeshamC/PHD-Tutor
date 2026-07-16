"""Google Custom Search provider (Strategy)."""
from __future__ import annotations

from typing import List

import httpx

from ai_tutor.app.config import Settings
from ai_tutor.app.schemas import SearchResult
from ai_tutor.app.search.base import SearchProvider


class GoogleProvider(SearchProvider):
    name = "google"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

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
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            resp = await client.get(
                "https://www.googleapis.com/customsearch/v1", params=params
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
