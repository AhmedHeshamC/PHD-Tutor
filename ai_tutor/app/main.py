"""FastAPI application: routers, lifespan, rate limiting, OpenAPI docs."""

from __future__ import annotations

import json
import time
from collections import defaultdict
from typing import AsyncIterator, Optional, cast

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sse_starlette.sse import EventSourceResponse

from ai_tutor.app.config import Settings, get_settings
from ai_tutor.app.db.connection import init_db
from ai_tutor.app.db.repositories import NoteRepository, TopicRepository
from ai_tutor.app.db.search_util import is_safe_fts
from ai_tutor.app.schemas import (
    AskRequest,
    AskResponse,
    NoteCreate,
    NoteUpdate,
    RevisionResponse,
    Topic,
    TopicCreate,
)
from ai_tutor.app.services.revision import RevisionService
from ai_tutor.app.services.tutor import TutorService

_RATE_BUCKETS: dict[str, list[float]] = defaultdict(list)


def _rate_limit(request: Request, settings: Settings) -> None:
    """Simple per-IP token-bucket-ish limiter to protect the shared key."""
    if settings.rate_limit_per_minute <= 0:
        return
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    window = 60.0
    bucket = _RATE_BUCKETS[ip]
    bucket[:] = [t for t in bucket if now - t < window]
    if len(bucket) >= settings.rate_limit_per_minute:
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Try again shortly.")
    bucket.append(now)


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or get_settings()
    settings.validate_secure_defaults()
    init_db(settings.db_path)

    topics = TopicRepository(db_path=settings.db_path)
    notes = NoteRepository(db_path=settings.db_path)
    tutor = TutorService(settings=settings, topics=topics, notes=notes)
    revision = RevisionService(settings=settings, notes=notes)

    app = FastAPI(title="AI-Tutor", version="1.0.0")
    # Restrict CORS to the configured demo origin (or open only if unset).
    allow_origins = [settings.allowed_origin] if settings.allowed_origin else ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["X-API-Key", "Content-Type"],
    )

    # Apply API-key auth to every /api route (health stays public).
    if settings.auth_enabled:

        @app.middleware("http")
        async def _auth(request: Request, call_next):  # type: ignore[no-untyped-def]
            # Allow CORS preflight (OPTIONS) through; the CORS middleware handles
            # it and browsers send no X-API-Key on preflight.
            if request.method == "OPTIONS":
                return await call_next(request)
            if (
                request.url.path.startswith("/api/")
                and request.headers.get("X-API-Key") != settings.api_key
            ):
                from fastapi.responses import JSONResponse

                return JSONResponse(
                    status_code=401, content={"detail": "Invalid or missing API key."}
                )
            return await call_next(request)

    @app.get("/health")
    def health() -> dict[str, object]:
        return {"status": "ok", "providers": tutor._search.available_providers}

    # ---------------- Topics ----------------
    @app.post("/api/topics", response_model=Topic, status_code=201)
    def create_topic(req: TopicCreate, request: Request) -> Topic:
        _rate_limit(request, settings)
        existing = topics.get_by_name(req.name)
        if existing:
            raise HTTPException(status_code=409, detail="Topic name already exists")
        return topics.create(req.name, req.description)

    @app.get("/api/topics", response_model=list[Topic])
    def list_topics() -> list[Topic]:
        return topics.list()

    @app.get("/api/topics/{topic_id}", response_model=Topic)
    def get_topic(topic_id: str) -> Topic:
        topic = topics.get(topic_id)
        if not topic:
            raise HTTPException(status_code=404, detail="Topic not found")
        return topic

    @app.delete("/api/topics/{topic_id}", status_code=204)
    def delete_topic(topic_id: str, request: Request) -> Response:
        _rate_limit(request, settings)
        if not topics.delete(topic_id):
            raise HTTPException(status_code=404, detail="Topic not found")
        return Response(status_code=204)

    # ---------------- Ask (Q&A) ----------------
    @app.post("/api/topics/{topic_id}/ask", response_model=AskResponse)
    async def ask(topic_id: str, req: AskRequest, request: Request) -> AskResponse:
        _rate_limit(request, settings)
        if not topics.get(topic_id):
            raise HTTPException(status_code=404, detail="Topic not found")
        return await tutor.ask(topic_id, req.question, req.max_sources)

    @app.post("/api/topics/{topic_id}/ask/stream")
    async def ask_stream(topic_id: str, req: AskRequest, request: Request) -> EventSourceResponse:
        _rate_limit(request, settings)
        if not topics.get(topic_id):
            raise HTTPException(status_code=404, detail="Topic not found")

        async def event_gen() -> AsyncIterator[dict[str, str]]:
            # Single search: sources + tokens come from one TutorService call,
            # so the displayed sources match what the model cites (no double search).
            async for kind, payload in tutor.ask_stream_with_sources(
                topic_id, req.question, req.max_sources
            ):
                if kind == "sources":
                    srcs = cast(list[dict[str, object]], payload)
                    yield {
                        "event": "sources",
                        "data": json.dumps([dict(s) for s in srcs]),
                    }
                else:
                    yield {"event": "token", "data": str(payload)}

        return EventSourceResponse(event_gen())

    # ---------------- Notes ----------------
    @app.post("/api/topics/{topic_id}/notes", response_model=dict, status_code=201)
    def create_note(topic_id: str, req: NoteCreate, request: Request) -> dict[str, object]:
        _rate_limit(request, settings)
        if not topics.get(topic_id):
            raise HTTPException(status_code=404, detail="Topic not found")
        note = notes.create(topic_id, req.title, req.body, req.tags)
        revision.invalidate(topic_id)
        return note.model_dump()

    @app.get("/api/topics/{topic_id}/notes", response_model=list[dict[str, object]])
    def list_notes(topic_id: str, q: Optional[str] = None) -> list[dict[str, object]]:
        if not topics.get(topic_id):
            raise HTTPException(status_code=404, detail="Topic not found")
        if q is not None and not is_safe_fts(q):
            raise HTTPException(status_code=422, detail="Invalid search query syntax.")
        result = notes.search(topic_id, q) if q else notes.list_by_topic(topic_id)
        return [n.model_dump() for n in result]

    @app.put("/api/notes/{note_id}", response_model=dict)
    def update_note(note_id: str, req: NoteUpdate, request: Request) -> dict[str, object]:
        _rate_limit(request, settings)
        note = notes.update(note_id, req.title, req.body, req.tags)
        if not note:
            raise HTTPException(status_code=404, detail="Note not found")
        revision.invalidate(note.topic_id)
        return note.model_dump()

    @app.delete("/api/notes/{note_id}", status_code=204)
    def delete_note(note_id: str, request: Request) -> Response:
        _rate_limit(request, settings)
        note = notes.get(note_id)
        if not note:
            raise HTTPException(status_code=404, detail="Note not found")
        notes.delete(note_id)
        revision.invalidate(note.topic_id)
        return Response(status_code=204)

    # ---------------- Revision ----------------
    @app.get("/api/topics/{topic_id}/revision", response_model=RevisionResponse)
    async def revision_view(topic_id: str, request: Request) -> RevisionResponse:
        _rate_limit(request, settings)
        if not topics.get(topic_id):
            raise HTTPException(status_code=404, detail="Topic not found")
        return await revision.summarize(topic_id)

    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run("ai_tutor.app.main:app", host="0.0.0.0", port=8000, reload=True)
