# Notes Building Guide for ICAI NCE Financial Statements

## Purpose

This document translates the ICAI Guidance Note on Financial Statements of Non-Corporate Entities, the August 2025 ICAI FAQ, the official illustrative Excel workbook, and the repository handoff requirements into a practical build guide for engineers.

The goal is to remove guesswork:

- What the user must do
- How the product prepares each statement component
- What is derived from source data versus manually entered
- Which validations must pass before draft or final export
- What the product must never infer or silently fix

Authoritative sources:

- [docs/handoff/00_MASTER_PRD.md](00_MASTER_PRD.md)
- [docs/handoff/03_DATA_IMPORT_SPECIFICATION.md](03_DATA_IMPORT_SPECIFICATION.md)
- [docs/handoff/04_NOTE_APPLICABILITY_MATRIX.md](04_NOTE_APPLICABILITY_MATRIX.md)
- [docs/handoff/75516asb61093-a.pdf](75516asb61093-a.pdf)
- [docs/handoff/86963asb-aps1419-faq-gn-of-fs-of-nces.pdf](86963asb-aps1419-faq-gn-of-fs-of-nces.pdf)
- [docs/handoff/75640asb61187a.xlsx](75640asb61187a.xlsx)

## Core principle

The product prepares financial statements from accounting data as provided. It does not post journal entries, compute bookkeeping adjustments, or invent accounting policy wording. If the source data is incomplete or ambiguous, the product must ask the user to confirm, classify, or enter the missing information.

This is the central accuracy rule:

1. Import and normalize the source data.
2. Classify every ledger into a fixed ICAI note or mark it for review.
3. Build notes from classified balances plus required manual disclosures.
4. Derive the face statements from the note totals.
5. Reconcile and validate every linked total before export.

## What the user must do

The product cannot build a compliant output without user participation. The required user activities are:

1. Create or open an engagement and confirm the entity profile.
2. Choose the entity constitution, reporting period, rounding basis, and statement basis.
3. Answer the MSME applicability questions.
4. Import source accounting data.
5. Review ledger classification suggestions and resolve anything uncertain.
6. Fill manual note data that cannot be derived from the trial balance.
7. Confirm roll-forward data from the prior year when available.
8. Review validation errors and warnings.
9. Enter signatory details and UDIN for final output.
10. Generate a draft, review it, approve it, and then generate the final export.

If the user has not completed one of these steps, the product should show the missing input as a blocker or a required review item. It must not fabricate values.

## Comparative and corresponding figures

The ICAI guidance expects corresponding figures for the immediately preceding reporting period except for the first set of financial statements. In the product, the user does not type comparatives into a generic free-form report. Comparative values are supplied through the engagement state and then displayed in the schedules and face statements as the prior-year column or corresponding figure column.

### How the user supplies them

The product supports four sources for comparative figures:

1. Prior-year engagement in this system, rolled forward into the current engagement
2. Tally or other source export that already contains prior-year data
3. Separate prior-year file import, where supported by the backend workflow
4. Manual prior-year entry when the system does not have a prior source

If the entity is in its first year of existence, the comparative figures are zero or blank as appropriate and the UI must not turn that into an error.

### How they are displayed

Comparative figures are displayed as:

- Current year and prior year columns inside note tables
- Corresponding figures on the face Balance Sheet and Statement of Profit and Loss
- Roll-forward opening balances in notes that reconcile opening to closing movement
- Prior-year status and source indicators in the User Data page

The current frontend does not expose a separate standalone "comparative input" route. Instead:

- The User Data page shows the comparative source and prior-engagement linkage
- The note editor shows note-level autofill, manual fields, and review status
- The draft preview and final output surfaces show the derived statements that include comparative columns where applicable

### Why they matter

Comparative figures are needed for:

- Comparability across periods
- Reader understanding of movement in assets, liabilities, income, and expenses
- Validation of roll-forward schedules
- Reconciliation of opening and closing balances
- Preserving ICAI format requirements for current and corresponding periods

The product should treat comparative data as required evidence, not as decorative history.

## Note applicability, hard blocks, and missing note data

These three states are not the same thing.

### 1. Not applicable

A note is not applicable when the entity does not have that accounting area or disclosure at all for the period. Example cases:

- No inventory, so inventory notes are not applicable
- No borrowings, so borrowing disclosures are not applicable
- Trust or society entity types where capital-account notes are not used in the same way as proprietorships or partnerships

How the product records this:

- The engagement state carries an `applicability` map
- The frontend filters `visibleNotes(state)` by `state.applicability[key] !== false`
- If a note is not applicable, it is hidden from the note list and omitted from output, while its fixed note number remains reserved

How the user communicates this:

- By confirming the entity profile and operational facts that drive applicability
- By completing the note editor for the notes that are shown
- By allowing the system to mark the note as not applicable when no source data and no user-entered disclosure are required

The user should not need a separate "Not Applicable" button for every note unless the backend adds one later. The current product communicates applicability through the calculated engagement state and the visible note list.

### 2. Missing required note data

A note is applicable but incomplete when the note exists and the product still needs user input.

This is represented by:

- `missing_manual_fields` for fields the note still needs
- `manual_fields` for fields the user has already entered
- `validation_errors` when note-level validation fails

Typical examples:

- Note 2 is applicable, but the basis of preparation text is missing
- Note 5 is applicable, but security or repayment terms are missing
- Note 9 is applicable, but MSME supplier disclosure values are missing
- Note 11 is applicable, but opening balances or movement data are missing

Missing required data is not automatically a hard block until the validation layer decides it blocks export readiness. It is, however, always a required action for the user.

### 3. Hard block

A hard block is a validation issue that prevents draft or final output readiness. In the schema, hard blockers are represented as validation messages with severity `HARD_BLOCK`, and the export gate also depends on `ERROR`-class checks that are not resolved or overridden.

Hard blocks are used for conditions such as:

- Trial balance does not tally
- Required source data is missing
- Required note data is missing for an applicable note
- Face statements do not reconcile to note totals
- Mandatory final-output fields are absent, such as UDIN for final export

Hard blocks are different from warnings. Warnings can be surfaced to the user without stopping the workflow. Hard blocks stop draft or final export until the issue is fixed or, where permitted, explicitly overridden by an authorized reviewer with audit trail.

### How to decide which bucket a problem belongs in

Use this rule:

1. If the note is not applicable, hide it and do not require data for it.
2. If the note is applicable but a disclosure field is missing, show it as required manual input.
3. If the missing field prevents a correct note total, a correct face-statement total, or a mandatory export field, treat it as a hard block.
4. If the issue is informative only and does not block reconciliation or compliance, keep it as a warning or info item.

### Practical frontend behavior

- The User Data page shows missing required fields and prior-year linkage
- The Note Editor shows the selected note, autofilled values, user-entered fields, and review status
- The Draft Preview page shows whether the statements are ready for draft generation
- The Approval & Final page shows final blockers and prevents final release until they are cleared

This means the absence of data for a note is not automatically a hard block. The block appears only when the missing data is required for an applicable note or required for export readiness.

### Decision matrix

| Situation | Product state | User action | Export impact |
| --- | --- | --- | --- |
| No data and note not applicable | Hidden by `applicability = false` | No entry required | No impact |
| Note applicable but required disclosure missing | `missing_manual_fields` shown in User Data / Note Editor | Enter the missing disclosure or confirm the note is not applicable | Blocks draft only if the missing field is needed for readiness |
| Note data present but note total does not reconcile | `validation_errors` and/or `hard_blockers` | Fix the source data, mapping, or manual schedule values | Hard block until resolved or valid reviewer override exists |
| Mandatory export field missing | `hard_blockers` | Enter the missing export field, such as UDIN for final release | Hard block for final export |

## How the product prepares the statements

### 1. Import and normalize source data

The product accepts ordinary Tally XML as the primary format, with Excel and CSV trial balances as secondary formats. The source data must be parsed without changing its accounting meaning.

Required import behavior:

- Preserve the raw ledger balance sign convention
- Keep every ledger row
- Preserve parent and primary group context when available
- Reject or warn on malformed or unbalanced input according to the import rules
- Display the preprocessing notice before import

The import notice matters because the engine does not correct unfinalized books. If year-end adjustments have not been posted in the ERP, the resulting output can only be as accurate as the imported data.

### 2. Classify every ledger

Each ledger must be assigned to one fixed ICAI note or explicitly flagged for user review. Classification priority is:

1. Prior-year confirmed mapping for the same ledger name
2. Tally group to ICAI note mapping
3. Keyword or heuristic fallback
4. User override

No ledger may be discarded. Every rupee must land somewhere in the financial statements.

### 3. Build note schedules

Prepared notes are not free-form reports. They are controlled schedules with:

- Fixed note numbers
- Defined row structures
- Current year and prior year columns where applicable
- Manual fields that the user must enter
- Calculated totals and roll-forward values

The product should treat each note as a small data model with validations, not as arbitrary text.

### 4. Derive the face statements from notes

The Balance Sheet and Statement of Profit and Loss should be generated from the note totals, not typed independently.

Examples:

- Note 4 feeds reserves and surplus on the face Balance Sheet
- Note 11 feeds PPE and intangible asset lines
- Note 19 feeds revenue from operations
- Note 25 feeds depreciation and amortization expense

If a note total does not reconcile to the matching face line, the output is not ready.

### 5. Apply rounding once, consistently

The selected rounding basis applies to all statements and all notes in the engagement. The product should not round one sheet differently from another.

If rounding creates a residual difference, the system must calculate and disclose it as a rounding off difference line item so the Balance Sheet still balances.

## Note-building rules

### Fixed numbering

Note numbers are fixed. If a note is not applicable, the number is skipped in the output, but it is never renumbered.

This means:

- Do not compress 1 to 26 into a new sequence when a note is hidden
- Do not move later notes into earlier unused numbers
- Preserve the note reference used by the face statements

### Comparative figures

Comparatives are required for the immediately preceding period except for the first financial statements of a newly incorporated or newly existing entity. The FAQ also confirms that nil line items can be omitted when they are nil in both periods and omitting them does not affect the true and fair view.

Implementation rule:

- If both current year and prior year are nil, the line may be hidden
- If current year has a value, the prior year column must still be shown, even if it is zero
- For first-year entities, the comparative source must be recorded as zero or manual opening data as appropriate

### Manual versus derived data

The product should distinguish between:

- Derived values: coming from the imported balances or formulas
- User-confirmed values: classifications, bifurcations, policy selections, and reviewer overrides
- User-entered values: disclosures that do not exist in the trial balance

Do not silently convert one into the other.

## Note-by-note preparation map

### Notes 1 and 2

#### Note 1: Brief about the entity

Prepared from:

- Entity master
- User confirmation
- Registration details
- Reporting period

User must provide or confirm:

- Nature of business
- Constitution
- Address
- Optional registration details

Validation:

- Entity name and nature of business must exist
- Reporting period must be set

#### Note 2: Summary of significant accounting policies

Prepared from:

- Roll-forward template
- User edits
- MSME applicability status
- Current year facts such as inventory, PPE, leases, foreign currency, borrowings, and related parties

User must provide or confirm:

- Basis of preparation
- Revenue recognition policy
- PPE and depreciation policy if assets exist
- Inventory valuation method if inventories exist
- Deferred tax policy
- Related party policy where applicable
- Any changed policy and why it changed

Accuracy rule:

- Generic placeholders are not acceptable for release
- If a policy is not applicable, it should not be forced into the output as fabricated text
- If the entity is MSME and has used an exemption or relaxation, the note must say so and list the exemption

### Notes 3a and 3b: Owners' funds

Prepared from:

- Prior-year roll-forward
- Current-year capital movements
- Profit or loss allocation
- User-entered partner or owner details

User must provide:

- Owner or partner names
- Profit-sharing ratios
- Capital introduced
- Remuneration and interest, where applicable and already computed outside the product
- Withdrawals

Validation:

- Profit-sharing percentages total 100 percent
- Capital and current account balances reconcile to the face Balance Sheet
- The product must not compute partner remuneration or interest on capital on its own

### Notes 4 to 10: Liabilities

#### Note 4: Reserves and surplus

Prepared from:

- Trial balance reserve ledgers
- Current-year profit or loss

Validation:

- Note total equals the face Balance Sheet reserve line

#### Note 5: Borrowings

Prepared from:

- Borrowing ledgers
- User bifurcation into long-term and short-term portions
- User-entered security and repayment terms

Validation:

- Long-term and short-term totals each reconcile to the face Balance Sheet
- Current maturity of long-term debt must move to Note 10, not stay in Note 5 short-term

#### Note 6: Deferred tax

Prepared from:

- User-entered deferred tax workings
- MSME applicability choices

Validation:

- If the entity is an MSME that has availed the AS 22 exemption, the note must be hidden and deferred tax should not be shown on the face statements
- If deferred tax is shown, the closing balance must reconcile to the face statement

#### Note 7: Other long-term liabilities

Prepared from:

- Long-term liabilities that are not borrowings or provisions
- User descriptions for any "others" line

#### Note 8: Provisions

Prepared from:

- Long-term and short-term provision balances
- User explanations for tax, gratuity, leave encashment, warranties, sales returns, and other provisions

#### Note 9: Trade payables

Prepared from:

- Trial balance
- Bill-wise payable details when available
- Manual MSME supplier disclosure input

Validation:

- MSME supplier disclosure requires manual input
- Trade payable totals reconcile to the face Balance Sheet

#### Note 10: Other current liabilities

Prepared from:

- GST and TDS payables
- Current maturities of long-term debt
- Other current liability balances

Validation:

- Current maturity portion of long-term debt must be split here
- The total must reconcile to the face Balance Sheet

### Notes 11 to 18: Assets

#### Note 11: Property, plant and equipment and intangible assets

Prepared from:

- Fixed asset register or user-entered schedule
- Roll-forward opening balances
- Current-year additions, deductions, and depreciation or amortization
- Optional Zoho fixed asset references as review evidence only

User must provide:

- Asset class movements
- Opening balances when prior year is unavailable
- Lease tagging where applicable

Validation:

- Closing net block reconciles to the face Balance Sheet
- Total depreciation and amortization reconciles to Note 25
- Negative gross block is not allowed

#### Note 12: Investments

Prepared from:

- Trial balance investment balances
- User-entered split between quoted and unquoted, current and non-current
- Required footnotes for partnership investments and diminution where applicable

Validation:

- Non-current and current totals reconcile separately

#### Note 13: Loans and advances

Prepared from:

- Trial balance
- User classification into secured and unsecured
- User split between long-term and short-term

Validation:

- Long-term and short-term totals reconcile to the face Balance Sheet

#### Note 14: Other non-current assets

Prepared from:

- Long-term deposits, prepaid expenses, and other non-current balances

#### Note 15: Inventories

Prepared from:

- Stock summary data when available
- User classification of raw materials, WIP, finished goods, stock-in-trade, stores, and others
- Inventory valuation policy from Note 2

Validation:

- Closing inventory reconciles to the face Balance Sheet
- Closing inventory also feeds Note 22

#### Note 16: Trade receivables

Prepared from:

- Bill-wise receivables when available
- Manual ageing buckets when bill-wise data is unavailable
- User flags for security and doubtful status

Validation:

- Total receivables reconcile to the face Balance Sheet

#### Note 17: Cash and bank balances

Prepared from:

- Cash, bank accounts, fixed deposits, cheques on hand, and other bank balances

Validation:

- This note is always shown for operating entities

#### Note 18: Other current assets

Prepared from:

- Current assets that do not belong in Notes 13, 15, 16, or 17
- User-described nature of each balance

### Notes 19 to 26: Profit and loss

#### Note 19: Revenue from operations

Prepared from:

- Sales of products
- Sales of services
- Grants or donations where relevant
- Other operating revenue

Validation:

- Total reconciles to the face Statement of Profit and Loss

#### Note 20: Other income

Prepared from:

- Interest income
- Dividend income
- Sale of investments
- Other non-operating income

#### Note 21: Cost of material consumed / purchases of stock-in-trade

Prepared from:

- Opening stock
- Purchases
- Closing stock
- Trading purchases by category

Validation:

- Calculations must use the imported or confirmed stock figures

#### Note 22: Changes in inventories

Prepared from:

- Opening and closing stock figures from Note 15

Validation:

- Closing inventory must match Note 15

#### Note 23: Employee benefits expense

Prepared from:

- Salaries, wages, bonuses, provident fund, gratuity, staff welfare, and contract labour where applicable

#### Note 24: Finance costs

Prepared from:

- Interest on borrowings
- Lease finance charges
- Interest on partners' or members' capital where applicable

#### Note 25: Depreciation and amortization expense

Prepared from:

- Note 11 depreciation and amortization totals

Validation:

- Note 25 must equal the sum of asset schedule depreciation or amortization

#### Note 26: Other expenses

Prepared from:

- All remaining operating expenses not classified in Notes 21 to 25
- Separate disclosure for items above the threshold required by the guidance
- Auditor's remuneration sub-note when non-zero

### Notes 27 and above: Additional disclosures

These notes are added sequentially after Note 26 when applicable:

- Contingent liabilities and commitments
- Related party disclosures
- Events after the reporting period
- Prior period items and changes in accounting policies
- Segment reporting

The product should only show these notes when the underlying condition exists. It should not create filler content.

## How the product ensures accuracy

Accuracy comes from controlled data flow and explicit reconciliation.

### 1. No silent adjustments

The product must not:

- Post journal entries
- Reclassify balances without user confirmation
- Net off unexplained items
- Invent assumptions
- Hide uncategorized ledgers

### 2. Total reconciliation checks

The system should check:

- Trial balance debits equal credits
- Each note total matches the linked face statement line
- The Balance Sheet balances
- Depreciation in Note 11 matches Note 25
- Inventory closing values match between Notes 15 and 22
- Borrowing maturity splits reconcile to the borrowing note and current liabilities note

### 3. Review and override control

Any ledger or note item with low confidence, missing data, or an exception must be visible to the user.

If a reviewer overrides a validation issue:

- A reason is required
- The action is audited
- Stale overrides must be detectable if the source data changes later

### 4. Roll-forward control

When a prior-year engagement exists, the product should roll forward:

- Accounting policies
- Entity details
- Fixed asset opening balances
- Signatory details
- Accepted ledger mappings

It should not roll forward:

- Trial balance values
- MSME status
- Rounding basis without user confirmation
- Current-year note figures

### 5. Export gating

Draft export may proceed only when draft blockers are cleared. Final export requires the stricter review and signing gate, including mandatory UDIN for final output.

## Rendering rules for the face statements

### Balance Sheet

The Balance Sheet should display only the lines that are applicable, while preserving fixed note references.

Rules:

- Hide non-applicable lines
- Keep cash and bank balances visible
- Do not renumber notes when lines are hidden
- Show zero lines only when both current and comparative amounts are needed for context or when the guidance requires it

### Statement of Profit and Loss

The face P and L must be driven by notes 19 to 26 and should follow the same visibility rules:

- Hide empty lines when both periods are nil and omission is acceptable
- Keep note references stable
- Preserve entity-specific terminology

## Frontend page map

The current frontend is a single workbench with public entry screens and authenticated sections. The "pages" below are the actual user-facing surfaces the product exposes today.

### Public entry pages

| Page | Need | Use | Relevance |
| --- | --- | --- | --- |
| Login | Authenticate an existing firm user | Enter email and password to restore the workspace session | Entry point for returning users and the only path to the authenticated workbench |
| Signup | Create the first workspace and engagement | Capture firm details, first client, statement basis, and optional reviewer | Initial setup path that creates the tenant, users, entity, and first engagement |

### Authenticated workflow pages

| Page | Need | Use | Relevance |
| --- | --- | --- | --- |
| Data Ingestion | Bring source accounting data into the engagement | Upload Tally XML or import from Zoho Books, review import status, inspect the trial balance, and see the preprocessing notice | This is the source-of-truth intake screen; without it no notes or statements can be prepared |
| User Data | Collect manual note data and compare prior-year linkage | Review missing fields, inspect prior-year comparative source, open a note, enter manual disclosure data, and submit or approve notes | This is where the user fills all disclosures the trial balance cannot provide and confirms note-level content |
| Draft Preview | Check statement readiness and produce reviewable output | Review the draft Balance Sheet, P&L, and Cash Flow readiness, inspect note previews, confirm NCE format where needed, and generate draft exports | This is the gate before reviewer submission; it proves the statements are complete enough for review |
| Approval & Final | Complete reviewer sign-off and final release | Return the draft with comments, approve the draft, enter signing details, generate final exports, and produce the MRL | This is the final compliance and release screen; no final output should be possible without it |

### Workbench section pages

| Page | Need | Use | Relevance |
| --- | --- | --- | --- |
| Dashboard | At-a-glance progress | Show backend status, client count, active engagement, and workflow status | A navigation summary, not a data-entry surface |
| Clients | Pick and open engagements | List client engagements with status, period, processor, reviewer, and open action | Operational list for managing multiple client engagements |
| Documents | Inspect generated files | Show generated draft and final outputs for the active engagement | File registry for exported work product |
| My Tasks | Identify manual work outstanding | Show notes and disclosures that still need processor input | The work queue for the preparer |
| Review Points | Resolve classification and validation items | Show review findings, low-confidence classifications, and override/approval controls | The main triage screen for uncertainty and exceptions |
| Approvals | Check reviewer state | Show workflow submission and reviewer approval status and open the approval workflow | A lightweight status and navigation page for approval control |
| Reports | Review generated outputs | Show the same generated file history in report-oriented language | Reporting view of exported deliverables |
| Settings | Configure runtime and templates | Show billing state, access state, and firm template text for policies, note wording, signature block, and grouping preferences | Administrative configuration surface for firm-level defaults |

### Persistent surfaces

| Surface | Need | Use | Relevance |
| --- | --- | --- | --- |
| Engagement Setup drawer | Change the active client context | Create or load an engagement, assign processor/reviewer, and confirm setup data | It controls which engagement every workflow page is editing |
| Client rail | Fast context switching | Show client forms and existing engagements while keeping the current page open | The always-available workspace control for multi-client firms |
| Stage tabs | Move through the preparation lifecycle | Switch between Data Ingestion, User Data, Draft Preview, and Approval & Final | The main workflow navigation for the authenticated engagement |

The page map matters because engineers should not treat every screen as equal. Some are entry points, some are workflow gates, and some are administrative or informational views.

## Practical build order for engineers

If you are implementing this flow, build it in this order:

1. Import and normalize source balances
2. Classification and review
3. Note data models for Notes 1 to 26
4. Roll-forward from prior year
5. Validation and reconciliation engine
6. Face statement derivation
7. Export readiness and sign-off
8. Draft and final output generation

Do not start with export formatting before the note models and validations are correct. The output is only as good as the note data behind it.

## Short implementation checklist

- Every ledger is classified or flagged
- Every mandatory note has a data source
- Every manual field has a validation rule
- Every note total has a face-statement reconciliation
- Comparative data is present or explicitly absent for first-year entities
- Nil lines are omissible only when both periods are nil and the omission is acceptable
- Fixed note numbers never renumber
- MSME exemptions are reflected in the notes and face statements
- Final export requires all blockers cleared and UDIN entered

## Bottom line

The product is not a generic financial-report generator. It is a controlled compiler from source accounting data into ICAI-format financial statements. The only safe way to build it is to keep the source data visible, force user confirmation where the source is ambiguous, and reject any output that does not reconcile.
