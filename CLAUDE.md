# Project Instructions

## Tech Stack

- Backend: Python 3.11+, FastAPI, SQLAlchemy, Celery, Redis, PostgreSQL, S3-compatible storage.
- Frontend: React 18, TypeScript, Vite, Tailwind CSS.
- File processing: lxml for Tally XML, openpyxl for Excel, WeasyPrint for PDF.

## Build And Run

- Backend install: `.\.venv\Scripts\python -m pip install -e ".\backend[dev]"`
- Backend tests: `.\.venv\Scripts\python -m pytest .\backend`
- Backend dev server: `.\.venv\Scripts\python -m uvicorn app.main:app --reload --app-dir backend`
- Frontend install: `npm install`
- Frontend dev server: `npm run dev --workspace frontend`
- Frontend tests: `npm run test --workspace frontend`
- Frontend build: `npm run build --workspace frontend`
- Full local stack: `docker compose up --build`

## Product Rules

- Treat `docs/handoff/` as the source of product requirements.
- Every persisted business row must be tenant-scoped by `tenant_id`.
- Client entities and engagements are distinct. Roll-forward only happens within the same entity.
- Do not create accounting entries, suggest journal entries, compute tax, maintain payroll, or access Tally directly.
- Do not discard imported ledger balances. Unknown balances must stay unclassified for user review.
- Tally NCE XML sign convention: positive means credit, negative means debit.
- Preserve fixed ICAI note numbering. Hide non-applicable notes without renumbering.

## Code Style

- Keep domain logic separate from API routes.
- Prefer small modules with explicit dataclasses or Pydantic models for financial transformations.
- Use structured parsers for XML, Excel, CSV, and JSON instead of ad hoc string parsing.
- Add tests before production behavior changes.
