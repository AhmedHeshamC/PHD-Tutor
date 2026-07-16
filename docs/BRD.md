# Business Requirements Document (BRD) — AI-Tutor

**Version:** 1.0
**Date:** 2026-07-16
**Status:** Draft for approval
**Author:** Product Owner (PhD student) + Codex (GPT-5.6 assisted)

---

## 1. Purpose & Background

PhD students repeatedly face two high-friction study moments:

1. **First-reads** — orienting in an unfamiliar paper, method, or field with no prior mental model.
2. **Pre-exam revision** — quickly re-absorbing accumulated knowledge across many topics.

Generic chatbots are ephemeral: they answer once and forget. They do not help a student *accumulate* and *revisit* understanding over a multi-year degree.

**AI-Tutor** is a web companion that combines (a) web-grounded Q&A, (b) per-topic note storage, and (c) fast revision surfaces, so knowledge compounds instead of evaporating.

---

## 2. Business Objectives

| # | Objective | Success Measure |
|---|-----------|-----------------|
| BO-1 | Reduce time-to-orient on a new topic | User reaches a usable summary + saved notes in < 5 min |
| BO-2 | Make revision faster than re-reading | Topic notes retrievable in < 1 s; revision view renders instantly |
| BO-3 | Keep knowledge durable & organized | Every topic has its own isolated note store |
| BO-4 | Be judge- and user-testable with zero rebuild | Hosted demo reachable via URL; runs on our OpenAI key |
| BO-5 | Demonstrate Codex + GPT-5.6 collaboration | Clear README + Codex session evidence |

---

## 3. Stakeholders

| Stakeholder | Interest |
|-------------|----------|
| PhD students (primary users) | Fast, grounded, organized study help |
| Judges (Devpost / OpenAI) | Working demo, clean code, clear Codex story |
| Product Owner | Validates scope and acceptance |
| Codex (GPT-5.6) | Builds implementation; co-author of architecture |

---

## 4. Scope

### In Scope (v1)
- Web app: FastAPI backend + Streamlit frontend.
- Topic creation and management (one isolated note store per topic).
- Web-grounded Q&A using OpenAI GPT-5.6, with sources from Google, Bing, and NCBI/PubMed.
- Per-topic note creation, edit, list, and search.
- Revision view: condensed topic summary + key notes.
- SQLite persistence (local, self-contained).
- Hosted demo instance using our OpenAI API key.
- Strict TDD, linting (ruff/flake8), pre-commit hooks, design patterns, performance optimization.

### Out of Scope (v1)
- Multi-user auth / accounts (single shared demo key; optional later).
- PDF / paper ingestion pipelines (manual paste only for v1).
- Mobile-native app.
- Fine-tuning or RAG over private corpora (web-grounded only for v1).
- Billing / monetization.

---

## 5. Functional Requirements (Summary)

| ID | Requirement |
|----|-------------|
| FR-1 | User can create a topic; system creates an isolated note store. |
| FR-2 | User can ask a question within a topic; system returns a GPT-5.6 answer grounded in web search results. |
| FR-3 | System cites sources (Google / Bing / NCBI-PubMed) with the answer. |
| FR-4 | User can save a note to a topic; notes persist in SQLite. |
| FR-5 | User can list, edit, delete, and full-text search notes within a topic. |
| FR-6 | User can open a revision view that summarizes the topic and surfaces key notes. |
| FR-7 | Hosted demo is reachable at a public URL and uses our OpenAI key via env config. |

---

## 6. Non-Functional Requirements

| ID | Requirement |
|----|-------------|
| NFR-1 (Perf) | Note retrieval < 50 ms p95; topic list < 100 ms. |
| NFR-2 (Latency) | Q&A round-trip minimized via streaming + cached search where possible. |
| NFR-3 (Quality) | 100% of business logic covered by unit tests (strict TDD). |
| NFR-4 (Style) | Linting enforced via pre-commit; zero lint errors on CI. |
| NFR-5 (Security) | API key never committed; served only from env on hosted instance. |
| NFR-6 (Portability) | Runs locally with `pip install -e .` + `.env`, and on hosted demo. |

---

## 7. Assumptions & Constraints

- **ASS-1:** We hold a valid OpenAI API key authorized for GPT-5.6 usage.
- **ASS-2:** Google/Bing/NCBI search access is available (API keys or programmatic endpoints); NCBI-PubMed has a public E-utilities API with usage policies we will honor (polite rate limits, identifying User-Agent).
- **CON-1:** Hosted demo shares one key; rate limits must be guarded.
- **CON-2:** Built entirely within Codex during the submission period (evidence required).

---

## 8. Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| Search API keys unavailable | Blocks grounding | Support NCBI public E-utilities (no key) + graceful degradation |
| OpenAI latency spikes | Poor demo | Streaming responses + cached topic context |
| Demo key abuse | Cost / ToS | Light rate limiting + read-only-ish demo guardrails |
| Scope creep | Miss deadline | Strict v1 scope; out-of-scope list enforced |

---

## 9. Acceptance Criteria

1. Hosted demo URL loads and answers a topic question with cited sources.
2. A note can be created, listed, edited, searched, and deleted per topic.
3. Revision view renders a condensed summary.
4. `pytest` passes with full coverage of business logic.
5. `pre-commit run --all-files` is clean.
6. README documents Codex + GPT-5.6 collaboration with session ID.
