# Backend Recovery Final Report

Date: 2026-06-19

## Scope Completed

This pass implemented the backend-only recovery plan from `docs/RECOVERY_AUDIT.md`. Frontend rebuild, AI reviewer assistant, and durable recurring Zoho token/sync management were deliberately not implemented in this pass.

## Fixed Issues

1. PDF output fidelity
   - Refined PDF export structure in `backend/app/application/export_generation.py`.
   - Added print-style heading hierarchy, fixed table widths, repeat table headers, paper/ink table styling, footer/page numbering, and a styled draft notice.
   - Moved sign-off details after the notes so final PDFs read as statement packs.
   - Preserved final export separation from draft-only validation gates and draft import notice.
   - Added PDF assertions for note sequencing, final sign-off/UDIN presence, draft sign-off placeholder behavior, page numbering, and absence of draft-only text in final PDF.

2. Roll-forward completeness
   - Replaced the remaining-note generic fallback for Notes 4, 6-10, 13-14, and 16-26 with explicit per-note handlers in `backend/app/application/roll_forward.py`.
   - Roll-forward now moves prior current-year values into comparative fields, resets current-year amounts requiring fresh evidence, preserves useful labels/terms, and strips prior source evidence from source-backed notes.
   - Preview now exposes `note_schedule_sections_requiring_current_year_update`.
   - Regression coverage proves copied and reset-required sections are visible and prior source bills are not treated as current-year evidence.

3. Source-detail reconciliation and overrides
   - Existing source-backed gates for Notes 9, 11, 15, 16, and 22 remain intact.
   - Current canonical source evidence covers bill-wise receivables/payables, stock-summary inventory, and asset-register evidence. No additional source-backed notes were found with persisted canonical evidence that could support exact reconciliation gates without inventing ERP behavior.
   - Added a regression proving `NOTE_9_SOURCE_PAYABLES_CONFLICT` cannot be reviewer-overridden.

4. Reviewer override policy
   - Added explicit canonical override policy metadata under `validations.override_policy`.
   - The schema now requires override policy metadata.
   - Policy exposes allowed codes, reason requirement, actor audit requirement, stale override detection, export-readiness effect, and non-overridable categories.
   - Missing required schedules, policies, source lineage, approvals, signatory/UDIN, note validation errors, and source-detail conflicts remain non-overridable.

5. Backend readiness contract
   - Added `docs/BACKEND_WORKBENCH_CONTRACT.md`.
   - The contract documents setup, source package, diagnostics, classification review, note schedules, validation center, output preview, release controls, roll-forward, API surfaces, canonical state fields, role permissions, and disabled export states.

6. Recovery audit
   - Updated `docs/RECOVERY_AUDIT.md` with entries 96-100 covering this pass.

## Files Changed

- `backend/app/application/export_generation.py`
- `backend/app/application/engagement_state.py`
- `backend/app/application/roll_forward.py`
- `backend/app/schemas/engagement_state.schema.json`
- `backend/tests/test_exports_api.py`
- `backend/tests/test_engagement_state_api.py`
- `backend/tests/test_note_schedule_state.py`
- `docs/RECOVERY_AUDIT.md`
- `docs/BACKEND_WORKBENCH_CONTRACT.md`
- `docs/BACKEND_RECOVERY_FINAL_REPORT.md`

## Verification Run

Static checks:

- `python -m ruff check backend/app backend/tests`
  - Result: passed.
- `python -m json.tool backend/app/schemas/engagement_state.schema.json`
  - Result: passed.

Focused checks run during implementation:

- Roll-forward targeted tests: 2 passed.
- PDF targeted tests: 2 passed.
- Override/schema targeted tests: 36 passed.
- Source-conflict override targeted test: 1 passed.
- Stale policy fixture regression: 1 passed.

Final requested backend confidence suite:

- Command:
  `python -m pytest backend/tests/test_note_schedule_state.py backend/tests/test_engagement_state_api.py backend/tests/test_schema_registry.py backend/tests/test_exports_api.py backend/tests/test_e2e_source_to_icai_workbook.py backend/tests/test_icai_template_export.py backend/tests/test_official_workbook_sections.py backend/tests/test_export_face_statement_mappings.py -q -p no:cacheprovider --basetemp .tmp/pytest-backend-recovery-final`
- Result: 101 passed.
- Warnings: 7 existing openpyxl warnings:
  `UserWarning: Print area cannot be set to Defined name: 'Balance Sheet'!$A:$F.`

## Operational Evidence

- Notes 1-30 remain fixed-number canonical notes in `notes.note_1` through `notes.note_30`.
- Note approvals remain blocked when current canonical note data is incomplete or invalid.
- Draft/final export readiness remains backend-driven through canonical validations and export state.
- Final PDF export excludes draft validation gates and draft import notice.
- Final XLSX/PDF exports remain connected to backend canonical state and tested through E2E source-to-workbook flows.
- Roll-forward now handles the requested note range explicitly and does not carry prior source evidence as current evidence.
- Reviewer overrides are non-authoritative, audited, allowlisted, and stale-detected.

## Deferred Items

- Frontend rebuild is deferred by scope and should use `docs/BACKEND_WORKBENCH_CONTRACT.md`.
- AI reviewer assistant is deferred and must remain auditable/non-authoritative when implemented.
- Durable recurring Zoho sync and token storage are deferred; Zoho remains a one-shot connected import adapter.
- The openpyxl print-area warnings remain. They come from loading the official ICAI workbook defined names and do not fail the export tests.
