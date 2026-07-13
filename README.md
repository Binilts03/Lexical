# Lexical

Cloud SaaS for preparing ICAI Guidance Note-compliant actual, provisional, and projected financial statements for non-corporate entities. Each engagement records its statement basis separately from draft/final workflow status, and generated Excel/PDF outputs carry the basis label and the normal validation gates. The source handoff artifacts are copied into `docs/handoff/` and the canonical engagement JSON schema is also available to the backend at `backend/app/schemas/engagement_state.schema.json`.

## Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 18, Vite, Nginx production container |
| Backend | Python 3.11+, FastAPI |
| Data | PostgreSQL 16, SQLAlchemy, JSONB-ready engagement state |
| Jobs | PostgreSQL-backed ingestion job table with deployable polling worker |
| Storage | S3-compatible storage, MinIO for local development |
| Files | openpyxl, lxml, ReportLab |

## Local Prerequisites

- Python 3.11 or newer
- Docker Desktop for full local infrastructure

This machine currently has Python 3.12 and Docker Desktop available.

## Quick Start

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e ".\backend[dev]"
```

Run checks:

```powershell
.\.venv\Scripts\python -m pytest .\backend
```

Run the app without Docker:

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --reload --app-dir backend
```

Full infrastructure once Docker is available:

```powershell
docker compose up --build
```

## Production Container Deployment

The production path is container-first so the app does not depend on local PowerShell,
Node, Python, or PATH state. Use this on a cloud VM or container host with Docker
Compose installed.

```powershell
Copy-Item .env.production.example .env.production
# Edit .env.production and replace every secret placeholder.
docker compose -f docker-compose.prod.yml --env-file .env.production up --build -d
```

Production compose behavior:

- Serves the React app from Nginx on `HTTP_PORT`, default `80`.
- Proxies `/auth`, `/engine`, `/billing`, and `/health` from Nginx to the internal FastAPI backend.
- Runs Postgres and MinIO on the private Docker network without public host ports.
- Runs `alembic upgrade head` before starting the backend and worker.
- Sets `APP_ENV=production`, disables local header auth, and disables OpenAPI docs.

Required before public traffic:

- Replace `SECRET_KEY`, `POSTGRES_PASSWORD`, `S3_ACCESS_KEY_ID`, and `S3_SECRET_ACCESS_KEY`.
- Point DNS and TLS termination at the cloud host. If TLS is terminated by a reverse proxy,
  forward traffic to the `frontend` service.
- Set `ZOHO_REDIRECT_URI` to the public HTTPS origin before enabling Zoho import.
- To enable payments, set all `RAZORPAY_*` credentials and plan amounts, then configure a Razorpay webhook for `order.paid` and `payment.captured` at `https://your-domain.example/billing/webhooks/razorpay`. Use a distinct webhook secret and enter the same value as `RAZORPAY_WEBHOOK_SECRET`.

## Product Boundaries

The engine prepares financial statements from already-finalized accounting data. It must not create vouchers, post journal entries, compute taxes, perform payroll, access Tally directly, or act as an ERP.

Core flows from the handoff:

1. Create a tenant-scoped CA firm account, client entity, and annual engagement.
2. Profile the entity, period, first-year/comparative status, rounding basis, and MSME AS applicability.
3. Import trial balance data from ordinary Tally XML first, with optional Tally NCE XML, Excel, CSV, or manual-entry validation paths.
4. Classify every ledger to ICAI note lines, with user confirmation for ambiguous or split balances.
5. Capture non-derivable note data, validations, signatory details, and reviewer overrides.
6. Generate draft or final Excel/PDF outputs after validation gates pass.

## Handoff Documents

- `docs/handoff/00_MASTER_PRD.md`
- `docs/handoff/02_CANONICAL_JSON_SCHEMA.json`
- `docs/handoff/03_DATA_IMPORT_SPECIFICATION.md`
- `docs/handoff/04_NOTE_APPLICABILITY_MATRIX.md`
- `docs/handoff/75640asb61187a.xlsx`
- `docs/handoff/75516asb61093-a.pdf`
- `docs/handoff/86963asb-aps1419-faq-gn-of-fs-of-nces.pdf`

## Frontend Status

The frontend is now a backend-backed CA engagement workbench. It must remain connected
to canonical backend state; do not reintroduce browser-only client or engagement data.

## Agent Skills

Repo-local agent skills live in `.agents/skills/` so Codex can discover them in local and web/cloud sessions. Downloaded skills from the Anthropic skills repository are retained there with source metadata in `.agents/skills/README.md`.

- Use `frontend-design` only when rebuilding a fresh frontend against a stable backend contract.
- Use `webapp-testing` for browser verification after the new frontend exists.
- Use `xlsx`, `docx`, and `pdf` for generated workbook, document, and PDF workflows.
- Use `nce-fs-output-generation` for ICAI NCE-specific Excel/PDF/document export rules, handoff-document alignment, and export validation gates.
