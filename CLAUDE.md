# Lexical Operating Context

Lexical is a multi-tenant SaaS application for chartered accountants preparing ICAI Guidance Note-compliant financial statements for non-corporate entities from finalized reporting-period balances.

## Stack and commands

- Backend: Python 3.11+, FastAPI, SQLAlchemy, PostgreSQL, S3-compatible storage.
- Frontend: React 18, TypeScript, Vite.
- Outputs: openpyxl for Excel and ReportLab for PDF.
- Local stack: `scripts/dev-local.sh up`; first run: `scripts/dev-local.sh migrate`.
- Regression checks: `scripts/verify.sh`.
- Browser gate, against a running stack: `python e2e/run.py`.

Read `AGENTS.md` first for golden rules and the repository map. Human onboarding is in `docs/ONBOARDING.md`; review requirements are in `CONTRIBUTING.md`; product requirements live in `docs/handoff/`; runtime architecture lives in `docs/ARCHITECTURE.md`.

## Verification

- Backend: `PYTHONPATH=backend pytest backend/tests -q -p no:cacheprovider --basetemp=.tmp/pytest-agent`
- Backend lint/format: `ruff check backend` and `ruff format --check backend`
- Frontend: `npm --prefix frontend test` and `npm --prefix frontend run build`
- Production topology: `docker compose -f docker-compose.prod.yml --env-file .env.production.example config`
- Browser gate: start the API and frontend, then run `python e2e/run.py`

Financial-output changes additionally require the repository `nce-fs-output-generation`, `xlsx`, and `pdf` procedures and human financial-content review.

## Key entry points

- API registration: `backend/app/main.py`
- Persistence: `backend/app/persistence/models.py`
- Workflow state: `backend/app/application/engagement_state.py`
- Export routing and generation: `backend/app/application/reporting_frameworks.py`, `backend/app/application/export_generation.py`
- Billing: `backend/app/api/billing.py`, `backend/app/application/billing.py`
- Frontend orchestration: `frontend/src/App.tsx`
- CI and E2E: `.github/workflows/ci.yml`, `e2e/run.py`

## Knowledge base (full model: `ARCHITECTURE.md`)

Artifacts are global, foldered by kind: `signals/` holds feedback, ideas, friction, and observations; `docs/` holds durable analyses, decisions, and learnings. A `domain:` frontmatter field links an artifact to one or more loops. Artifacts are never duplicated under a domain.

Domains under `domains/*/` are recurring agent loops. Each domain README owns the loop charter, current focus, inline backlog, and append-only Timeline. Each artifact folder's README is its schema.

Reuse before creating:

- Start with only `signal` and `doc`; add a kind only after it earns a distinct status machine, queryable fields, and body shape.
- Add work to an existing domain unless it is a separable workstream with its own cadence.
- Append one short entry to `LOG.md` when a major work bulk ships.

Kinds now: signal and doc.
Domains now: `lexical-product`.
