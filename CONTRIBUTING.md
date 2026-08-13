# Contributing to Lexical

## Before coding

- Read `AGENTS.md`, `docs/ONBOARDING.md`, `SECURITY.md`, and the relevant product requirements under `docs/handoff/`.
- Start from an up-to-date `main` and create a focused feature branch.
- Confirm whether the change affects tenancy, financial output, migrations, external integrations, or production operations; those areas require explicit acceptance evidence.

## Development rules

- Keep backend state authoritative and tenant-scoped.
- Validate uploads, OAuth responses, payment callbacks, and all cross-tenant access at the boundary.
- Prepare financial statements only from finalized reporting-period balances; draft/final controls review and release status.
- Do not bypass export blockers or weaken a test merely to make CI pass.
- Do not commit credentials, customer data, generated exports, browser traces, caches, or local environment files.
- Add the smallest regression test that fails before the fix and passes after it.
- Add an Alembic migration for every persistent schema change.

## Required checks

From the repository root:

```powershell
$env:PYTHONPATH = "backend"
.\.venv\Scripts\python -m pytest backend/tests -q -p no:cacheprovider --basetemp=.tmp/pytest-agent
.\.venv\Scripts\python -m ruff check backend
.\.venv\Scripts\python -m ruff format --check backend
npm --prefix frontend test
npm --prefix frontend run build
docker compose -f docker-compose.prod.yml --env-file .env.production.example config
```

Start the stack and run the browser gate for user-visible, authentication, persistence, payment, deployment, or cross-layer workflow changes:

```powershell
.\.venv\Scripts\python e2e/run.py
```

For financial-output changes, also follow `.agents/skills/nce-fs-output-generation/references/output-checklist.md` and visually inspect generated XLSX/PDF files. A chartered accountant owns financial-content acceptance.

## Pull requests

A reviewable PR contains:

- a concise user-visible outcome;
- scope and non-goals;
- tests and manual acceptance evidence;
- migration, rollback, security, and data implications;
- screenshots or generated-output evidence when behavior is visual;
- no unrelated formatting, generated files, or local artifacts.

All GitHub checks must pass before merge: backend, frontend, production Compose, and E2E.

When dependencies change, also run `.\.venv\Scripts\python -m pip check` and `npm --prefix frontend audit --audit-level=high`, and explain any accepted advisory in the PR.

## Database changes

- Generate a new revision under `backend/alembic/versions/`; never edit an already-deployed migration.
- Test upgrade from the previous head against PostgreSQL, not SQLite alone.
- Describe data backfill and rollback implications in the PR.
- Preserve row-level security and tenant isolation for new business tables.

## External integrations

- Use Razorpay test mode for payment development. Never expose key secrets or webhook secrets to the frontend.
- Use non-production Zoho credentials and redact tokens from logs and evidence.
- Make retries and callbacks idempotent before enabling production traffic.

## Handoff standard

Do not call work complete until another engineer can reproduce it from the documented commands, understand remaining limitations, and locate the relevant code and tests without private context.
