"""Revision service: condensed topic summary with LRU caching."""

from __future__ import annotations

import asyncio
import hashlib
from functools import lru_cache
from typing import Optional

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
        # LRU cache keyed by (topic_id, notes_hash); bounded to limit memory.
        self._cache = lru_cache(maxsize=128)(self._generate_sync)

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
        summary, key_points = await self._cache(topic_id, digest)
        return RevisionResponse(summary=summary, key_points=key_points, note_count=count)

    def invalidate(self, topic_id: str) -> None:
        """Drop any cached summary for a topic (call after note writes)."""
        self._cache.cache_clear()

    def _generate_sync(self, topic_id: str, digest: str) -> asyncio.Future[tuple[str, list[str]]]:
        """Cached coroutine factory; each call returns a fresh awaitable."""
        return asyncio.ensure_future(self._generate(topic_id, digest))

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
