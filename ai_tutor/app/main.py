"""FastAPI application: routers, lifespan, rate limiting, OpenAPI docs."""

from __future__ import annotations

import contextlib
import json
import logging
import secrets
import sqlite3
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
from ai_tutor.app.redis_utils import get_redis_client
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
# When the set of tracked IPs exceeds this, a cheap sweep prunes all stale
# buckets on the next request. This bounds memory without O(N) work per request.
_BUCKET_SWEEP_THRESHOLD = 1000

logger = logging.getLogger("ai_tutor")


def _trusted_proxy_set(settings: Settings) -> set[str]:
    return {p.strip() for p in settings.trusted_proxies.split(",") if p.strip()}


def _get_client_ip(request: Request, settings: Settings | None = None) -> str:
    """Extract client IP; honor X-Forwarded-For only behind trusted proxies."""
    host = request.client.host if request.client else "unknown"
    if settings is None:
        return host
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded and host in _trusted_proxy_set(settings):
        return forwarded.split(",")[0].strip() or host
    return host


def _rate_limit(request: Request, settings: Settings) -> None:
    """Simple per-IP token-bucket-ish limiter with memory-leak eviction."""
    if settings.rate_limit_per_minute <= 0:
        return
    ip = _get_client_ip(request, settings)
    now = time.monotonic()
    window = 60.0
    bucket = _RATE_BUCKETS.get(ip)
    if bucket is not None:
        bucket[:] = [t for t in bucket if now - t < window]
        if not bucket:
            del _RATE_BUCKETS[ip]
            bucket = None
    # Bounded-memory sweep: only when the tracked IP set grows too large.
    if len(_RATE_BUCKETS) > _BUCKET_SWEEP_THRESHOLD:
        for key in list(_RATE_BUCKETS.keys()):
            b = _RATE_BUCKETS[key]
            b[:] = [t for t in b if now - t < window]
            if not b:
                del _RATE_BUCKETS[key]
    if bucket is None:
        _RATE_BUCKETS[ip] = [now]
        return
    if len(bucket) >= settings.rate_limit_per_minute:
        logger.warning("Rate limit exceeded", extra={"ip": ip})
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Try again shortly.")
    bucket.append(now)
    # Bounded-memory sweep: only when the tracked IP set grows too large.
    if len(_RATE_BUCKETS) > _BUCKET_SWEEP_THRESHOLD:
        for key in list(_RATE_BUCKETS.keys()):
            b = _RATE_BUCKETS[key]
            b[:] = [t for t in b if now - t < window]
            if not b:
                del _RATE_BUCKETS[key]


async def _rate_limit_async(
    request: Request, settings: Settings, redis_client
) -> None:
    """Rate limiting with Redis backend, falling back to in-memory."""
    if settings.rate_limit_per_minute <= 0:
        return

    ip = _get_client_ip(request, settings)
    window = 60.0

    # Try Redis rate limiting first
    if redis_client is not None:
        from ai_tutor.app.redis_utils import check_rate_limit

        allowed = await check_rate_limit(
            redis_client=redis_client,
            ip=ip,
            limit=settings.rate_limit_per_minute,
            window=window,
            ttl=settings.redis_rate_limit_ttl,
        )
        if not allowed:
            raise HTTPException(status_code=429, detail="Rate limit exceeded. Try again shortly.")
        return

    # Fallback to in-memory rate limiting
    _rate_limit(request, settings)


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or get_settings()
    settings.validate_secure_defaults()
    init_db(settings.db_path)

    topics = TopicRepository(db_path=settings.db_path)
    notes = NoteRepository(db_path=settings.db_path)
    tutor = TutorService(settings=settings, topics=topics, notes=notes)
    revision = RevisionService(settings=settings, notes=notes)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Initialize Redis on startup, close on shutdown."""
        if settings.has_redis:
            redis_client = await get_redis_client(settings.redis_url)
            app.state.redis_client = redis_client
            revision.set_redis_client(redis_client)
            logger.info("Redis initialized")
        else:
            app.state.redis_client = None
            revision.set_redis_client(None)
            logger.info("Redis not configured, using in-memory fallbacks")
        yield
        # Cleanup
        if hasattr(app.state, "redis_client") and app.state.redis_client is not None:
            from ai_tutor.app.redis_utils import close_redis

            await close_redis()
            logger.info("Redis closed")

    app = FastAPI(
        title="AI-Tutor",
        version="1.0.0",
        lifespan=lifespan,
    )
    # Initialize redis_client for tests (lifespan doesn't run in TestClient)
    app.state.redis_client = None
    # Restrict CORS to the configured demo origin (or open only if unset).
    allow_origins = [settings.allowed_origin] if settings.allowed_origin else ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["X-API-Key", "Content-Type"],
    )

    @app.middleware("http")
    async def _security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        return response

    # Apply API-key auth to every /api route (health stays public).
    if settings.auth_enabled:

        @app.middleware("http")
        async def _auth(request: Request, call_next):  # type: ignore[no-untyped-def]
            # Allow CORS preflight (OPTIONS) through; the CORS middleware handles
            # it and browsers send no X-API-Key on preflight.
            if request.method == "OPTIONS":
                return await call_next(request)
            if request.url.path.startswith("/api/") and not secrets.compare_digest(
                request.headers.get("X-API-Key", ""), settings.api_key
            ):
                from fastapi.responses import JSONResponse

                logger.warning(
                    "Authentication failed",
                    extra={"ip": _get_client_ip(request, settings)},
                )
                return JSONResponse(
                    status_code=401, content={"detail": "Invalid or missing API key."}
                )
            return await call_next(request)

    @app.get("/health")
    def health() -> dict[str, object]:
        return {"status": "ok", "providers": tutor._search.available_providers}

    # ---------------- Topics ----------------
    @app.post("/api/topics", response_model=Topic, status_code=201)
    async def create_topic(req: TopicCreate, request: Request) -> Topic:
        await _rate_limit_async(request, settings, app.state.redis_client)
        existing = topics.get_by_name(req.name)
        if existing:
            raise HTTPException(status_code=409, detail="Topic name already exists")
        try:
            return topics.create(req.name, req.description)
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Topic name already exists") from None

    @app.get("/api/topics", response_model=list[Topic])
    async def list_topics(
        request: Request, skip: int = 0, limit: int = 100
    ) -> list[Topic]:
        await _rate_limit_async(request, settings, app.state.redis_client)
        return topics.list(skip=skip, limit=limit)

    @app.get("/api/topics/{topic_id}", response_model=Topic)
    def get_topic(topic_id: str) -> Topic:
        topic = topics.get(topic_id)
        if not topic:
            raise HTTPException(status_code=404, detail="Topic not found")
        return topic

    @app.delete("/api/topics/{topic_id}", status_code=204)
    async def delete_topic(topic_id: str, request: Request) -> Response:
        await _rate_limit_async(request, settings, app.state.redis_client)
        if not topics.delete(topic_id):
            raise HTTPException(status_code=404, detail="Topic not found")
        return Response(status_code=204)

    # ---------------- Ask (Q&A) ----------------
    @app.post("/api/topics/{topic_id}/ask", response_model=AskResponse)
    async def ask(topic_id: str, req: AskRequest, request: Request) -> AskResponse:
        await _rate_limit_async(request, settings, app.state.redis_client)
        if not topics.get(topic_id):
            raise HTTPException(status_code=404, detail="Topic not found")
        return await tutor.ask(topic_id, req.question, req.max_sources)

    @app.post("/api/topics/{topic_id}/ask/stream")
    async def ask_stream(topic_id: str, req: AskRequest, request: Request) -> EventSourceResponse:
        await _rate_limit_async(request, settings, app.state.redis_client)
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
    async def create_note(topic_id: str, req: NoteCreate, request: Request) -> dict[str, object]:
        await _rate_limit_async(request, settings, app.state.redis_client)
        if not topics.get(topic_id):
            raise HTTPException(status_code=404, detail="Topic not found")
        note = notes.create(topic_id, req.title, req.body, req.tags)
        topics.touch(topic_id)
        await revision.invalidate(topic_id)
        return note.model_dump()

    @app.get("/api/topics/{topic_id}/notes", response_model=list[dict[str, object]])
    async def list_notes(
        topic_id: str,
        request: Request,
        q: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[dict[str, object]]:
        await _rate_limit_async(request, settings, app.state.redis_client)
        if not topics.get(topic_id):
            raise HTTPException(status_code=404, detail="Topic not found")
        if q is not None and not is_safe_fts(q):
            raise HTTPException(status_code=422, detail="Invalid search query syntax.")
        result = (
            notes.search(topic_id, q, limit)
            if q
            else notes.list_by_topic(topic_id, skip=skip, limit=limit)
        )
        return [n.model_dump() for n in result]

    @app.put("/api/notes/{note_id}", response_model=dict)
    async def update_note(note_id: str, req: NoteUpdate, request: Request) -> dict[str, object]:
        await _rate_limit_async(request, settings, app.state.redis_client)
        note = notes.update(note_id, req.title, req.body, req.tags)
        if not note:
            raise HTTPException(status_code=404, detail="Note not found")
        topics.touch(note.topic_id)
        await revision.invalidate(note.topic_id)
        return note.model_dump()

    @app.delete("/api/notes/{note_id}", status_code=204)
    async def delete_note(note_id: str, request: Request) -> Response:
        await _rate_limit_async(request, settings, app.state.redis_client)
        note = notes.get(note_id)
        if not note:
            raise HTTPException(status_code=404, detail="Note not found")
        notes.delete(note_id)
        topics.touch(note.topic_id)
        await revision.invalidate(note.topic_id)
        return Response(status_code=204)

    # ---------------- Revision ----------------
    @app.get("/api/topics/{topic_id}/revision", response_model=RevisionResponse)
    async def revision_view(topic_id: str, request: Request) -> RevisionResponse:
        await _rate_limit_async(request, settings, app.state.redis_client)
        if not topics.get(topic_id):
            raise HTTPException(status_code=404, detail="Topic not found")
        return await revision.summarize(topic_id)

    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run("ai_tutor.app.main:app", host="0.0.0.0", port=8000, reload=True)
