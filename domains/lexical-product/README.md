---
kind: domain
domain: lexical-product
status: active
goal: Keep Lexical reliable, compliant, and easy to change through small verified improvements.
cadence: manual
---

# lexical-product — verified product stewardship

This loop consumes repository state, test results, product requirements, and user feedback. It produces small code or documentation improvements through the repo harness and records durable evidence or decisions only when the run earns them.

## Current focus

Keep the practitioner workspace calm and ERP-neutral: support actual financial statements only, present Tally and Zoho Books as equal source paths where their proven capabilities overlap, and adopt scroll behavior only when it improves navigation without obscuring financial context.

## Backlog

- [x] Decouple practitioner signup from client and engagement creation; a new authenticated firm account must be valid with zero clients and zero engagements.
- [x] Make client entities first-class and distinct: practitioners can create, list, and switch among multiple clients with their own constitution and data, without cross-client reuse or leakage.
- [x] Support multiple annual engagements per client while preserving the entity-versus-engagement boundary and backend-authoritative assignment, state, and roll-forward rules.
- [x] Simplify first-run and workbench UX with progressive disclosure, backend-derived defaults, useful empty states, and no tenant/engagement technical IDs as accountant inputs.
- [x] Add focused backend, frontend, and browser regressions covering zero-client signup, two different client constitutions, multiple engagements, switching, isolation, and return-login restore.
- [x] Run an independent running-app verification plus the full repository gates; approve production readiness only when every acceptance criterion passes with recorded evidence.
- [x] Research shadcn's current scroll-engineering techniques and evaluate the smallest accessible subset appropriate for Lexical's existing workbench.
- [x] Delete provisional and projected financial-statement modes and their obsolete engagement data from the backend domain, persistence, APIs, canonical state, exports, roll-forward logic, and migrations without relabeling them.
- [x] Remove provisional and projected controls, notices, branches, and types from the frontend, tests, E2E journey, and current product documentation.
- [x] Give Tally and Zoho Books equal prominence in source selection and product language while preserving capability-specific limitations and avoiding unsupported ERP claims.
- [x] Run full regression, migration, browser, accessibility, and independent verification gates before approving the actual-only release.
- [x] Run the browser journey when a user-facing workflow changes.
- [x] Remove management-representation-letter generation from the backend, frontend, tests, and current product documentation.
- [ ] Promote recurring failures or architectural decisions into linked signals or docs.
- [ ] Use the repo-local `pr` skill when a verified change is ready to ship.

## Evidence & analysis

None yet.

## Metrics

Not established; add deterministic collectors only after a recurring measurable need appears.

## Timeline
2026-08-13 | scope reduction — removed management-representation-letter generation completely and verified the live Finalise page and removed API route.
2026-08-13 | actual-only run — removed non-actual modes and data, made source selection ERP-neutral, researched targeted scroll behavior, and passed full backend, frontend, migration, Compose, and fresh-database browser gates.
2026-07-13 | test run — audited the new harness; backend tests, frontend tests/build, Compose validation, and containerized shell checks passed. Native WSL bash remains unavailable on this workstation.
2026-08-13 | recovery run — decoupled practitioner signup, restored the client-to-engagement hierarchy and empty workspace, reduced first-run input, and independently verified multi-client isolation through the running application and full repository gates.
