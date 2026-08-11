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

The canonical backend recognises six valid comparative sources:

1. `TALLY_XML`: prior-period balances contained in the accepted Tally package
2. `EXCEL_IMPORT`: prior-period balances contained in an accepted Excel import
3. `PRIOR_ENGAGEMENT`: an approved prior engagement rolled into the current engagement
4. `MANUAL_ENTRY`: ledger-level prior-period balances entered by the user
5. `ZERO_FIRST_YEAR`: nil comparatives for the entity's first financial statements
6. `STATEMENT_IMPORT`: confirmed normalized facts from previous financial statements analysed from `.xlsx` or born-digital PDF

Sources exposes prior-engagement roll-forward, manual entry, first-financial-statements confirmation, and a previous-statements analysis/review flow. Imported facts remain proposals until exact-period preparer confirmation and independent reviewer approval.

### How they are displayed

Comparative figures are displayed as:

- Current year and prior year columns inside note tables
- Corresponding figures on the face Balance Sheet and Statement of Profit and Loss
- Roll-forward opening balances in notes that reconcile opening to closing movement
- Comparative source, prior-engagement candidate, roll-forward preview, or manual ledger grid in Sources

The current frontend does not expose a separate standalone comparative route. Sources owns the decision and entry because comparative figures are source evidence. Prepare shows their effect in notes and schedules, while Review and Finalise show the derived current/comparative statement columns.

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

- Sources shows comparative source, manual prior balances, roll-forward choices, and source diagnostics
- Mapping shows classifications that require an accountant decision
- Prepare shows missing required fields, the selected note, source-derived values, user-entered values, and note review status
- Validate shows canonical hard blockers, warnings, and deterministic review findings
- Review shows read-only statement and note readiness proof and provides the valid submission action
- Finalise shows role/status prerequisites, signing details, final blockers, and basis-specific output actions

This means the absence of data for a note is not automatically a hard block. The block appears only when the missing data is required for an applicable note or required for export readiness.

### Decision matrix

| Situation | Product state | User action | Export impact |
| --- | --- | --- | --- |
| No data and note not applicable | Hidden by `applicability = false` | No entry required | No impact |
| Note applicable but required disclosure missing | `missing_manual_fields` shown in Prepare | Enter the missing disclosure or record a supported applicability decision | Blocks draft only if canonical validation says the field is needed for readiness |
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
- Editable creditor workings prefilled from imported bill-wise evidence
- Manual MSME supplier disclosure input

Validation:

- MSME supplier disclosure requires manual input
- The user must confirm the MSME flag because it cannot be inferred reliably from the trial balance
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
- Asset-level calculation rows grouped into the fixed ICAI tangible and intangible classes
- When no asset register is imported, classified Note 11 trial-balance ledgers prefill the asset name, suggested class, any explicit rate in the ledger name, and closing-balance reference; the closing balance is never misrepresented as opening gross cost

User must provide:

- Asset class movements
- Depreciation method, rate, residual value, addition/disposal dates, opening accumulated depreciation, and depreciation removed on disposal
- Opening balances when prior year is unavailable
- Lease tagging where applicable
- A calculation or register reference; any manual depreciation override also requires a reason

Validation:

- Closing net block reconciles to the face Balance Sheet
- Total depreciation and amortization reconciles to Note 25
- Negative gross block is not allowed
- A depreciation override without a reason is not releasable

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
- The seven ICAI classes: raw materials, work-in-progress, finished goods, stock-in-trade, stores and spares, loose tools, and others with nature specified
- Inventory valuation policy from Note 2
- Current-period closing value and comparative-period value for each class

Presentation and user workflow:

- Show the ICAI Note 15 matrix first, with current and comparative reporting-date columns.
- Show imported stock items in a separate evidence tab, grouped to the same seven classes.
- Goods in transit is not an eighth class. Include it in the relevant class and display this instruction beside the schedule.
- When `Others` is non-zero, require the user to specify its nature.
- Use the canonical input path `inventory_breakup.categories.<category>.current_year/previous_year`; do not accept the former flat category object.

Validation:

- Closing inventory reconciles to the face Balance Sheet
- Closing inventory also feeds Note 22
- A user-adjusted class total reconciles to the imported stock-summary class total when that source exists

#### Note 16: Trade receivables

Prepared from:

- Bill-wise receivables when available
- Manual ageing buckets when bill-wise data is unavailable
- User flags for security and doubtful status
- Bill-level allowance and evidence reference where the imported source does not carry collectability evidence

Validation:

- Total receivables reconcile to the face Balance Sheet
- A bill-level allowance cannot exceed the related outstanding amount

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

## Calculation workpapers and source-to-note traceability

The ICAI Guidance Note and its illustrative workbook define the presentation and reconciliation outcome. They do not provide a complete sub-ledger calculation engine. The product therefore keeps two connected layers:

1. **Supporting workings:** asset, lease, receivable, or payable rows with source references and user decisions.
2. **ICAI note presentation:** the fixed note table derived from those rows.

The backend, not the browser, recalculates the presentation totals when a note is saved. A browser preview is for immediate feedback only. The saved response is the authoritative result.

### Published note proof versus preparation data

Selecting a note in Prepare must display the actual financial-statement note, not a dump of backend keys. The proof contains only the note title, reporting dates, narrative disclosures, ICAI line items, current amounts, and comparative amounts. It must not display source counts, imported row arrays, validation arrays, internal visibility flags, workpaper references, or technical field names.

The applicable input fields and supporting workpaper sit below the proof. After save, the backend response refreshes the proof so the user can verify the exact note produced by the entered information. If required information is still absent, show a short incompleteness message and only the fields needed to resolve it.

Empty free-text fields must show a short, disclosure-specific example as placeholder text. For example, security terms should illustrate the charged asset/collateral, repayment terms should illustrate instalments, dates, and interest, and a workpaper reference should illustrate the expected document or schedule identifier. Placeholder text disappears visually when the user types and is never submitted or treated as evidence.

### Entity operation decisions

Use one `sells_goods` decision for sale or trading of goods. Do not ask separately whether the entity `trades_goods`; that is the same applicability fact from the user's perspective. Keep `manufactures_goods` separate because it controls manufacturing-specific material consumption and inventory movement disclosures. `has_inventory` independently controls Notes 15 and 22.

### Indian date presentation

All user-facing dates use `dd/mm/yyyy`, including reporting periods, comparative periods, bill due dates, asset addition/disposal dates, imports, approvals, and event history. API and persistence values remain ISO `yyyy-mm-dd`; the frontend converts only complete valid Indian-format dates at the boundary.

### Why a ledger is marked for review

Every mapping decision row must state all of the following in plain language:

- Ledger name
- Current-year amount and debit/credit nature
- Proposed ICAI destination
- Evidence used, such as Tally group, ledger-name keyword, prior-year mapping, or manual choice
- Why that evidence is insufficient for automatic confirmation
- Action required from the processor or reviewer

Example: `Rs. 32,83,669.34 credit balance inherits its suggestion from the Tally group. Confirm the group is specific enough for Note 5 - Borrowings.` A generic label such as `medium confidence` is not an explanation.

### Depreciation and amortisation workpaper

The source format is the official illustrative workbook `75640asb61187a.xlsx`, sheet `Notes to BS 11`. The Guidance Note requires asset-class reconciliation of opening and closing gross and net carrying amounts, additions, disposals, adjustments, depreciation/amortisation, impairment effects, and separate identification of assets under lease. The workbook classes and fixed layout remain the presentation target.

For each asset or homogeneous asset group, the product captures:

| Input | Purpose |
| --- | --- |
| Asset name/number, tangible or intangible type, and ICAI class | Groups the row into the correct Note 11 column without renumbering or inventing classes |
| Opening gross block and opening accumulated depreciation | Establishes the roll-forward starting point |
| Additions and addition date | Adds cost and applies reporting-period time apportionment |
| Deductions/disposals at cost, disposal date, and accumulated depreciation removed | Reconciles gross block and accumulated depreciation independently |
| SLM or WDV method, annual rate, and residual value | Defines the calculation basis; the system does not infer a statutory rate |
| Finance-lease tag | Satisfies separate identification of assets under lease within the class |
| Working/register reference | Connects the row to the source calculation or fixed asset register |
| Depreciation override and reason | Allows an accountant-supported amount while preserving the system calculation and rationale |

The backend calculates current-year depreciation using the selected method, rate, reporting-period dates, and time-apportioned additions/disposals. It then calculates:

```text
closing gross block = opening gross block + additions - deductions
closing accumulated depreciation = opening accumulated depreciation + charge - depreciation on disposals
closing net block = closing gross block - closing accumulated depreciation
```

The user must split assets into separate rows when rates, methods, addition dates, or disposal dates differ. A single aggregated row with mixed rates cannot produce a defensible calculation.

### Finance-lease obligation workpaper

The Guidance Note presentation places long-term finance-lease obligations with borrowings, current maturities in Note 10, finance charges in Note 24, and leased assets separately within Note 11. The product captures one roll-forward per finance lease:

```text
closing obligation = opening obligation + new obligations + finance charge - lease payments
non-current obligation = closing obligation - current maturity
```

The user supplies the effective interest rate, finance charge from the detailed lease calculation, repayment terms, and agreement/calculation reference. The product does not pretend that a single annual roll-forward replaces a payment-by-payment present-value schedule. Where the entity uses a detailed external schedule, its reference must be retained.

### Trade payable workpaper

Imported payable bills prefill supplier, bill reference, due date, amount, and the source channel. The user confirms the supplier and MSME status. The product derives:

- Total outstanding dues of micro and small enterprises
- Total outstanding dues of creditors other than micro and small enterprises
- Total trade payables

The separate MSMED Act disclosure remains a user confirmation because the trial balance and normal Tally bill export do not establish all statutory facts. The nil choice and all five disclosure items are mutually exclusive states, not optional decorative fields.

### Trade receivable workpaper

Imported receivable bills prefill customer, bill, due date, amount, and source ageing. The user confirms secured/unsecured, considered-good/doubtful, unbilled status, allowance, and evidence reference. The product groups the rows into the official Note 16 sections:

- Outstanding up to six months from due date
- Outstanding over six months from due date
- Secured, considered good
- Unsecured, considered good
- Doubtful
- Allowance for doubtful receivables
- Unbilled receivables

### Workpaper decision matrix

| Situation | User experience | Validation result |
| --- | --- | --- |
| Imported supporting rows exist | Prefill rows and label their source; require confirmation of judgement fields | No block merely because a row was imported |
| No supporting file but the note can be prepared manually | Show an empty workpaper and the required fields | No import hard block; final release depends on note completeness and reconciliation |
| Applicable balance has no schedule/workpaper | Link the blocker directly to the relevant note tab | Final-release hard block |
| Workpaper total differs from the classified ledger balance | Show source total, calculated total, and difference | Hard block unless that validation code explicitly permits reviewer override |
| Calculated depreciation is overridden without a reason | Keep both calculated and entered values visible | Hard block until a reason is entered |
| Asset deductions exceed available gross block | Identify the exact asset row | Hard block; cannot be overridden as a presentation choice |
| Receivable allowance exceeds the bill balance | Identify the exact customer/bill row | Hard block |
| Finance-lease current maturity exceeds closing obligation | Identify the exact lease row | Hard block |
| Note or working is genuinely not applicable | User records N/A at applicability level with an entity-specific reason | No note-data block; fixed note number remains reserved |

## Frontend page map

The frontend must expose the accounting workflow rather than mirror backend modules. Pages are divided into firm-level work and a seven-stage engagement file.

### Public entry pages

| Page | Need | Use | Relevance |
| --- | --- | --- | --- |
| Login | Authenticate a firm user | Enter credentials and restore the last authorised engagement with canonical backend state | Returning users must resume real work rather than an empty shell |
| Signup | Create the first firm, client, users, and engagement | Capture firm details, statement basis, period, and reviewer requirement | Establishes the tenant and first accountable workflow |

### Firm-level pages

| Page | Need | Use | Relevance |
| --- | --- | --- | --- |
| Dashboard | Identify portfolio attention | Show engagements needing mapping, information, review, or finalisation | Useful only when it drives work; decorative metrics are not relevant |
| Clients | Manage permanent entity context | Open entity records and their financial-year engagements | Separates permanent client facts from annual preparation work |
| Engagements | Enter or resume a preparation file | Select the client, period, basis, processor, reviewer, status, and next action | Primary operational register for a multi-client firm |
| My Tasks | Find assigned work | Deep-link to missing note fields, mapping reviews, validations, and comments | Reduces searching through every note |
| Outputs | Find generated deliverables | Inspect version, mode, basis, source revision, integrity state, and download | Replaces duplicated Documents and Reports pages |
| Settings | Administer the firm | Manage team, roles, templates, integrations, terminology, and subscription | Firm controls must not be mixed into an engagement note form |

### Engagement workflow

| Stage | Need | User activity | Product responsibility |
| --- | --- | --- | --- |
| Setup | Define what is being prepared | Confirm entity, period, Actual/Provisional/Projected basis, framework, rounding, assignments, first-year status, MSME facts, operations, and cash-flow choice | Persist authoritative preparation and applicability facts and explain downstream impact |
| Sources | Establish trustworthy current and comparative data | Analyse Tally, Zoho, or `.xlsx` current books; analyse `.xlsx`/born-digital PDF previous statements; link a prior engagement; or enter manual comparatives | Discard original source bytes, persist only confirmed normalized versions and audit metadata, and never alter accounting meaning |
| Mapping | Decide where every ledger belongs | Review unmapped or low-confidence ledgers, rationale, balances, comparative mapping, and overrides | Ensure no ledger disappears and every classification is confirmed or escalated |
| Prepare | Build the statements and notes | Complete policies, note schedules, cash flow, manual disclosures, projected assumptions, and provisional adjustments | Derive what can be derived; ask only for facts the source cannot provide |
| Validate | Test the current revision | Resolve reconciliations, hard blockers, warnings, stale decisions, and permitted overrides | Name the exact gate effect and link each issue to its corrective field |
| Review | Record independent review | Submit a revision, discuss findings, return or approve notes/sections, and approve the engagement | Enforce role and lifecycle rules and retain a complete event history |
| Finalise | Authorise and release outputs | Complete signatories and UDIN, review final blockers, prepare MRL, generate outputs, and inspect versions | Generate final output only from approved canonical state and retain integrity metadata |

### Persistent workbench surfaces

| Surface | Need | Use | Relevance |
| --- | --- | --- | --- |
| Engagement context bar | Prevent cross-client mistakes | Keep client, period, basis, status, processor, and reviewer visible | The user must always know which financial statements are being changed |
| Seven-stage navigation | Move without losing context | Open Setup through Finalise directly and show open-item counts | A blocker must not trap the user away from the field needed to fix it |
| Working-paper index | Replace giant note lists | Group notes and statements by needs input, review, ready, and not applicable | One authoritative index prevents duplicate editing surfaces |
| Evidence inspector | Prove every material amount | Show source, ledger, mapping, calculation, validation, comment, and history | Accuracy and review depend on traceability, not visual confidence |
| Lifecycle action bar | Prevent invalid transitions | Present the one valid save, submit, return, approve, reopen, or export action with prerequisites | The frontend must not send actions known to violate backend state or role |

### Basis-specific workflow

| Basis | User must provide | Product must do |
| --- | --- | --- |
| Actual | Finalised and reconciled reporting-period balances | Apply the normal finalisation gate and actual statement titles |
| Provisional | Reconciled provisional balances and known outstanding year-end adjustments | Retain the provisional limitation in draft and final output; never label it actual |
| Projected | Projected balances, assumptions, horizon, and preparation method | Retain the projection limitation, distinguish assumptions from achieved results, and never invent assumptions |

Draft/final is separate from the basis. A final provisional statement is still provisional, and a final projected statement is still projected.

#### Implemented basis-evidence contract

The frontend saves basis evidence through `PUT /engine/engagements/{engagement_id}/state` under `basis_details`. The backend normalises it into the authoritative engagement state; it must never remain only in React state.

| Basis | Canonical object | Fields collected from the user |
| --- | --- | --- |
| Actual | `basis_details.actual` | `balances_finalised`, `reconciliation_reference` |
| Provisional | `basis_details.provisional` | `adjustment_status` (`NONE` or `OUTSTANDING`), `outstanding_adjustments`, `limitation_statement` |
| Projected | `basis_details.projected` | `projection_horizon`, `methodology`, `assumptions`, `limitation_statement` |

These fields document management inputs; they do not authorise the product to invent adjustments, assumptions, or reconciliations. If the basis changes before source import, the frontend must show and save the corresponding evidence object. After source import, period and basis changes are blocked to protect lineage.

### Product workflow decision matrix

| Situation | UI treatment | User action | Gate effect |
| --- | --- | --- | --- |
| No source data | Explain accepted sources and required preprocessing | Import or link a source | Prepare remains unavailable only where the backend requires source data |
| No note data and applicability undecided | Show `Applicability decision required` | Confirm relevant entity facts or provide a reasoned N/A assertion | Not automatically a hard block |
| Backend confirms note is not applicable | Move to collapsed Not applicable group with reason | No note entry required | No block; fixed note number remains reserved |
| Applicable note lacks required information | Show exact missing fields and affected note | Enter the information | Blocks only the gate identified by canonical validation |
| Note total does not reconcile | Show calculation, difference, source, and affected face line | Correct source, mapping, or schedule | Hard block for the named gate unless an allowed reviewer override exists |
| Comparative missing for a non-first-year entity | Show comparative source decision | Link, import, or enter comparatives | Blocks review submission when canonical validation requires comparatives |
| Comparative absent for first financial statements | Show `No comparative: first financial statements` | Confirm first-year status | No block |
| Invalid lifecycle action | Keep action disabled with prerequisite | Complete the prerequisite or use an authorised role | No HTTP request is sent |
| Source changes after review | Mark dependent decisions and approvals stale | Revalidate and resubmit affected work | Blocks the affected approval or output gate |

The page map matters because engineers should not treat every screen as equal. Setup and Sources establish facts, Prepare creates working papers, Validate proves them, Review records independent decisions, and Finalise releases immutable output.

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
