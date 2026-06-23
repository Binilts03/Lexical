# Codex Web Handoff

## Goal
Make this financial statement preparation product production-ready without mock frontend behavior, disconnected backend paths, lazy legacy implementations, or known build/test failures.

## Product Workflow
The intended user is a chartered accountant managing multiple clients.

Required workflow:
1. User signs in or creates the firm/client/processor/reviewer setup.
2. User opens a client engagement.
3. User uploads Tally XML or connects Zoho Books.
4. Backend processes source data and returns import success/failure, warnings/errors, source summary, and imported trial balance totals.
5. User completes missing note disclosures on a separate user-data page.
6. Processor reviews balance sheet, profit and loss, cash flow, and notes on a draft-preview page, edits note items, and submits for approval.
7. Reviewer comments, returns, or approves on the approval/final page.
8. Final ICAI-format financial statements are exported only when backend validations allow it.

Do not expose tenant IDs, engagement IDs, or other technical IDs to the accountant as workflow inputs.

## Current Local State
Key frontend split already implemented:
- `frontend/src/routes.ts`: route definitions for `/login`, `/setup`, `/upload`, `/workflow/user-data`, `/workflow/draft-preview`, `/output`, and secondary sections.
- `frontend/src/pages/AuthPage.tsx`: separate login and first-engagement setup public pages.
- `frontend/src/components/workbench/WorkbenchShell.tsx`: authenticated app shell with left nav, context strip, workflow stepper, and engagement setup rail.
- `frontend/src/pages/SectionPage.tsx`: non-workflow app sections.
- `frontend/src/App.tsx`: reduced orchestration/state layer; no longer a monolithic UI shell.

Recent fix:
- Authenticated unknown routes now normalize to `/upload`.
- Regression test added in `frontend/src/App.test.tsx`.

Backend/auth changes already present:
- Bearer-token auth flow exists.
- Logout endpoint exists and revokes refresh token sessions.
- Production config rejects unsafe default secrets, local DB URL, and localhost CORS in production mode.

## Verified Locally
Run from `C:\Users\Binil\Documents\NCE_FS_Engine`.

Frontend:
```powershell
$env:PATH='C:\Users\Binil\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin;' + $env:PATH
cd frontend
.\node_modules\.bin\tsc.cmd -b
.\node_modules\.bin\vitest.cmd run --environment jsdom --globals
$env:VITE_API_BASE_URL='/'
.\node_modules\.bin\vite.cmd build
```

Observed result:
- TypeScript compile: exit 0.
- Vitest: `15 passed`.
- Vite production build: exit 0.

Backend:
```powershell
$tempName = ".tmp\pytest-$([guid]::NewGuid().ToString('N'))"
$env:PYTHONPATH='C:\Users\Binil\Documents\NCE_FS_Engine\backend'
pytest backend/tests -q -p no:cacheprovider --basetemp=$tempName
```

Observed result:
- Backend tests passed.
- Warnings remain from `openpyxl` print area definitions in workbook tests.

Live local services restored:
```powershell
cd frontend
.\node_modules\.bin\vite.cmd --host 127.0.0.1 --port 5173

cd backend
$env:PYTHONPATH='C:\Users\Binil\Documents\NCE_FS_Engine\backend'
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Observed:
- `http://127.0.0.1:5173/login` returned HTTP 200.
- `http://127.0.0.1:8000/health` returned `{"status":"ok","service":"nce-fs-engine-api","schema_id":"nce-engagement-state-v1"}`.

Browser QA:
- In-app browser loaded `/login` and `/setup`.
- DOM showed separate public pages.
- Console warnings/errors were empty.
- Screenshot capture worked for `/login`; setup screenshot capture timed out once, but DOM and route checks passed.

## Environment Blockers Found Locally
- Docker is not installed or not on PATH: `docker --version` fails with command not found.
- `docker compose -f docker-compose.prod.yml --env-file .env.production.example config` cannot be verified locally until Docker is available.
- Default backend config expects Postgres at `localhost:5432`; full real local workflows need Postgres/MinIO or a cloud environment with equivalent services.
- `.pytest-tmp` is locked or inaccessible on this Windows machine; backend tests pass when using a fresh `--basetemp`.
- This checkout has no Git remote configured, so it cannot be pushed to Codex web/GitHub from this machine yet.

## Codex Web Setup Recommendation
Codex web works from a GitHub repository. Connect GitHub in Codex web, select the repo/branch, and configure the cloud environment setup script.

Suggested setup script:
```bash
python -m pip install -e backend[dev]
cd frontend
npm ci
cd ..
```

Suggested verification commands for the cloud task:
```bash
cd frontend && npm run build && npm test -- --environment jsdom --globals
cd ..
PYTHONPATH=backend pytest backend/tests -q -p no:cacheprovider --basetemp=.tmp/pytest-cloud
```

If Docker is available in the cloud environment, also run:
```bash
docker compose -f docker-compose.prod.yml --env-file .env.production.example config
```

## Prompt For Codex Web
Continue from this handoff. Audit and finish the frontend/backend product so it is not a mock UI and not a single long workflow page. Preserve the CA financial statement preparation workflow exactly:

- `/login` and `/setup` are separate public pages.
- Authenticated workflow pages are `/upload`, `/workflow/user-data`, `/workflow/draft-preview`, and `/output`.
- The visual shell should follow the provided reference screenshot: dark left nav, compact top context strip, numbered workflow stepper, central task canvas, right engagement setup drawer, no hero/header blocks.
- Backend remains the source of truth for tenants, clients/entities, users, engagement assignment, ingestion state, note readiness, validation blockers, reviewer comments, approval, and final exports.
- Do not expose technical IDs as user workflow inputs.
- Default reporting period for the current task context is FY 2025-26: `2025-04-01` to `2026-03-31`, while accepting FY 2024-25 onward.
- Remove or fix any remaining disconnected frontend controls, mock-only behavior, deployment config gaps, token refresh/logout edge cases, and CI/CD gaps.
- Run frontend compile/tests/build, backend tests, browser QA, and Docker compose validation when available.
