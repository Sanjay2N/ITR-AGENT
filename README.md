# ITR Agent

AI-powered Indian ITR filing assistant. Guides users through document collection,
extraction, classification, regime comparison, form selection, deterministic tax
computation, validation, and filing-ready summaries.

**This project never files returns and is for educational/assistive use.**
Tax rules encoded are for AY 2026-27 and must be re-validated before real use.

## Architecture

See [PLAN.md](PLAN.md) for the full architecture, data model, security model,
API surface, test strategy, and roadmap.

Highlights:

- **Deterministic tax engine** — the LLM never does math; every figure is computed
  and explained step-by-step.
- **Structured outputs** — typed Pydantic models across all module boundaries.
- **Provider-agnostic LLM** — swap OpenAI/Anthropic/Gemini/mock via config.
- **Journey as a state machine** — auditable, resumable, explainable.

## Quick start

```bash
make setup          # create .venv and install deps
cp .env.example .env
make dev            # http://localhost:8000
```

Run quality gates:

```bash
make test           # pytest
make lint           # ruff
make typecheck      # mypy
make security       # bandit + pip-audit
```

## Layout

```
app/
  core/          config, logging, errors
  domain/        pure tax/regime/form/validation logic (no I/O, no LLM)
  llm/           provider-agnostic adapter (mock/openai/anthropic/gemini)
  ingestion/     upload validation + PDF text extraction
  extraction/    document schemas + LLM structured extraction
  classification/income heads + deduction classification
  orchestration/ journey FSM, context, audit trail
  reporting/     filing-ready summaries + explanations
  api/           REST routes
  storage/       persistence (SQLite + document store)
  web/           server-rendered UI (Jinja2 + vanilla JS)
tests/           unit + integration tests
```
