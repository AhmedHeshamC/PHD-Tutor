# AI-Tutor

> A web-grounded, note-taking study companion for PhD students. It makes **first-reads** faster and **pre-exam revision** instant.

AI-Tutor combines web-grounded Q&A (OpenAI **GPT-5.6**) with **per-topic note storage** and a fast **revision view**, so knowledge compounds instead of evaporating after each chat.

- **Search:** Google, Bing, and NCBI/PubMed (pluggable Strategy providers, concurrent fan-out).
- **Stack:** FastAPI (backend, streaming) + Streamlit (frontend) + SQLite (WAL + FTS5).
- **Quality:** Strict TDD, `ruff` + `mypy` (strict), pre-commit hooks, design patterns, performance-focused.
- **Hosted demo:** public URL, runs on our OpenAI key (injected via environment). Search providers degrade gracefully if keys are absent.

> Requirements & design: [`docs/BRD.md`](docs/BRD.md), [`docs/PRD.md`](docs/PRD.md), [`docs/SSR.md`](docs/SSR.md).

---

## How it works (core loop)

1. **Create a topic** → an isolated note store is created in SQLite.
2. **Ask a question** → the orchestrator fans out to Google/Bing/PubMed concurrently, ranks results (min-heap top-k + dedup), and GPT-5.6 returns a cited, grounded answer (streamed token-by-token).
3. **Save notes** → per-topic, full-text searchable (FTS5).
4. **Revise** → one click produces a condensed summary + key points (LRU-cached until notes change).

```
Streamlit UI ──HTTP/SSE──▶ FastAPI ──▶ Search Orchestrator (Google/Bing/PubMed)
                                  └──▶ GPT-5.6 (OpenAI)  └──▶ SQLite (WAL + FTS5)
```

---

## Codex + GPT-5.6 Collaboration

This project was built with **Codex (GPT-5.6)** during the hackathon submission period, following a strict TDD workflow (red → green → refactor) with a local commit after every task.

- **Where Codex accelerated the workflow:**
  - Scaffolded the full FastAPI + Streamlit + SQLite layout and `pyproject.toml`/pre-commit config in minutes.
  - Generated the TDD test suites (unit + integration) alongside every module, catching real bugs (e.g., a `contextmanager` decorator omission, a 3.9-incompatible `X | None` annotation breaking pydantic, and an LRU-cache-on-coroutine reuse error).
  - Implemented the concurrent search orchestrator (asyncio fan-out + semaphore), the min-heap top-k ranking, and the streaming GPT-5.6 client.
- **Key product / engineering / design decisions (made with Codex):**
  - **Patterns:** Strategy (per-provider search), Facade (`TutorService`), Repository (persistence), Builder (prompt assembly), LRU cache (revision summaries).
  - **Zero-dependency persistence:** SQLite WAL + FTS5 — self-contained, so judges run it without external services.
  - **Low latency:** concurrent provider calls, SSE streaming for first-token-fast answers, indexed PKs (note ops target p95 < 50 ms), cached revision summaries invalidated on write.
  - **Graceful degradation:** NCBI E-utilities need no key, so the demo works even without Google/Bing keys; missing providers are skipped automatically.
  - **Safety:** per-IP rate limiting protects the shared OpenAI key on the hosted demo.
- **GPT-5.6 contribution:** powers the tutor's grounded answers and revision summaries via the OpenAI API.

**Codex session ID:** _(paste the `/feedback` session ID where core functionality was built — required for judging)_

---

## Quickstart (local)

Reproducible, pinned installs use the committed lockfiles (no guessing versions, works offline once wheels are cached):

```bash
make install        # pinned runtime deps from requirements.lock.txt + editable pkg
make install-dev    # + dev/quality tools from requirements-dev.lock.txt
# or manually:
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.lock.txt && pip install -e .
pip install -r requirements-dev.lock.txt
```

Then:

```bash
pre-commit install
cp .env.example .env        # add OPENAI_API_KEY (and optional search keys)
pytest                      # strict TDD suite (89 tests)
./run.sh                    # starts API :8000 + UI :8501
```

> Note: `run.sh` prefers `requirements.lock.txt` when present, falling back to `pip install -e ".[dev]"`.
> Regenerate lockfiles after changing `pyproject.toml` deps with `make lock`.

## Hosted demo

A public instance runs with our OpenAI key (env-injected, never in repo). It is reachable at the demo URL provided in the submission. Search providers degrade gracefully if keys are absent.

## API surface

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/topics` | Create topic |
| GET | `/api/topics` | List topics |
| GET | `/api/topics/{id}` | Get topic |
| DELETE | `/api/topics/{id}` | Delete topic |
| POST | `/api/topics/{id}/ask` | Web-grounded Q&A (cited) |
| POST | `/api/topics/{id}/ask/stream` | Streaming Q&A (SSE) |
| POST | `/api/topics/{id}/notes` | Create note |
| GET | `/api/topics/{id}/notes` | List / full-text search notes |
| PUT | `/api/notes/{id}` | Update note |
| DELETE | `/api/notes/{id}` | Delete note |
| GET | `/api/topics/{id}/revision` | Revision summary (cached) |

## Security notes (hosted demo)

- **API key gate:** when `API_KEY` is set in the environment, every `/api/*` route requires the header `X-API-Key: <API_KEY>`. `/health` stays public. This prevents anonymous reads/writes/deletes on the shared demo.
- **CORS:** restricted to `ALLOWED_ORIGIN` (defaults to open only if unset — set it for the demo).
- **Rate limiting:** per-IP throttle protects the shared OpenAI key.
- **Safe search input:** note-search text is sanitized/escaped before FTS5 `MATCH`; invalid syntax returns `422`, never a 500.
- **Graceful degradation:** NCBI E-utilities need no key; missing Google/Bing keys are skipped automatically.

## Known limitations / prior review fixes

A GPT-5.6 review flagged five issues; all are fixed with regression tests:
1. No auth / open CORS → API-key gate + restricted CORS.
2. `top_k` collapsed equal scores → stable heap key `(score, index)`.
3. `create_app` ignored configured `db_path` → explicit `db_path` threaded through connection + repositories.
4. Malformed FTS query → 500 → safe query builder + `422`.
5. Failed revision-LLM future cached indefinitely → cache stores results; failures evicted so retries succeed.

A second GPT-5.6 review flagged five more issues; all fixed with regression tests:
1. UI couldn't use the API-key gate → UI sends `X-API-Key` from `api_key` (not the OpenAI key); `create_topic` uses `name` not `id`.
2. Permissive contracts → dedicated `TopicCreate` schema; bounded/validated question/note/tag/source sizes.
3. Revision cache didn't coalesce concurrent requests → in-flight task dedupe (1 LLM call); failed tasks evicted.
4. Rate limiting incomplete → DELETE routes now limited; process-local limitation documented.
5. Streaming endpoint omitted sources → `/ask/stream` emits a `sources` SSE event before tokens.

A third GPT-5.6 review flagged five more issues; all fixed with regression tests:
1. UI auth incomplete → `X-API-Key` now sent on list/update/delete notes and revision (not just topics/ask/create).
2. CORS preflight blocked by auth → auth middleware skips `OPTIONS` preflight.
3. Streaming searched twice → `ask_stream_with_sources` searches once; displayed sources match citations.
4. Not reproducible offline → committed pinned `requirements.lock.txt` + `requirements-dev.lock.txt`, `Makefile`, `run.sh` uses lockfile.
5. Insecure defaults → `API_KEY` without `ALLOWED_ORIGIN` fails fast on startup (secure-by-default).

## License

MIT
