# Lexical

Lexical is a multi-tenant financial-statement preparation platform for chartered accountants managing non-corporate entity engagements. It accepts finalized accounting data, supports **actual**, **provisional**, and **projected** statement bases, and produces validation-gated Excel and PDF financial statements aligned with the ICAI Guidance Note workflow.

The backend is authoritative for firms, users, clients, engagements, imports, classifications, note readiness, reviewer actions, approvals, billing entitlements, and exports. The frontend is a workbench over that state; tenant and engagement identifiers are never accountant-entered workflow fields.

## What is implemented

- Firm signup, bearer-token login, refresh, logout, and tenant-scoped users.
- Client entities and annual engagements with separate statement basis and workflow status.
- Trial-balance ingestion from Tally XML, Tally NCE XML, Excel, CSV, and Zoho Books packages.
- Durable raw-ingestion records, a PostgreSQL-backed processing queue, and a polling worker.
- Ledger classification, manual overrides, compliance profiles, note schedules, validation blockers, reviewer comments, approval, return, and roll-forward flows.
- Draft/final XLSX and PDF generation with statement-basis labels and output-readiness gates.
- Razorpay checkout orders, signature verification, webhook verification, and tenant entitlement activation.
- Docker Compose development and production topology, migrations, CI, and a real browser E2E gate.

Lexical prepares statements from supplied accounting data. It is not an ERP: it does not create vouchers, post journals, calculate tax, run payroll, or modify the source accounting system.

## Architecture

```mermaid
flowchart LR
  Browser["React workbench"] --> API["FastAPI API"]
  API --> DB["PostgreSQL 16"]
  API --> Storage["S3-compatible storage"]
  Worker["Ingestion worker"] --> DB
  Worker --> Storage
  API --> Razorpay["Razorpay Orders API"]
```

| Area | Technology |
| --- | --- |
| Frontend | React 18, TypeScript, Vite, Nginx in production |
| Backend | Python 3.11+, FastAPI, SQLAlchemy, Alembic |
| Data | PostgreSQL 16 |
| Jobs | PostgreSQL-backed ingestion queue and polling worker |
| Files | S3-compatible storage; MinIO locally |
| Output | openpyxl, ReportLab, lxml |
| Payments | Razorpay Orders API and signed webhooks |

New engineers should start with [docs/ONBOARDING.md](docs/ONBOARDING.md). The detailed module map and invariants are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and the current delivery state is in [docs/HUMAN_DEVELOPER_HANDOFF.md](docs/HUMAN_DEVELOPER_HANDOFF.md).

## Repository map

```text
backend/                 FastAPI application, migrations, worker, and tests
frontend/                React workbench and frontend tests
e2e/                     Playwright browser acceptance gate
scripts/                 Local stack and verification entry points
docs/                    Architecture, contracts, handoff, and source references
docs/handoff/            Canonical PRD, schemas, ICAI references, and templates
.agents/skills/          Repository-scoped development and output-review skills
domains/lexical-product/ Ongoing product-stewardship loop
```

## Prerequisites

- Python 3.11 or newer
- Node.js 22 and npm
- Docker Desktop with Docker Compose
- Bash and tmux for the one-command local launcher; Windows users can use WSL or the manual commands below

## First-time setup

If `.env` already exists, review and retain it; do not overwrite working credentials. Otherwise create it from the example.

PowerShell:

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e ".\backend[dev]"
npm --prefix frontend ci
docker compose up -d --wait postgres minio
docker compose run --rm minio-init
.\.venv\Scripts\python -m alembic -c backend/alembic.ini upgrade head
```

Bash/WSL/Linux/macOS:

```bash
test -f .env || cp .env.example .env
python -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e './backend[dev]'
npm --prefix frontend ci
docker compose up -d --wait postgres minio
docker compose run --rm minio-init
.venv/bin/python -m alembic -c backend/alembic.ini upgrade head
.venv/bin/python -m playwright install chromium
```

Review `.env` before starting. The example contains local-only credentials and disables Razorpay checkout until test credentials and amounts are supplied.

For WSL, install Python, Node, and tmux inside WSL and enable Docker Desktop integration for that distribution. Create the virtual environment inside WSL; do not reuse a Windows-created `.venv`.

## Run locally

The harness launcher starts PostgreSQL, MinIO, the API, ingestion worker, and frontend in one tmux session:

```bash
scripts/dev-local.sh up
scripts/dev-local.sh status
scripts/dev-local.sh logs api
scripts/dev-local.sh down --all
```

On PowerShell, start infrastructure once, then keep each application command running in its own terminal from the repository root.

```powershell
# Terminal 1: infrastructure and API
docker compose up -d --wait postgres minio
.\.venv\Scripts\python -m uvicorn app.main:app --reload --app-dir backend
```

```powershell
# Terminal 2: ingestion worker
$env:PYTHONPATH = "backend"
.\.venv\Scripts\python -m app.workers.ingestion
```

```powershell
# Terminal 3: frontend
npm --prefix frontend run dev
```

| Service | Local address |
| --- | --- |
| Web app | <http://127.0.0.1:5173> |
| API health | <http://127.0.0.1:8000/health> |
| PostgreSQL | `localhost:5432` |
| MinIO API | <http://127.0.0.1:9000> |
| MinIO console | <http://127.0.0.1:9001> |

## Verification

Run the complete regression sweep from the repository root:

```bash
PYTHON_BIN=.venv/bin/python scripts/verify.sh
.venv/bin/python e2e/run.py
```

Equivalent focused commands:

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

The E2E gate expects the frontend on port `5173` and API on port `8000`. It creates a real provisional engagement, verifies persisted backend state, and saves trace/video evidence under the ignored `e2e/artifacts/` directory.

Provision Chromium once before the first local E2E run:

```powershell
.\.venv\Scripts\python -m playwright install chromium
```

A healthy stack returns JSON with `"status":"ok"` from `/health`, loads the web app on port `5173`, and shows all five service ports as up in `scripts/dev-local.sh status`. Use `scripts/dev-local.sh logs api|worker|web` for harness-managed processes; use `docker compose logs postgres minio` for infrastructure. Stop manual processes with `Ctrl+C`, then run `docker compose stop postgres minio` to preserve local volumes.

## Statement bases and exports

`ACTUAL`, `PROVISIONAL`, and `PROJECTED` are engagement-level values independent of draft/final workflow status:

- **Actual** uses finalized balances for the completed reporting period.
- **Provisional** uses balances still subject to finalization or year-end adjustment.
- **Projected** uses forecast balances and preparer-supplied assumptions; it is not a statement of achieved results.

Draft output is a reviewable work product and may still change. Final output is released only after the required validation and approval state is complete. A final provisional or projected statement remains provisional or projected; final does not convert its basis to actual.

The selected basis is persisted in PostgreSQL, returned by the API, shown in the workbench, included in filenames and face-statement headings, and accompanied by the appropriate cautionary notice.

Exports remain blocked until required workflow validations pass. Do not weaken these gates or generate a final output from browser-only state.

## Razorpay configuration

Razorpay is disabled when plan amounts are zero or credentials are absent. For development and verification, use Razorpay **test mode only**:

```dotenv
RAZORPAY_KEY_ID=rzp_test_...
RAZORPAY_KEY_SECRET=...
RAZORPAY_WEBHOOK_SECRET=...
RAZORPAY_MONTHLY_AMOUNT_PAISE=...
RAZORPAY_ANNUAL_AMOUNT_PAISE=...
RAZORPAY_CURRENCY=INR
```

Configure the webhook endpoint as:

```text
https://your-domain.example/billing/webhooks/razorpay
```

The backend verifies checkout fields returned by the browser, accepts `order.paid` and `payment.captured`, verifies the raw-body webhook HMAC, reconciles the Razorpay order, and then activates the tenant entitlement. Never expose the key secret or webhook secret to the frontend. The current integration uses Razorpay orders plus Lexical-managed monthly/annual expiry; it does not yet use Razorpay's recurring Subscriptions API.

## Production deployment

```powershell
Copy-Item .env.production.example .env.production
# Replace every placeholder and review allowed hosts/CORS.
docker compose -f docker-compose.prod.yml --env-file .env.production up --build -d
```

Production Compose runs migrations before the API and worker, keeps PostgreSQL and MinIO off public host ports, serves the frontend through Nginx, and proxies `/auth`, `/engine`, `/billing`, and `/health` to FastAPI.

Before public traffic:

1. Replace every example secret and database/storage credential.
2. Configure HTTPS, DNS, `ALLOWED_HOSTS`, and `CORS_ALLOWED_ORIGINS`.
3. Configure object-storage durability and backups.
4. Set the public Zoho redirect URI if Zoho import is enabled.
5. Complete Razorpay test-mode checkout and webhook verification before switching credentials.

## Documentation

- [Human developer handoff](docs/HUMAN_DEVELOPER_HANDOFF.md)
- [Developer onboarding](docs/ONBOARDING.md)
- [Contribution and review workflow](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Documentation index](docs/index.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Master product requirements](docs/handoff/00_MASTER_PRD.md)
- [Canonical engagement schema](docs/handoff/02_CANONICAL_JSON_SCHEMA.json)
- [Import specification](docs/handoff/03_DATA_IMPORT_SPECIFICATION.md)
- [Note applicability matrix](docs/handoff/04_NOTE_APPLICABILITY_MATRIX.md)
- [Production deployment notes](docs/deployment-vercel-supabase.md)

Source PDFs and the ICAI workbook template are intentionally retained under `docs/handoff/`; generated text dumps, test traces, screenshots, caches, and local secrets are intentionally excluded.

## Contribution rules

- Keep tenant-scoped backend state authoritative.
- Never ask accountants to enter technical IDs.
- Validate all uploads, external callbacks, and cross-tenant access at the trust boundary.
- Add the smallest runnable check for non-trivial logic.
- Use a feature branch and run the verification commands above before opening a PR.
- Preserve formula integrity and visually review generated Excel/PDF changes with the repository output-generation skills.

See [AGENTS.md](AGENTS.md) for the concise repository rules, [CONTRIBUTING.md](CONTRIBUTING.md) for the review contract, and [docs/HUMAN_DEVELOPER_HANDOFF.md](docs/HUMAN_DEVELOPER_HANDOFF.md) for the current delivery state and next engineering priorities.
