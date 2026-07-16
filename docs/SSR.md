# System & Software Requirements (SSR) — AI-Tutor

**Version:** 1.0
**Date:** 2026-07-16
**Status:** Draft for approval
**Linked docs:** BRD.md, PRD.md

---

## 1. Architecture Overview

```
┌──────────────┐      HTTP/WS       ┌────────────────────┐
│  Streamlit   │ ─────────────────▶ │     FastAPI        │
│   (Frontend) │ ◀───────────────── │     (Backend)      │
└──────────────┘   JSON / SSE       └─────────┬──────────┘
                                              │
                       ┌──────────────────────┼──────────────────────┐
                       ▼                      ▼                      ▼
                 ┌───────────┐        ┌──────────────┐       ┌──────────────┐
                 │ Search    │        │  GPT-5.6     │       │   SQLite     │
                 │ Orchestr. │        │  (OpenAI)    │       │  (WAL + FTS5)│
                 │ (Strategy)│        │              │       │              │
                 └─────┬─────┘        └──────────────┘       └──────────────┘
        ┌──────────────┼───────────────┐
        ▼              ▼               ▼
   Google/Bing    NCBI-PubMed     (extensible)
```

- **Frontend:** Streamlit (rapid UI, demo-friendly).
- **Backend:** FastAPI (async, streaming SSE for Q&A).
- **LLM:** OpenAI GPT-5.6 via official SDK (env key).
- **Search:** Pluggable Strategy providers (Google, Bing, NCBI E-utilities).
- **Persistence:** SQLite (WAL mode) with FTS5 for note search.

---

## 2. Technology Stack

| Layer | Choice | Rationale |
|-------|--------|-----------|
| Language | Python 3.11+ | FastAPI/Streamlit ecosystem |
| Backend | FastAPI + Uvicorn | Async, streaming, OpenAPI docs |
| Frontend | Streamlit | Low-code demo UI |
| LLM | openai (GPT-5.6) | Required by rules |
| Search | httpx (async) | Concurrent provider calls |
| DB | sqlite3 (stdlib) + FTS5 | Zero-dependency, self-contained |
| Tests | pytest | Strict TDD |
| Lint/Type | ruff, mypy | Quality gates |
| Hooks | pre-commit | Enforce quality pre-commit |
| Config | pydantic-settings | Env-based config |

---

## 3. Module / Package Design

```
ai_tutor/
├── app/
│   ├── main.py            # FastAPI app + routers
│   ├── config.py          # pydantic-settings (env)
│   ├── db/
│   │   ├── connection.py  # SQLite WAL pool
│   │   └── repositories.py# Repository pattern (Topic, Note)
│   ├── search/
│   │   ├── base.py        # SearchProvider (Strategy interface)
│   │   ├── google.py      # Google provider
│   │   ├── bing.py        # Bing provider
│   │   ├── pubmed.py      # NCBI E-utilities provider
│   │   └── orchestrator.py# Fan-out + merge/top-k (heap)
│   ├── llm/
│   │   └── client.py      # GPT-5.6 wrapper (streaming)
│   ├── services/
│   │   ├── tutor.py       # Q&A use case (Facade)
│   │   └── revision.py    # Summary + LRU cache
│   └── schemas.py         # pydantic models
├── ui/
│   └── app.py             # Streamlit frontend
└── tests/
    ├── unit/              # 100% business-logic coverage
    └── integration/       # API + search (mocked)
```

**Design patterns used:**
- **Strategy** — per-provider search.
- **Facade** — `tutor.py` orchestrates search + LLM + persistence.
- **Repository** — persistence abstraction.
- **Builder** — prompt assembly.
- **Cache (LRU)** — revision summaries.

---

## 4. Data Model (SQLite)

```sql
PRAGMA journal_mode=WAL;

CREATE TABLE topics (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    description TEXT,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);

CREATE TABLE notes (
    id         TEXT PRIMARY KEY,
    topic_id   TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,
    tags       TEXT,            -- comma-separated
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX idx_notes_topic ON notes(topic_id);

-- Full-text search over notes
CREATE VIRTUAL TABLE notes_fts USING fts5(title, body, content='notes', content_rowid='rowid');
```

---

## 5. Algorithms & DSA

| Concern | Approach |
|---------|----------|
| Concurrent search | `asyncio.gather` fan-out across providers (bounded by semaphore) |
| Result ranking | Score by source weight + recency; select top-k via min-heap (O(n log k)) |
| Dedup | Hash set on normalized URL |
| Note search | FTS5 inverted index (sub-linear query) |
| Revision cache | LRU (OrderedDict / `functools.lru_cache`) keyed by topic + notes hash |
| ID generation | UUID4 / nanoid (collision-free, no central seq) |

---

## 6. Performance & Latency Plan

- **NFR-1:** Note retrieval p95 < 50 ms (indexed PK + topic index).
- **NFR-2:** Q&A streaming via SSE; providers called concurrently; first token returned ASAP.
- **SQLite:** WAL mode + single writer; read concurrency.
- **Caching:** revision summaries invalidated on note write.
- **Connection reuse:** `httpx.AsyncClient` singleton; SQLite `check_same_thread=False` with lock.

---

## 7. Security & Config

- OpenAI key + search keys from env only (`.env`, git-ignored).
- Hosted demo: key injected via platform env; never in repo.
- Input validation via pydantic.
- Light rate limiting (per-IP) on `/ask` to protect shared key.
- NCBI E-utilities: set identifying `User-Agent`, honor rate guidance.

---

## 8. Testing & Quality Gates

- **TDD:** write failing test → implement → refactor.
- **Coverage:** 100% of `services/`, `search/`, `db/`, `llm/` business logic.
- **Pre-commit:** ruff (lint+format), mypy (strict), EOF/whitespace, no large files.
- **CI (optional):** GitHub Actions runs pytest + pre-commit on push.

---

## 9. Deployment (Hosted Demo)

- **Option A (recommended):** Streamlit Community Cloud or a small VM running `uvicorn` + `streamlit run`, behind a public URL.
- Env: `OPENAI_API_KEY`, `GOOGLE_API_KEY` (opt), `BING_API_KEY` (opt), `NCBI_TOOL_EMAIL`.
- Graceful degradation: if a search provider key is missing, skip it; if all missing, answer from GPT-5.6 knowledge with a "no web sources" notice.

---

## 10. Acceptance / Verification Mapping

| BRD AC | SSR implementation |
|--------|--------------------|
| Demo answers w/ citations | F-2 + search orchestrator + GPT-5.6 |
| Note CRUD + search | F-3 + FTS5 |
| Revision view | F-4 + LRU cache |
| pytest passes | §8 testing plan |
| pre-commit clean | §8 quality gates |
| README Codex story | docs + README |
