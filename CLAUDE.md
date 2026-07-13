# Lexical Operating Context

Lexical is a multi-tenant SaaS application for chartered accountants preparing ICAI Guidance Note-compliant actual, provisional, and projected financial statements for non-corporate entities.

## Stack and commands

- Backend: Python 3.11+, FastAPI, SQLAlchemy, PostgreSQL, S3-compatible storage.
- Frontend: React 18, TypeScript, Vite.
- Outputs: openpyxl for Excel and ReportLab for PDF.
- Local stack: `scripts/dev-local.sh up`; first run: `scripts/dev-local.sh migrate`.
- Regression checks: `scripts/verify.sh`.
- Browser gate, against a running stack: `python e2e/run.py`.

Read `AGENTS.md` first for golden rules and the repository map. Product requirements live in `docs/handoff/`; architecture lives in `docs/ARCHITECTURE.md`.

## Knowledge base (full model: `ARCHITECTURE.md`)

Artifacts are global, foldered by kind: `signals/` holds feedback, ideas, friction, and observations; `docs/` holds durable analyses, decisions, and learnings. A `domain:` frontmatter field links an artifact to one or more loops. Artifacts are never duplicated under a domain.

Domains under `domains/*/` are recurring agent loops. Each domain README owns the loop charter, current focus, inline backlog, and append-only Timeline. Each artifact folder's README is its schema.

Reuse before creating:

- Start with only `signal` and `doc`; add a kind only after it earns a distinct status machine, queryable fields, and body shape.
- Add work to an existing domain unless it is a separable workstream with its own cadence.
- Append one short entry to `LOG.md` when a major work bulk ships.

Kinds now: signal and doc.
Domains now: `lexical-product`.
