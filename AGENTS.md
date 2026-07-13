# Lexical Agent Instructions

Lexical is a multi-tenant financial-statement preparation SaaS for chartered accountants.

## Project Map

```text
backend/          FastAPI, domain/application logic, persistence, migrations, tests
frontend/         React/Vite workbench and component tests
e2e/              Running-stack Playwright journeys
docs/             Architecture, product requirements, deployment, and handoff sources
scripts/          Local developer and verification commands
domains/          Recurring agent-loop state
.agents/skills/   Repository-specific operating skills
```

## Repo-Scoped Skills

Codex should discover this repository's reusable skills from `.agents/skills/`.
Use them when the task matches their `SKILL.md` frontmatter:

- `frontend-design`: frontend redesign, UI/UX critique, reference-driven visual work.
- `webapp-testing`: browser QA, screenshots, frontend interaction verification.
- `nce-fs-output-generation`: ICAI NCE financial statement exports, Excel/PDF validation, output-generation rules.
- `xlsx`: Excel workbook inspection, generation, formulas, recalculation, and validation.
- `pdf`: PDF inspection, rendering, form/layout validation, and generated PDF review.
- `docx`: Word/document creation, editing, comments, and tracked-change workflows.
- `dev-local`: start, inspect, restart, or stop the Lexical local stack.
- `pr`: verify a completed change through the running app and regression gates before shipping.

When a relevant skill is needed, read that skill's `SKILL.md` before acting. Resolve any referenced files relative to that skill directory.

## Product Boundary

This is a financial statement preparation engine for chartered accountants managing multiple clients. Keep backend state authoritative for tenants, clients/entities, users, engagement assignment, ingestion state, note readiness, validation blockers, reviewer comments, approvals, and exports.

Do not expose tenant IDs, engagement IDs, or other technical IDs as accountant workflow inputs.

## Where to Look

| Need | Source of truth |
| --- | --- |
| Architecture and module boundaries | `docs/ARCHITECTURE.md` |
| Product and ICAI output requirements | `docs/handoff/` |
| Canonical engagement state | `backend/app/schemas/engagement_state.schema.json` |
| Local stack and browser gate | `.agents/skills/dev-local/SKILL.md`, `e2e/README.md` |
| Knowledge artifacts and active loops | `ARCHITECTURE.md`, `domains/` |
| Documentation index | `docs/index.md` |

## Verification

Use the smallest checks that prove the change:

```bash
cd frontend && npm test
cd frontend && npm run build
PYTHONPATH=backend pytest backend/tests -q -p no:cacheprovider --basetemp=.tmp/pytest-agent
ruff check backend
ruff format --check backend
```

If Docker is available, also validate:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.production.example config
```

Report unavailable tools as environment blockers instead of implying the project failed.
