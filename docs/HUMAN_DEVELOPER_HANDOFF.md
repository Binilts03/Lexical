# Lexical human developer handoff

**Prepared:** 13 July 2026

**Code baseline before this handoff refresh:** `main` merge commit `e87b214aab62d0729b66ae2dd5067aa1ac19898b`; identify the exact handoff revision with `git log -1 -- docs/HUMAN_DEVELOPER_HANDOFF.md`

**Audience:** engineers taking ownership of product development, deployment, and support

## Executive summary

Lexical is a working multi-tenant CA workbench for preparing ICAI Guidance Note-aligned financial statements for non-corporate entities. The backend owns workflow state; the React frontend consumes it. The current product supports actual, provisional, and projected engagements, source-data ingestion, classification and note workflows, validation-gated XLSX/PDF exports, and Razorpay order-based subscription activation.

The product was independently exercised through browser signup, provisional-engagement creation, two Razorpay checkout-load retries, payment-verification replay, expired-entitlement reporting, and statement-basis-aware roll-forward selection. GitHub CI passed backend tests, frontend tests/build, production Compose validation, and E2E after the billing and roll-forward corrections in [pull request #6](https://github.com/Binilts03/nce-fs-engine/pull/6) and the resulting [`main` workflow](https://github.com/Binilts03/nce-fs-engine/actions/runs/29249722753).

This is a credible engineering baseline, not a declaration that the product is ready for unsupervised public launch. Production secrets, infrastructure operations, live payment certification, financial-output acceptance, and support procedures still require human ownership.

Some infrastructure identifiers still contain the historical `nce_fs_engine` or `nce-fs-engine` name, including default database and object-storage names. They are compatibility identifiers, not the customer-facing product name. Do not rename them casually: a production rename requires a database, storage, environment, deployment, and backup migration plan.

## Delivered product capabilities

### Identity and tenancy

- Public firm/first-engagement signup and authenticated login.
- Short-lived access tokens, refresh-token sessions, logout revocation, and `/auth/me`.
- Tenant-scoped users, clients, engagements, source data, workflow records, billing orders, and exports.
- PostgreSQL row-level-security migrations for public-table lockdown.

### Engagement workflow

- One client and financial year per engagement.
- Statement basis stored separately as `ACTUAL`, `PROVISIONAL`, or `PROJECTED`.
- Import, classification, user-data, draft-review, approval/return, validation override, roll-forward, and export flows.
- Backend state remains authoritative; browser storage is session/selection convenience only.

### Imports and processing

- Tally ledger-object XML and Trial Balance `DSP*` report parsing.
- Optional Tally NCE XML shapes.
- Excel/CSV trial-balance parsing with sign-convention validation.
- Zoho Books package and connected-import seams.
- Raw uploads in S3-compatible storage, normalized ledgers in PostgreSQL, and a durable polling-worker queue.

### Financial statements

- ICAI workbook-based and generated XLSX/PDF output paths.
- Balance Sheet, Statement of Profit and Loss, Cash Flow where applicable, and notes.
- Draft/final output mode remains distinct from the actual/provisional/projected statement basis.
- Basis labels and notices are included in generated filenames and statements.
- Final generation is blocked when required validations are unresolved.

Statement-basis semantics:

- **Actual:** finalized balances for the completed reporting period.
- **Provisional:** balances subject to finalization or year-end adjustment.
- **Projected:** forecast balances based on supplied assumptions, not achieved results.

Draft/final is an independent release dimension. Draft means reviewable and changeable; final means the required validations and approvals have completed. A final provisional or projected output does not become actual.

### Billing

- Authenticated billing-status endpoint.
- Monthly/annual Razorpay order creation.
- Backend verification of checkout fields returned by the browser.
- Raw webhook HMAC verification for `order.paid` and `payment.captured`.
- Server-side Razorpay order reconciliation before entitlement activation.
- Replay-safe paid-order verification; duplicate verification does not extend access again.
- Effective `EXPIRED` status when an active entitlement has passed its end time.
- Lexical-managed entitlement expiry: 30 days for monthly and 365 days for annual orders.

The current billing design is an **Orders API integration**, not Razorpay recurring subscriptions. There is no automated renewal, cancellation, refund, invoice, proration, or dunning workflow yet.

## Runtime architecture

| Component | Responsibility | Primary location |
| --- | --- | --- |
| React workbench | Accountant-facing workflow | `frontend/src/` |
| FastAPI | Authentication, workflow, billing, exports | `backend/app/api/` |
| Domain/application layer | Import, classification, state, billing, export logic | `backend/app/domain/`, `backend/app/application/` |
| PostgreSQL | Authoritative tenant and engagement state | `backend/app/persistence/models.py` |
| Alembic | Schema and RLS migrations | `backend/alembic/versions/` |
| MinIO/S3 | Raw uploads and generated deliverables | `backend/app/application/storage.py` |
| Ingestion worker | Durable queued import processing | `backend/app/workers/ingestion.py` |
| Nginx | Production frontend and API reverse proxy | `frontend/nginx.conf` |

Read [ARCHITECTURE.md](ARCHITECTURE.md) before changing module boundaries. Read the source requirements under `docs/handoff/` before altering financial-statement behavior.

## Authoritative invariants

1. Every business record is tenant-scoped and cross-tenant access is rejected server-side.
2. Tenant IDs, engagement IDs, and other technical identifiers are not accountant-entered workflow fields.
3. The backend owns engagement status, statement basis, import state, note readiness, blockers, review decisions, approval, entitlement, and export records.
4. Actual/provisional/projected basis is not inferred from draft/final status.
5. External uploads, Razorpay callbacks, and Zoho responses are trust boundaries and must be validated before state changes.
6. Final outputs cannot bypass validation gates.
7. Razorpay secrets remain server-side and all payment verification uses server-observed order data.

## Local development

Follow the root [README](../README.md) for prerequisites and first-time setup. The normal harness entry points are:

```bash
scripts/dev-local.sh up
scripts/dev-local.sh status
scripts/dev-local.sh logs api
PYTHON_BIN=.venv/bin/python scripts/verify.sh
.venv/bin/python e2e/run.py
```

The two-minute codebase orientation and common-change map are in [ONBOARDING.md](ONBOARDING.md). Branch, migration, evidence, and PR expectations are in [CONTRIBUTING.md](../CONTRIBUTING.md).

The launcher expects Bash/tmux, a populated `.env`, installed Python/frontend dependencies, and a running Docker engine. On Windows, use WSL or start the API, worker, and frontend with the PowerShell commands in the README.

Do not overwrite an existing `.env` during onboarding. WSL users should enable Docker Desktop integration and create their Python virtual environment inside WSL instead of reusing `.venv` from Windows.

## Verification contract

Before handing a change to review, run:

```bash
PYTHONPATH=backend .venv/bin/python -m pytest backend/tests -q -p no:cacheprovider --basetemp=.tmp/pytest-agent
.venv/bin/python -m ruff check backend
.venv/bin/python -m ruff format --check backend
npm --prefix frontend test
npm --prefix frontend run build
docker compose -f docker-compose.prod.yml --env-file .env.production.example config
.venv/bin/python e2e/run.py
```

Provision the browser once with `.venv/bin/python -m playwright install chromium` on Bash or `.\.venv\Scripts\python -m playwright install chromium` on PowerShell. A successful local startup returns `status: ok` from `http://127.0.0.1:8000/health` and loads the workbench at `http://127.0.0.1:5173`. The README contains log and teardown commands.

For generated financial outputs, use [the output checklist](../.agents/skills/nce-fs-output-generation/references/output-checklist.md), inspect the workbook/PDF visually, and validate formulas, references, error cells, page breaks, labels, and statement-basis notices. A chartered-accountant reviewer owns financial-content sign-off; attach the reviewed files and validation evidence to the delivery PR or release record. Use the repository-scoped `nce-fs-output-generation`, `xlsx`, and `pdf` skills for that work.

The E2E journey requires a running app and creates a real provisional engagement. It verifies the authenticated server state rather than relying only on rendered text.

## Deployment and secrets

Production Compose is the most complete deployment path in this repository. It runs PostgreSQL, MinIO, migrations, API, worker, frontend, and Nginx. Vercel/Supabase deployment notes exist, but engineers must validate that path separately before treating it as equivalent.

Never commit `.env`, `.env.production`, Razorpay keys, webhook secrets, database passwords, JWT secrets, Supabase service-role keys, generated payment payloads, or customer data. Rotate any credential that has ever appeared in a log, screenshot, temp directory, or shared conversation.

Required production ownership includes:

- HTTPS/DNS and reverse-proxy configuration.
- Database backups, restore drills, and migration rollback plans.
- Object-storage durability, retention, and access policy.
- Secret storage and rotation.
- Monitoring for API errors, worker backlog, failed imports, failed webhooks, and export failures.
- An internal Razorpay test-mode acceptance run followed by a controlled live-mode cutover; no formal Razorpay certification is implied.

## Known limitations and next priorities

### Release blockers before public launch

1. Complete financial-output acceptance with chartered-accountant reviewers against representative actual, provisional, and projected engagements.
2. Run Razorpay test-mode checkout and webhook scenarios using dashboard-generated events; confirm duplicate-event idempotency and entitlement state.
3. Decide whether order-based fixed-duration access is sufficient. If true recurring billing is required, design the Razorpay Subscriptions API lifecycle before adding UI.
4. Establish production backups, restore testing, alerting, and incident ownership.
5. Perform a production security review covering tenancy, token lifecycle, upload limits, webhook replay behavior, RLS, and secret handling.

### Engineering follow-ups

- Export generation is synchronous in the API request. Move large or batch exports behind the existing job/worker boundary when scale requires it.
- The ingestion worker is a polling worker. Add operational metrics and dead-letter/retry policy before high-volume use.
- Zoho connected import needs production OAuth credential management and token-refresh operations.
- Payment refunds, cancellations, invoices, proration, automated renewals, and dunning are not implemented.
- The backend tests emit one upstream FastAPI/Starlette TestClient deprecation warning about the future `httpx2` test client. Application-owned deprecated HTTP status aliases have been removed; plan the upstream test-client migration when the supported dependency path is stable.
- Keep the canonical `.github/workflows/ci.yml`; do not recreate documentation copies of executable CI configuration.

## High-value files for new engineers

| Need | File |
| --- | --- |
| Repository rules | `AGENTS.md` |
| Architecture | `docs/ARCHITECTURE.md` |
| Product requirements | `docs/handoff/00_MASTER_PRD.md` |
| Canonical engagement schema | `docs/handoff/02_CANONICAL_JSON_SCHEMA.json` |
| Import rules | `docs/handoff/03_DATA_IMPORT_SPECIFICATION.md` |
| Note applicability | `docs/handoff/04_NOTE_APPLICABILITY_MATRIX.md` |
| Persistence model | `backend/app/persistence/models.py` |
| API registration | `backend/app/main.py` |
| Export generation | `backend/app/application/export_generation.py` |
| Billing implementation | `backend/app/api/billing.py`, `backend/app/application/billing.py` |
| Frontend orchestration | `frontend/src/App.tsx` |
| Browser acceptance gate | `e2e/run.py` |
| CI | `.github/workflows/ci.yml` |

## Repository readiness work

- Reconciled README, onboarding, architecture, handoff, E2E, and contribution instructions with the current React/FastAPI product.
- Added a pull-request template that requires regression, migration, security, rollback, and evidence reporting.
- Made Ruff lint and formatting clean across the backend and enforced both checks in CI.
- Hardened CSV/Excel text import so malformed numeric cells fail explicitly and UTF-16 tabular exports are accepted.
- Removed obsolete, untracked implementation-plan drafts that described already-delivered work as incomplete.
- Retained only canonical source PDFs/XLSX under `docs/handoff/`; generated exports, traces, logs, caches, and local secrets remain ignored.
- Verified tracked files contain no high-confidence credential patterns; `pip check` passed and `npm audit --audit-level=high` reported zero known vulnerabilities at handoff time.

## First day checklist

1. Read this document, the root README, `docs/ONBOARDING.md`, `CONTRIBUTING.md`, `AGENTS.md`, and `docs/ARCHITECTURE.md`.
2. Copy `.env.example`, install dependencies, migrate a fresh PostgreSQL database, and start the stack.
3. Run the complete verification contract unchanged.
4. Create an actual, provisional, and projected engagement and inspect one output from each.
5. Review the release blockers above with the product owner and assign named owners before changing scope.

When implementation and documentation disagree, treat tested backend behavior and current migrations as the operational truth, then correct the documentation in the same change.
