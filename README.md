# AI-Tutor

> A web-grounded, note-taking study companion for PhD students. It makes **first-reads** faster and **pre-exam revision** instant.

AI-Tutor combines web-grounded Q&A (OpenAI **GPT-5.6**) with **per-topic note storage** and a fast **revision view**, so knowledge compounds instead of evaporating after each chat.

- **Search:** Google, Bing, and NCBI/PubMed (pluggable Strategy providers, concurrent fan-out).
- **Stack:** FastAPI (backend, streaming) + Streamlit (frontend) + SQLite (WAL + FTS5).
- **Quality:** Strict TDD, `ruff` + `mypy` (strict), pre-commit hooks, design patterns, performance-focused.

> Full requirements: see [`docs/BRD.md`](docs/BRD.md), [`docs/PRD.md`](docs/PRD.md), [`docs/SSR.md`](docs/SSR.md).

---

## Codex + GPT-5.6 Collaboration

This project was built with **Codex (GPT-5.6)** during the hackathon submission period.

- **Where Codex accelerated workflow:** scaffolding the FastAPI/Streamlit layout, generating the TDD test suites, implementing the concurrent search orchestrator and ranking algorithms, and wiring the GPT-5.6 streaming client.
- **Key product/engineering decisions:** choosing the Strategy + Facade + Repository patterns; using SQLite WAL + FTS5 for zero-dependency, self-contained persistence; selecting a min-heap top-k ranking for low-latency result merging; and designing graceful search degradation so the demo runs even without Google/Bing keys.
- **GPT-5.6 contribution:** powers the tutor's grounded answers and revision summaries via the OpenAI API.

**Codex session ID:** _(to be filled from the `/feedback` session where core functionality was built)_

---

## Quickstart (local)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pre-commit install
cp .env.example .env   # add OPENAI_API_KEY (and optional search keys)
pytest                 # strict TDD suite
uvicorn ai_tutor.app.main:app --reload   # API on :8000
streamlit run ai_tutor/ui/app.py         # UI on :8501
```

## Hosted demo

A public demo instance runs with our OpenAI key (injected via environment). Search providers degrade gracefully if keys are absent.

## License

MIT
