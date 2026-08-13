# Data Import Specification
## Lexical
### Version 1.0

---

## 1. Overview

The system accepts source accounting data through ERP-neutral entry points for Tally, Zoho Books, and Excel. Tally accepts ordinary XML exported from standard TallyPrime reports or collections and optional enriched NCE XML. Zoho Books uses the connected OAuth import. Excel accepts a structured trial balance; CSV remains an API-supported tabular adapter.

**Critical preprocessing notice** (display before every import):
> All year-end adjustments must be posted and all ledger balances verified in your ERP before exporting. The engine does not correct or adjust accounting entries — it prepares financial statements from the data as provided.

---

## 2. Tally XML Export

### 2.1 Background
Most Tally users can export XML from ordinary TallyPrime reports or XML collection/object requests. This is one supported accounting-source path; the NCE add-on export is not available in many client installations.

The system must parse ordinary Tally XML natively before considering add-on formats.

### 2.2 Accepted Tally XML Shapes

The primary Tally XML adapter accepts:
- Ledger/object XML rows such as `<LEDGER>` or `<ACCOUNT>` with names, parent groups, and balances.
- Official Trial Balance XML report rows using `<DSPACCNAME>` and `<DSPACCINFO>`, including debit/credit amount tags such as `<DSPCLDRAMTA>` and `<DSPCLCRAMTA>`.
- Optional separate XML exports for bill-wise receivables, bill-wise payables, and stock summary when available.

### 2.3 Optional Tally NCE XML Add-on

The file contains the following data sections:

| Section | Content | Used For |
|---------|---------|----------|
| Trial Balance (CY) | All ledgers with parent group, closing balance (debit as negative, credit as positive) | Primary mapping source |
| Trial Balance (PY) | Same structure for previous year | Comparative column |
| Stock Summary | Item-wise opening and closing stock values | Note 15 (Inventories) |
| Trade Payables | Party-wise outstanding with bill-wise breakup | Note 9 (Trade Payables) |
| Trade Receivables | Party-wise outstanding with bill-wise breakup | Note 16 (Trade Receivables) |

Use this adapter only when the client has the add-on export available. Do not make it mandatory for Tally users.

### 2.4 Tally XML — Trial Balance Structure

Tally uses a hierarchical group structure. Every ledger belongs to a group, which belongs to a parent group, up to a Primary group. Standard Tally primary groups are:

**Balance Sheet Groups:**
```
Capital Account
├── Partners' Capital Account (if configured)
├── Partners' Current Account (if configured)
└── Owner's Account

Loans (Liability)
├── Bank OD Accounts
├── Secured Loans
└── Unsecured Loans

Current Liabilities
├── Duties & Taxes
├── Provisions
└── Sundry Creditors

Fixed Assets
├── (user-defined sub-groups)

Investments

Current Assets
├── Cash-in-Hand
├── Bank Accounts
├── Deposits (Asset)
├── Loans & Advances (Asset)
├── Stock-in-Hand
└── Sundry Debtors

Miscellaneous Expenses (Asset)
```

**P&L Groups:**
```
Sales Accounts
Direct Income
Indirect Income
Purchase Accounts
Direct Expenses
Indirect Expenses
```

### 2.5 Tally XML — Balance Sign Convention

**CRITICAL:** In Tally XML:
- **Positive values = Credit balances** (liabilities, income, capital)
- **Negative values = Debit balances** (assets, expenses)

When the exported Trial Balance report provides separate debit and credit amount tags, debit amounts are mapped to negative internal balances and credit amounts to positive internal balances.

The system must use this sign convention when parsing and map accordingly.

### 2.6 Tally XML — Ledger Export Columns Available

When parsing the TB section, the following fields are available per ledger row:

| Field | Description | Always Present |
|-------|-------------|----------------|
| LEDGERNAME | Name of the ledger | Yes |
| PARENT | Immediate parent group | Yes |
| CLOSINGBALANCE | Closing balance (signed per above) | Yes |
| OPENINGBALANCE | Opening balance (signed per above) | Optional (if F12 configured) |
| LEDGERPHONE | Phone (irrelevant — ignore) | No |
| TAXTYPE | Tax classification in Tally | No |
| COSTCENTRENAME | Cost centre (if any) | No |

### 2.7 Parsing Algorithm for Tally XML

```
FOR each LEDGER in TB_CY:
  1. Extract: name, parent_group, closing_balance, opening_balance
  2. Traverse parent_group hierarchy to get primary_group
  3. Apply initial classification:
     - Primary group "Capital Account" → Owners' Funds (Note 3)
     - Primary group "Loans (Liability)" → Borrowings (Note 5)
     - Primary group "Current Liabilities" → split by sub-group
       - "Duties & Taxes" → Note 10 (Other Current Liabilities — GST/TDS payable)
       - "Provisions" → Note 8 (Short-term provisions)
       - "Sundry Creditors" → Note 9 (Trade Payables)
     - Primary group "Fixed Assets" → Note 11 (PPE)
     - Primary group "Investments" → Note 12
     - Primary group "Current Assets":
       - "Cash-in-Hand" / "Bank Accounts" → Note 17
       - "Stock-in-Hand" → Note 15
       - "Sundry Debtors" → Note 16
       - "Loans & Advances (Asset)" → Note 13
       - "Deposits (Asset)" → Note 14 or Note 17
     - Primary group "Sales Accounts" / "Direct Income" → Note 19
     - Primary group "Indirect Income" → Note 20
     - Primary group "Purchase Accounts" / "Direct Expenses" → Note 21 or Note 26
     - Primary group "Indirect Expenses" → Note 26
  4. Store confidence level (HIGH for direct Tally group matches)
  5. Flag any ledger with no clear classification for user review
```

### 2.8 Trade Payables and Trade Receivables from Tally XML

If Trade Payables and Trade Receivables are exported bill-wise:
- The system extracts outstanding balances per party
- For Trade Receivables (Note 16): Bills are categorised as < 6 months or > 6 months overdue
- For Trade Payables (Note 9): The MSME supplier flag is NOT available in Tally export — this MUST be manually entered by the user (see Section 8 below)

---

## 3. Zoho Books Connected Import

Zoho Books is a first-class current-period source alongside Tally and Excel. The user authorizes the selected Zoho Books organisation and supplies the callback authorization code; Lexical exchanges the code, pulls the available chart of accounts, invoices, bills, contacts, opening-balance metadata, and fixed-asset references, then persists normalized source lineage through the same engagement-state pipeline used by file imports.

The supported path is a one-shot connected import. Long-lived token storage and recurring synchronization are not implemented, so the UI must not imply that the engagement remains continuously connected. Provider-specific fields are shown only after the user selects Zoho Books. The import must enforce the selected engagement's reporting period and tenant boundary, and it must surface incomplete or ambiguous provider data for review rather than inventing balances.

## 4. Excel Trial Balance

This format is for users whose finalized trial balance is available as a structured workbook, regardless of the accounting system used.

### 4.1 Required Column Structure (Exact Headers — Case Insensitive)

The system must accept Excel files where the trial balance sheet contains these columns:

| Column | Required | Description |
|--------|----------|-------------|
| `Ledger Name` | **Mandatory** | Name of the ledger account |
| `Parent Group` | **Strongly Recommended** | Immediate parent group in the ERP |
| `Primary Group` | Optional | Topmost group (helps classification) |
| `Debit` | **Mandatory*** | Debit balance (positive number or blank) |
| `Credit` | **Mandatory*** | Credit balance (positive number or blank) |
| `Closing Balance` | **Mandatory*** | Signed closing balance (use if Debit/Credit not separate) |
| `Opening Balance` | Optional | Signed opening balance |
| `Balance Type` | Optional | "Dr" or "Cr" indicator (alternative to signed balance) |

*At least one of Debit+Credit OR Closing Balance is required.

### 4.2 Excel File Validation Rules

Before parsing:
1. Confirm total debit = total credit (if Debit/Credit columns used). If unequal, block import and show the difference.
2. Remove rows where Ledger Name is blank
3. Remove rows where both Debit and Credit are zero (or Closing Balance is zero) — unless Opening Balance is non-zero
4. Handle merged cells: unmerge and propagate values downward
5. Strip leading/trailing spaces from ledger names

### 4.3 Handling Debit/Credit Ambiguity

When only a single "Amount" or "Balance" column exists with Dr/Cr indicator:
- Dr amounts → treated as debit (assets, expenses)
- Cr amounts → treated as credit (liabilities, capital, income)

When signed single column:
- Assume user convention must be stated. Show a configuration prompt: "In your trial balance, positive values represent: [Debit balances] [Credit balances]"

### 4.4 Supported Excel Formats
- `.xlsx` only in the first safe release
- `.xlsm`, `.xls`, `.csv`, and `.ods` are rejected rather than converted server-side

### 4.5 Multi-Sheet Excel Files

If the uploaded file has multiple sheets:
1. Show the user a sheet selector
2. User picks which sheet is the trial balance
3. Optional: user picks a second sheet for prior-year trial balance

---

## 5. Deferred Format: CSV Trial Balance

CSV trial-balance import is not exposed by Source Analysis in this release. Add it only after the same ephemeral-stream, sign-convention, bounds, review, and no-retention controls are implemented and tested.

---

## 6. Prior Year Data Import

### 6.1 Source Options (user chooses)
1. **Previous financial statements `.xlsx`:** select only the exact immediately preceding period after entity, unit, mapping, and arithmetic checks
2. **PDF (roadmap):** all previous-statement PDFs currently fail closed before the request body is read. Born-digital parsing and scanned-PDF OCR remain disabled until an isolated, no-retention benchmark proves exact-period, table, sign, unit, completeness, and accounting-reconciliation safety.
3. **Prior engagement in system:** pull from the same entity's exact approved predecessor engagement
4. **Manual entry:** user enters comparative figures with an audit trail
5. **First financial statements:** nil comparatives after an explicit first-year declaration

### 6.2 Validation of Prior Year Data
- Derive the expected comparative period from the authoritative engagement dates. For FY 2025-26, accept only 1 April 2024 to 31 March 2025 and discard all FY 2023-24 amounts before candidate extraction.
- Missing, conflicting, duplicate, or ambiguous expected-period evidence is a hard block; filename, column order, and “latest” labels are never period evidence.
- The preparer must confirm the exact dates and may edit each proposed amount only with a reason. A different assigned reviewer must approve the immutable version before final export.
- Verify entity/PAN, currency, presentation unit, Balance Sheet equality, P&L arithmetic, available face-to-note/cash reconciliations, and complete treatment of material mapped lines.
- If prior year data is imported and the entity has a prior engagement in the system, verify that the comparative figures match the prior engagement's approved Balance Sheet
- If mismatch: flag for user review, show difference, require reviewer sign-off to proceed

All source analysis uses an authenticated raw request stream. Original bytes, filenames, raw hashes, extracted snippets, and ignored-period amounts are never stored in object storage, PostgreSQL, queues, logs, or browser storage. Only confirmed normalized revisions and audit metadata persist.

---

## 7. Ledger Classification Engine

### 7.1 Classification Inputs (in priority order)
1. Prior-year confirmed mapping for the same ledger name (highest priority)
2. Provider evidence: Tally parent group or Zoho Books account type
3. Ledger name keyword analysis (fallback)
4. User manual classification (always overrides above)

### 7.2 Standard Tally Group → ICAI Note Mapping Table

| Tally Parent Group | ICAI Note | Sub-classification |
|-------------------|-----------|-------------------|
| Capital Account | Note 3a (Capital) | — |
| Partners' Capital Account | Note 3a (Capital) | Per partner |
| Partners' Current Account | Note 3b (Current) | Per partner |
| Reserves & Surplus | Note 4 | — |
| Bank OD Accounts | Note 5 (Short-term Borrowings) | From banks |
| Secured Loans | Note 5 (Long-term Borrowings) | Term loans — secured |
| Unsecured Loans | Note 5 (Long-term/Short-term) | — |
| Duties & Taxes | Note 10 | GST/TDS sub-lines |
| Provisions | Note 8 | Provision for tax / employee benefits |
| Sundry Creditors | Note 9 (Trade Payables) | Other than MSME |
| Fixed Assets | Note 11 | By asset class |
| Accumulated Depreciation | Note 11 | Contra |
| Capital Work-in-Progress | Note 11 | CWIP line |
| Investments | Note 12 | — |
| Cash-in-Hand | Note 17 | Cash on hand |
| Bank Accounts | Note 17 | Current accounts |
| Fixed Deposits | Note 17 | FD < 3 months (A) or > 3 months (B) |
| Stock-in-Hand | Note 15 | By category |
| Sundry Debtors | Note 16 (Trade Receivables) | — |
| Loans & Advances (Asset) | Note 13 | Short-term |
| Deposits (Asset) | Note 14 | Security deposits |
| Advance Tax | Note 13 | Short-term loans & advances |
| TDS Receivable | Note 13 | Short-term loans & advances |
| GST Input Credit | Note 13 | Short-term loans & advances |
| Sales Accounts | Note 19 | Sale of products/services |
| Direct Income | Note 19 | Other operating revenue |
| Indirect Income | Note 20 | Other income |
| Purchase Accounts | Note 21/26 | Based on entity type |
| Direct Expenses | Note 21/23/26 | — |
| Salaries | Note 23 | Employee benefits |
| Interest on Loan | Note 24 | Finance costs |
| Depreciation | Note 25 | — |
| Indirect Expenses | Note 26 | Other expenses |
| Miscellaneous Expenses (Asset) | Note 18 | Other current assets |
| Profit & Loss A/c | Note 4 (Undistributed Surplus) | — |

### 7.3 Ambiguous Ledger Handling

Ledgers that cannot be confidently classified are flagged with:
- Confidence level: LOW
- Suggested classification: best guess
- Reason for uncertainty
- Action required: User must confirm or reassign

The system MUST NOT discard or ignore any ledger. Every rupee from the trial balance must appear somewhere in the financial statements.

### 7.4 Classification Review Screen

Shows all ledgers with:
- Source ledger name
- Tally parent group (if available)
- System-suggested ICAI note
- Confidence: HIGH / MEDIUM / LOW
- User action: Confirm / Reassign
- Override reason (if reassigning)

Filters available:
- Show only LOW confidence
- Show only unconfirmed
- Show by note
- Show by group

### 7.5 Bifurcation Requirements

Some ledgers require splitting into Current and Non-Current portions:
- Long-term borrowings: Term loans may have current maturity portions that go to "Current maturities of long-term debt" (Note 10)
- Loans & Advances: Some may be long-term, some short-term
- The system asks the user to specify the bifurcation amount when a ledger is classified to a note that has both long-term and short-term components

---

## 8. MSME Trade Payables Data (Mandatory Manual Input)

The MSMED Act disclosure (Note 9) requires information about amounts due to MSME suppliers. A source system may provide supplier markers, but they are supporting evidence only; the user must confirm the disclosure amounts.

### 8.1 MSME Supplier Input Method

Present a structured checklist with these fields:
1. Total principal outstanding to MSME suppliers (₹)
2. Total interest outstanding on overdue MSME payments (₹)
3. Interest paid under Section 16 of MSMED Act during the year (₹)
4. Payments made to MSME suppliers beyond appointed day (₹) — during the year
5. Interest accrued and remaining unpaid at year-end (₹)
6. Further interest remaining due in succeeding years (₹)

If the user has no MSME trade payables: checkbox "No amounts due to MSME suppliers" — this hides the MSME sub-table in Note 9 and shows only "Total outstanding dues of creditors other than micro, small and medium enterprises."

---

## 9. Depreciation Schedule Data Collection

The system does NOT calculate depreciation. It collects the data needed to present the depreciation schedule (Note 11) and reconcile to the trial balance.

### 9.1 Fixed Asset Register Data

For each asset class (Land, Buildings, Plant & Equipment, Office Equipment, Furniture & Fixtures, Vehicles, Others):

**Gross Block:**
- Opening balance (at 1 April of current year)
- Additions during the year (per asset)
- Deductions/Adjustments during the year (at cost)
- Closing balance (auto-calculated: Opening + Additions - Deductions)

**Accumulated Depreciation:**
- Opening balance (at 1 April of current year)
- Depreciation for the year
- Deductions/Adjustments (accumulated depreciation on disposed assets)
- Closing balance (auto-calculated: Opening + Current year depreciation - Deductions)

**Net Block:**
- Current year closing net block (auto-calculated: Gross Block Closing - Accumulated Depn Closing)
- Prior year closing net block (from roll-forward or user entry)

### 9.2 Source of Opening Figures
- **Year 2+:** Opening figures roll-forward from prior year engagement's Note 11
- **Year 1:** User enters opening figures manually
- **Validation:** Sum of all asset classes' net block closing = Balance Sheet PPE line item. If mismatch → validation error.

### 9.3 CWIP and Intangibles Under Development
Separate schedules with:
- Opening balance
- Additions during year
- Capitalized during year
- Closing balance

### 9.4 Intangible Assets
Same structure as tangible assets, but using amortization instead of depreciation. Asset classes: Goodwill, Brands/Trademarks, Computer Software, Mining Rights, Masthead/Publishing Title, Copyrights/Patents, Recipes/Formulae/Models/Designs, Licenses/Franchise, Others.

---

## 10. Import Error Handling

| Error Type | Severity | Behavior |
|------------|----------|----------|
| Trial balance does not tally (Dr ≠ Cr) | HARD BLOCK | Reject import, show difference amount |
| Unrecognized file format | HARD BLOCK | Reject, show expected formats |
| Zero-row file | HARD BLOCK | Reject |
| Duplicate ledger names | WARNING | Merge duplicates, flag for user review |
| Negative balance in unexpected ledger | WARNING | Allow, flag for review |
| Ledger name change from prior year | INFO | Show "New ledger since prior year" tag |
| Prior year balance mismatch with closed engagement | WARNING | Flag, require reviewer override to proceed |
| Encoding issues (non-UTF8 characters) | WARNING | Clean and import, show what was cleaned |
