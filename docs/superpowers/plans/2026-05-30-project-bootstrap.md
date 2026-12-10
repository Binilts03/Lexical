# Project Bootstrap Implementation Plan

> Status: superseded. The original frontend described in this bootstrap plan has been removed. Current recovery is backend-first; any future frontend must be rebuilt from a stable backend preparation contract.

> Historical note: this bootstrap plan has been superseded by `docs/ARCHITECTURE.md`
> and `CONTEXT.md`. The current runtime uses a PostgreSQL-backed ingestion job
> table and polling worker, not a Redis queue.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a buildable monorepo foundation for the NCE Financial Statement Preparation Engine from the handoff documents.

**Architecture:** The repository is split into a FastAPI backend, a React/Vite frontend, and Docker Compose infrastructure for PostgreSQL, MinIO, migration, API, worker, and frontend services. Initial behavior covers schema loading, health checks, and first-pass Tally ledger classification so the project starts from verified domain requirements.

**Tech Stack:** Python 3.11+, FastAPI, jsonschema, PostgreSQL, S3-compatible storage, React 18, TypeScript, Vite, Tailwind CSS, Vitest, pytest.

---

### Task 1: Repository Foundation

**Files:**
- Create: `.gitignore`
- Create: `.env.example`
- Create: `README.md`
- Create: `docker-compose.yml`
- Create: `docs/ARCHITECTURE.md`
- Create: `docs/ONBOARDING.md`
- Copy: `docs/handoff/*`

- [x] **Step 1: Copy authoritative handoff artifacts**

Run:

```powershell
New-Item -ItemType Directory -Force docs\handoff | Out-Null
Copy-Item .\source-documents\00_MASTER_PRD.md docs\handoff\
Copy-Item .\source-documents\02_CANONICAL_JSON_SCHEMA.json docs\handoff\
Copy-Item .\source-documents\03_DATA_IMPORT_SPECIFICATION.md docs\handoff\
Copy-Item .\source-documents\04_NOTE_APPLICABILITY_MATRIX.md docs\handoff\
```

Expected: four handoff documents exist under `docs/handoff/`.

- [x] **Step 2: Add local environment and infrastructure config**

Create `.env.example` with database, S3, JWT, and Vite API variables. Create `docker-compose.yml` with `postgres`, `minio`, `migrate`, `backend`, `worker`, and `frontend` services.

- [x] **Step 3: Document setup**

Create `README.md`, `docs/ARCHITECTURE.md`, and `docs/ONBOARDING.md` with exact install, test, dev, and Docker commands.

### Task 2: Backend Verified Foundation

**Files:**
- Create: `backend/pyproject.toml`
- Create: `backend/tests/test_schema_registry.py`
- Create: `backend/tests/test_classification.py`
- Create: `backend/tests/test_health.py`
- Create: `backend/app/main.py`
- Create: `backend/app/core/config.py`
- Create: `backend/app/domain/schema_registry.py`
- Create: `backend/app/domain/classification.py`
- Copy: `backend/app/schemas/engagement_state.schema.json`

- [x] **Step 1: Write backend tests first**

Tests assert that the canonical schema is valid Draft 7, invalid payloads are rejected, Tally positive balances are credits, Tally negative balances are debits, known Tally groups map to ICAI notes, unknown ledgers remain preserved for review, and `/health` reports the service and schema ID.

- [x] **Step 2: Run tests and verify RED**

Run:

```powershell
.\.venv\Scripts\python -m pytest .\backend
```

Expected: tests fail because `app.domain` and `app.main` do not exist.

- [x] **Step 3: Implement minimal backend code**

Add settings, schema registry, classification dataclasses, and health endpoint. Keep database models out until persistence endpoints are implemented.

- [x] **Step 4: Run tests and verify GREEN**

Run:

```powershell
.\.venv\Scripts\python -m pytest .\backend
```

Expected: all backend tests pass.

### Task 3: Frontend Verified Foundation

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/index.html`
- Create: `frontend/src/App.test.tsx`
- Create: `frontend/src/App.tsx`
- Create: `frontend/src/main.tsx`
- Create: `frontend/src/index.css`
- Create: `frontend/vite.config.ts`
- Create: `frontend/tailwind.config.js`
- Create: `frontend/postcss.config.js`
- Create: `frontend/eslint.config.js`

- [x] **Step 1: Write frontend test first**

Test that the first screen is an engagement setup workflow, includes the mandatory import disclaimer, shows Tally XML, note applicability, and draft export workflow labels.

- [x] **Step 2: Run tests and verify RED**

Run:

```powershell
npm run test --workspace frontend
```

Expected: test fails because `src/App.tsx` does not exist.

- [x] **Step 3: Implement workflow-first UI**

Create a non-marketing first screen focused on engagement setup, import readiness, classification review, notes, validations, and export status.

- [x] **Step 4: Run tests and build**

Run:

```powershell
npm run test --workspace frontend
npm run build --workspace frontend
```

Expected: tests pass and Vite produces a production build.

### Task 4: Final Verification

**Files:**
- Inspect: `git status --short`

- [x] **Step 1: Run backend tests**

Run:

```powershell
.\.venv\Scripts\python -m pytest .\backend
```

Expected: exit code 0.

- [x] **Step 2: Run frontend tests**

Run:

```powershell
npm run test --workspace frontend
```

Expected: exit code 0.

- [x] **Step 3: Run frontend build**

Run:

```powershell
npm run build --workspace frontend
```

Expected: exit code 0.

- [x] **Step 4: Report Docker limitation if still unavailable**

Run:

```powershell
docker --version
```

Expected if Docker is missing: report that Docker Desktop must be installed before `docker compose up --build` can be verified.
