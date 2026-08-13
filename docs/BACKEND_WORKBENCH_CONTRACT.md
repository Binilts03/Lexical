# Backend Workbench Contract

This contract defines the backend surface a future preparation workbench must use. It is intentionally backend-first: every visible UI control must read from or write to one of these APIs or canonical state fields.

## Workflow Stages

1. Setup
   - Create tenant, users, client entity, and engagement.
   - Assign processor and reviewer.
   - Capture entity setup: reporting period, comparative source, MSME status, cash-flow applicability, and rounding.
   - Required APIs: `POST /engine/tenants`, `POST /engine/users`, `POST /engine/entities`, `POST /engine/engagements`, `POST /engine/engagements/{engagement_id}/assign`, `PUT /engine/engagements/{engagement_id}/state`.

2. Source Package
   - Upload/import finalized accounting data.
   - Tally, Zoho Books, and Excel are equal source-system entry points where their proven capabilities overlap. Tally NCE XML is an optional enriched Tally format; Zoho remains a one-shot connected import.
   - Required APIs: `POST /engine/ingestions`, `POST /engine/ingestions/{ingestion_id}/process`, `POST /engine/imports/tally/validate`, `POST /engine/imports/excel-csv/validate`, `POST /engine/zoho/oauth/callback-import`.
   - Canonical state fields: `source_data.ingestions`, `source_data.raw_source_hashes`, `source_data.prior_engagement_source`, `validations.import_issues`.

3. Diagnostics
   - Show import errors, warnings, source files, raw hashes, and source lineage.
   - Hard import failures must block processing or export and must not be hidden behind reviewer overrides.
   - Required state fields: `validations.import_issues`, `validations.hard_blockers`, `source_data`.

4. Classification Review
   - Show every ledger classification, source channel, Tally group evidence, confidence, review status, and manual override audit.
   - Manual classification overrides are reviewer/admin actions.
   - Required APIs: `POST /engine/engagements/{engagement_id}/classifications/generate`, `GET /engine/engagements/{engagement_id}/classifications`, `PATCH /engine/classifications/{classification_id}`.
   - Required state fields: `classification.mappings`, `classification.unclassified_balance`, `validations.hard_blockers`.

5. Note Schedules
   - The UI must render Notes 1-30 from `notes.note_1` through `notes.note_30`; fixed note numbering is mandatory.
   - Applicable notes expose schedule rows, manual fields, missing fields, source evidence, note validation errors, and current/prior totals.
   - Required API: `PUT /engine/engagements/{engagement_id}/state`.
   - Required state fields: `notes`, `applicability`, `note_review`.
   - Required user entry areas include Note 1 entity narratives, Note 2 accounting policies, partner capital/current accounts, reserves, borrowings, deferred tax, provisions, payables, PPE/intangibles, inventories, receivables, loans/advances, revenue, expenses, contingencies, related parties, events after reporting period, and segment disclosures.

6. Review And Approval
   - Processors can submit notes or sections for review.
   - Reviewers/admins can approve or return notes/sections.
   - Approval must be disabled when the current canonical note is inapplicable, has missing manual fields, has note validation errors, or has active hard blockers for that note.
   - Required APIs: `POST /engine/engagements/{engagement_id}/notes/{note_number}/submit-review`, `POST /engine/engagements/{engagement_id}/notes/{note_number}/approve`, `POST /engine/engagements/{engagement_id}/notes/{note_number}/return`, `POST /engine/engagements/{engagement_id}/notes/{note_number}/sections/{section_key}/submit-review`, `POST /engine/engagements/{engagement_id}/notes/{note_number}/sections/{section_key}/approve`, `POST /engine/engagements/{engagement_id}/notes/{note_number}/sections/{section_key}/return`.

7. Validation Center
   - Show hard blockers, warnings, import issues, check statuses, and override policy.
   - Overrides are reviewer/admin only and currently allowed only for `BALANCE_SHEET_NOT_BALANCED`.
   - Missing schedules, missing policies, missing source lineage, missing approval, missing signatory/UDIN, note validation errors, and source-detail conflicts are non-overridable.
   - Required API: `POST /engine/engagements/{engagement_id}/validations/{blocker_code}/override`.
   - Required state fields: `validations.hard_blockers`, `validations.warnings`, `validations.checks`, `validations.override_policy`.

8. Output Preview
   - Preview must be derived from canonical state only.
   - Draft exports may contain validation-gate material. Final exports must not contain draft-only validation text or internal review sheets/text.
   - Required API: `POST /engine/engagements/{engagement_id}/exports`, `GET /engine/exports/{export_id}/download`.
   - Required state fields: `statements`, `notes`, `export.ready_for_draft`, `export.ready_for_final`, `export.final_blockers`.

9. Release Controls
   - Draft export is disabled when `export.ready_for_draft` is false.
   - Final export is disabled when `export.ready_for_final` is false.
   - Final export requires approved engagement, clear effective hard blockers, complete note approvals, compliance profile, signatory data, and UDIN.

10. Roll-Forward
   - Roll-forward preview is read-only and must show copied sections and reset-required sections.
   - Roll-forward execution must preserve useful labels/terms/descriptions, move prior current-year values to comparatives, and never treat prior source evidence as current-year source evidence.
   - Required APIs: `POST /engine/engagements/{engagement_id}/roll-forward/preview`, `POST /engine/engagements/{engagement_id}/roll-forward`.

## Role Permissions

- `FIRM_ADMIN`: can perform setup, assignment, classification override, review actions, validation override, roll-forward, and export.
- `REVIEWER`: can review assigned engagements, override allowed validations, roll-forward assigned work, and create final exports.
- `PROCESSOR`: can update preparation state and submit notes/sections for review.

## Non-Negotiable UI Rules

- No disconnected controls. If a field is visible, it must map to a backend field or endpoint in this document.
- No hidden compliance assumptions. Missing user-provided schedules and policies must show as blockers.
- No AI-authored final compliance data. AI reviewer suggestions are deferred and must remain auditable and non-authoritative if added later.
- No product drift. The product is an ERP-agnostic ICAI NCE financial statement preparation engine. Tally, Zoho Books, and Excel are supported source entry points; their provider-specific limitations must remain explicit.
