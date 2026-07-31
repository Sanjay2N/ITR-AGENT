# ITR Filing Agent — Architecture & Delivery Plan

An AI-powered assistant that guides a taxpayer through the Indian Income Tax Return
(ITR) filing journey. It does **not** file on the government portal. It collects
documents, extracts and classifies information, selects the right form, compares
old vs new regimes, validates completeness, computes tax with **deterministic**
logic, and produces filing-ready summaries — all explainable, step by step.

> **Compliance disclaimer**: All tax rules are encoded for educational purposes
> for AY 2026-27. Rules change every budget; they must be re-validated before any
> real use. The agent never files returns and never guarantees correctness of
> actual tax filings.

---

## 1. Guiding principles

1. **LLM for reading, not math.** The LLM turns unstructured documents into
   structured JSON. Every monetary computation is done by a deterministic,
   unit-tested engine. LLM output is *always* validated against Pydantic schemas.
2. **Structured outputs everywhere.** No free-form dicts crossing module
   boundaries. Every module speaks typed Pydantic models.
3. **Explainability is a first-class output.** Every tax figure carries a chain of
   `ComputationStep`s (inputs → formula → result). Every decision carries a
   `Reason`.
4. **Deterministic state machine.** The user journey is a finite state machine.
   No hidden LLM-driven branching; the LLM only fills in data within a step.
5. **Security by default.** No PII in logs, strict file validation, no secrets in
   repo, dependency scanning, and uploads treated as untrusted input.
6. **Provider-agnostic LLM.** A thin adapter interface (`LLMProvider`) so OpenAI /
   Anthropic / Gemini / local models are interchangeable, with a deterministic
   `MockProvider` for tests and offline dev.

---

## 2. System context

```
                          ┌──────────────────────────────────────────────┐
   User ──web──►          │                 ITR Agent                     │
 (browser)                │                                              │
                          │  ┌───────────┐   ┌──────────┐   ┌─────────┐  │
   Documents ──────────────► │ Ingestion │──►│Extraction│──►│Classif. │  │
   (PDF Form 16,           │  └───────────┘   └──────────┘   └────┬────┘  │
    rent receipts, ...)    │                                      ▼       │
                          │   ┌──────────────────────────────────────┐    │
                          │   │          Orchestration (Journey)      │    │
                          │   │  state machine + context + audit log  │    │
                          │   └───────┬─────────┬─────────┬───────────┘    │
                          │           ▼         ▼         ▼                │
                          │   ┌──────────┐┌────────┐┌──────────────┐      │
                          │   │Tax Engine││ Form   ││ Regime       │      │
                          │   │(determ.) ││Selector││ Comparator   │      │
                          │   └────┬─────┘└────────┘└──────────────┘      │
                          │        ▼                                      │
                          │   ┌──────────┐   ┌──────────┐                 │
                          │   │Validation│──►│ Reporting │──► summaries   │
                          │   └──────────┘   └──────────┘                 │
                          └──────────────────────────────────────────────┘
```

---

## 3. Architecture layers

### 3.1 `app/domain/` — pure business logic, zero I/O, zero LLM
- `models.py` — `Taxpayer`, `IncomeHeads`, `Deductions`, `GrossTotals`.
- `slabs.py` — tax slab definitions, **configurable per assessment year**.
- `regimes.py` — old regime vs new regime (§115BAC) rules.
- `forms.py` — deterministic ITR form selection rules (ITR-1 … ITR-7).
- `tax_engine.py` — deterministic computation: gross total income → taxable income
  → tax → surcharge → cess → rebate §87A → net liability. Emits `ComputationStep`s.
- `validation.py` — completeness & consistency rules (must-have fields, cross-field
  checks like rent > HRA exemption cap).

### 3.2 `app/llm/` — provider-agnostic adapter
- `base.py` — `LLMProvider` ABC with `extract(structured: Type[BaseModel], ...)`.
- `openai_provider.py`, `anthropic_provider.py`, `gemini_provider.py` — thin
  wrappers that only return JSON validated against the requested schema.
- `mock_provider.py` — deterministic fixtures for tests/dev.
- Temperature 0, JSON-mode / structured-output, schema-bound prompts.

### 3.3 `app/ingestion/` — untrusted input
- `documents.py` — upload validation (mime sniffing, extension allow-list, size cap),
  content-hash based storage, PII-safe filenames (never use original names in paths).
- `pdf.py` — text-layer extraction (`pypdf`), with a pluggable OCR hook
  (`pytesseract`) for scanned docs (flagged as `low_confidence` when used).

### 3.4 `app/extraction/` — document → typed data
- `schemas.py` — Pydantic schemas per document type (`Form16`, `RentReceipt`,
  `BankStatementSummary`, `CapitalGainsNote`, `InterestCertificate`).
- `extractor.py` — orchestrates LLM extraction + schema validation + retry.
- `prompts.py` — versioned, jailbreak-resilient prompt templates.

### 3.5 `app/classification/`
- `income.py` — maps extracted items to the five heads of income
  (salary, house property, business/profession, capital gains, other sources).
- `deductions.py` — classifies deductions to sections (80C, 80D, 80G, 24(b), …)
  and attaches `documents_required` metadata.

### 3.6 `app/orchestration/` — the journey
- `states.py` — the FSM definition (`welcome → docs → extraction → review →
  classification → regime → form → tax → validation → summary`).
- `journey.py` — state transitions, allowed-action checks, resume support.
- `context.py` — typed journey context + append-only **audit trail**
  (every event: who/what/when/which data changed).

### 3.7 `app/reporting/`
- `summaries.py` — generates the filing-ready summary: prefilled form view,
  old-vs-new comparison table, tax computation break-up, missing-documents list,
  plain-language explanations generated from the structured reasoning (not raw math).

### 3.8 `app/api/` + `app/web/` — HTTP surface
- REST API under `/api/v1` (documents, extraction, tax, journey, summary).
- Lightweight server-rendered web UI (Jinja2 + vanilla JS) — zero build step.
  A React/Vite frontend can be dropped in later against the same API.

### 3.9 `app/storage/`
- Repository over SQLite (journey state, audit log, extracted records).
- Documents stored on disk under `data/` with hashed names.

---

## 4. The filing journey (flow-by-flow)

| # | Step | Input | Output | Owned by |
|---|------|-------|--------|----------|
| 1 | **Welcome & eligibility** | Basic facts (PAN, age, filing status) | `EligibilityCheck` | orchestration |
| 2 | **Document collection** | PDFs (Form 16, rent receipts, etc.) | `DocumentSet` with statuses | ingestion |
| 3 | **Extraction** | Documents | `ExtractedRecords` per schema | extraction |
| 4 | **Human review** | Extracted records | Confirmed/edited records | orchestration + web |
| 5 | **Classification** | Confirmed records | `IncomeHeads` + `Deductions` | classification |
| 6 | **Regime choice** | Classified data | Old vs New liability + recommendation | tax_engine + regimes |
| 7 | **Form selection** | Profile + income heads | `ITRFormChoice` (ITR-1 … 4) | forms |
| 8 | **Tax computation** | Income + deductions | `TaxComputation` with step-by-step | tax_engine |
| 9 | **Completeness validation** | Everything | `ValidationReport` | validation |
| 10 | **Summary & explanation** | Everything | Filing-ready summary, next steps | reporting |

Each step is individually runnable and independently testable; the orchestrator only
sequences them and enforces invariants.

---

## 5. Data model (core entities)

- `Taxpayer`: PAN (masked in UI/logs), name, DOB, gender, residential status, filing status.
- `IncomeHeads`: `salary`, `houseProperty`, `business`, `capitalGains`, `otherSources`
  with sub-fields and `sources: list[ExtractionProvenance]`.
- `Deductions`: `section80c`, `80d`, `80g`, `24b_interest`, `hra`, `elss`, `nps` …
- `TaxComputation`: per-regime result with `steps: list[ComputationStep]`.
- `ComputationStep`: `{label, inputs: dict, formula: str, result: Decimal}`.
- `Reason`: `{rule_ref, explanation, severity}` — attached to any decision.
- `JourneyEvent`: append-only audit entry.

---

## 6. Security & privacy

- PAN & Aadhaar **masked** in all logs, error messages, and traces.
- Uploaded files: MIME sniffing + extension allow-list (`.pdf`, `.jpg`, `.png`),
  10 MB cap, content-hash naming, `data/` outside the web root.
- Extraction prompts: no raw document text in prompts sent to the LLM beyond a
  bounded character window; API keys only via environment variables.
- No secrets in the repo; `.env` git-ignored; `bandit` + `pip-audit` in CI.
- Session-based journey isolation; CORS locked to configured origins.

---

## 7. Tax engine design (deterministic)

1. Compute gross total income (GTI) from the five heads.
2. Apply deductions per regime (old regime gets the full chapter VI-A basket;
   new regime only allowed deductions: §80CCD(2) employer NPS, §80JJAA, §80LA …).
3. Arrive at taxable income; clamp at zero.
4. Apply slabs → income tax.
5. Apply §87A rebate (new regime: income ≤ ₹12L; old: ≤ ₹7L).
6. Apply surcharge (>₹50L income bands) → advance tax rate.
7. Add 4% health & education cess.
8. Emit a `ComputationStep` at each stage.

Slabs live in `slabs.py` keyed by `assessment_year` so future AYs are data changes,
not code changes.

---

## 8. API surface (v1)

- `POST /api/v1/documents` — upload (multipart).
- `GET  /api/v1/documents` — list with extraction status.
- `POST /api/v1/extractions/{doc_id}/run` — extract structured data.
- `PATCH /api/v1/journey/{id}/records/{record_id}` — human correction.
- `GET  /api/v1/journey/{id}/regimes` — old vs new comparison.
- `GET  /api/v1/journey/{id}/form` — form recommendation.
- `POST /api/v1/journey/{id}/tax/compute` — deterministic computation.
- `GET  /api/v1/journey/{id}/validation` — completeness report.
- `GET  /api/v1/journey/{id}/summary` — filing-ready summary.
- `GET  /api/v1/journey/{id}/audit` — explainability trail.
- `GET  /api/v1/health` — liveness.

---

## 9. Test strategy

- **Unit**: tax engine golden cases (rebate boundary, surcharge bands, cess),
  slab data integrity, form-selection truth table, FSM transitions, validation rules.
- **Integration**: extraction with `MockProvider` → classification → computation.
- **Security**: upload MIME spoofing, oversized files, path traversal on filenames.
- **Frontend**: smoke test on served pages via FastAPI `TestClient`.
- CI: `ruff`, `mypy`, `pytest`, `bandit`, `pip-audit`.

---

## 10. Roadmap (feature-by-feature)

1. **M0 — Scaffold** (this commit): project layout, config, health endpoint, test rig.
2. **M1 — Tax engine**: slabs, regimes, computation, validation rules + unit tests.
3. **M2 — Ingestion & extraction**: PDF text extraction, schemas, Mock LLM path.
4. **M3 — Classification & form selection**: five heads, deductions, ITR form rules.
5. **M4 — Orchestration & reporting**: FSM, audit trail, summaries, explanations.
6. **M5 — Web UI**: guided wizard over the same API.
7. **M6 — Real LLM providers**: OpenAI/Anthropic/Gemini adapters + resilience/retry.
8. **M7 — Hardening**: OCR path, rate limits, multi-tenant isolation, E2E suite.

---

## 11. Run it

```bash
make setup      # venv + deps
make test       # ruff, mypy, pytest
make dev        # uvicorn on :8000 → http://localhost:8000
```

See `README.md` for details.
