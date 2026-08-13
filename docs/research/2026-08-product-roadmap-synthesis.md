# Lexical product roadmap synthesis

**Date:** 13 August 2026  
**Inputs:** [practitioner workflow research](./2026-08-practitioner-workflow-opportunities.md), [ERP ingestion research](./2026-08-erp-ingestion-opportunities.md), and [product UX and automation research](./2026-08-product-ux-automation-opportunities.md)

## Decision

The next product work should expose and protect backend truth before adding more frontend surfaces. The three research tracks independently converge on portfolio orientation, exact source authority, revision-safe editing, and review integrity. The roadmap therefore starts with one correctness repair and three shared foundations.

## Ordered delivery backlog

### P0 — correctness and product eligibility

1. **Correct the current Zoho Books import contract.** Request documented balances with `showbalance=true`, use the documented singular `ZohoBooks.fixedasset.READ` scope, and stop treating current chart or outstanding balances as evidence for a closed financial year. A closed-year import remains blocked unless an exact-date trial balance and open-item position are proven and reconciled.
2. **Add a versioned service-context and reporting-framework eligibility decision.** Determine NCE versus LLP versus excluded/specially prescribed formats from confirmed facts. Store the rule/source version, assessor, rationale, and review state; drive terminology, output schema, signatories, dates, and UDIN prompts from this decision.

### P1 — firm orientation and safe editing

3. **Build a backend-authoritative portfolio attention endpoint and dashboard.** Return only engagements visible to the current user with client, period, assignees, stage, last activity, blocker/review counts, target date, and one computed next action. First views: `Mine`, `Needs preparation`, `Needs review`, and `Ready to finalise`. Avoid decorative charts and opaque completion scores.
4. **Project one canonical exception queue from existing state.** Merge import findings, mapping decisions, unresolved manual facts, validation blockers/warnings, returned review items, and final blockers without persisting a duplicate task database. Every item must deep-link to the resolving control and disappear or change state from backend evidence.
5. **Add conflict-safe state revisions before autosave.** Mutations must include the revision edited and reject stale writes with 409/412 while preserving unsaved browser input. Only after this works may note/profile drafts autosave on blur or short idle. Submit, approve, return, and export remain explicit actions.

### P1 — source and review integrity

6. **Introduce a provider-neutral, exact-date source snapshot manifest.** Separate trial-balance authority from optional bills, inventory, fixed-asset, contact, and hierarchy enrichments. Stage, reconcile, diff, review, and atomically activate snapshots; persist normalized row lineage and capability declarations without retaining raw source files.
7. **Bind preparation and review sign-offs to content versions.** Sign-offs identify their target and canonical hash. A material edit preserves the old sign-off as audit history, marks it stale, records the invalidating event, and reopens only affected work.
8. **Make roll-forward explainable and reviewable.** Persist a decision ledger of what carried, reset, changed, or needs reconfirmation. Never carry current-period balances, MSME results, or approvals. Every comparative amount must trace to an approved prior engagement, reviewed comparative source, or approved amendment.

### P2 — broader sources and lower user effort

9. **Add provider-aware workbook/export-pack intake.** Detect file roles, exact period, columns, and sign convention; allow a firm to save a mapping profile without retaining source data. Use this foundation for documented BUSY XML/export packs, followed by fixture-proven Marg and Vyapar workbook profiles.
10. **Add a source-to-note evidence inspector.** For amounts whose lineage can be proven, show contributing normalized rows, signs, mapping source/confidence, manual components, actor/time, validations, and output staleness. Say `Lineage not available` where the backend cannot prove the chain.
11. **Add anchored reviewer findings.** Use append-only findings scoped to engagement, note, section, mapping, or validation with `Open`, `Answered`, and `Cleared` states. A processor response never overwrites reviewer text; only the assigned reviewer/admin clears it.
12. **Add progressive `Continue preparation`.** Default to applicable unresolved work owned by the user, collapse completed/not-applicable notes, and keep all notes reachable. Derived facts remain read-only with an explanation.

## Deferred until foundations are proven

- Durable Zoho refresh tokens and connection health follow exact-date snapshot correctness.
- Previewed bulk year-end creation and assignment follow the portfolio/task model.
- Notifications follow stable ownership events and task deduplication; start in-app and digest-first.
- Keyboard shortcuts and an editable mapping grid require a dedicated accessibility gate; read-only tables remain native tables.
- A signed local Tally bridge is convenience work after provider-neutral snapshots; it must use loopback only and produce the same tested XML package as manual export.
- AI suggestions are limited to an opt-in mapping pilot after provenance and review controls exist. AI never mutates canonical state, clears blockers, decides applicability, approves, or releases exports.
- QuickBooks Online is not an India-first priority because Intuit discontinued the India product.

## Explicit anti-features

- No decorative portfolio dashboard, generic cross-client activity feed, opaque health score, or single completion percentage.
- No second persisted task system duplicating deterministic backend state.
- No autosave with last-write-wins semantics.
- No generic AI chat panel, unsolicited prose, or automatic accounting decisions.
- No bulk financial-data edits or copying a prior trial balance into a new period.
- No raw-source retention for search, AI, or lineage.
- No reverse-engineered ERP databases, mobile backups, or undocumented APIs.
- No nested vertical workbench scrollers or hidden overflow.

## Release gates

Each increment must prove tenant and assignment scoping, two distinct client entities, two periods for one entity, backend-derived next actions, no technical IDs in accountant inputs, deterministic rollback/idempotency, and a Dockerized PostgreSQL/MinIO/Nginx browser journey. Source increments additionally require exact-date and control-total reconciliation; review increments require stale-approval invalidation; editing increments require a two-session conflict test.
