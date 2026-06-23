# Onboarding Guide: NCE FS Engine

## Overview

This repository is the product foundation for an ICAI Guidance Note-compliant financial statement preparation engine for non-corporate entities. It starts from finalized accounting exports and prepares validation-gated Excel/PDF financial statements.

## Tech Stack

| Layer | Technology | Version |
| --- | --- | --- |
| Backend language | Python | 3.11+ |
| API | FastAPI | 0.111+ |
| Frontend | Removed pending backend completion | N/A |
| Database | PostgreSQL | 16+ |
| Jobs | PostgreSQL ingestion job table, polling worker | current |
| Storage | S3-compatible storage | MinIO locally |
| File processing | openpyxl, lxml, ReportLab | current |

## Key Entry Points

- `backend/app/main.py`: FastAPI app and health endpoint.
- `backend/app/domain/schema_registry.py`: canonical engagement state schema loading.
- `backend/app/domain/classification.py`: initial Tally group to note classification.
- `backend/app/schemas/engagement_state.schema.json`: copied canonical schema from the handoff.
- `docker-compose.yml`: PostgreSQL, MinIO, migration, API, and worker services.

## Directory Map

| Path | Purpose |
| --- | --- |
| `backend/app/` | Python backend source |
| `backend/tests/` | Backend tests |
| `docs/handoff/` | Original handoff/source artifacts |
| `docs/superpowers/plans/` | Agent implementation plans |
| `.agents/skills/` | Repo-local downloaded and project-specific agent skills discovered by Codex |

## Request Lifecycle

1. API clients send tenant-scoped requests with bearer tokens issued by `/auth/login`. `X-User-Id` remains a local/test-only fallback.
2. FastAPI validates request payloads and applies tenant scoping.
3. Domain modules parse imports, classify ledgers, validate note state, and update engagement state.
4. Raw ingestions are queued in PostgreSQL and processed by `python -m app.workers.ingestion`.
5. Current export endpoints generate XLSX/PDF files synchronously, write them to S3-compatible storage, and persist export audit rows in PostgreSQL.

## Common Tasks

- Install backend: `.\.venv\Scripts\python -m pip install -e ".\backend[dev]"`
- Run backend tests: `.\.venv\Scripts\python -m pytest .\backend`
- Run API: `.\.venv\Scripts\python -m uvicorn app.main:app --reload --app-dir backend`
- Run full stack: `docker compose up --build`

## Agent Skill Usage

- Do not start UI work until the backend contract is complete enough for the preparation workflow. When frontend work resumes, start with `frontend-design`; the product should remain a dense, professional CA compliance workspace rather than a marketing dashboard.
- Use `webapp-testing` for browser verification only after a new frontend exists.
- Use `xlsx` when implementing Excel exports. Financial statement workbooks must keep formulas live, use professional formatting, and be recalculated/checked for formula errors before delivery.
- Use `docx` and `doc-coauthoring` when implementing Word-style report drafts, review packs, or coauthored narrative deliverables.
- Use `anthropic-pdf` or PDF guidance when implementing print-ready PDFs, especially for table layout, font safety, and generated-file validation. Runtime PDF generation currently uses ReportLab.

## Conventions

- Use tenant scoping for persisted business data.
- Keep source import parsing separate from ledger classification and note preparation.
- Do not discard ledgers. Unknown balances stay unclassified for user review.
- Ordinary Tally XML is the primary import path. The parser accepts ledger-object XML and official Trial Balance report XML with `DSPACCNAME`/`DSPACCINFO` rows. Tally NCE XML is optional enriched input only.
- Tally signed balances use positive values for credits and negative values for debits.
- Tests live beside the subsystem they verify.
- Financial years must not be silently defaulted by any future frontend; the preparer must choose the reporting year before continuing.
