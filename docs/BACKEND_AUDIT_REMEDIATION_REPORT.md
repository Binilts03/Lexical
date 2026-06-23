# Backend Audit Remediation Report

Date: 2026-06-20

## Scope

Implemented the backend-only audit remediation pass for workflow authorization, release-critical export integrity, import parser hardening, refresh-token persistence, worker claiming, compliance validation, and deployment hardening. Frontend rebuild and AI reviewer features remain out of scope for this pass.

## Completed Fixes

### Workflow Authorization And Mutation Boundaries

- Added centralized workflow guards in `backend/app/api/workflow_auth.py`.
- Enforced processor/admin access for engagement state updates, ingestion upload/process/job creation, Zoho connected import, classification generation, and draft export generation.
- Enforced reviewer/admin access and assignment checks for compliance updates, classification approval/override, validation override, roll-forward, and final export.
- Added `409 Conflict` rejection for source/state/classification mutations attempted after an engagement is `APPROVED` or `EXPORTED`.
- Removed silent approved/exported-to-draft downgrades from generic state, validation override, and note review mutation paths.

### Canonical State And Export Integrity

- Added runtime canonical engagement-state schema validation before state API responses and export generation.
- Refactored export generation to lock engagement/state rows where supported, build one canonical snapshot, validate that exact snapshot, generate the export from it, and persist the matching canonical hash.
- Added controlled `500` API response for internal canonical schema failures instead of returning partially valid state.

### Upload And Parser Hardening

- Added bounded upload reader in `backend/app/api/upload_utils.py`; oversize uploads now return `413`.
- Added extension allowlists:
  - Tally XML/package files: `.xml`
  - Excel/CSV imports: `.xlsx`, `.xlsm`, `.csv`, `.tsv`
- Removed unsupported `.xls` and `.ods` acceptance unless runtime dependencies are intentionally added later.
- Disabled public import-validation endpoints outside local/development/test by default.
- Hardened XML parser: no entity resolution, no network, no recovery, no huge tree.
- Added explicit DTD/entity declaration rejection.
- Added XML node-count hard limit and spreadsheet row-count hard limit.
- Changed amount parsing and trial-balance checks to use `Decimal` parsing before compatibility conversion, rejecting non-finite numeric values.

### Auth And Session Security

- Added `refresh_token_sessions` persistence model and Alembic migration.
- Refresh tokens now store a SHA-256 hash of the token JTI.
- `/auth/refresh` now rotates refresh tokens, revokes the used token, stores replacement linkage, rejects reused/revoked tokens, and revokes active tokens on reuse detection.
- Deactivated users cannot refresh.

### Worker And Deployment Hardening

- Ingestion job claiming now uses `FOR UPDATE SKIP LOCKED` on non-SQLite databases and keeps deterministic behavior for SQLite tests.
- Added stale `RUNNING` job recovery using the configured timeout.
- Added production settings for upload, XML, spreadsheet, public validation, docs exposure, and worker stale timeout limits.
- OpenAPI/Swagger/ReDoc URLs are now settings-driven and disabled by default outside local/development/test.
- Dockerfile now runs the backend as a non-root `nce` user.

### Compliance Validation

- Added Pydantic validation constraints:
  - CA membership number: six digits.
  - UDIN: uppercase alphanumeric accepted length range.
  - MSME principal and interest amounts: non-negative.

## Regression Coverage Added Or Updated

- Refresh-token rotation and reuse rejection.
- Unsupported upload extensions rejected before object storage.
- Oversized uploads rejected before object storage.
- Malformed Tally XML rejected without recovery.
- Tally XML DTD/entity declarations rejected.
- Legacy `.xls` spreadsheet extension rejected.
- Approved engagement generic state update returns `409` and preserves approval status.
- Decimal-backed trial-balance hard-block message assertions updated.

## Key Files Changed

- `backend/app/api/auth.py`
- `backend/app/api/classifications.py`
- `backend/app/api/compliance.py`
- `backend/app/api/engagement_state.py`
- `backend/app/api/engine.py`
- `backend/app/api/exports.py`
- `backend/app/api/ingestions.py`
- `backend/app/api/upload_utils.py`
- `backend/app/api/workflow_auth.py`
- `backend/app/application/engagement_state.py`
- `backend/app/application/export_generation.py`
- `backend/app/application/ingestion_processing_jobs.py`
- `backend/app/core/config.py`
- `backend/app/domain/imports/common.py`
- `backend/app/domain/imports/excel_csv.py`
- `backend/app/domain/imports/tally_xml.py`
- `backend/app/main.py`
- `backend/app/persistence/models.py`
- `backend/alembic/versions/20260619_0002_refresh_token_sessions.py`
- `backend/Dockerfile`
- `backend/tests/test_auth_api.py`
- `backend/tests/test_engagement_state_api.py`
- `backend/tests/test_import_core_v2.py`
- `backend/tests/test_ingestion_api.py`
- `backend/tests/test_ingestion_processing.py`

## Verification

- `python -m ruff check backend/app backend/tests`
  - Result: passed.
- `python -m json.tool backend/app/schemas/engagement_state.schema.json`
  - Result: passed.
- Targeted suite:
  - Command: `python -m pytest backend/tests/test_auth_api.py backend/tests/test_ingestion_api.py backend/tests/test_import_core_v2.py backend/tests/test_engine_api.py backend/tests/test_classification_api.py backend/tests/test_engagement_state_api.py backend/tests/test_exports_api.py -q -p no:cacheprovider`
  - Result: 74 passed.
- Full backend suite:
  - Command: `python -m pytest backend/tests -q -p no:cacheprovider --basetemp backend/.pytest-tmp`
  - Result: 226 passed.

## Remaining Warnings

- Existing openpyxl warning remains during export-related tests:
  - `Print area cannot be set to Defined name: 'Balance Sheet'!$A:$F.`
- This warning is from reading the official ICAI workbook template defined names and does not fail workbook generation tests.

## Remaining Non-Backend Items

- Frontend workbench rebuild is still deferred.
- AI reviewer assistant is still deferred.
- Durable recurring Zoho sync/token storage is still deferred; one-shot connected import remains supported.
