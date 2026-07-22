"""Pydantic schemas for API and internal data models."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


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
class TopicCreate(BaseModel):
    """Request body for creating a topic. Server generates id/timestamps."""

    name: str = Field(min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("Name cannot be blank")
        return stripped


class TopicUpdate(BaseModel):
    """Request body for updating a topic's metadata."""

    description: Optional[str] = Field(default=None, max_length=2000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    max_sources: Optional[int] = Field(default=None, ge=1, le=20)


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20000)
    tags: List[str] = Field(default_factory=list, max_length=50)


class NoteUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    body: Optional[str] = Field(default=None, min_length=1, max_length=20000)
    tags: Optional[List[str]] = Field(default=None, max_length=50)


# ----------------------------- API responses -----------------------------
class AskResponse(BaseModel):
    answer: str
    sources: List[SearchResult] = Field(default_factory=list)
    used_web: bool = False


class RevisionResponse(BaseModel):
    summary: str
    key_points: List[str] = Field(default_factory=list)
    note_count: int = 0
