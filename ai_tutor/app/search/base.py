"""Search provider Strategy interface and shared ranking utilities."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List

from ai_tutor.app.schemas import SearchResult


class SearchProvider(ABC):
    """Strategy interface for a web search backend."""

    name: str = "base"

    @abstractmethod
    async def search(self, query: str, max_results: int, timeout_s: float) -> List[SearchResult]:
        """Return ranked search results for the query."""
        raise NotImplementedError

    @property
    def available(self) -> bool:
        """Whether this provider is configured/can be used."""
        return True


def _normalize_url(url: str) -> str:
    """Normalize a URL for dedup (drop trailing slash, fragment, lower host)."""
    from urllib.parse import urlsplit, urlunsplit

    try:
        parts = urlsplit(url)
        host = parts.netloc.lower()
        path = parts.path.rstrip("/")
        return urlunsplit((parts.scheme.lower(), host, path, parts.query, ""))
    except Exception:  # pragma: no cover - defensive
        return url.strip().lower()


def dedupe(results: List[SearchResult]) -> List[SearchResult]:
    """Deduplicate by normalized URL, keeping the highest-scored first occurrence."""
    seen: set[str] = set()
    out: List[SearchResult] = []
    for r in sorted(results, key=lambda x: x.score, reverse=True):
        key = _normalize_url(r.url)
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def top_k(results: List[SearchResult], k: int) -> List[SearchResult]:
    """Select the top-k results by score using a stable min-heap (O(n log k)).

    Uses (score, index) as the heap key so equal scores never collide; ties are
    broken deterministically by original order.
    """
    import heapq

    if k <= 0 or not results:
        return []
    heap: List[tuple[float, int]] = []
    chosen: dict[int, SearchResult] = {}
    for idx, r in enumerate(results):
        key = (r.score, idx)
        if len(heap) < k:
            heapq.heappush(heap, key)
            chosen[idx] = r
        elif key > heap[0]:
            smallest = heapq.heapreplace(heap, key)
            chosen.pop(smallest[1], None)
            chosen[idx] = r
    ordered = sorted(chosen.values(), key=lambda x: x.score, reverse=True)
    return ordered
