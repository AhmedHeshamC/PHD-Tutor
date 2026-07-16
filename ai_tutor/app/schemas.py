"""Pydantic schemas for API and internal data models."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from pydantic import BaseModel, Field


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ----------------------------- Entities -----------------------------
class Topic(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class Note(BaseModel):
    id: str
    topic_id: str
    title: str
    body: str
    tags: List[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


# ----------------------------- Search -----------------------------
class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str = ""
    source: str  # provider name: google | bing | pubmed
    score: float = 0.0


# ----------------------------- API requests -----------------------------
class AskRequest(BaseModel):
    question: str
    max_sources: Optional[int] = None


class NoteCreate(BaseModel):
    title: str
    body: str
    tags: List[str] = Field(default_factory=list)


class NoteUpdate(BaseModel):
    title: Optional[str] = None
    body: Optional[str] = None
    tags: Optional[List[str]] = None


# ----------------------------- API responses -----------------------------
class AskResponse(BaseModel):
    answer: str
    sources: List[SearchResult] = Field(default_factory=list)
    used_web: bool = False


class RevisionResponse(BaseModel):
    summary: str
    key_points: List[str] = Field(default_factory=list)
    note_count: int = 0
