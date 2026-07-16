"""Revision service: condensed topic summary with LRU caching."""

from __future__ import annotations

import asyncio
import hashlib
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
        # Manual LRU-ish cache (bounded dict) keyed by (topic_id, notes_hash).
        # Stores the generated (summary, key_points) RESULT (not a coroutine),
        # so a cached entry is reusable across requests. Failed generations are
        # never stored, so a later request can retry.
        self._cache: Dict[Tuple[str, str], Tuple[str, list[str]]] = {}
        self._cache_order: list[Tuple[str, str]] = []
        self._cache_max = 128
        # In-flight tasks keyed by (topic_id, notes_hash) to coalesce concurrent
        # first requests (avoid N simultaneous LLM calls on a shared key).
        self._inflight: Dict[Tuple[str, str], asyncio.Task[Tuple[str, list[str]]]] = {}

    def _cache_get(self, key: Tuple[str, str]) -> Optional[Tuple[str, list[str]]]:
        return self._cache.get(key)

    def _cache_put(self, key: Tuple[str, str], value: Tuple[str, list[str]]) -> None:
        if key in self._cache:
            self._cache_order.remove(key)
        self._cache[key] = value
        self._cache_order.append(key)
        while len(self._cache_order) > self._cache_max:
            old = self._cache_order.pop(0)
            self._cache.pop(old, None)

    def _notes_hash(self, topic_id: str) -> str:
        notes = self._notes.list_by_topic(topic_id)
        raw = "|".join(f"{n.title}::{n.body}" for n in notes)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]

    async def summarize(self, topic_id: str) -> RevisionResponse:
        count = self._notes.count_by_topic(topic_id)
        if count == 0:
            return RevisionResponse(
                summary="No notes yet for this topic.", key_points=[], note_count=0
            )
        digest = self._notes_hash(topic_id)
        key = (topic_id, digest)
        cached = self._cache_get(key)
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
        self._cache_put(key, (summary, key_points))
        return RevisionResponse(summary=summary, key_points=key_points, note_count=count)

    def invalidate(self, topic_id: str) -> None:
        """Drop any cached summary for a topic (call after note writes)."""
        for k in list(self._cache.keys()):
            if k[0] == topic_id:
                self._cache.pop(k, None)
                self._cache_order.remove(k)

    async def _generate(self, topic_id: str, digest: str) -> tuple[str, list[str]]:
        notes = self._notes.list_by_topic(topic_id)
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
