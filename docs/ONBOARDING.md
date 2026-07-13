# Onboarding guide: Lexical

## What this repository is

Lexical is a multi-tenant workbench for chartered accountants preparing financial statements for non-corporate entities. It imports accounting data, persists the preparation and review workflow, and produces validation-gated XLSX and PDF outputs for actual, provisional, and projected engagements.

The backend is authoritative. The browser may retain authentication and navigation state, but tenancy, engagement state, classifications, note readiness, review decisions, billing entitlement, and exports are server-owned.

## Read these first

1. [`README.md`](../README.md) for installation, startup, verification, payment configuration, and deployment.
2. [`AGENTS.md`](../AGENTS.md) for repository invariants and the smallest required checks.
3. [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) for runtime boundaries and request flow.
4. [`docs/HUMAN_DEVELOPER_HANDOFF.md`](HUMAN_DEVELOPER_HANDOFF.md) for the current delivery state, limitations, and release blockers.
5. [`docs/handoff/00_MASTER_PRD.md`](handoff/00_MASTER_PRD.md) before changing financial-statement behavior.

## Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 18, TypeScript, Vite, Vitest |
| API | Python 3.11+, FastAPI, Pydantic |
| Persistence | PostgreSQL 16, SQLAlchemy, Alembic |
| Background work | PostgreSQL-backed ingestion queue and polling worker |
| Object storage | S3-compatible API; MinIO locally |
| Financial outputs | openpyxl, ReportLab, lxml |
| Browser acceptance | Playwright |
| Payments | Razorpay Orders API and signed webhooks |

Runtime dependency versions are pinned in [`backend/pyproject.toml`](../backend/pyproject.toml) and [`frontend/package-lock.json`](../frontend/package-lock.json).

## Repository map

| Path | Responsibility |
| --- | --- |
| `backend/app/api/` | HTTP routes, authentication, tenancy checks, and trust-boundary validation |
| `backend/app/application/` | Workflow orchestration, persistence operations, exports, billing, and review logic |
| `backend/app/domain/` | Parsers and deterministic financial-domain rules |
| `backend/app/persistence/` | SQLAlchemy models and session construction |
| `backend/alembic/` | Schema and row-level-security migrations |
| `backend/tests/` | Backend unit and integration regression suite |
| `frontend/src/` | Accountant workbench, API client, workflow model, and component tests |
| `e2e/` | Running-stack browser acceptance journey |
| `scripts/` | Local stack and verification entry points |
| `docs/handoff/` | Product requirements, canonical schema, source references, and ICAI workbook |
| `.agents/skills/` | Repository-specific development and output-review procedures |

## Request lifecycle

```mermaid
sequenceDiagram
  participant UI as React workbench
  participant API as FastAPI
  participant DB as PostgreSQL
  participant S3 as MinIO or S3
  participant Worker as Ingestion worker

  UI->>API: Bearer-authenticated request
  API->>API: Validate payload, role, and tenant scope
  API->>DB: Read or update authoritative workflow state
  API->>S3: Store uploads or generated exports
  API-->>UI: Canonical state or artifact response
  Worker->>DB: Claim queued ingestion
  Worker->>S3: Read immutable source bytes
  Worker->>DB: Persist normalized ledgers and status
```

For billing, the API creates and reconciles Razorpay orders. Browser-returned fields and webhook bodies are untrusted until their signatures and server-observed order state have been verified.

## First setup

From the repository root on PowerShell:

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e ".\backend[dev]"
npm --prefix frontend ci
.\.venv\Scripts\python -m playwright install chromium
docker compose up -d --wait postgres minio
docker compose run --rm minio-init
.\.venv\Scripts\python -m alembic -c backend/alembic.ini upgrade head
```

Do not overwrite an existing `.env`. It may contain working local credentials. Never reuse a Windows-created `.venv` from WSL.

## Start the application

Bash, WSL, Linux, or macOS with tmux:

```bash
scripts/dev-local.sh migrate
scripts/dev-local.sh up
scripts/dev-local.sh status
```

On PowerShell, use three terminals after starting PostgreSQL and MinIO:

```powershell
# API
.\.venv\Scripts\python -m uvicorn app.main:app --reload --app-dir backend

# Worker
$env:PYTHONPATH = "backend"
.\.venv\Scripts\python -m app.workers.ingestion

# Frontend
npm --prefix frontend run dev
```

The workbench is at `http://127.0.0.1:5173`; API health is at `http://127.0.0.1:8000/health`.

## Verification contract

Run these before requesting review:

```powershell
$env:PYTHONPATH = "backend"
.\.venv\Scripts\python -m pytest backend/tests -q -p no:cacheprovider --basetemp=.tmp/pytest-agent
.\.venv\Scripts\python -m ruff check backend
.\.venv\Scripts\python -m ruff format --check backend
npm --prefix frontend test
npm --prefix frontend run build
docker compose -f docker-compose.prod.yml --env-file .env.production.example config
.\.venv\Scripts\python e2e/run.py
```

The E2E command requires the API and frontend to be running. Financial-output changes also require workbook/PDF inspection under the repository's `nce-fs-output-generation`, `xlsx`, and `pdf` skills; unit tests alone do not prove a statement is professionally usable.

## Conventions that matter

- Create branches with the `codex/` prefix for Codex work; human teams may adopt their own documented equivalent.
- Keep request handlers thin. Put orchestration in `application` and deterministic parsing/rules in `domain`.
- Every persisted business query and mutation must be tenant-scoped.
- Do not silently discard or auto-classify ambiguous ledgers.
- Tally signed balances use positive credits and negative debits in normalized state.
- Treat upload bytes, OAuth responses, and payment callbacks as hostile input.
- Add one focused regression check for non-trivial behavior, then run the full gates before merge.
- Add Alembic migrations for schema changes; do not mutate production schemas at application startup.
- Preserve actual/provisional/projected basis independently of draft/final workflow status.

## Where to make common changes

| Change | Start at | Prove with |
| --- | --- | --- |
| Add an API endpoint | `backend/app/api/`, `backend/app/main.py` | Matching backend API test |
| Change persisted data | `backend/app/persistence/models.py`, `backend/alembic/versions/` | Migration and integration tests |
| Add an import rule | `backend/app/domain/imports/` | Parser test plus ingestion regression |
| Change export content | `backend/app/application/export_generation.py` | Export tests plus visual XLSX/PDF review |
| Change statement framework routing | `backend/app/application/reporting_frameworks.py` | Framework and export tests |
| Change billing | `backend/app/api/billing.py`, `backend/app/application/billing.py` | Test-mode browser and backend entitlement checks |
| Change workflow UI | `frontend/src/App.tsx`, `frontend/src/pages/` | Vitest and Playwright acceptance |
| Change deployment | Compose files, Dockerfiles, `.env.production.example` | Production Compose config and a disposable deployment |

## Git and review workflow

Follow [`CONTRIBUTING.md`](../CONTRIBUTING.md). Keep unrelated work out of the same commit, include migration and rollback implications in the PR, attach generated-output evidence where relevant, and merge only after backend, frontend, production Compose, and E2E checks pass.

If code and documentation disagree, treat current migrations and tested backend behavior as operational truth, then correct the documentation in the same change.
