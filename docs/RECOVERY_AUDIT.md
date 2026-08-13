# Lexical Recovery Audit

## Current Competitive Baseline

TallyPrime now has an NCE financial statement add-on workflow: export Tally XML, import it into a smart Excel template, and complete manual template fields. This project must therefore compete by being ERP-agnostic, preserving a canonical preparation state, supporting processor/reviewer workflow, roll-forward, structured note completion, and controlled Excel/PDF release. A generic workbook exporter is not enough.

## Critical Flaws Identified

1. Canonical note state is incomplete.
   - Notes 3-30 now have structured recovery slices.
   - XLSX note tabs and XLSX face-statement note rows now render from canonical note schedules.

2. Frontend note preparation is still not a proper note workbench.
   - The previous frontend has been removed because it was not a faithful preparation workbench.
   - A new frontend must be rebuilt only after backend canonical state, note schedules, validation gates, role workflow, and export contracts are complete enough to drive real screens.

3. Processor/reviewer workflow is only partially implemented.
   - Backend roles, status transitions, assignment fields, workflow events, and review comments now exist.
   - Classification review queue and reviewer approval/override resolution APIs now exist.
   - Per-note submit/approve/return handoff state now exists in canonical engagement state.
   - Per-section submit/approve/return handoff state now exists for complex note sections.
   - Remaining gaps include richer override approval policies for non-classification schedules and UI rebuild.

4. Roll-forward is partially implemented.
   - Backend roll-forward now sets `prior_engagement_id`, comparative source, stable setup flags, Note 1/2 policy state, Note 3 opening balances, Note 11 opening blocks, signatory/CA details with dates and UDIN reset, and prior confirmed ledger mappings by ledger name.
   - Backend prior engagement discovery and read-only roll-forward preview APIs now exist for a future frontend workbench.
   - Remaining gaps include prior-year source package linkage and broader schedule roll-forward beyond the recovered Note 3 and Note 11 slices.

5. Source data persistence is still not complete enough for all ERPs.
   - Raw ingestion, normalized ledgers, ordinary Tally multi-file package manifests, Tally bill-wise receivable/payable rows, and Tally stock summary rows are now persisted and exposed in canonical `source_data`.
   - Zoho connected-source pulls now have a durable persistence service for normalized ledgers, bill-wise rows, fixed-asset references, and `ZOHO_JSON` source manifests.
   - Zoho OAuth callback/import now exchanges an OAuth code, pulls Zoho Books data, and persists the connected import through the same source-lineage persistence path.
   - Remaining gaps include prior-year source package linkage and durable long-lived Zoho connection/token management if recurring sync is required.

6. Export engine is still too shallow.
   - It uses the official ICAI workbook template, and visible note tabs now render canonical note schedules instead of flat classification rows.
   - XLSX face statements now use ICAI section/subtotal rows and formulas instead of generic note summaries.
   - PDF/state no longer use raw `NOTE_*` classification codes as the visible statement contract.
   - PDF output now produces a canonical financial statement pack with cover/sign-off, face statements, detailed notes, and draft-only validation gates.
   - Remaining PDF gap: exact ICAI print-layout typography/pagination still needs refinement against the official illustrative format.

7. Validation coverage is incomplete.
   - Current hard blockers cover TB tally, unclassified ledgers, some required manual data, and final sign-off.
   - A canonical balance-sheet imbalance now hard-blocks export when source-detail schedules do not reconcile into prepared statement totals.
   - Missing blockers remain for comparative locking, current/non-current bifurcation, cash flow applicability, and reviewer overrides.

8. AI reviewer assistant is not implemented.
   - No auditable suggestion layer exists for classification or disclosure review.

## Recovery Slices Completed In This Pass

1. Note 9 MSMED disclosure changed from prose to structured data:
   - `no_amounts_due`
   - principal outstanding
   - interest outstanding
   - interest paid under Section 16
   - payments beyond appointed day
   - interest accrued unpaid
   - further interest due

2. Note 11 PPE changed from prose to structured gross block/depreciation/net block data for plant and equipment, with reconciliation against classified fixed asset balances.

3. Canonical state edits after approval/export now reset the engagement to `DRAFT` and clear approval audit fields.

4. Note 5 borrowings now support structured backend schedule rows:
   - long-term/current bifurcation
   - secured/unsecured status
   - security terms
   - repayment terms
   - owner/partner guarantee amount
   - reconciliation against classified borrowing balances

5. Tally bill-wise receivables/payables and stock summary rows are now persisted as durable source-detail records and returned by canonical engagement state under:
   - `source_data.trade_receivables_billwise`
   - `source_data.trade_payables_billwise`
   - `source_data.stock_summary`

6. Backend roll-forward service and API added:
   - `POST /engine/engagements/{engagement_id}/roll-forward`
   - copies prior-year Note 1/2 state, Note 3 openings, Note 11 openings, signatory/CA details, and prior confirmed classification mappings for current-year review.

7. Ordinary Tally XML packages can now be uploaded as production ingestions instead of validation-only files:
   - `POST /engine/ingestions/tally-package`
   - stores ledger master/NCE XML, bill-wise receivable XML, bill-wise payable XML, and stock summary XML with per-file object keys, SHA-256 hashes, byte sizes, roles, and primary-file flags.
   - processing reads those package files and persists bill-wise/stock source data.

8. Zoho remains an optional connected ERP adapter, not the product identity:
   - Connected Zoho import results can be persisted as a `ZOHO_API` ingestion.
   - `POST /engine/zoho/oauth/callback-import` performs the connected import without changing the product into a Zoho product.
   - The persisted manifest stores a `ZOHO_JSON` source file with SHA-256 hash, object key, and byte size.
   - Canonical engagement state now exposes Zoho fixed-asset references under `source_data.zoho_asset_references`.

9. Current frontend removed:
   - `frontend/`, root npm workspace manifests, and the Docker Compose frontend service were deleted.
   - Future UI work must start from a backend API/workflow contract, not from the removed implementation.

10. Processor/reviewer workflow backend primitives added:
   - engagements now store assigned processor and assigned reviewer IDs
   - workflow events persist assignment, submission, approval, return-to-draft, and comments
   - canonical engagement state now includes the workflow timeline
   - assignment validates that processors and reviewers are active users with the correct tenant role

11. Notes 15 and 16 now use persisted source details:
   - Note 15 inventories aggregate persisted Tally stock summary rows into ICAI inventory heads.
   - Note 15 validates the inventory breakup against classified inventory balances.
   - Note 16 trade receivables aggregate persisted bill-wise receivable rows into under/over six-month secured, unsecured, and doubtful buckets.
   - Note 16 validates net receivables against classified trade receivable balances.

12. Notes 10, 13, 14, 17, and 18 now have deterministic ledger-derived schedules:
   - Note 10 groups other current liabilities including current maturities, GST, TDS, income received in advance, unearned revenue, interest accruals, and other payables.
   - Note 13 groups loans and advances by long/short term, secured/unsecured, and ICAI disclosure category.
   - Note 14 groups other non-current assets into security deposits, prepaid expenses, and others.
   - Note 17 splits cash and bank balances between cash/cash equivalents and other bank balances.
   - Note 18 groups other current assets including interest accruals, insurance claims, employee recoverables, and others.
   - Each recovered note validates its schedule total against classified balances.

13. Note 12 investments now has a canonical investment schedule:
   - supports non-current/current sections
   - supports quoted/unquoted investment disclosure
   - captures face value, units, book value, market value, diminution provision, and partnership firm detail payloads
   - computes aggregate quoted amount, quoted market value, unquoted amount, and provision for diminution
   - validates net investment schedule total against classified investment balances

14. Notes 19-26 now have deterministic P&L note schedules:
   - Note 19 splits revenue from operations into products, services, grants/donations, and other operating revenue, with excise-duty netting.
   - Note 20 groups other income into interest, dividend, investment-sale gains, and others.
   - Note 21 supports material-consumption rows and purchases of stock-in-trade.
   - Note 22 computes changes in inventories from stock summary opening/closing values and preserves signed expense/income effect.
   - Notes 23-25 group employee benefits, finance costs, and depreciation/amortization expenses.
   - Note 26 groups the ICAI other-expense categories, computes the AS separate-disclosure threshold, flags threshold items, and blocks missing auditor-remuneration sub-details when audit fees exist.
   - Each recovered P&L note validates its schedule total against classified P&L balances.

15. Notes 4 and 6-8 now have canonical balance-sheet schedules:
   - Note 4 groups reserves and surplus into reserve/surplus categories and reconciles to classified reserve balances.
   - Note 6 requires a structured deferred-tax schedule because deferred tax cannot be safely derived from trial balance alone.
   - Note 6 computes gross DTA, gross DTL, and net deferred-tax liability/(asset), then reconciles to classified deferred-tax balances when the schedule is present.
   - Note 7 groups other long-term liabilities into customer advances and others.
   - Note 8 groups provisions by long-term/short-term and ICAI provision category.
   - Each recovered note validates its schedule total against classified balances.

16. Notes 27-30 now have canonical disclosure schedules:
   - Note 27 captures contingent liabilities and commitments by ICAI category.
   - Note 28 captures related parties, transactions, balances, doubtful-debt provisions, and write-offs.
   - Note 29 captures adjusting and non-adjusting events after the reporting period.
   - Note 30 captures segment-reporting basis and segment revenue/result/asset/liability rows.
   - Applicability for Notes 27-30 is inferred from canonical schedule flags instead of a disconnected UI trigger.
   - Applicable disclosure notes block export when required structured rows are missing.

17. XLSX note export now consumes canonical engagement state:
   - export generation builds canonical engagement state before workbook rendering
   - Notes 3-26 visible workbook tabs are populated from canonical schedule payloads
   - Balance Sheet and P&L statement rows are populated from canonical note numbers, note titles, totals, and preparation status
   - missing manual fields and validation errors are surfaced inside the affected note sections
   - flat ledger classification output is retained only in the hidden `Classification Review` audit sheet
   - regression coverage proves a manually captured Note 3 owner/partner schedule and canonical face-statement label reach the generated workbook

18. Canonical statements now use note schedules instead of ledger-classification buckets:
   - `engagement_state.statements` now matches the schema-shaped statement contract derived from prepared notes.
   - balance-sheet totals are computed from owners' funds, liability notes, asset notes, deferred tax, inventories, receivables, cash/bank, and other asset schedules.
   - P&L totals are computed from canonical Notes 19-26.
   - PDF statement summaries now render canonical statement totals and prepared note statuses instead of raw classification-code buckets.
   - canonical balance-sheet imbalance creates a hard validation blocker before draft/final export.

19. Zoho connected import API is now wired end to end:
   - `POST /engine/zoho/oauth/callback-import` validates tenant access, exchanges the OAuth authorization code, pulls chart of accounts, invoices, bills, contacts, opening balance metadata, and fixed asset references.
   - The endpoint persists a `ZOHO_API` raw ingestion, a primary `ZOHO_JSON` source manifest, normalized ledgers, bill-wise receivables/payables, fixed asset references, and import issues.
   - Regression coverage uses a mocked Zoho HTTP transport to verify the API persistence path without live Zoho network access.

20. Roll-forward discovery and preview APIs are now available:
   - `GET /engine/engagements/{engagement_id}/roll-forward/candidates` returns same-entity prior periods ordered by latest period end and marks the recommended candidate.
   - `POST /engine/engagements/{engagement_id}/roll-forward/preview` returns setup changes, copied note sections, compliance-copy availability, and classification mapping matches.
   - Preview reuses the same Note 3/Note 11 roll-forward transforms as execution while leaving the current engagement, state record, and classifications unchanged.

21. Classification review queue and resolution APIs are now available:
   - `GET /engine/engagements/{engagement_id}/classifications/review-queue` returns unconfirmed or review-required classification rows.
   - `POST /engine/engagements/{engagement_id}/classifications/{ledger_id}/approve` lets a reviewer approve a suggested non-`UNCLASSIFIED` mapping without converting it into a manual override.
   - Existing manual override remains available for rows where the ICAI note must change, including `UNCLASSIFIED` rows.
   - Both approval and override preserve reviewer audit fields and clear final-export review blockers.

22. XLSX face statements now preserve ICAI statement structure:
   - Balance Sheet generation writes the official owners' funds, non-current liabilities, current liabilities, non-current assets, current assets, and total rows.
   - Statement of Profit and Loss generation writes the official income, expense, tax, continuing/discontinuing operation, and profit/loss rows.
   - Section totals use workbook formulas on the face statement rows rather than backend-hardcoded totals.
   - Regression coverage checks the key ICAI face-statement row labels and formulas.

23. PDF export is now a canonical financial statement pack:
   - Draft PDFs contain a cover/sign-off section, mandatory preparer notice, Balance Sheet, Statement of Profit and Loss, note status summary, detailed Notes 1-30, and draft-only validation gates.
   - Detailed notes are rendered from the same canonical note payload rows used by XLSX exports.
   - Final PDFs do not include the internal validation-gate section.
   - Regression coverage verifies the pack headings and generated Note 3 owner data are present in the exported PDF.

24. Per-note review handoff is now canonical backend state:
   - `note_review` is part of the engagement-state schema and exposes Notes 1-30 with `DRAFT`, `SUBMITTED`, `APPROVED`, or `CHANGES_REQUESTED` status.
   - `POST /engine/engagements/{engagement_id}/notes/{note_number}/submit-review` records processor/preparer handoff.
   - `POST /engine/engagements/{engagement_id}/notes/{note_number}/approve` records reviewer approval.
   - `POST /engine/engagements/{engagement_id}/notes/{note_number}/return` records reviewer changes requested.
   - Note review actions are persisted as workflow events and reset already-approved/exported engagements back to draft when review state changes.

25. Per-section review handoff is now canonical backend state:
   - `note_review.note_X.sections` stores section-level `DRAFT`, `SUBMITTED`, `APPROVED`, or `CHANGES_REQUESTED` status.
   - `POST /engine/engagements/{engagement_id}/notes/{note_number}/sections/{section_key}/submit-review` records section handoff.
   - `POST /engine/engagements/{engagement_id}/notes/{note_number}/sections/{section_key}/approve` records section approval.
   - `POST /engine/engagements/{engagement_id}/notes/{note_number}/sections/{section_key}/return` records section changes requested.
   - Section keys are normalized and path-safe; section review actions are persisted as workflow events.

26. Roll-forward now covers additional recurring note schedules:
   - Note 5 borrowings are copied forward with prior current-year amounts becoming current comparative amounts while retaining lender, security, and repayment terms.
   - Note 12 investments are copied forward with prior book values and units becoming comparative fields, and aggregate disclosure comparatives carried from prior current-year disclosures.
   - Note 15 inventory manual breakup is copied forward with prior current-year category values becoming comparative category values.
   - Roll-forward preview now reports Notes 5, 12, and 15 alongside Notes 3 and 11 when those schedules exist in the prior engagement.
   - Regression coverage proves the executed roll-forward and read-only preview expose these schedules through canonical engagement state.

27. Source-to-ICAI-workbook E2E fixtures now exist:
   - `backend/tests/fixtures/e2e/tally-ledger-master.xml` is an ordinary Tally XML package using the official `ENVELOPE` / `HEADER` / `BODY` / `DATA` shape.
   - The Tally fixture includes ledger, bill-wise receivable, bill-wise payable, and stock-summary XML files that reconcile to the trial balance.
   - `backend/tests/fixtures/e2e/zoho-books-package.json` is a connected-source mock with chart of accounts, invoices, bills, MSME contact metadata, fixed-asset references, and opening-balance metadata.
   - `backend/tests/test_e2e_source_to_icai_workbook.py` now verifies Tally XML package import, processing, classification, canonical state completion, final export gates, and generated ICAI XLSX workbook cells.
   - The same E2E test verifies Zoho mock import, reviewer approval of Zoho account-type classifications, canonical state completion, final export gates, and generated ICAI XLSX workbook cells.

28. Note 9 now carries ICAI trade-payables evidence:
   - The canonical Note 9 payload includes the official split between total outstanding dues of MSME suppliers and creditors other than MSME suppliers.
   - Persisted bill-wise payable rows from Tally and Zoho are now passed into the note schedule builder instead of being stranded only in `source_data`.
   - Note 9 now includes source bill count, source bill rows, MSME flags, and outstanding amounts for reviewer evidence.
   - Bill-wise payable totals reconcile against classified Note 9 trade payable balances and raise `NOTE_9_TRADE_PAYABLES_RECONCILIATION_FAILED` when they disagree.
   - Regression coverage verifies Tally non-MSME payable evidence, Zoho MSME payable evidence, and continued final XLSX export through the E2E source-to-workbook tests.

29. XLSX Note 9 now writes the official ICAI workbook section:
   - The `Notes to BS 7 to 10` sheet now writes the fixed Note 9 rows from the official ICAI workbook rather than only generic canonical note rows.
   - The workbook output fills the MSME supplier total, non-MSME creditor total, total trade payables formula, MSMED principal, interest, and related disclosure amount rows in the official row positions.
   - E2E workbook tests assert the exact official row labels and cells `F24`, `F25`, `F26`, `F31`, and `F33` for both Tally and Zoho source packages.

30. XLSX Notes 15 and 16 now write official ICAI workbook rows:
   - The `Notes to BS 12 to 18` sheet now fills the official inventory rows `I132:J140` from canonical Note 15.
   - The same sheet now fills the official trade receivables ageing rows `I144:J156` from canonical Note 16.
   - Tally E2E workbook coverage verifies stock-summary evidence reaches the official finished-goods row and receivable bill evidence reaches the official unsecured receivables row.
   - Zoho E2E workbook coverage verifies receivable bill evidence reaches the same official receivables section while inventory remains zero when no stock-summary source exists.

31. Official workbook cell mappings now have better locality:
   - Official row/cell mapping logic moved from `export_generation.py` into `official_workbook_sections.py`.
   - The exporter now calls one interface, `write_official_workbook_note_sections(workbook, canonical_notes)`, after generic note rendering.
   - This is still an incremental migration strategy, not the ideal end state; the final direction should be an official-template filling module for every note section, with generic rendering retained only for internal review/audit sheets.

32. XLSX Notes 10, 17, and template-defined Note 18 rows now write official ICAI workbook cells:
   - The `Notes to BS 7 to 10` sheet now fills Note 10 other-current-liability rows `F40:F48` from canonical current-liability categories.
   - The `Notes to BS 12 to 18` sheet now fills Note 17 cash-and-bank rows `I160:I175` from canonical cash-equivalent and other-bank-balance categories.
   - The same sheet now fills the official Note 18 interest-accrued rows `I180:I182`; other Note 18 categories are still retained in canonical state and generic review detail because the official workbook section does not provide fixed amount rows for those categories.
   - `backend/tests/test_official_workbook_sections.py` exercises non-zero official-template mappings for Notes 10, 17, and 18.
   - The E2E source-to-workbook tests now assert the generated final workbook contains the official Note 10, Note 17, and Note 18 row labels/formulas and Note 17 cash values.

33. XLSX Profit-and-Loss Notes 19-26 now write official ICAI workbook cells:
   - The `Notes to P & L 19 to 26` sheet now fills the official rows for revenue from operations, other income, cost of material consumed/purchases, inventory changes, employee benefits, finance cost, depreciation/amortisation, and other expenses.
   - Note 21 writes closing inventory as a negative amount on the official "Less" rows because the ICAI workbook total rows use `SUM` formulas.
   - Contract labour in Note 23 is included in the salaries/wages row, matching the official sheet note "Including contract labour".
   - `backend/tests/test_official_workbook_sections.py` now exercises non-zero mappings for Notes 19-26 and their official formulas.
   - The E2E source-to-workbook tests now assert the final exported workbook contains the official P&L note row labels and formulas.

34. XLSX Notes 4, 6, 7, and 8 now write official ICAI workbook cells:
   - The `Notes to BS 4 to 6` sheet now fills Note 4 reserves/surplus rows and Note 6 deferred-tax rows from canonical state.
   - Deferred-tax charge/benefit cells preserve the official workbook formulas while canonical opening and closing amounts fill the official amount columns.
   - The `Notes to BS 7 to 10` sheet now fills Note 7 other-long-term-liability rows and Note 8 provision buckets.
   - Note 8 maps warranty and sales-return provisions into the official "Other Provisions" row, and remaining provision balances into the official "Other" row.
   - Direct workbook-section tests exercise non-zero mappings for Notes 4, 6, 7, and 8; E2E tests assert the final workbook contains the official row labels and formulas.

35. XLSX Notes 12, 13, and 14 now write official ICAI workbook cells:
   - The `Notes to BS 12 to 18` sheet now fills Note 12 investment rows across non-current/current and quoted/unquoted sections, including aggregate disclosure rows.
   - Investment provisions are written as negative amounts on the official "Less: Provision for diminution" rows where the workbook totals use `SUM`.
   - Note 13 loans-and-advances buckets now fill the secured/unsecured and long-term/short-term official rows.
   - Note 14 other-non-current-asset rows now fill security deposits, prepaid expenses, and other asset rows.
   - Direct workbook-section tests exercise non-zero mappings for Notes 12, 13, and 14; E2E tests assert the final workbook contains the official row labels and formulas.

36. Note 5 and Note 11 now have stronger canonical models and official workbook output:
   - Note 5 borrowing rows now preserve `borrowing_kind` and `lender_type`, allowing the official workbook writer to place balances into term-loan, demand-loan, deferred-payment, related-party, finance-lease, and other-loan rows without guessing from ledger names.
   - The engagement-state schema now documents row-level Note 5 borrowings and the official placement fields.
   - Note 11 now emits both tangible and intangible asset schedules from canonical state, plus capital work in progress and intangible assets under development.
   - Statement totals now include Note 11 CWIP and intangible-assets-under-development closing balances.
   - Roll-forward now carries tangible assets, intangible assets, CWIP, and intangible-assets-under-development schedules into the next engagement.
   - The official workbook writer now fills the `Notes to BS 4 to 6` Note 5 section and the `Notes to BS 11` PPE/intangible/CWIP sections.
   - Direct workbook-section tests exercise non-zero Note 5, tangible, intangible, CWIP, and intangible-under-development mappings; E2E tests assert the generated final workbook contains the official Note 5 and Note 11 row labels/formulas.

37. Ordinary Tally XML bill-wise evidence is more faithful:
   - Tally bill allocation parsing now inherits party name and bill date from enclosing voucher/ledger-entry context, so `BILLALLOCATIONS.LIST` rows from detailed voucher XML are not silently skipped when the bill row itself lacks `LEDGERNAME` or `DATE`.
   - Tally payable bills now preserve conservative MSME source markers from bill or ancestor tags such as `ISMSME`, `MSMEREGISTRATIONNUMBER`, and `UDYAMREGISTRATIONNUMBER`.
   - The ordinary Tally E2E fixture now includes an Udyam registration marker on the payable bill, and the final workbook test verifies the source-derived MSME split and MSMED principal reach Note 9 official cells.
   - Parser tests cover voucher-context bill allocations and MSME payable source markers; ingestion/persistence/source-to-workbook tests cover the downstream path.

38. XLSX face statements now use current canonical keys:
   - The Balance Sheet face now reads Note 11 intangible-assets-under-development from `intangible_assets_under_development`, matching the canonical Note 11 payload.
   - The Statement of Profit and Loss face now reads Note 21 purchases from `purchases_of_stock_in_trade` and Note 22 inventory change from `change_in_inventory_cy`.
   - `backend/tests/test_export_face_statement_mappings.py` guards these mappings directly so stale key names cannot silently produce zero values on the face statements while note sheets contain the correct schedules.

39. Official ICAI note sheets and final XLSX exports no longer carry generic audit rows:
   - Draft XLSX exports now write generic note-source/status/classification detail only to a hidden `Canonical Note Detail` internal worksheet.
   - Final XLSX exports now omit `Canonical Note Detail`, `Classification Review`, and `Validation Gates` entirely so client deliverables contain only the official ICAI workbook sheets.
   - Official ICAI note sheets are reserved for official template rows, formulas, and fixed note positions instead of mixed audit rows.
   - E2E workbook tests now assert that official note sheets do not contain generic `Note - ...`, `Source / Status`, or `Classified ledgers` rows.
   - Export API tests assert that internal sheets are hidden in downloadable draft workbooks and absent from downloadable final workbooks.

40. Applicable Notes 27-30 now reach final XLSX client deliverables:
   - When canonical disclosure schedules mark contingencies, related parties, events after the reporting period, or segment information as applicable, the exporter now appends a visible `Notes 27 to 30` sheet.
   - The new sheet renders client-facing disclosure rows only; it does not reuse hidden audit-sheet columns such as `Source / Status` or `Classified ledgers`.
   - Final XLSX exports without applicable additional disclosures still contain only the official ICAI template sheets.
   - Export API coverage now completes Notes 27-30, downloads the final workbook, and verifies the disclosure note titles and schedule rows are present while internal audit sheets remain absent.

41. Final export gates now enforce per-note reviewer approval:
   - Final export readiness now reads canonical `applicability` and `note_review` state and blocks any applicable Note 1-30 that is not approved.
   - Section-level review state is also checked; a note with a returned, submitted, or draft section cannot be released as final.
   - Tally and Zoho E2E final-export fixtures now explicitly carry reviewer-approved note state for the applicable notes used in the generated workbook.
   - Export API coverage verifies that a submitted but unapproved applicable note blocks final XLSX generation before any object is stored.

42. Note edits now invalidate stale note-review approvals:
   - Canonical state updates compare changed Note 1, Note 2, and schedule payloads and downgrade previously approved affected notes back to `DRAFT`.
   - Invalidated notes clear `approved_by` and `approved_at` so a prior approval cannot authorize changed disclosure content.
   - Engagement-state API coverage verifies that editing approved Note 2 invalidates its note-review approval.
   - Export API coverage verifies that re-approving the engagement after a note edit still blocks final XLSX until the edited note is reviewed again.

43. Classification changes now invalidate stale note-review approvals:
   - Classification approval and manual override paths now invalidate affected note approvals when the classification row changes the canonical note payload.
   - Manual overrides that move a ledger between ICAI notes invalidate both the source note and destination note review approvals.
   - Approved/exported engagements are reset to `DRAFT` when classification changes affect note content.
   - Regression coverage verifies that moving a ledger from Note 17 to Note 18 downgrades both notes from `APPROVED` to `DRAFT` and clears the engagement approval.

44. Manual classification mappings now refresh source balances on reclassification:
   - Re-running classification after a source balance change now refreshes `closing_balance` and `ledger_name` for existing `USER_MANUAL` mappings while preserving the reviewer-selected ICAI note.
   - New classification rows now invalidate the destination note approval because the canonical note payload has changed.
   - Manual mappings whose refreshed source balance changes now invalidate the affected note approval, preventing stale reviewed totals from reaching final export.
   - Regression coverage verifies that an approved manual Note 18 mapping keeps its manual note but updates from `-1000` to `-1250` and downgrades Note 18 review to `DRAFT`.

45. Removed source ledgers no longer leave stale classifications behind:
   - Re-running classification now deletes `LedgerClassification` rows whose source `NormalizedLedger` is no longer present after a refreshed import.
   - Deleted stale classifications invalidate the affected note approvals so removed ledger balances cannot remain hidden behind an old review.
   - Regression coverage verifies that removing a Cash ledger deletes its stale Note 17 classification and downgrades Note 17 review from `APPROVED` to `DRAFT`.

46. Refreshed imports now replace current derived source rows and stale import issues:
   - Persisting a parsed Tally/Excel/CSV/Zoho import now clears prior normalized ledgers, bill-wise rows, stock rows, and Zoho asset references for the engagement before writing the fresh parsed result.
   - Raw ingestion and source-file lineage remains intact, but canonical state now reflects the latest processed source package instead of accumulating old and new rows.
   - Import issue persistence now clears previous engagement import issues before writing the latest parser issues, preventing stale hard blocks from surviving a clean refresh import.
   - Regression coverage verifies both direct persistence replacement and a bad CSV import followed by a clean CSV refresh that clears the old hard-block issue and exposes only the new source rows.

47. Refreshed imports now clear stale classifications before reclassification:
   - Persisting a fresh parsed import now deletes prior `LedgerClassification` rows for the engagement because their `ledger_id` values point to replaced source rows.
   - Source refresh invalidates source-derived Note 3-26 approvals and resets approved/exported engagements back to `DRAFT`.
   - Regression coverage verifies that an approved Note 17 classification from an old Cash ledger is removed after a Bank-only refresh import and that Note 17 review is downgraded to `DRAFT`.

48. Canonical export readiness now matches the final export gate:
   - `build_engagement_state` now reports `export.final_blockers` and computes `export.ready_for_final` using hard validations, compliance profile presence, and per-note review approval.
   - Draft readiness remains tied to hard validation errors, so users can still create draft outputs while note review is pending.
   - Regression coverage verifies that submitted-but-unapproved Note 17 keeps draft export ready but marks final export not ready with `NOTE_REVIEW_APPROVAL_REQUIRED`.

49. Engagement-state schema now covers live export readiness fields:
   - `backend/app/schemas/engagement_state.schema.json` now describes `validations.hard_blockers`, `validations.warnings`, `validations.import_issues`, `export.ready_for_draft`, `export.ready_for_final`, `export.final_blockers`, and generated export rows.
   - Schema coverage now validates a real `build_engagement_state` payload from the backend fixture instead of only checking that the schema file is syntactically valid.
   - This keeps frontend/API clients aligned with the canonical readiness contract used by final export gates.

50. Engagement-state schema now rejects missing live workflow fields:
   - `validations.hard_blockers`, `validations.warnings`, `validations.import_issues`, `export.ready_for_draft`, `export.ready_for_final`, `export.final_blockers`, and `export.exports` are now required fields, not optional documentation.
   - Validation messages and generated export records now require their minimum client-facing identity/status fields.
   - Schema regression coverage deletes each live workflow field from a real backend payload and verifies `validate_engagement_state` rejects the drift.
   - Focused verification passed for schema validation and the source-to-ICAI export workflow: schema registry tests passed 10/10 and export/E2E tests passed 18/18.

51. Generated exports now carry canonical state and source-package fingerprints:
   - `GeneratedExport` now stores the XLSX/PDF artifact hash, the canonical preparation-state hash, and the source-package hash that produced the artifact.
   - Export API responses and canonical engagement state expose `sha256_hex`, `canonical_state_sha256`, and `source_package_sha256` for generated exports.
   - The engagement-state schema requires those lineage hashes in generated export rows, and the Alembic foundation migration creates the columns on `generated_exports`.
   - Regression coverage verifies draft export API responses, canonical export history, Tally final XLSX export, and Zoho final XLSX export all carry 64-character lineage hashes.
   - Focused verification passed with workspace-local pytest temp output: schema registry tests passed 10/10 and migration/export/E2E tests passed 19/19.

52. Note 15 and Note 22 inventory schedules now have a cross-note consistency gate:
   - Canonical validation now hard-blocks when Note 22 closing stock-in-trade, work-in-progress, or finished-goods figures do not agree with the corresponding Note 15 inventory breakup.
   - The blocker catches cases where Note 15 and Note 22 each individually reconcile to their classified ledger balances but would still produce inconsistent ICAI note outputs.
   - Regression coverage verifies the mismatch is blocked by `NOTE_15_22_INVENTORY_LINKAGE_FAILED` while the individual Note 15 and Note 22 reconciliation checks remain clear.
   - Focused verification passed: note schedule tests passed 10/10 and export/E2E tests passed 18/18.

53. Note 11 and Note 25 depreciation schedules now have a cross-note consistency gate:
   - Canonical validation now hard-blocks when Note 25 depreciation/amortization expense does not agree with Note 11 current-year depreciation/amortization charges for tangible or intangible assets.
   - The blocker catches cases where Note 11 net block and Note 25 expense each reconcile independently but would still produce contradictory ICAI note outputs.
   - Regression coverage verifies the mismatch is blocked by `NOTE_11_25_DEPRECIATION_LINKAGE_FAILED` while the individual Note 11 and Note 25 reconciliation checks remain clear.
   - Focused verification passed: note schedule tests passed 11/11 and export/E2E tests passed 18/18.

54. Note 16 manual ageing now cannot contradict imported receivable bill evidence:
   - When bill-wise receivable source data exists, manual Note 16 ageing buckets must agree with the source-derived secured/unsecured/doubtful bucket totals.
   - The blocker catches cases where manual ageing still reconciles to the ledger balance but moves balances into a different ageing/classification bucket than the imported Tally or Zoho bills support.
   - Regression coverage verifies the mismatch is blocked by `NOTE_16_SOURCE_AGEING_CONFLICT` while the ordinary Note 16 ledger reconciliation remains clear.
   - Focused verification passed: note schedule tests passed 12/12 and export/E2E tests passed 18/18.

55. Note 26 material threshold items now require separate disclosure particulars:
   - Note 26 now carries structured `threshold_disclosures` for expense items exceeding the separate disclosure threshold.
   - Material threshold items now appear in `missing_manual_fields` until the preparer supplies disclosure particulars keyed to the ledger name.
   - Regression coverage verifies that `Audit Fees` above the threshold requires `threshold_disclosures.Audit Fees` and clears after particulars are provided.
   - Focused verification passed: note schedule tests passed 13/13 and export/E2E tests passed 18/18.

56. Invalid MSME accounting-standard exemption combinations now hard-block export:
   - Canonical validation now blocks `as18_as28_exempt` when the engagement is not marked as an MSME.
   - Canonical validation now blocks `as22_deferred_tax_exemption_availed` when the engagement is not marked as an MSME, preventing invalid setup state from suppressing or confusing deferred-tax applicability.
   - Regression coverage verifies non-MSME state with both exemption flags produces `AS18_AS28_EXEMPTION_INVALID` and `AS22_EXEMPTION_INVALID`, and marks draft export not ready.
   - Focused verification passed: engagement-state API tests passed 8/8 and export/E2E tests passed 18/18.

57. Rounding basis eligibility now hard-blocks invalid export readiness:
   - Canonical validation now applies the existing rounding-basis domain rule against computed total income from the prepared statement of profit and loss.
   - Invalid combinations such as `THOUSANDS` rounding for total income at or above Rs. 100 crore now produce `ROUNDING_BASIS_INVALID` and mark draft export not ready.
   - Regression coverage seeds a Rs. 100 crore revenue engagement and verifies the canonical blocker appears from the engagement-state API.
   - Focused verification passed: engagement-state API tests passed 9/9 and export/E2E tests passed 18/18.

58. Comparative-source eligibility now hard-blocks invalid export readiness:
   - Canonical validation now applies the existing comparative-source domain rule inside `build_engagement_state` readiness computation instead of leaving it as a stranded setup helper.
   - Established entities with `NONE` or `ZERO_FIRST_YEAR` comparative sources now produce `COMPARATIVE_SOURCE_INVALID` and cannot be marked ready for draft export.
   - Exportable test fixtures now declare a valid first-year zero-comparative setup where they intentionally model an opening-year engagement.
   - Focused verification passed: engagement-state API tests passed 10/10 and export/E2E tests passed 18/18.

59. Manual split schedules now require explicit current/non-current placement:
   - Note 8 provision manual rows now block export with `NOTE_8_PROVISION_BUCKET_REQUIRED` when the preparer omits or supplies an invalid long-term/short-term bucket.
   - Note 12 investment manual rows now block export with `NOTE_12_INVESTMENT_SECTION_REQUIRED` when the preparer omits or supplies an invalid current/non-current section.
   - Note 13 loan and advance manual rows now block export with `NOTE_13_LOAN_ADVANCE_BUCKET_REQUIRED` when the preparer omits or supplies an invalid current/non-current and secured/unsecured bucket.
   - Focused verification passed: note schedule tests passed 14/14 and export/E2E tests passed 18/18.

60. Cash-flow applicability now has canonical setup and statement gates:
   - Non-MSME engagements that do not include an AS 3 cash flow statement now hard-block with `CASH_FLOW_DECLINE_REASON_REQUIRED` until a decline reason is recorded in canonical engagement state.
   - Engagement-state updates now persist `cash_flow_decline_reason` and expose it in the canonical entity payload for frontend/reviewer workflows.
   - When `cash_flow_included` is true, canonical validation now hard-blocks with `CASH_FLOW_STATEMENT_REQUIRED` until operating, investing, financing, and net-change cash-flow figures are supplied.
   - The statement payload now reflects persisted cash-flow figures instead of emitting a zero placeholder, and mismatched net change is blocked with `CASH_FLOW_NET_CHANGE_MISMATCH`.
   - Focused verification passed: engagement-state API tests passed 12/12, schema registry tests passed 10/10, and export/E2E tests passed 18/18.

61. Validation overrides now have a real reviewer-controlled canonical policy:
   - The engagement-state API now exposes a reviewer/admin-only validation override endpoint instead of leaving override support as a schema-only placeholder.
   - Canonical state now emits `validations.checks` for active hard blockers, overridden blockers, and stale overrides that are no longer applicable.
   - Effective `validations.hard_blockers`, draft readiness, and final readiness now exclude only audited overrides with blocker code, reason, reviewer, and timestamp.
   - Override actions are persisted in engagement state and recorded in workflow events, preserving review evidence for draft/internal outputs.
   - Focused verification passed: engagement-state API tests passed 13/13, schema registry tests passed 11/11, and export/E2E tests passed 18/18.

62. Roll-forward now preserves prior engagement source-package lineage:
   - Roll-forward preview now reports the prior engagement source manifest used to support comparative roll-forward.
   - Actual roll-forward now stores prior source package lineage in canonical state, including prior engagement period, ingestion format, object key, file hash, byte size, and child source files when present.
   - Canonical `source_data.prior_engagement_source` exposes this evidence so reviewers can trace comparatives back to the prior source package instead of seeing only `PRIOR_ENGAGEMENT`.
   - Focused verification passed: engagement-state API tests passed 13/13, schema registry tests passed 11/11, and export/E2E tests passed 18/18.

63. Roll-forward now carries disclosure masters without copying stale current-year facts:
   - Notes 27-30 are now included in roll-forward preview and actual roll-forward when they exist in the prior engagement.
   - Note 27 contingent-liability and commitment rows now carry prior current-year amounts into comparative amounts while resetting current-year amounts.
   - Note 28 related-party parties are retained, related-party transactions carry prior amounts into comparative amounts, and current-year transaction amounts reset for review.
   - Note 29 subsequent-event rows are not copied as current-year events; they are retained only as prior-year event memory for reviewer context.
   - Note 30 segment basis and names are retained while current-year segment figures reset and prior figures are carried in the rolled raw schedule.
   - Focused verification passed: engagement-state API tests passed 13/13, schema registry tests passed 11/11, and export/E2E tests passed 18/18.

64. Note 9 manual payable splits now cannot hide or contradict source bill evidence:
   - Imported payable bill rows remain visible in Note 9 even when the preparer enters manual MSME/other creditor totals.
   - Manual Note 9 MSME/other creditor totals now hard-block with `NOTE_9_SOURCE_PAYABLES_CONFLICT` when they do not agree with imported bill-wise payable evidence.
   - Regression coverage verifies a manual split can reconcile to the classified ledger total while still being blocked for contradicting Tally/Zoho bill evidence.
   - Focused verification passed: note schedule tests passed 15/15 and export/E2E tests passed 18/18.

65. Manual-field validation blocker IDs are now path-safe:
   - Missing manual field paths such as `threshold_disclosures.Audit Fees` no longer create invalid blocker codes containing dots or spaces.
   - The engagement-state API now returns structured validation blockers instead of collapsing the whole state response into a 404 when a source/manual field path contains punctuation.
   - This was exposed by the Note 9 recovery loop because all note-state tests shared the same blocker normalization path.
   - Focused verification passed: note schedule tests passed 15/15 and export/E2E tests passed 18/18.

66. Note 15 manual inventory breakup now cannot hide or contradict stock-summary evidence:
   - Imported stock-summary item rows remain visible in Note 15 even when the preparer enters a manual inventory category breakup.
   - Manual Note 15 inventory categories now hard-block with `NOTE_15_SOURCE_INVENTORY_CONFLICT` when they do not agree with imported stock-summary category evidence.
   - Regression coverage verifies a manual breakup can reconcile to the classified inventory total while still being blocked for moving stock-in-trade into the wrong category.
   - Focused verification passed: note schedule tests passed 16/16 and export/E2E tests passed 18/18.

67. Note 22 manual inventory-change categories now cannot contradict stock-summary evidence:
   - Manual Note 22 opening/closing inventory category values now hard-block with `NOTE_22_SOURCE_INVENTORY_CHANGE_CONFLICT` when imported stock-summary evidence exists and disagrees.
   - Regression coverage verifies a manual inventory-change schedule can reconcile to the classified P&L change while still being blocked for category-level source conflict.
   - Focused verification passed: note schedule tests passed 17/17 and export/E2E tests passed 18/18.

68. Note 11 now consumes imported fixed-asset register evidence:
   - Zoho fixed-asset references are now passed into the Note 11 schedule engine instead of remaining stranded in `source_data`.
   - Note 11 now exposes `source_asset_count` and `source_assets` so reviewers can see the imported asset-register rows beside the PPE roll-forward schedule.
   - Manual Note 11 net block now hard-blocks with `NOTE_11_SOURCE_ASSET_REGISTER_CONFLICT` when it reconciles to classified ledger totals but contradicts imported asset-register current values.
   - The canonical engagement-state schema now documents Note 11 source asset evidence.
   - Focused verification passed: note schedule tests passed 18/18, schema registry tests passed 11/11, and export/E2E tests passed 18/18.

69. Roll-forward prior source lineage now includes schedule-level evidence summaries:
   - Prior engagement source manifests now include `schedule_evidence` for Note 9 payables, Note 16 receivables, Note 15 inventories, and Note 11 fixed assets.
   - Evidence summaries are computed from persisted normalized source tables, not from rolled manual note JSON, so they preserve traceability without copying stale current-year schedule facts.
   - Roll-forward preview and actual roll-forward both expose the same prior evidence summaries for reviewer planning and current-year review context.
   - The canonical engagement-state schema now documents the roll-forward schedule evidence contract.
   - Focused verification passed: engagement-state API tests passed 13/13, schema registry tests passed 11/11, and export/E2E tests passed 18/18.

70. Note 21 raw/packing/other material purchase ledgers now require consumption schedules:
   - Raw material, packing material, and other material purchase ledgers are no longer silently treated as stock-in-trade purchase lines.
   - Note 21 now carries `material_purchase_source_totals` and zeroes those material categories out of the stock-in-trade purchase section.
   - When material purchase ledgers exist, the preparer must provide opening inventory, purchases, and closing inventory for the relevant material-consumption schedule; otherwise export hard-blocks through `NOTE_21_*_CONSUMPTION_REQUIRED` and the Note 21 reconciliation gate.
   - Regression coverage verifies raw material purchases fail when the required consumption schedule is unavailable.
   - Focused verification passed: note schedule tests passed 19/19, engagement-state/schema tests passed 24/24, and export/E2E tests passed 18/18.

71. Note 2 accounting policies are now required when the corresponding notes exist:
   - Revenue recognition policy now hard-blocks when Note 19 revenue exists and the policy is blank.
   - Inventory policy now hard-blocks when Note 15 inventories or Note 22 inventory movement exists and the policy is blank.
   - PPE and depreciation policies now hard-block when Note 11 fixed-asset balances or Note 25 depreciation/amortization expense exists and the policy is blank.
   - Related-party policy now hard-blocks when Note 28 related-party disclosures are applicable and the policy is blank.
   - Exportable fixtures now supply the required policy text instead of bypassing the validation.
   - Focused verification passed: note schedule tests passed 20/20, engagement-state/schema tests passed 24/24, and export/E2E tests passed 18/18.

72. Disclosure notes now reject blank descriptive rows:
   - Note 27 contingent-liability and commitment rows now hard-block when a row is present without a description, and `no_items` cannot be combined with disclosure rows.
   - Note 28 related-party rows now hard-block when party names, relationships, transaction party names, transaction natures, or balance descriptions are blank, and `no_transactions` cannot be combined with transaction/balance rows.
   - Note 29 event rows now hard-block when description or financial effect is blank, and `no_events` cannot be combined with event rows.
   - Note 30 segment reporting now requires a primary reporting basis and named segment rows when applicable.
   - Regression coverage verifies Notes 27-30 do not pass merely because an empty row object exists.
   - Focused verification passed: note schedule, engagement-state, and schema tests passed 45/45, and export/E2E tests passed 18/18.

73. Structured financial schedule rows now require identifying labels:
   - Note 3 owner/partner schedule rows now hard-block when a capital/current account row is present without an owner/partner name.
   - Note 5 borrowing rows with amounts now hard-block when the lender name is blank, even if classification, terms, and totals are otherwise valid.
   - Note 12 investment rows with carrying amounts or diminution provisions now hard-block when the investment description is blank.
   - Note 13 manual loan/advance rows with amounts now hard-block when the description is blank.
   - Regression coverage verifies the new identifier gates, including rows whose totals otherwise reconcile for Notes 3, 5, and 12.
   - Focused verification passed: ruff passed, note schedule tests passed 22/22, and export/E2E tests passed 18/18.

74. Generic manual note rows now require descriptions:
   - Shared manual detail rows with nonzero amounts now hard-block when descriptions are blank for Notes 4, 7, 10, 14, 18, 19, 20, 21, 23, 24, 25, and 26.
   - This closes another route where a preparer could enter an amount that affected statement totals without leaving a reviewable schedule label.
   - Regression coverage verifies each affected note emits its own hard-blocking `NOTE_*_MANUAL_ROW_DESCRIPTION_REQUIRED` validation code.
   - Focused verification passed: ruff passed, note schedule tests passed 23/23, and export/E2E tests passed 18/18.

75. Canonical source manifest schema now matches persisted source channels:
   - The engagement-state schema now accepts every persisted source channel emitted by the backend: `TALLY_XML`, `TALLY_NCE_XML`, `ZOHO_API`, `EXCEL`, and `CSV`.
   - The schema no longer advertises unsupported `MANUAL` source imports in the persisted import log.
   - Import log entries now require source identity fields, and source-file entries now require role, file name, object key, SHA-256 hash, byte size, and primary-file marker.
   - Regression coverage verifies canonical state accepts all persisted source channels and rejects incomplete source-file lineage.
   - Focused verification passed: ruff passed, schema/engagement-state tests passed 26/26, and export/E2E tests passed 18/18.

76. Canonical source evidence rows now carry required lineage and nullable source values:
   - Bill-wise payable and receivable evidence rows now require party, bill, ageing, amount, source-channel, and reviewer flag fields in the schema.
   - Bill dates are correctly nullable to match Tally/Zoho imports where a bill date may be unavailable.
   - Stock-summary evidence rows now require item identity, stock group, unit, opening values, and closing values, while allowing nullable quantities/values from source systems.
   - Zoho fixed-asset reference rows now require the full source reference shape while preserving nullable optional values.
   - Regression coverage verifies missing bill source-channel lineage is rejected and nullable stock/asset source values remain valid.
   - Focused verification passed: ruff passed, schema/engagement-state tests passed 28/28, and export/E2E tests passed 18/18.

77. Note review workflow now enforces processor/reviewer separation:
   - Note and section submission endpoints now require a processor or firm-admin role.
   - Approval and return endpoints remain restricted to reviewer or firm-admin roles.
   - Regression coverage verifies a reviewer cannot submit a note, a processor can submit it, a processor cannot approve it, and a reviewer can approve it with separate submitted/approved audit fields.
   - Focused verification passed: ruff passed, engagement-state/schema tests passed 29/29, and export/E2E tests passed 18/18.

78. Note review workflow now respects assigned processor/reviewer users:
   - When an engagement has an assigned processor, note and section submission actions are limited to that processor or a firm admin.
   - When an engagement has an assigned reviewer, note and section approval/return actions are limited to that reviewer or a firm admin.
   - Unassigned engagements remain workable for users with the correct role, preserving existing setup flow while enforcing assignments once configured.
   - Regression coverage verifies same-role but unassigned processors/reviewers are rejected and assigned users retain the correct submitted/approved audit fields.
   - Focused verification passed: ruff passed, engagement-state/schema tests passed 30/30, and export/E2E tests passed 18/18.

79. Canonical classification mapping schema now matches emitted backend sources:
   - The engagement-state schema now accepts every classification source emitted by the domain and persistence layers: `PRIOR_YEAR`, `TALLY_GROUP`, `ZOHO_ACCOUNT_TYPE`, `KEYWORD`, `USER_MANUAL`, and `UNCLASSIFIED`.
   - Classification mappings now require `ledger_name` and `classification_source`, preventing canonical state from validating mappings that cannot be audited or traced.
   - Regression coverage verifies all emitted classification sources validate and mappings without classification source are rejected.
   - Focused verification passed: ruff passed, schema/engagement-state tests passed 32/32, and export/E2E tests passed 18/18.

80. Canonical workflow schema now accepts validation override audit events:
   - Validation override actions already persisted `VALIDATION_OVERRIDE` workflow events, but the engagement-state schema did not permit that action.
   - The workflow action enum now includes `VALIDATION_OVERRIDE`, so override responses remain valid canonical engagement state.
   - Regression coverage validates the API response from a reviewer override against the canonical schema.
   - Focused verification passed: ruff passed, schema/engagement-state tests passed 32/32, and export/E2E tests passed 18/18.

81. Bill-wise source evidence schema now uses exact source-channel and ageing-bucket contracts:
   - Bill evidence rows now use a shared `SourceEvidenceChannel` definition that includes parser-level `EXCEL_CSV` evidence in addition to persisted ingestion channels.
   - Bill evidence rows and prior-year bill evidence summaries now use a shared `AgeingBucket` definition limited to runtime buckets: `LESS_THAN_OR_EQUAL_6_MONTHS` and `MORE_THAN_6_MONTHS`.
   - Regression coverage verifies `EXCEL_CSV` bill evidence is accepted and unknown ageing buckets are rejected.
   - Focused verification passed: ruff passed, schema/engagement-state tests passed 34/34, and export/E2E tests passed 18/18.

82. Canonical generated-export payload now carries persisted artifact audit metadata:
   - Export state now includes the persisted object key, byte size, validation summary, and generated-by user in addition to hashes and timestamps.
   - The generated export schema now requires those audit fields and constrains export status to the persisted `GENERATED`/`BLOCKED` values.
   - Regression coverage validates a real draft XLSX export response through the canonical schema and asserts exported artifact metadata is present in engagement state.
   - Focused verification passed: ruff passed, schema/engagement-state tests passed 34/34, and export/E2E tests passed 18/18.

83. Canonical source-data object now requires its emitted evidence sections:
   - The engagement-state schema now requires `import_log`, `trial_balance`, `stock_summary`, `trade_payables_billwise`, `trade_receivables_billwise`, `zoho_asset_references`, and `prior_engagement_source` inside `source_data`.
   - This prevents an empty or partial source-data object from validating as canonical engagement state.
   - Regression coverage extends the missing-field schema checks to source-data import and bill evidence sections.
   - Focused verification passed: ruff passed, schema/engagement-state tests passed 38/38, and export/E2E tests passed 18/18.

84. Disclosure narratives now survive canonical export rendering:
   - The canonical note payload row builder no longer drops non-numeric disclosure values, so event descriptions, related-party relationships, segment bases, and other narrative disclosures reach downstream artifacts.
   - Amount-bearing disclosure rows now preserve descriptive qualifiers such as transaction nature, relationship, and financial effect instead of showing only the party/name and amount.
   - Regression coverage exports a final PDF through the API and verifies Notes 27-30 include the actual narrative disclosures, not only note headings or numeric totals.
   - Focused verification passed: ruff passed, export API tests passed 16/16, note-state/API tests passed 38/38, and export/E2E tests passed 19/19.

85. Note 2 accounting policies now render from canonical state:
   - The XLSX and PDF exporters no longer hardcode only a small subset of Note 2 policies.
   - A shared policy-row renderer now emits every populated canonical Note 2 accounting-policy disclosure, including related-party, MSME, going-concern, tax, provisions, borrowing-cost, and other policy fields.
   - The Note 1 to 3 workbook sheet now lets Note 3 move after the actual Note 2 policy rows instead of forcing a stale fixed row that could overwrite or hide disclosures.
   - Regression coverage verifies a related-party policy reaches both the final XLSX Note 1 to 3 sheet and the final PDF.
   - Focused verification passed: ruff passed, export API tests passed 16/16, and export/E2E tests passed 19/19.

86. AS 17/AS 18 disclosure exemptions now require and render a basis:
   - Applicable Note 28 and Note 30 disclosures can no longer be suppressed by setting `as18_exempt` or `as17_exempt` without a documented exemption basis.
   - The canonical note payload now preserves `as18_exemption_basis` and `as17_exemption_basis`.
   - The client-facing Notes 27 to 30 workbook sheet now renders exemption-basis rows instead of silently skipping exempt applicable notes.
   - Regression coverage verifies missing bases hard-block validation, documented bases clear row-required blockers, and final XLSX output includes the accepted exemption basis.
   - Focused verification passed: ruff passed, note/export tests passed 42/42, and export/E2E tests passed 20/20.

87. Canonical schema now requires the runtime Note 1-30 contract:
   - The engagement-state schema now requires `notes.note_1` through `notes.note_30`, preventing a partial note payload from validating as canonical state.
   - The applicability schema now requires current runtime keys `note_1` through `note_30` plus cash-flow/tax/remuneration flags.
   - Stale applicability keys such as `note_3a`, `note_5_lt`, and `note_27_contingent` no longer satisfy or extend the canonical contract.
   - Regression coverage verifies missing `notes.note_30`, missing `applicability.note_30`, stale applicability key substitutions, and extra legacy applicability keys are rejected.
   - Focused verification passed: JSON schema validation passed, ruff passed, schema/API tests passed 42/42, and export/E2E tests passed 20/20.

88. Canonical prepared-note schema now matches emitted Note 3-30 envelopes:
   - The schema now applies a shared `PreparedNote` contract to every runtime note from `note_3` through `note_30`.
   - Prepared notes must include the envelope emitted by the note engine: title, visibility, classified rows, required/manual/missing manual fields, validation errors, and current/prior totals.
   - Stale top-level `notes.note_3a` and `notes.note_3b` schema entries were removed; those structures belong inside `notes.note_3`, not beside Note 1-30.
   - Regression coverage verifies malformed prepared-note envelopes and extra legacy top-level note keys are rejected.
   - Focused verification passed: JSON schema validation passed, ruff passed, schema/API tests passed 44/44, and export/E2E tests passed 20/20.

89. Validation overrides can no longer bypass missing required data:
   - Validation override support is now explicitly allowlisted instead of removing any hard blocker whose code appears in `validation_overrides`.
   - Missing required schedules, policies, disclosures, cash-flow data, classifications, and invalid setup blockers remain non-overridable and must be fixed in source/canonical data.
   - The current allowlist only permits `BALANCE_SHEET_NOT_BALANCED`, preserving the existing reviewer residual-judgment workflow while preventing required-input bypass.
   - Regression coverage verifies an attempted override of `NOTE_3_OWNER_CAPITAL_SCHEDULE_REQUIRED` is rejected and the hard blocker remains active in rebuilt engagement state.
   - Focused verification passed: ruff passed, schema/API tests passed 45/45, and export/E2E tests passed 20/20.

90. Reviewer approval now requires the note to be valid in current canonical state:
   - Note and section approval now rebuild current engagement state before mutating review state and reject approval when the note is inapplicable, has missing manual fields, has note validation errors, or has active hard blockers for that note.
   - Generic workflow tests now use complete Note 17 rather than normalizing approval of incomplete Note 5/Note 11 data.
   - Regression coverage verifies an attempted approval of incomplete Note 3 is rejected and the note remains unapproved.
   - Focused verification passed: ruff passed, schema/API tests passed 46/46, and export/E2E tests passed 20/20.

91. Section approval now has explicit regression coverage against incomplete note data:
   - Section approval shares the current-state note validity gate used by whole-note approval.
   - Regression coverage verifies an attempted approval of Note 3 section `note_3a` is rejected when the owner capital schedule is missing.
   - The failed section approval does not persist section review state, preventing partial reviewer sign-off on incomplete required schedules.
   - Focused verification passed: ruff passed, schema/API tests passed 47/47, and export/E2E tests passed 20/20.

92. Placeholder/lazy-code scan cleanup:
   - Replaced a manual `try`/`except`/`pass` ingestion regression branch with an explicit `pytest.raises` assertion against the actual `TRIAL_BALANCE_NOT_TALLY` contract.
   - Corrected the Note 2 handoff matrix so revenue-recognition policy is documented as required user-entered entity policy when revenue exists, not a releasable placeholder template.
   - A backend/docs scan now leaves only intentional history/audit text, explicit legacy-import documentation, schema regression test names, and SQLAlchemy's declarative base marker.
   - Focused verification passed: ingestion-processing tests passed 8/8 and ruff passed across `backend/app` and `backend/tests`.

93. Roll-forward no longer drops unsupported note schedules:
   - Prior roll-forward copied only Notes 3, 5, 11, 12, 15, and 27-30, silently dropping user-entered schedules for Notes 4, 6-10, 13-14, and 16-26.
   - The roll-forward service now preserves every remaining `note_*` schedule with a generic current-to-prior rollover for explicit `_cy` fields, while retaining specialized handlers for schedules with note-specific movement rules.
   - Regression coverage proves a prior-year Note 23 employee-benefit schedule survives into current engagement state, appears in canonical note payload with `amount_py`, and is listed in roll-forward preview.
   - The official workbook section writer now tolerates partial note dictionaries when Notes 27-30 disclosure payloads are absent or only some disclosure notes are present, instead of raising `KeyError`.
   - Focused verification passed: ruff passed across `backend/app` and `backend/tests`; state/note tests passed 43/43; export/E2E tests passed 20/20; workbook mapping tests passed 4/4.

94. Note 2 always-required accounting policies now hard-block blank compliance output:
   - Runtime validation now blocks export when `use_of_estimates`, `tax_policy`, or `provisions_policy` is blank, instead of allowing empty rows in the Summary of Significant Accounting Policies.
   - The canonical engagement-state schema now requires the core Note 2 policy keys: basis of preparation, use of estimates, revenue recognition, tax policy, and provisions policy.
   - Exportable and E2E fixtures now explicitly provide the always-required Note 2 policies, so passing final export tests prove the data was supplied rather than inherited from blank defaults.
   - Regression coverage verifies missing core Note 2 keys fail schema validation and missing always-required policies appear as hard blockers.
   - Focused verification passed: ruff passed for edited Python files; `engagement_state.schema.json` parsed as valid JSON; schema/note-state tests passed 59/59; export/E2E tests passed 20/20; workbook mapping tests passed 4/4.

95. Note 2 contextual accounting policies now match exported schedules:
   - Runtime validation now blocks blank `investments_policy`, `employee_benefits_policy`, `borrowing_costs_policy`, `foreign_currency_policy`, and `leases_policy` when the related note schedules or categories are present.
   - The gates are tied to canonical schedule evidence: Note 12 investments, Note 23 employee costs, Note 5/24 borrowing and finance cost data, Note 24/26 foreign exchange categories, and finance lease or leased-asset indicators.
   - Regression coverage extends the Note 2 policy test to prove each contextual policy appears as a hard blocker when its related data exists.
   - Focused verification passed: ruff passed for edited Python files; schema/note-state tests passed 59/59; export/E2E tests passed 20/20; workbook mapping tests passed 4/4.

96. Roll-forward now uses explicit Note 4, 6-10, 13-14, and 16-26 handlers:
   - The roll-forward service no longer relies on a broad remaining-note fallback for these notes.
   - Each handled note moves current-year values into prior/comparative fields, preserves useful labels/terms/descriptive metadata, and resets current-year amounts that require fresh source or preparer evidence.
   - Source-backed Notes 9, 16, and 22 strip prior-year source bill/item evidence during roll-forward so prior records cannot masquerade as current-year ERP evidence.
   - Roll-forward preview now exposes `note_schedule_sections_requiring_current_year_update`, making reset-required sections explicit for the future workbench.
   - Focused verification passed: ruff passed for roll-forward/state tests and targeted roll-forward API tests passed 2/2.

97. PDF export now has a stricter ICAI-style print structure:
   - The PDF generator now uses print-style heading hierarchy, repeatable table headers, fixed table widths, paper/ink table styling, footer/page numbering, and a clear draft notice block.
   - Sign-off details now render after the notes instead of on the cover, matching the expected statement-pack reading order.
   - Detailed notes are paginated into readable groups while preserving fixed Note 1-30 numbering and skipping inapplicable notes without renumbering.
   - Final PDFs continue to exclude draft-only validation gates and the mandatory draft import notice.
   - Focused verification passed: ruff passed for export files and targeted draft/final PDF tests passed 2/2.

98. Reviewer override policy is now explicit canonical state:
   - `validations.override_policy` now exposes allowed override codes, reason requirement, actor-audit requirement, stale override detection, export-readiness effect, and non-overridable categories.
   - The engagement-state schema now requires the override policy in the canonical validation payload.
   - Regression coverage verifies the allowed `BALANCE_SHEET_NOT_BALANCED` override still works with audit metadata.
   - Source-detail reconciliation conflicts are documented as non-overridable categories.
   - Focused verification passed: JSON schema validation passed, ruff passed, and override/schema tests passed 36/36.

99. Source-detail conflict overrides are blocked by regression:
   - Existing source-backed gates remain intact for Notes 9, 11, 15, 16, and 22.
   - The audit found no additional canonical source evidence beyond the existing bill-wise, stock-summary, and asset-register evidence channels.
   - Regression coverage now proves a Note 9 bill-wise payable contradiction hard-blocks with `NOTE_9_SOURCE_PAYABLES_CONFLICT` and cannot be reviewer-overridden.
   - Focused verification passed: ruff passed and the Note 9 source-conflict override regression passed 1/1.

100. Backend workbench contract is documented for the deferred frontend rebuild:
   - Added `docs/BACKEND_WORKBENCH_CONTRACT.md` covering setup, source package, diagnostics, classification review, note schedules, validation center, output preview, release controls, and roll-forward.
   - The contract documents exact API surfaces, canonical state fields, role permissions, blocker behavior, and disabled export states.
   - The current contract presents Tally, Zoho Books, and Excel as equal source entry points; Tally NCE XML remains enriched optional input, Zoho remains a one-shot connected adapter, and AI reviewer work remains deferred/non-authoritative.

## Next Recovery Loop

1. Refine PDF print-layout typography/pagination against the official ICAI illustrative format.
2. Extend roll-forward with note-specific handlers where future evidence proves generic `_cy` to `_py` rollover is insufficient.
3. Add exact source-detail reconciliation policies for remaining source-backed notes where still shallow.
4. Add durable long-lived Zoho connection/token management only if recurring sync becomes a requirement.
5. Define a fresh frontend rebuild contract only after these backend capabilities are present.
