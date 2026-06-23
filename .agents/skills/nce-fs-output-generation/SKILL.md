---
name: nce-fs-output-generation
description: Generate and review ICAI Guidance Note-compliant NCE financial statement outputs for this repository. Use when working on Excel workbook exports, PDF financial statements, document co-authoring/report outputs, note schedules, output validation, or any task that must combine the NCE handoff requirements with docx, pdf, or xlsx skills.
---

# NCE FS Output Generation

Use this skill with the downloaded `xlsx`, `pdf`, and `docx` skills in `agent/skills/` when producing or reviewing financial statement outputs.

## Source Requirements

Before generating or changing an output workflow, read only the relevant source references:

- Product scope and export rules: `docs/handoff/00_MASTER_PRD.md`
- Canonical engagement state: `backend/app/schemas/engagement_state.schema.json`
- Import and classification rules: `docs/handoff/03_DATA_IMPORT_SPECIFICATION.md`
- Note applicability and validation rules: `docs/handoff/04_NOTE_APPLICABILITY_MATRIX.md`
- Condensed output checklist: `references/output-checklist.md`

## Output Workflow

1. Confirm the engagement has selected financial year, entity type, reporting period, rounding basis, MSME status, and export type.
2. Validate that every imported ledger is classified or explicitly awaiting user review. Do not drop or net away unexplained balances.
3. Preserve fixed ICAI note numbering. Hide non-applicable notes without renumbering.
4. Generate Excel first. The Excel workbook is the print-ready working artifact and must use formulas for derived totals and checks where practical.
5. Generate PDF from validated output state or rendered workbook/template state. Draft PDFs must include the mandatory preprocessing notice.
6. Use document co-authoring workflows only for professional document outputs such as reviewer notes, compilation support schedules, or client-facing narratives. Do not include audit report generation in product scope.
7. Run output verification before claiming completion.

## Excel Quality Rules

- Use the `xlsx` or spreadsheet skill for workbook structure, formatting, formulas, and validation.
- Include visible checks for Balance Sheet equality, unclassified balance, required note data, UDIN requirement for final exports, and reviewer override status.
- Keep workbook sheets presentation-ready: clear headers, freeze panes for large schedules, readable column widths, consistent amount formats, and no clipped key labels.
- For draft exports, include the mandatory preprocessing disclaimer as a prominent note or watermark-equivalent sheet/footer.

## PDF and Document Quality Rules

- Use the `pdf` skill for PDF inspection or validation and the `docx` skill for document co-authoring workflows.
- Keep generated financial statement PDFs A4-printable with readable tables and consistent terminology by entity type.
- Do not generate audit reports, tax computations, GST returns, payroll reports, journal entries, or voucher suggestions.

## Verification Gate

Before finishing output work, verify:

- Selected FY and reporting period appear correctly.
- Output terminology matches entity type.
- All active face-statement rows link to the correct fixed note numbers.
- Zero rows hidden only when both current and comparative values are zero.
- Cash flow, related party, deferred tax, and MSME relaxations follow applicability rules.
- Draft/final export rules are respected, including UDIN mandatory for final exports.
