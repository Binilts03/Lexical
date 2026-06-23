# Backend Remediation Plan For Group 2 And Group 3 Findings

Date: 2026-06-20

## Scope

This plan covers the larger remediation items that should not be mixed into the immediate hardening patch because they require migrations, workflow redesign, or product decisions.

## Group 2: Backend Hardening And Data Integrity

### 1. Concurrent Import Safety

Problem: current source replacement is engagement-wide. Two successful imports for the same engagement can race and replace each other's normalized source state.

Implementation plan:
- Add an engagement-level import lock around source replacement.
- On PostgreSQL, lock the engagement row with `FOR UPDATE` before replacing source-backed rows.
- Add an active import/job constraint so one `QUEUED` or `RUNNING` processing job per engagement/source package is allowed.
- Move replacement into a source-set swap model:
  - parse into ingestion-scoped rows;
  - validate complete source package;
  - mark a source set as current only after successful persistence;
  - preserve previous source set until the new set is fully committed.
- Add tests with two simulated workers processing imports for the same engagement.

### 2. Tenant-Scoped Database Integrity

Problem: application queries are tenant-scoped, but the database does not enforce all tenant boundaries with composite constraints.

Implementation plan:
- Add unique constraints:
  - `client_entities(tenant_id, entity_id)`
  - `engagements(tenant_id, engagement_id)`
  - `engagements(tenant_id, entity_id, period_start, period_end)`
  - `users(tenant_id, email)` if product policy permits duplicate email across firms.
- Add composite foreign keys from child tables to `(tenant_id, engagement_id)`.
- Add tenant-aware prior-engagement integrity:
  - either composite FK from `(tenant_id, prior_engagement_id)` to engagements;
  - or application + migration backfill validation if nullable DB constraint is too invasive.
- Add indexes on `(tenant_id, engagement_id)` for all source, classification, issue, export, and workflow tables.
- Write migration tests that insert cross-tenant inconsistent rows and prove DB rejection.

### 3. Zoho OAuth State Validation

Problem: the one-shot OAuth import does not persist and validate OAuth state.

Implementation plan:
- Add `zoho_oauth_states` table:
  - state hash;
  - tenant ID;
  - user ID;
  - redirect URI;
  - expiry;
  - consumed timestamp.
- Persist state when generating authorization URL.
- Require callback payload to include `state`.
- Validate tenant/user binding, expiry, redirect URI, and single-use consumption.
- Keep durable recurring Zoho token storage deferred unless product scope changes.
- Avoid accepting OAuth app secrets from arbitrary clients in production; move to tenant/app configuration.

## Group 3: Larger Architecture And Product Decisions

### 1. Async Export Job Boundary

Problem: XLSX/PDF generation still runs synchronously inside the API request.

Implementation plan:
- Add `export_generation_jobs` table with queued/running/succeeded/failed/dead-letter states.
- Make `POST /exports` enqueue and return job metadata.
- Add worker command for export generation.
- Move workbook/PDF build into worker execution using the same canonical snapshot hash.
- Keep draft/final readiness validation at enqueue time and repeat validation inside worker.
- Add retry count, failure reason, object key, generated export ID, and idempotency key.
- Add API endpoints:
  - get export job;
  - list export jobs;
  - download generated export after success.

### 2. Mypy And Type-Safety Cleanup

Problem: strict mypy currently fails, especially around schedule dictionaries, roll-forward payloads, export numeric types, and enum mismatches.

Implementation plan:
- Add typed schedule models or `TypedDict` boundaries for prepared notes and roll-forward sections.
- Fix enum boundary between persistence `SourceChannel` and domain import `SourceChannel`.
- Add explicit numeric conversion helpers for Decimal/float export rendering.
- Add stubs only for third-party libraries where needed.
- Make `python -m mypy backend/app` a required CI gate after cleanup.

### 3. Draft Export Policy For Unclassified Ledgers

Problem: draft export currently blocks on unclassified ledgers. Product policy may prefer draft output with warnings.

Implementation plan:
- Decide product rule:
  - option A: draft blocks on unclassified ledgers for strict preparation discipline;
  - option B: draft allows unclassified ledgers but final blocks.
- If option B:
  - downgrade draft unclassified blockers to warnings;
  - add unclassified ledger count and list to draft validation sheet;
  - keep final export hard-block unchanged.
- Add explicit canonical readiness fields:
  - `draft_export_ready`;
  - `final_export_ready`;
  - `blocked_codes`;
  - `warning_codes`.

### 4. Malformed Note Schedule Hardening

Problem: malformed user-provided schedule values can still reach numeric conversion paths.

Implementation plan:
- Add safe schedule numeric coercion helpers that return structured validation errors instead of raising raw exceptions.
- Validate `notes_json` schedule fragments before note builder execution.
- Add per-note malformed-input tests for high-risk notes:
  - borrowings;
  - PPE/intangibles;
  - receivables/payables ageing;
  - provisions/contingencies;
  - cash flow.

### 5. Documentation Stack Alignment

Problem: historical handoff documents mention frontend and PDF implementation choices that differ from current architecture.

Implementation plan:
- Mark `docs/handoff/*` as historical source artifacts.
- Keep current architecture in `docs/ARCHITECTURE.md` and backend workbench contract docs.
- Decide ReportLab vs WeasyPrint for PDF generation.
- If retaining ReportLab, update PRD-derived docs and add PDF visual/regression checks around official output requirements.
