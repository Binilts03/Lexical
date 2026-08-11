---
kind: doc
type: analysis
domain: []
status: draft
links:
  - ../CONTEXT.md
  - ARCHITECTURE.md
  - handoff/03_DATA_IMPORT_SPECIFICATION.md
  - end-to-end-user-flow.md
---

# Financial source import and comparative auto-fill research

Research date: 10 August 2026

> Implementation status (11 August 2026): ephemeral Tally XML/Tally NCE XML/current-TB XLSX analysis and strict prior-statement XLSX review are implemented. All PDF/OCR analysis currently fails closed before request-body parsing; the PDF/OCR sections below describe the gated future design, not a supported production capability.

## Recommendation

Build one accountant-facing **Source Analysis module** with two clearly separate jobs:

1. **Current-year books** — import the trial balance that drives the current-period statements.
2. **Previous-year corresponding figures** — propose comparatives from the immediately preceding period, but do not commit them until period, entity, arithmetic, mapping and user-confirmation gates pass.

Do not present “supporting files” as a peer alternative to a trial balance. Supporting schedules enrich a current-year import; they cannot replace its authoritative trial balance. The primary-source selector should therefore be:

- Ordinary Tally Trial Balance XML (recommended default for Tally users)
- Excel trial balance
- Tally NCE add-on XML
- Zoho Books
- Other spreadsheet (CSV/TSV, behind “More formats”)

After the primary import, offer **Add supporting schedules** for ledger master, receivables, payables and stock summary. The comparative-source selector should be separate:

- Approved immediately preceding Lexical engagement (recommended when available)
- Previous-year financial statements: Excel
- Previous-year financial statements: PDF
- Previous-year trial balance: Excel/XML
- Manual comparative entry
- First financial statements: nil comparatives

The product should call extracted values a **proposed prefill**, never a completed auto-fill. The preparer reviews and confirms it; the reviewer independently approves it before final export. Automated arithmetic checks improve reliability but do not establish that the accounts are true, complete or audited.

## Standards and technical evidence

### Comparative presentation

The ICAI Guidance Note requires, except for an entity's first financial statements after incorporation, corresponding amounts for the **immediately preceding reporting period** for every item shown in the financial statements, including notes. Its prescribed Balance Sheet and Statement of Profit and Loss formats use explicit current and previous reporting-period dates rather than relying on a loose “FY” label. The ICAI FAQ also says comparative figures are to use the prescribed format. See the [ICAI Guidance Note, paragraph 5 and illustrative formats](https://resource.cdn.icai.org/75516asb61093-a.pdf) and [ICAI FAQ, question 9](https://resource.cdn.icai.org/86963asb-aps1419-faq-gn-of-fs-of-nces.pdf).

As of this research date, ICAI's 31 March 2026 announcement applies the Guidance Notes in phases: periods beginning on or after 1 April 2025 for entities with turnover above ₹5 crore, and periods beginning on or after 1 April 2026 for all entities. The non-corporate Guidance Note excludes LLPs, for which ICAI has a separate Guidance Note. See the [ICAI applicability announcement](https://www.icai.org/post/23950) and [ICAI Guidance Notes index](https://www.icai.org/post/guidance-notes).

SA 710 defines corresponding figures as prior-period amounts and disclosures forming an integral part of the current-period statements. It requires evaluation that comparative information agrees with the amounts and disclosures presented in the prior period, is appropriately classified, and reflects consistent accounting policies or properly disclosed changes. It also distinguishes audited from unaudited prior-period statements. See [ICAI SA 710, paragraphs 6–14](https://resource.cdn.icai.org/18793annex1SA710.pdf).

SA 510 says opening balances derive from the preceding period's closing balances and requires checking that those closing balances were correctly brought forward, with appropriate accounting policies. It treats the prior audited financial statements and relevant supporting schedules as evidence, not as a substitute for current-period audit work. See [ICAI SA 510, paragraphs 4–9 and A2](https://resource.cdn.icai.org/15390Link25_510text.pdf).

For the common Indian tax year, the Income Tax Department describes the uniform financial year as ending 31 March. New businesses can have a shorter first period. See the [Income Tax Department's explanatory Circular 516](https://www.incometaxindia.gov.in/w/516-circular-no.-516-dated-15-06-1988) and [Income-tax Act section 3](https://www.incometaxindia.gov.in/w/section-3-259). The product should nevertheless validate the engagement's exact start/end dates, because ICAI's rule is “immediately preceding reporting period,” not merely a matching two-digit year label.

### Spreadsheet reliability

In SpreadsheetML, a formula and its value are different facts: the `<v>` value is a cached result from the last calculation. `openpyxl`'s `data_only=True` reads that stored value, not a newly evaluated formula. Spreadsheet formulas may also reference external workbooks, whose cached values can differ or fail when the source is unavailable. See [Microsoft's SpreadsheetML formula documentation](https://learn.microsoft.com/en-us/office/open-xml/spreadsheet/working-with-formulas), [openpyxl's loading documentation](https://openpyxl.readthedocs.io/en/3.1/tutorial.html), and [Microsoft's external-link behaviour note](https://learn.microsoft.com/en-us/troubleshoot/microsoft-365-apps/excel/external-links-calculated-open-workbook-earlier-version-excel).

Excel dates may be ISO strings or serial numbers and workbooks can use a 1900 or 1904 date base. The workbook property, number format and cell type must be considered together; a raw number is not sufficient period evidence. See [Microsoft's OOXML workbook properties](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.spreadsheet.workbookproperties) and [openpyxl's date-system documentation](https://openpyxl.readthedocs.io/en/3.0/datetime.html).

Consequences for this feature:

- Inspect every worksheet, including whether it is hidden; do not silently use only the active sheet.
- Detect the header/table region instead of assuming row 1.
- Read formulas and displayed/cached values separately.
- Treat formula cells with missing cache, formula errors, unsupported functions or external links as unresolved.
- If recalculation is offered, perform it in an isolated, network-disabled office container with macros disabled; never enable workbook macros. LibreOffice documents that macros from untrusted sources can be disabled and that link updates are controlled by security settings. See [LibreOffice macro security](https://help.libreoffice.org/latest/en-GB/text/shared/01/securitywarning.html).
- Record the detected workbook date system and normalize period evidence to ISO dates.
- Prefer `.xlsx`; accept legacy `.xls` only through an explicitly sandboxed converter. Reject or safely strip `.xlsm` macros in the first release rather than presenting macro-capable files as ordinary spreadsheets.

### PDF reliability

PDF preserves visual presentation, not necessarily logical reading order or table semantics. Adobe notes that character rendering order need not be reading order, untagged structure inference is less satisfactory, and scanned images without OCR appear empty. Untagged PDFs can therefore produce reordered columns; complex tables can be recognized incorrectly even after automatic tagging. See [Adobe's PDF accessibility SDK documentation](https://opensource.adobe.com/dc-acrobat-sdk-docs/library/accessibility/index.html), [Adobe's accessibility features guidance](https://helpx.adobe.com/uk/acrobat/using/accessibility-features-pdfs.html), and [Adobe's table-tagging limitations](https://helpx.adobe.com/in/acrobat/using/touch-reading-order-tool-pdfs.html).

Consequences for this feature:

- Classify each PDF as tagged text, untagged text or image-only before extraction.
- Use self-hosted OCR for image-only pages if raw-document non-retention is required. A public OCR API creates another processor and retention surface.
- Preserve page and bounding-box coordinates in the in-memory analysis so the preparer can see each amount beside its source during confirmation.
- Confidence is per field, not per document. A clearly detected title does not make a poorly recognized amount reliable.
- A PDF amount is never silently committed. Low-confidence digits, bracketed negatives, multi-column ambiguity, missing dates, table reconstruction failures and non-reconciling totals require correction or manual entry.

### Upload security and raw-file non-retention

OWASP recommends an extension allow-list, signature/type validation rather than trusting `Content-Type`, randomized server filenames, size and decompression limits, authorized uploaders, malware/sandbox scanning, parser hardening and storage outside the web root. It specifically calls out XML/ZIP bombs and parser exploits. See the [OWASP File Upload Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html).

The Digital Personal Data Protection Act's section 8 includes reasonable safeguards and erasure once the specified purpose is no longer served unless law requires retention; section 12 provides a right to erasure. Its substantive provisions have a phased commencement, but it is still a useful minimisation design baseline. See the [official Act text](https://www.indiacode.nic.in/bitstream/123456789/22037/1/a2023-22.pdf) and [MeitY commencement notification](https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf).

The user's requirement should be formalized as **no persistence of raw uploaded bytes**:

- raw XML, Excel and PDF bytes never enter object storage, the database, logs, telemetry, backups or error reports;
- process them in bounded memory or an encrypted `tmpfs` inside an isolated parser, delete on success, failure, cancellation and timeout, and impose a short kill-switch TTL for crashed workers;
- use self-hosted malware scanning, OCR and recalculation, all without outbound network access;
- return a deletion receipt showing that raw bytes were discarded;
- retain only the normalized, user-confirmed accounting records required to operate the product, plus minimal provenance such as source type, parser version, timestamp and a SHA-256 digest; omit the original filename or store a user-supplied neutral label;
- never put extracted entity names, ledger names, amounts or OCR text in application logs.

A literal ban on retaining **all user-provided data** is incompatible with a saved engagement: the product cannot later render, review, amend or export financial statements without retaining normalized accounting figures. Before implementation, the product requirement must explicitly distinguish raw source files (not retained) from normalized, user-confirmed engagement data (retained). A raw-file digest is not enough to reconstruct the source, but retaining even that derivative should be disclosed.

## Current implementation assessment

The repository already has useful foundations:

- `backend/app/domain/imports/excel_csv.py` parses `.xlsx`, `.xlsm`, `.csv` and `.tsv`, supports Dr/Cr or signed balances, validates total debits and credits, and requires a sign convention where necessary.
- `backend/app/api/engine.py` has a synchronous Excel/CSV validation route that reads the upload and returns normalized results without itself writing an object.
- `backend/app/domain/engagement_setup.py` validates Indian `YYYY-YY` labels and already models `EXCEL_IMPORT`, `PRIOR_ENGAGEMENT`, manual entry and first-year comparatives.
- `frontend/src/components/ComparativePanel.tsx` supports prior engagement, manual entry, first-year nil figures and locks initial manual entries for preparers.

The gaps are material:

- The Sources UI exposes only XML and Zoho even though the backend can parse Excel.
- The spreadsheet adapter reads only the active sheet, treats the first row as headers, reads cached formula values only, and ignores the engagement dates it receives.
- `.xlsm` is accepted without an accountant-facing macro risk policy; `.xls` and `.ods` are promised in the handoff specification but not implemented.
- The persistent ingestion path writes every raw file into object storage and exposes object keys in engagement state. This directly conflicts with raw-file non-retention.
- The job worker requires the raw object to remain available, so the current queue seam cannot satisfy zero raw persistence.
- The current comparative interface has no Excel/PDF prior-statement adapter, no exact-period gate, no extracted-column isolation, no source-to-canonical mapping review and no preparer confirmation record.
- The canonical model already names `EXCEL_IMPORT`, but the frontend union currently omits it.

Do not layer PDF and smarter Excel parsing onto `RawIngestion`. Replace the raw-object lifecycle for interactive uploads with a source-analysis seam, while continuing to persist normalized ledgers and review/audit events.

## Accountant-first workflow

### A. Current-year books

1. Display the engagement context prominently: entity and `1 Apr 2025 – 31 Mar 2026 (FY 2025–26)`.
2. Ask “Where is the final trial balance?” with the primary-source dropdown. Default to the user's last successful method for that firm; otherwise default to Ordinary Tally XML.
3. Show only the file fields and guidance for that method.
4. Analyze the upload without persistence.
5. If Excel contains one obvious trial-balance table, skip configuration. If ambiguous, ask only the unresolved questions: sheet, table/header row, Dr/Cr versus signed balance, and sign convention.
6. Present an import review:
   - detected entity and period, if available;
   - ledger count and debit/credit totals;
   - duplicate, zero, formula, external-link and sign warnings;
   - unmapped/low-confidence ledgers;
   - a clear “raw file deleted after analysis” receipt.
7. Require the existing final-books confirmation, then commit normalized ledgers and classify them.
8. After success, ask for supporting schedules only when the classified balances make them relevant.

### B. Previous-year corresponding figures

For a current engagement `1 Apr 2025 – 31 Mar 2026`, the expected comparative period is exactly `1 Apr 2024 – 31 Mar 2025`. A source containing columns for 2024–25 and 2023–24 must select **only 2024–25**. The 2023–24 column is recognized, counted and reported as ignored; its figures must never enter a candidate mapping.

1. Derive and display the expected period from the engagement before upload.
2. Prefer an approved preceding Lexical engagement whose entity and dates match exactly.
3. Otherwise accept prior financial statements in Excel or PDF. Ask whether they are signed/final and audited; capture the prior auditor opinion status if available, but do not infer assurance merely because an audit-report-looking page exists.
4. Detect all period labels and exact dates first, before extracting amounts.
5. Apply the strict period gate below.
6. Extract Balance Sheet, P&L, applicable Cash Flow and notes. Map source labels—ICAI or otherwise—to canonical ICAI heads with source label, target head and confidence visible.
7. Run statement and cross-statement reconciliation.
8. Show a review table grouped by Balance Sheet, P&L and notes:
   - target ICAI line;
   - proposed amount;
   - source label and source location (sheet/cell or page region, during this session);
   - confidence and validation state;
   - editable amount and required reason when changed.
9. Show a period banner: “Using 1 Apr 2024 – 31 Mar 2025; ignored 1 Apr 2023 – 31 Mar 2024.”
10. Require an explicit preparer declaration: “I confirm these corresponding figures are for 1 Apr 2024 to 31 Mar 2025, agree to the final prior-period financial statements after the recorded edits, and the source's audit status is stated correctly.”
11. Commit a versioned comparative set containing original proposal, accepted value, edit delta, reason, validation results, preparer and timestamp. Raw source bytes are already gone.
12. A reviewer sees only exceptions first, can inspect all lines, and approves or returns the comparative set. Any subsequent edit creates a new version and invalidates dependent approvals.

## Strict period gate

Period detection must be a deterministic hard gate, not an OCR confidence threshold alone.

| Evidence | Result |
| --- | --- |
| Exact start and end dates equal the expected period | Eligible for proposed prefill |
| Balance Sheet has exact expected “as at” date and P&L has exact expected from/to dates | Eligible |
| Only an unambiguous `FY 2024–25` label is present | Require the preparer to confirm the expanded dates before any proposal; never silently infer |
| Expected period appears alongside older periods | Extract expected column only; explicitly ignore all older columns |
| No exact expected period, only 2023–24 or another year | Hard block; explain expected versus found |
| Multiple columns claim the expected period or header-to-value alignment is ambiguous | Hard block automated selection; require a visual column choice, then rerun checks |
| Entity appears to differ | Hard block until the user proves/records a name-change or corrects the source |
| Short/irregular reporting period | Use the engagement's configured immediately preceding period; require reviewer confirmation rather than assuming a standard 12-month FY |

The system must never choose the “nearest,” “latest,” first or right-most year. Period selection precedes amount extraction, and the selected column identifier is passed into every extractor so older-column values are outside the extraction set.

## Validation model

Use `HARD_BLOCK`, `REVIEW_REQUIRED` and `INFORMATION`, not a single opaque confidence score.

### Current trial balance

- accepted signature/type, bounded size, safe XML/ZIP parsing and no macros/external network access;
- non-empty ledger names and numeric amounts;
- one side per Dr/Cr row;
- total debit equals total credit at unrounded precision;
- source reporting period agrees with engagement where the source exposes dates;
- duplicate ledgers merged only under an explicit, reviewable rule;
- formulas successfully and safely recalculated or marked unresolved;
- every non-zero ledger survives normalization and reaches classification review.

### Previous financial statements

- exact prior-period and entity gates pass;
- Balance Sheet total assets equals owners' funds plus liabilities;
- each displayed subtotal recalculates from its source children;
- P&L income, expense and profit chain recalculates;
- face-statement lines reconcile to mapped note totals;
- closing cash/cash equivalents reconcile between the Cash Flow Statement and Balance Sheet, when Cash Flow applies;
- PPE, intangible, capital and other roll-forward schedules reconcile opening + movements to closing where present;
- prior closing balances agree to current opening balances where both sources expose them, consistent with SA 510;
- all material non-zero source lines are mapped or explicitly excluded with reason;
- signs, presentation unit and rounding are normalized explicitly;
- prior audit status and any modified opinion or unaudited status are recorded for reviewer attention.

Validate source statements in their stated presentation unit. Use row-aware rounding tolerance derived from that unit and the number of operands, and show the difference. Do not use a percentage tolerance that could conceal a large absolute error. A rounding-only difference may be `REVIEW_REQUIRED`; a difference beyond the computed rounding envelope is a hard block.

These checks prove internal consistency, not accounting accuracy. Fraud, omitted accounts, wrong classification, valuation, cut-off, accounting-policy suitability and audit evidence remain professional judgments.

## Conceptual interface and seam

The **Source Analysis module** should be deep: one small interface hides format detection, sandboxing, period discovery, table extraction, normalization, mapping, validation and raw-byte deletion.

```text
analyze(source stream, purpose, engagement context, optional user choices)
  -> SourceAnalysis

commit(confirmed SourceAnalysis, edits, declarations)
  -> CommittedSourceVersion
```

`purpose` is either `CURRENT_TRIAL_BALANCE` or `PRIOR_CORRESPONDING_FIGURES`. `engagement context` supplies tenant-derived authorization, entity identity, constitution, current dates, expected comparative dates, reporting framework and rounding basis. `SourceAnalysis` returns only candidate normalized records, period candidates, mappings, validations, session-only source locators and a signed digest. It never returns or stores an object key.

The external seam has adapters for ordinary Tally XML, Tally NCE XML, Excel/CSV, PDF and connected accounting systems. Parser and OCR adapters are internal seams. The interface is also the test surface: fixtures should exercise the same `analyze` and `commit` calls as production, including malicious, ambiguous and wrong-period inputs.

The commit call must revalidate the canonical payload, authorization, period choice and all edited arithmetic rather than trusting the browser. A signed analysis digest can make the flow stateless between analyze and commit, but it must not be treated as proof that the source was correct. If session-only source locators are not persisted, the UI must tell the user that later visual reinspection requires re-uploading the original file.

```mermaid
flowchart LR
  U["Upload stream"] --> A["Analyze in isolated memory"]
  A --> P["Purge raw bytes in finally block"]
  A --> R["Reject with no imported amount"]
  A --> D["Detect and isolate exact period"]
  D --> C["Request choice or correction"]
  C --> D
  D --> E["Proposed values and checks"]
  E --> PC["Preparer confirms"]
  PC --> RA["Reviewer approves"]
  RA --> M["Commit normalized version"]
```

Raw purge is orthogonal to the business flow: deletion must happen in the parser's guaranteed cleanup path after analysis on success, rejection, cancellation and timeout, not only after a successful commit.

## Failure language

Errors should say what was expected, what was found and what the accountant can do next.

- **Wrong comparative period:** “This engagement needs figures for 1 Apr 2024–31 Mar 2025. The uploaded statements contain 1 Apr 2023–31 Mar 2024 only. No amount was imported.”
- **Two matching columns:** “Two columns are labelled 2024–25 and their alignment is ambiguous. Choose the correct column in the page preview; Lexical will rerun every check.”
- **Balance Sheet difference:** “The extracted Balance Sheet differs by ₹12,450: Assets ₹8,425,000; Owners' funds and liabilities ₹8,412,550. Correct the extraction or upload a final statement before confirming.”
- **Spreadsheet formula:** “Cell H42 depends on an external workbook and cannot be safely recalculated. Replace it with a final value or confirm it manually with a reason.”
- **Scanned PDF:** “This is an image-only PDF. OCR found three low-confidence amounts. Review the highlighted fields; no figures have been saved.”
- **Raw deletion:** “Analysis complete. The uploaded file was deleted; only figures you confirm will be saved.”

## Delivery sequence and trade-offs

1. **First release:** expose the existing Excel current-TB capability properly, deepen it with sheet/header selection, period checks, formula/link handling and the no-raw-persistence path. Add the primary-source selector and keep supportings separate.
2. **Second release:** previous-statement Excel for exact ICAI-shaped and well-structured workbooks, then non-ICAI mapping with exception review.
3. **Third release:** text-based PDF extraction with exact-period gating and source-overlay confirmation.
4. **Fourth release:** self-hosted OCR for scanned PDFs, released only against a representative, professionally reviewed evaluation corpus.
5. **Finally:** controlled legacy `.xls` conversion and other lower-frequency formats if usage justifies their security and maintenance cost.

This ordering gives the common caller value without pretending that arbitrary PDFs are reliably machine-readable. Excel has richer structure but formulas and dates still need explicit handling. PDF covers more historical statements but has materially higher extraction and review cost. Strict raw-file non-retention improves privacy and eliminates object-storage exposure, but it removes later document preview and makes long-running queued parsing harder; users must re-upload the source to reproduce a past extraction. Persisting minimal normalized provenance and versioned confirmations is the appropriate trade-off for an auditable financial-statement product.

## Decisions required before implementation

- Confirm that “no retention” means no raw uploaded file bytes, while normalized and confirmed financial data remains persisted.
- Decide whether a SHA-256 source digest and neutral source label may be retained.
- Decide whether preparer confirmation plus reviewer approval is mandatory for every uploaded comparative set; this research recommends yes.
- Define the authoritative expected period for short or irregular engagements.
- Define materiality and rounding policy at engagement level; do not hard-code one global threshold.
- Decide whether prior unaudited statements can be used with an explicit unaudited flag; this research recommends allowing a proposed prefill but requiring reviewer approval and disclosure handling.
- Decide initial accepted spreadsheet types; this research recommends `.xlsx` and CSV/TSV first, with `.xlsm` and `.xls` deferred or isolated.
