"""Revision service: condensed topic summary with Redis-backed caching."""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Dict, Optional, Tuple

from ai_tutor.app.config import Settings
from ai_tutor.app.db.repositories import NoteRepository
from ai_tutor.app.llm.client import LLMClient
from ai_tutor.app.schemas import RevisionResponse

_SYSTEM = (
    "You are AI-Tutor's revision engine. Given a topic's notes, produce a concise "
    "summary (2-4 sentences) and 3-5 key bullet points. Be precise and exam-focused."
)


class RevisionService:
    """Builds a revision summary, cached until notes change."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm: Optional[LLMClient] = None,
        notes: Optional[NoteRepository] = None,
    ) -> None:
        self._settings = settings or Settings()
        self._llm = llm or LLMClient(self._settings)
        self._notes = notes or NoteRepository(db_path=settings.db_path if settings else None)
        self._redis_client = None
        # Minimal in-memory fallback for tests (when Redis is not configured)
        self._mem_cache: Dict[Tuple[str, str], Tuple[str, list[str]]] = {}
        # In-flight tasks keyed by (topic_id, notes_hash) to coalesce concurrent
        # first requests (avoid N simultaneous LLM calls on a shared key).
        # This is process-local and not moved to Redis.
        self._inflight: Dict[Tuple[str, str], asyncio.Task[Tuple[str, list[str]]]] = {}

    def set_redis_client(self, redis_client) -> None:
        """Set the Redis client (called after app initialization)."""
        self._redis_client = redis_client

    async def _cache_get(self, key: Tuple[str, str]) -> Optional[Tuple[str, list[str]]]:
        """Get cached revision from Redis, with in-memory fallback."""
        if self._redis_client is not None:
            topic_id, digest = key
            redis_key = f"revision:{topic_id}:{digest}"

            try:
                from ai_tutor.app.redis_utils import cache_get

                value = await cache_get(self._redis_client, redis_key)
                if value:
                    data = json.loads(value)
                    return data["summary"], data["key_points"]
            except Exception:
                pass
        # In-memory fallback (for tests)
        return self._mem_cache.get(key)

    async def _cache_put(self, key: Tuple[str, str], value: Tuple[str, list[str]]) -> None:
        """Put revision cache into Redis, with in-memory fallback."""
        if self._redis_client is not None:
            topic_id, digest = key
            redis_key = f"revision:{topic_id}:{digest}"
            data = {"summary": value[0], "key_points": value[1]}

            try:
                from ai_tutor.app.redis_utils import cache_set

                await cache_set(
                    self._redis_client, redis_key, json.dumps(data), self._settings.redis_cache_ttl
                )
            except Exception:
                pass
        # In-memory fallback (for tests)
        self._mem_cache[key] = value

    def _notes_hash(self, topic_id: str) -> str:
        notes = self._notes.list_by_topic(topic_id)
        raw = "|".join(f"{n.title}::{n.body}" for n in notes)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    async def summarize(self, topic_id: str) -> RevisionResponse:
        count = await asyncio.to_thread(self._notes.count_by_topic, topic_id)
        if count == 0:
            return RevisionResponse(
                summary="No notes yet for this topic.", key_points=[], note_count=0
            )
        digest = await asyncio.to_thread(self._notes_hash, topic_id)
        key = (topic_id, digest)
        cached = await self._cache_get(key)
        if cached is not None:
            summary, key_points = cached
            return RevisionResponse(summary=summary, key_points=key_points, note_count=count)
        # Coalesce concurrent first requests: reuse an in-flight task if present.
        inflight = self._inflight.get(key)
        if inflight is None or inflight.done():
            inflight = asyncio.ensure_future(self._generate(topic_id, digest))
            self._inflight[key] = inflight
        try:
            summary, key_points = await inflight
        except Exception:
            # Evict the failed in-flight task so a later request retries.
            self._inflight.pop(key, None)
            raise
        self._inflight.pop(key, None)
        await self._cache_put(key, (summary, key_points))
        return RevisionResponse(summary=summary, key_points=key_points, note_count=count)

    async def invalidate(self, topic_id: str) -> None:
        """Drop any cached summary for a topic (call after note writes)."""
        if self._redis_client is not None:
            try:
                from ai_tutor.app.redis_utils import cache_delete

                pattern = f"revision:{topic_id}:*"
                await cache_delete(self._redis_client, pattern)
            except Exception:
                pass
        # In-memory fallback (for tests)
        for k in list(self._mem_cache.keys()):
            if k[0] == topic_id:
                self._mem_cache.pop(k, None)

    # Keep a synchronous version for backward compatibility with existing tests
    def invalidate_sync(self, topic_id: str) -> None:
        """Synchronous version of invalidate for backward compatibility."""
        # Clear in-memory cache
        for k in list(self._mem_cache.keys()):
            if k[0] == topic_id:
                self._mem_cache.pop(k, None)
        # Note: Redis cache will be cleared on next invalidation or expire naturally

    async def _generate(self, topic_id: str, digest: str) -> tuple[str, list[str]]:
        notes = await asyncio.to_thread(self._notes.list_by_topic, topic_id)
        notes_text = "\n".join(f"- {n.title}: {n.body}" for n in notes)
        prompt = (
            f"Topic notes:\n{notes_text}\n\n"
            "Return the summary, then a newline with 'KEYPOINTS:' and the bullet points."
        )
        raw = await self._llm.complete(_SYSTEM, prompt, temperature=0.3)
        return self._parse(raw)

    @staticmethod
    def _parse(raw: str) -> tuple[str, list[str]]:
        if "KEYPOINTS:" in raw:
            summary, _, kp = raw.partition("KEYPOINTS:")
            points = [p.strip("- ").strip() for p in kp.strip().splitlines() if p.strip()]
            return summary.strip(), [p for p in points if p]
        lines = [ln.strip() for ln in raw.strip().splitlines() if ln.strip()]
        if not lines:
            return "", []
        return lines[0], lines[1:]
