# Architecture

## Product Shape

The system is a multi-tenant SaaS app for CA firms preparing financial statements for non-corporate entities. A tenant owns users, client entities, annual engagements, confirmed normalized source revisions, prepared notes, validations, and generated Excel/PDF exports. Original uploaded source files are not retained.

```mermaid
flowchart LR
  UI["React workbench"] --> API
  API --> DB["PostgreSQL 16"]
  API --> S3["Generated exports only"]
  SOURCE["Ephemeral source bytes"] --> API
  API --> REVIEW["Signed browser-held analysis"]
  REVIEW --> API
```

## Domain Boundaries

- Tenant: CA firm account. Every persisted business row must include `tenant_id`.
- Client entity: the legal non-corporate entity being reported on.
- Engagement: one financial year for one client entity.
- Source data: Tally XML, optional Tally NCE XML, connected Zoho Books data, or `.xlsx` trial balances are normalized through ERP-specific adapters without retaining uploaded raw files. Previous financial statements currently use structured `.xlsx`; all PDF/OCR source analysis is rejected before the body is read until isolated document processing is separately proven.
- Classification: ledger-to-ICAI-note mappings, including bifurcations and user overrides.
- Notes and statements: prepared note data plus derived Balance Sheet, P&L, and optional Cash Flow.
- Export: draft/final Excel and PDF outputs persisted to object storage. Current export generation is synchronous inside the authenticated API request; move this behind the job table/worker boundary before supporting large output packs or batch exports.

## Tenancy isolation decision

Tenant isolation is enforced at the application layer: every query carries `tenant_id` predicates and every mutating route passes through the auth guards in `app.api.auth`. Migration `20260701_0003_lock_down_public_tables` enables RLS without policies purely as a Supabase PostgREST lockdown — it revokes the `anon`/`authenticated` roles so the public API surface cannot reach application tables. It is not a tenant-isolation mechanism, and no per-tenant RLS policies exist. The app intentionally connects as the table-owning role, which bypasses RLS, so correctness depends on the application-layer predicates above. Mutating routes derive `tenant_id` from the authenticated principal (JWT bearer token); a client-supplied `tenant_id` that disagrees with the token is rejected with 403, so tenant and engagement IDs are never accepted as accountant workflow inputs.

## Engagement workflow state machine

Engagements move `DRAFT -> IN_REVIEW -> APPROVED -> EXPORTED` (`EngagementStatus`). Exporting is terminal: `POST /engine/engagements/{engagement_id}/reopen` is the only transition back, and it is allowed only from `EXPORTED`, so a released export is never mutated in place. Every transition is appended to `engagement_workflow_events` (`ASSIGNED`, `SOURCE_REFRESHED`, `SUBMITTED_FOR_REVIEW`, `APPROVED`, `RETURNED_TO_DRAFT`, `COMMENTED`, `VALIDATION_OVERRIDE`, `NOTE_SUBMITTED`, `NOTE_APPROVED`, `NOTE_CHANGES_REQUESTED`, `SECTION_SUBMITTED`, `SECTION_APPROVED`, `SECTION_CHANGES_REQUESTED`). Notes and sections carry their own review lifecycle (`DRAFT -> SUBMITTED -> APPROVED` or `CHANGES_REQUESTED`), and the approval route re-evaluates validation blockers before allowing `APPROVED`.

## Backend Modules

- `app.main`: FastAPI application and route registration.
- `app.core.config`: environment-driven settings.
- `app.domain.schema_registry`: canonical JSON schema loading and validation.
- `app.domain.imports.tally_xml`: Tally ledger-object XML and Trial Balance `DSP*` report XML parsing, with optional NCE XML support.
- `app.domain.source_analysis`: ephemeral Tally/XML and `.xlsx` parsing, exact-period isolation, signed analysis models, and accounting validation. The API keeps PDF parsing disabled pending a sandboxed runtime.
- `app.domain.classification`: first-pass Tally group to ICAI note classification.
- `app.application.source_analysis`: confirmation, normalized lineage, immutable comparative versions, and independent review.
- `app.application.classification_persistence`: persisted classification generation and manual reviewer overrides.
- `app.application.export_generation`: export readiness validation plus current XLSX/PDF generation and storage.
- `app.api.auth`: bearer-token authentication with local/test-only `X-User-Id` fallback.
- `app.api.setup`, `app.api.source_analysis`, `app.api.classifications`, `app.api.compliance`, `app.api.exports`: persisted engagement workflow APIs. Legacy multipart ingestion endpoints return `410 Gone`.
- `app.api.engine`: stateless validation/helper APIs for import preflight, MSME, note applicability, and Zoho OAuth URL generation.

## Frontend Status

The React/Vite frontend is a backend-backed workbench for setup, source ingestion, classification review, note schedules, validation, review/approval, billing, and export release. Browser state may cache session and selection details, but backend engagement state remains authoritative.

## Agent Guidance Layer

Repo-local and installed Codex skills guide development and export review. They are intentionally non-runtime assets. For generated deliverables, use the `xlsx` skill to keep formulas live and error-free, `docx`/`doc-coauthoring` for reviewable Word-style deliverables, and `anthropic-pdf`/PDF guidance for print-safe PDF generation. Product logic still belongs in backend modules; skills inform implementation and verification standards, not runtime dependencies.

## Development gates

- Backend tests: `PYTHONPATH=backend .venv/bin/python -m pytest backend/tests -q -p no:cacheprovider --basetemp=.tmp/pytest-agent`
- Backend lint: `.venv/bin/ruff check backend`
- Backend format: `.venv/bin/ruff format --check backend`
- Frontend tests: `cd frontend && npm test`
- Frontend build: `cd frontend && npm run build`
- Production topology: `docker compose -f docker-compose.prod.yml --env-file .env.production.example config` (the services reference `env_file: .env.production`; copy `.env.production.example` to `.env.production` for a local validation run)
- Full local services: `scripts/dev-local.sh up`
- Browser gate against the running stack: `.venv/bin/python e2e/run.py`

See [`docs/ONBOARDING.md`](ONBOARDING.md) for the request lifecycle, common change map, and first-day setup. See [`CONTRIBUTING.md`](../CONTRIBUTING.md) for the PR contract.
