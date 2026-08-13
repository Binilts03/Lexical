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
- [ ] P0: Correct Zoho Books balance/scope semantics and block closed-year imports without proven exact-date trial-balance and open-item authority.
- [ ] P0: Add a versioned service-context and reporting-framework eligibility gate for NCE, LLP, and excluded/specially prescribed formats.
- [ ] P1: Build a backend-authoritative portfolio attention endpoint and practitioner dashboard with owned next actions, not decorative metrics.
- [ ] P1: Project one canonical exception queue from existing import, mapping, preparation, validation, review, and finalisation state.
- [ ] P1: Add state revisions, stale-write rejection, and conflict recovery before introducing autosave.
- [ ] P1: Add provider-neutral exact-date source snapshots with capability declarations, lineage, diff review, and atomic activation.
- [ ] P1: Bind preparer/reviewer sign-offs to content hashes and invalidate only affected approvals after changes.
- [ ] P1: Persist an explainable roll-forward decision ledger without carrying balances, MSME results, or approvals.
- [ ] P2: Add provider-aware workbook/export-pack intake, then fixture-proven BUSY, Marg, and Vyapar profiles.
- [ ] P2: Add source-to-note evidence inspection only where normalized contributors reconcile exactly.
- [ ] P2: Add anchored reviewer findings and a progressive Continue preparation queue.
- [ ] Defer bulk actions, notifications, local Tally bridge, and human-approved mapping AI until their prerequisite truth and review models are proven.
- [ ] Promote recurring failures or architectural decisions into linked signals or docs.
- [ ] Use the repo-local `pr` skill when a verified change is ready to ship.

## Evidence & analysis

- [August 2026 product roadmap synthesis](../../docs/research/2026-08-product-roadmap-synthesis.md)
- [Practitioner workflow opportunities](../../docs/research/2026-08-practitioner-workflow-opportunities.md)
- [ERP-neutral ingestion opportunities](../../docs/research/2026-08-erp-ingestion-opportunities.md)
- [Product UX and automation opportunities](../../docs/research/2026-08-product-ux-automation-opportunities.md)

## Metrics

Not established; add deterministic collectors only after a recurring measurable need appears.

## Timeline
2026-08-13 | roadmap research — three independent primary-source tracks produced a sequenced backlog led by Zoho correctness, portfolio truth, conflict-safe state, exact-date lineage, and version-bound review.
2026-08-13 | scope reduction — removed management-representation-letter generation completely and verified the live Finalise page and removed API route.
2026-08-13 | actual-only run — removed non-actual modes and data, made source selection ERP-neutral, researched targeted scroll behavior, and passed full backend, frontend, migration, Compose, and fresh-database browser gates.
2026-07-13 | test run — audited the new harness; backend tests, frontend tests/build, Compose validation, and containerized shell checks passed. Native WSL bash remains unavailable on this workstation.
2026-08-13 | recovery run — decoupled practitioner signup, restored the client-to-engagement hierarchy and empty workspace, reduced first-run input, and independently verified multi-client isolation through the running application and full repository gates.
