# NCE FS Engine Agent Instructions

## Repo-Scoped Skills

Codex should discover this repository's reusable skills from `.agents/skills/`.
Use them when the task matches their `SKILL.md` frontmatter:

- `frontend-design`: frontend redesign, UI/UX critique, reference-driven visual work.
- `webapp-testing`: browser QA, screenshots, frontend interaction verification.
- `nce-fs-output-generation`: ICAI NCE financial statement exports, Excel/PDF validation, output-generation rules.
- `xlsx`: Excel workbook inspection, generation, formulas, recalculation, and validation.
- `pdf`: PDF inspection, rendering, form/layout validation, and generated PDF review.
- `docx`: Word/document creation, editing, comments, and tracked-change workflows.

When a relevant skill is needed, read that skill's `SKILL.md` before acting. Resolve any referenced files relative to that skill directory.

## Product Boundary

This is a financial statement preparation engine for chartered accountants managing multiple clients. Keep backend state authoritative for tenants, clients/entities, users, engagement assignment, ingestion state, note readiness, validation blockers, reviewer comments, approvals, and exports.

Do not expose tenant IDs, engagement IDs, or other technical IDs as accountant workflow inputs.

## Verification

Use the smallest checks that prove the change:

```bash
cd frontend && npm test -- --environment jsdom --globals
cd frontend && npm run build
PYTHONPATH=backend pytest backend/tests -q -p no:cacheprovider --basetemp=.tmp/pytest-agent
```

If Docker is available, also validate:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.production.example config
```

Report unavailable tools as environment blockers instead of implying the project failed.
