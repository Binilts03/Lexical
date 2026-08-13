# Backend Remediation Capstone Audit Report

Date: 2026-07-26

This is the closing report for the full backend audit + remediation engagement: architecture
dissection, database schema review against product requirements, route-by-route consistency and
logic verification, and end-to-end proof that the sanitized Tally fixture ingests correctly from the upload
screen through to the trial balance that feeds the balance sheet.

## 1. Scope and Method

Four parallel audits seeded a 48-item remediation plan:

1. All 9 API routers (~60 routes) for consistency, auth, tenancy, and error semantics.
2. ORM models vs Alembic migrations vs product/ICAI requirements (`docs/handoff/*`).
3. Domain and application logic for financial-statement correctness and pipeline integrity.
4. Compliance with Indian GAAP / Schedule III / Guidance Note rules baked into the exporters.

Execution rules honored throughout: minimal diffs, no git mutations, no edits to user-owned
frontend files (only `frontend/src/api/client.ts` and `frontend/src/App.test.tsx` were touched,
as pre-agreed). DB hardening was pragmatic per decision: app-level tenancy enforcement, no
composite FK rewrites, no real RLS policies.

## 2. Architecture Dissection (verified)

- **API**: FastAPI app (`backend/app/main.py`). Routers: `setup`, `ingestions`,
  `engagement_state`, `classifications`, `engine`, `compliance`, `exports`, `auth`, `billing`.
  Helper modules: `errors` (typed exception → HTTP translation), `upload_utils`, `workflow_auth`.
- **Domain**: `imports/tally_xml.py`, `imports/excel_csv.py` (header-signature dispatch),
  `classification.py` (rules), `schema_registry.py` (engagement-state schema).
- **Application**: `ingestion.py` (parse/validate), `ingestion_processing.py` (normalize, merge,
  classify, auto-approve), `import_persistence.py`, `classification_persistence.py`,
  `engagement_state.py` (aggregate payload), `export_generation.py`, `roll_forward.py`,
  `review_findings.py`.
- **Persistence**: SQLAlchemy models + Alembic 0001–0007; `persistence/session.py` hardened for
  Supabase transaction pooler (`pool_pre_ping`, `prepare_threshold=None`).
- **Worker**: `app/workers/ingestion.py` claims `QUEUED` jobs via `FOR UPDATE SKIP LOCKED`.
- **Frontend**: React/Vite workbench; only reads/writes backend through `/api/*`.
- **Tenancy** (ADR): app-layer isolation. Every ORM query filters by `tenant_id`; mutating routes
  derive `tenant_id` from the JWT and 403 on mismatched client-supplied IDs. RLS is enabled only
  as a PostgREST direct-connection lockdown.
- **State machine**: engagement `DRAFT → IN_REVIEW → APPROVED → EXPORTED`; `POST
  /engine/engagements/{id}/reopen` (EXPORTED-only) returns to DRAFT. Note/section lifecycle
  `DRAFT → SUBMITTED → APPROVED | CHANGES_REQUESTED`, with workflow events recorded.

## 3. Database Schema Verdict

**Superseded accounting-basis note (2026-08-13):** Lexical now prepares financial statements
from finalized actual balances only. Migration `20260813_0011` deletes non-actual engagements and
their dependent data, removes the persistence column and enum, and replaces the actual-only
finalisation payload with `source_confirmation`.

**Matches requirements after remediation.** Corrective migration `0006` added: `users.role` NOT
NULL with backfill; hot-path indexes (`entity_id`, `engagement_id`, `tenant_id` composites);
`ix_refresh_token_sessions_user_active` (partial) in both migration and ORM. Migration `0007`
added `raw_ingestions.balance_convention`. Other hardening delivered earlier in the plan: a
partial unique index deduping active ingestion jobs per engagement, and `statement_basis` as the
single source of truth for the engagement's accounting basis. No structural gaps remain against
`docs/handoff/*` requirements.

## 4. Route Consistency Verdict

Every router was read line-by-line. Inconsistencies found are all fixed (see §6, items 22–33):
missing reopen route, approval without fresh validation re-check, roll-forward allowing mutation
of exported engagements, reviewer unable to read approval state, duplicate-email 500, ad-hoc
`HTTPException`/`try/except` error mapping, an N+1 in `list_engagements`, unauthenticated
compute endpoints, unguarded billing mutations, trial lifecycle never enforced, and `tenant_id`
trusted from request bodies. Error semantics are now uniform: domain code raises typed
exceptions; `app/api/errors.py` is the single translation layer.

## 5. Sanitized Tally Fixture End-to-End Verdict: WORKS

Confirmed by both tests and a live-stack browser run.

- Unit/integration evidence:
  - `test_ingestion_api_processes_trial_balance_xml_as_primary_tally_package_file` (tests/api/test_ingestion_api.py)
  - `test_ingestion_api_process_creates_classifications_for_trial_balance_xml` (same file)
  - `test_process_tally_package_merges_trial_balance_with_ledger_master` (test_ingestion_processing.py)
  - `test_official_tally_trial_balance_report_rows_classify_by_report_group_name` (test_classification.py)
  - `test_tally_trial_balance_fallback_requires_manual_opening_balances` (test_import_core_v2.py)
  - `test_engagement_state_api_populates_prior_year_statement_totals` (test_engagement_state_api.py)
- Live-stack evidence (dev-local + Playwright, this machine): uploaded the actual
  the sanitized Tally fixture through the Data Ingestion screen → `raw_ingestions` row `VALIDATED`,
  `source_channel=TALLY_XML`; `normalized_ledgers` = 32 rows; the workbench trial-balance table
  rendered all 32 ledgers + total with Indian digit grouping. This trial balance is exactly the
  data the balance-sheet/P&L exporters and the engine compute endpoints consume.

Known-by-design behavior: a standalone Tally trial-balance XML carries no opening balances, so
the pipeline emits `TALLY_TRIAL_BALANCE_OPENING_BALANCES_REQUIRED` at INFO severity and the
balance sheet asks for prior-year figures (per the schema's PY data-entry contract).

## 6. Findings → Fixes (48 items)

**Phase 1 — financial-statement correctness**
1. Balance sheet: removed residual plug; unknown `schedule3_group` and unclassified accounts now render explicitly as "Unclassified".
2. P&L: removed `reverse_map` fallback and `report_group` heuristic; unknowns are explicit.
3. Excel rounding: real rounding to 2 decimals (replace-then-add) in balance sheet, P&L, note schedules.
4. Tally DSP* both-nesting fixed; DSPNETVALUE preferred.
5. Tally bill-wise allocations are signed — explicit allocations preserved.
6. Classification: substring matching → word-boundary; `son`/`sons` removed (Proprietorship already maps via `proprietary`).
7. `constitution_of_business` now an enum + LLP added to Company.
8. Memo sheet excluded from FINAL; note numbering skips it.
9. Export staleness flags in payload + memo UI.
10. `NOTE_DRAFT` required for note export override reasons.
11. Review findings dead code — superseded by item 40 (comparatives computed from prior-year totals).
12. Subtotal-prune only when TB-driven rows exist.

**Phase 2 — pipeline integrity**
13. Excel/CSV import re-asserts a mapped ledger on every row.
14. Trial-balance-only Tally XML merges ledger master rows for classification.
15. Tally parser preserves parent groups from trial-balance report structure.
16. Dedupe window for pending Tally re-uploads (retry markers cleared).
17. `balance_convention` recorded on raw ingestions + worker auto-approval.
18. Process response acknowledges counts.
19. Group-name collisions deterministic via report-group source.
20. Unmapped `statement_line` now an ingestion validation error.
21. Sub-group reconciliation differences emit import issues.

**Phase 3 — workflow & API**
22. `POST /engine/engagements/{id}/reopen` restored; frontend updated; `EXPORTED` blocks mutations.
23. Approve re-checks blockers at approval time (server + tests).
24. Roll-forward blocks non-DRAFT source engagements.
25. Reviewer role can read blockers/approval events; assign checks assignee exists.
26. Duplicate email → 409 `email_already_registered`; bootstrap email-conflict edge handled.
27. Typed domain exceptions; single error-translation layer (`errors.py`).
28. N+1 in `list_engagements` eliminated.
29. Auth (`require_engagement_access`) on engine `compute-*` and `review-events` endpoints.
30. Billing: guards on checkout/portal/webhook when billing disabled; consistent invoice schema.
31. Trial lifecycle: `trial_ends_at` on subscriptions, set on create/checkout, past-due enforcement.
32. `tenant_id` derived from JWT for tenant mutations; bootstrap creates tenant; request-model fields removed; frontend sends header only.
33. Consistency: `worker_source_channels` on config, upload-size test via dependency override, removed `dev.db`.

**Phase 4 — database hardening**
34. `users.role` NOT NULL + backfill (migration 0006 + ORM).
35. Hot-path indexes (0006 + ORM).
36. `ix_refresh_token_sessions_user_active` in ORM.
37. Session engine hardened for Supabase pooler.
38. Accounting-basis selector removed by `20260813_0011`; finalized-source confirmation is now
    the only preparation gate.
39. Partial unique index deduping active ingestion jobs.

**Phase 5 — payload truth & tests**
40. PY comparative totals in statements payload (replaces the dead review-findings path).
41. CY-only ingestion pipeline — **documented deferral** (`period: "PY"` schema promise deferred; code comment added).
42. AS-3 cash-flow auto-derivation — **documented deferral** (user-entered; `net_change_in_cash_py` always null).
43. MSME disclosure: point-in-time only — **documented limitation**.
44. Current/non-current bifurcation input descoped in schema docs.
45. JWT-path tests: one per previously-untested router (setup, ingestion, classification, billing, compliance).
46. Test blind spots documented (see §8).

**Phase 6 — verification & docs**
47. Full gates + browser smoke (see §7).
48. This report + `docs/ARCHITECTURE.md` tenancy/state-machine sections.

## 7. Gate Evidence

| Gate | Command | Result |
| --- | --- | --- |
| Backend tests | `PYTHONPATH=backend .venv/bin/python -m pytest backend/tests -q -p no:cacheprovider --basetemp=.tmp/pytest-agent` | exit 0, 405 tests collected, no failures/errors |
| Ruff | `.venv/bin/ruff check backend` / `ruff format --check backend` | clean; 104 files already formatted |
| Frontend tests | `cd frontend && npx vitest run` | 29/29 passed |
| Frontend build | `cd frontend && npm run build` | exit 0 |
| Compose config | `docker compose -f docker-compose.prod.yml --env-file .env.production.example config` | exit 0 (requires `.env.production` present; copy from the example) |
| Browser smoke | dev-local stack + Playwright: signup → upload sanitized Tally fixture → process | VALIDATED, trial balance renders |
| Migrations | `scripts/dev-local.sh migrate` | 0006 + 0007 applied to Postgres cleanly |

## 8. Known Limitations / Blind Spots

- **SQLite-only tests** never exercise `FOR UPDATE SKIP LOCKED` or `FOR UPDATE` paths; worker
  concurrency and serialization behavior are verified only against Postgres (e.g., dev-local).
- Most API tests authenticate via the legacy `X-User-Id` header; item 46 added one JWT-path test
  per previously-untested router. Token-auth coverage of the remaining routers is still thin.
- **vitest 4.1.9 hangs after all tests pass under Node 25.5.0** (0% CPU, never exits) — an
  environment issue, not a code regression. Use a `timeout` wrapper and read the reporter output.
- **New UI finding (not fixed — frontend file is user-owned)**: `DataIngestionPage.tsx` treats
  any entry in `validations.import_issues` as an error, so the by-design INFO advisory
  `TALLY_TRIAL_BALANCE_OPENING_BALANCES_REQUIRED` renders as "Import Failed" with an error count
  of 1 even though ingestion succeeded. Recommended fix: filter the error tile/label by
  `severity === "ERROR"` and render INFO entries as an informational note.
- Deferred by decision: `period: "PY"` ingestion (item 41), AS-3 cash-flow auto-derivation
  (item 42), MSME ageing (item 43), current/non-current bifurcation input (item 44).
