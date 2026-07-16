# Product Requirements Document (PRD) — AI-Tutor

**Version:** 1.0
**Date:** 2026-07-16
**Status:** Draft for approval
**Linked docs:** BRD.md, SSR.md

---

## 1. Product Overview

AI-Tutor is a web application for PhD students that turns scattered study effort into a durable, per-topic knowledge base. It answers questions with web-grounded, cited responses (GPT-5.6) and stores notes in isolated per-topic stores, then offers a fast revision surface before exams.

**One-liner:** *A web-grounded, note-taking study companion that makes first-reads faster and revision instant.*

---

## 2. Target Users

- **Primary:** PhD students doing literature review, method orientation, and exam prep.
- **Secondary (demo/judges):** Anyone evaluating AI-for-education tooling.

**User story (core loop):**
> As a PhD student, I want to create a topic, ask grounded questions, and save notes so that I can revisit and revise them quickly before exams.

---

## 3. User Flows

### Flow A — First-read (primary)
1. Create topic (e.g., "Causal Inference").
2. Ask: "What is the difference between IV and RDD?"
3. AI-Tutor searches Google/Bing/PubMed, returns a GPT-5.6 answer with citations.
4. User saves a distilled note to the topic.
5. User repeats; notes accumulate.

### Flow B — Revision (primary)
1. Open topic.
2. Open Revision View → condensed summary + list of key notes (sorted by recency/relevance).
3. User scans in < 2 minutes.

### Flow C — Note management
1. List notes (full-text search).
2. Edit / delete a note.

---

## 4. Feature Specifications

### F-1 Topic Management
- **Create:** name + optional description. Isolated note store (SQLite table keyed by topic_id).
- **List / Open / Delete** topics.
- **Data model:** `Topic(id, name, description, created_at, updated_at)`.

### F-2 Web-Grounded Q&A
- **Input:** question + topic context.
- **Process:**
  1. Query search providers (Google, Bing, NCBI-PubMed) in parallel.
  2. Rank/merge results (dedup by URL, score by relevance).
  3. Build a grounded prompt with top-k snippets.
  4. Call GPT-5.6 (streaming) for answer + inline citations.
- **Output:** answer text + source list (title, URL, snippet).
- **Design pattern:** Strategy (per-provider search) + Facade (search orchestrator) + Builder (prompt assembly).

### F-3 Notes
- **CRUD:** create, read, update, delete.
- **Search:** full-text via SQLite FTS5.
- **Data model:** `Note(id, topic_id, title, body, tags, created_at, updated_at)`.
- **Design pattern:** Repository pattern for persistence.

### F-4 Revision View
- **Input:** topic_id.
- **Process:** aggregate notes → prompt GPT-5.6 for a concise summary + 3–5 key points.
- **Cache:** summary cached until notes change (invalidation on write).

### F-5 Hosted Demo
- Public URL, our OpenAI key from env, light rate limiting, graceful search degradation.

---

## 5. API Surface (FastAPI)

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/topics` | Create topic |
| GET | `/api/topics` | List topics |
| GET | `/api/topics/{id}` | Get topic |
| DELETE | `/api/topics/{id}` | Delete topic |
| POST | `/api/topics/{id}/ask` | Web-grounded Q&A (streaming) |
| POST | `/api/topics/{id}/notes` | Create note |
| GET | `/api/topics/{id}/notes` | List/search notes |
| PUT | `/api/notes/{id}` | Update note |
| DELETE | `/api/notes/{id}` | Delete note |
| GET | `/api/topics/{id}/revision` | Revision summary (cached) |

---

## 6. UI (Streamlit)

- **Sidebar:** topic selector + create.
- **Tab 1 — Ask:** question box, streaming answer, source cards.
- **Tab 2 — Notes:** create/edit/list/search notes.
- **Tab 3 — Revise:** one-click condensed summary + key notes.

---

## 7. Performance & Quality Plan

- **TDD:** Red-Green-Refactor; business logic 100% covered.
- **Lint/Format:** `ruff` (lint + format), `mypy` (strict types).
- **Pre-commit:** ruff, mypy, trailing-whitespace, end-of-file, large-file check.
- **Algorithms/DSA:** parallel async search fan-out; merge sort / heap-based top-k result ranking; FTS5 index for note search; LRU cache for revision summaries.
- **Latency:** streaming GPT-5.6; concurrent provider calls; connection pooling for SQLite (WAL mode); cached revision summaries.

---

## 8. Success Metrics

- Demo answers a question with ≥ 2 distinct cited sources.
- Note ops p95 < 50 ms.
- Test coverage of business logic = 100%.
- Pre-commit clean on every commit.

---

## 9. Open Questions

- Q1: Do we need Google/Bing API keys, or use a keyless approach (NCBI E-utilities + scraping/serp fallback)? → Decide based on key availability.
- Q2: Single shared demo key rate-limit guardrails (per-IP throttle).
- Q3: Should revision summary be auto-generated or on-demand only? → On-demand + cache (v1).
