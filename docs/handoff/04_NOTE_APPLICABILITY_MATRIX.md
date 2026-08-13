# Note Applicability Matrix
## All Notes — Complete Specification
### Version 1.0

---

## How to Read This Document

Each note entry contains:
- **Note Number and Name** (as per ICAI Excel illustrative format)
- **Applicability Trigger:** When this note appears
- **Data Sources:** Where the data comes from
- **User Input Required:** What the user must enter (cannot be auto-derived)
- **Auto-Derivable:** What the system calculates from imported data
- **Roll-Forward:** What carries over from prior year
- **Validation:** How the note is validated before export
- **Face Statement Link:** Where this note appears in the Balance Sheet or P&L

**Note Numbers are FIXED.** When a note is not applicable, its number is skipped in the output, but no renumbering occurs. The ICAI format uses fixed note numbers.

---

## Always-Present Notes (Notes 1 and 2)

---

### Note 1 — Brief About the Entity

**Always applicable.** Present in every engagement.

**Data Source:** User entry (not derivable from trial balance)

**Fields to Capture:**
- Legal name of entity (pre-filled from entity master)
- Nature of business / principal activities (free text, 500 char max)
- Constitution / legal form (auto-filled from entity type)
- Place of business / registered address (pre-filled from entity master)
- PAN number (optional but recommended)
- Registration details (optional: GST registration, partnership deed date, trust registration number, etc.)
- Reporting period (auto-filled from engagement dates)

**Roll-Forward:** Full roll-forward from prior year. User confirms or edits.

**Validation:** At minimum, entity name and nature of business must be present.

**Output:** Separate Note 1 sheet in Excel workbook; top of notes section in PDF.

---

### Note 2 — Summary of Significant Accounting Policies

**Always applicable.** Present in every engagement.

**Data Source:** User entry (free text templates provided). Roll-forward from prior year.

**Accounting Policies to Capture (each is a free-text field with template):**

| Policy Area | Applicable When | Template Provided |
|------------|----------------|-------------------|
| Basis of preparation | Always | Yes — "prepared on historical cost basis in accordance with..." |
| Use of estimates | Always | Yes |
| Revenue recognition | Required when revenue exists | User-entered entity policy required; generic placeholders are not acceptable for release |
| Property, Plant and Equipment | When PPE exists | Yes — include depreciation method and rates |
| Depreciation method and rates | When PPE exists | Yes — list asset classes and rates |
| Intangible assets | When intangibles exist | Yes |
| Inventories | When inventory exists | Yes — state valuation method (cost/NRV lower of) |
| Investments | When investments exist | Yes |
| Employee benefits | When salary/PF/gratuity exists | Yes — with MSME-specific simplified version |
| Borrowing costs | When borrowings exist | Yes |
| Foreign currency | When FC transactions exist | Yes |
| Taxes on income | Always | Yes — with deferred tax or no-deferred-tax variant |
| Provisions and contingencies | Always | Yes |
| Impairment of assets | Large entities or applicable MSMEs | Yes |
| Related parties | AS 18 applicable entities | Yes |
| Leases | When leases exist | Yes |

**MSME Disclosure Required in Note 2:**
If entity is MSME and has availed any exemption/relaxation from AS:
- Must state: "The entity is a Micro, Small and Medium Sized Entity as defined by ICAI and has complied with Accounting Standards insofar as they are applicable to an MSME."
- Must list each AS for which an exemption/relaxation was availed

**Going Concern:** If there are doubts about going concern, a disclosure is added here.

**Changes in Accounting Policies:** If any policy changed from prior year, state the change, reason, and financial impact per AS 5.

**Roll-Forward:** Full roll-forward of all policies. User must confirm each policy.

**Validation:** At minimum, basis of preparation must be present. Any policy that was changed requires a change description.

**Output:** Note 2 sheet. In the face Balance Sheet, cross-referenced as "Note 2."

---

## Owners' Funds Notes (Notes 3a and 3b)

---

### Note 3a — Owners'/Partners' Capital Account

**Applicable when:** Entity type is Proprietorship, Partnership, HUF, AOP, or any entity type that has a capital account structure. Always applicable for proprietorships and partnerships.

**NOT applicable for:** Trusts (Trust Corpus is different), Societies (handled in reserves).

**Data Source:** Combination of trial balance and user entry.

**Fields — Per Owner/Partner (unlimited rows, no cap on number of partners):**

| Column | Source |
|--------|--------|
| Sr. No. | Auto |
| Name of Partner/Proprietor/Owner | User entry (roll-forward) |
| Share of Profit/(Loss) (%) | User entry — must total 100% for all partners |
| Opening Balance (As at 1 April) | Auto from PY closing or user entry for Y1 |
| Capital Introduced/Contributed during year | User entry or TB derivation |
| Remuneration for the year | User entry (pre-computed in ERP) |
| Interest for the year | User entry (pre-computed in ERP) |
| Withdrawals during the year | User entry or TB derivation |
| Share of Profit/Loss for the year | Auto-calculated from P&L net profit × sharing ratio |
| Closing Balance (As at 31 March) | Auto: Opening + Introduced + Remuneration + Interest - Withdrawals + Share |
| Previous Year row | Roll-forward from prior year closing |

**Multiple partners:** The schedule repeats for each partner. A "Total" row is added automatically.

**Proprietorship:** Only one row. No profit-sharing ratio column (or shown as 100%).

**HUF:** Karta shown in first row. Other coparceners in subsequent rows.

**Validation:**
- Sum of all partners' profit-sharing ratios = 100% (error if not)
- Total closing balance in Note 3a = Balance Sheet line item "Owners'/Partners' Capital Account"
- If there are both Capital Account and Current Account ledgers in the trial balance, the system must ask the user which partners have both (and assign appropriately to 3a vs 3b)

**Roll-Forward:** Prior year closing balance becomes opening balance for current year.

---

### Note 3b — Owners'/Partners' Current Account

**Applicable when:** Entity has both capital accounts and current accounts for partners (common in partnerships where drawings and remuneration are tracked separately).

**Data source and structure:** Identical to Note 3a.

**Validation:** Total closing balance in Note 3b = Balance Sheet line item "Owners'/Partners' Current Account."

**Note:** For entities without a current account (most proprietorships), Note 3b does not appear in the output.

---

## Balance Sheet Notes — Liabilities (Notes 4 to 10)

---

### Note 4 — Reserves and Surplus

**Applicable when:** Any reserve or surplus balance exists in the trial balance.

**Sub-classifications:**

| Item | Source |
|------|--------|
| Capital Reserve | TB ledger(s) classified here |
| Revaluation Reserve | TB ledger(s) classified here |
| Other Reserves (specify nature and purpose) | TB ledger(s) + user description |
| Undistributed Surplus (balance from P&L) | Auto: Net profit for year + opening undistributed surplus |

**Special rules:**
- If P&L shows a net loss (debit balance), show as negative under Undistributed Surplus
- If total Reserves and Surplus is negative after netting, show the negative figure (do not reclassify as liability)

**Columns:** Current year closing | Prior year closing

**Validation:** Total Note 4 = Balance Sheet "Reserves and Surplus" line item.

---

### Note 5 — Borrowings

**Applicable when:** Any borrowing balance exists.

**Structure:** This note has FOUR columns:
- Long-Term Current Year
- Long-Term Prior Year
- Short-Term Current Year
- Short-Term Prior Year

**Classification:**

| Classification | Long-Term | Short-Term |
|---------------|-----------|------------|
| Secured — Term loans from banks | ✅ | ❌ |
| Secured — Term loans from other parties | ✅ | ❌ |
| Secured — Loans repayable on demand from banks | ❌ | ✅ |
| Secured — Loans repayable on demand from other parties | ❌ | ✅ |
| Secured — Deferred payment liabilities | ✅ | ✅ |
| Secured — Loans and advances from related parties | ✅ | ✅ |
| Secured — Current maturities of finance lease | ✅ | ❌ |
| Secured — Other loans | ✅ | ✅ |
| Unsecured — (same sub-classifications as above) | ✅/✅ | ✅/✅ |

**Required footnotes (user must enter):**
1. Nature of security (for each secured loan)
2. Terms of repayment (for each term loan)
3. Aggregate amount of loans guaranteed by partners/proprietor/owners (per category)

**Note on current maturities:** Current maturities of long-term borrowings appear in Note 10 (Other Current Liabilities), NOT in Note 5 Short-Term. The trial balance amount for a term loan must be bifurcated by the user into long-term portion (Note 5) and current maturity (Note 10).

**Validation:**
- Note 5 Long-Term total = Balance Sheet "Long-term borrowings" line
- Note 5 Short-Term total = Balance Sheet "Short-term borrowings" line
- All secured loans must have nature of security entered
- All term loans must have repayment terms entered

---

### Note 6 — Deferred Tax

**Applicable when:**
- Entity is a Large entity (AS 22 fully applies), OR
- Entity is an MSME that has NOT availed the AS 22 exemption

**NOT applicable when:** Entity is MSME and has availed AS 22 exemption (deferred tax note is hidden; only current tax appears in P&L).

**Structure:** Three-column table:
- Opening balance (1 April)
- Charge/(benefit) for year
- Closing balance (31 March)

**Items:**
- Deferred Tax Assets:
  - Expenses provided but allowable on payment basis (e.g., gratuity, leave encashment)
  - Provision for doubtful debts
  - Difference between book depreciation and tax depreciation (if timing difference creates DTA)
  - Others (specify)
  - Gross Deferred Tax Asset (A)
- Deferred Tax Liabilities:
  - Difference between book depreciation and tax depreciation
  - Others (specify)
  - Gross Deferred Tax Liability (B)
- Net Deferred Tax Liability/(Asset) = (B - A)

**Data source:** User entry. Cannot be derived from trial balance alone.

**Transition for MSME first availing AS 22 exemption:**
Opening accumulated DTA/DTL must be adjusted against opening Revenue Reserves/Owner's Funds.

**Validation:**
- Net DTA: Note 6 closing balance = BS "Deferred tax assets (Net)"
- Net DTL: Note 6 closing balance = BS "Deferred tax liabilities (Net)"

---

### Note 7 — Other Long-Term Liabilities

**Applicable when:** Any non-borrowing, non-provision long-term liabilities exist.

**Items:**
- Advance from customers (long-term, >12 months)
- Others (specify nature) — any other liability not falling in borrowings or provisions

**Columns:** Current year | Prior year

**Validation:** Total = BS "Other long-term liabilities"

---

### Note 8 — Provisions (Long-Term and Short-Term)

**Applicable when:** Any provision exists.

**Structure:** Four columns (Long-Term CY, Long-Term PY, Short-Term CY, Short-Term PY)

**Items:**
- Provision for employee benefits:
  - Provision for gratuity
  - Provision for leave encashment
- Other provisions:
  - Provision for income tax [net of advance tax — user states advance tax amount]
  - Provision for warranties
  - Provision for sales return
  - Others (specify)

**Validation:**
- Note 8 Long-Term total = BS "Long-term provisions"
- Note 8 Short-Term total = BS "Short-term provisions"

---

### Note 9 — Trade Payables

**Applicable when:** Any trade payable balance exists.

**Face amount (two lines):**
- Total outstanding dues of MSME suppliers
- Total outstanding dues of creditors other than MSME

**MSME Disclosure table** (see Data Import Spec Section 8 for data collection):
All five MSMED Act disclosure items as per ICAI format.

**Columns:** Current year | Prior year

**Validation:**
- Total Note 9 = BS "Trade payables"
- If MSME principal > 0, all five MSMED Act items must be entered

---

### Note 10 — Other Current Liabilities

**Applicable when:** Any current liability other than trade payables, short-term borrowings, and short-term provisions exists.

**Items:**
- Current maturities of finance lease obligations
- Interest accrued but not due on borrowings
- Interest accrued and due on borrowings
- Income received in advance
- Unearned revenue
- Goods and Service Tax payable (auto-classified from "Duties & Taxes" group)
- TDS payable (auto-classified from "Duties & Taxes" group)
- Other payables (specify nature)

**Note on current maturities of long-term debt:** This is distinct from the above. Per ICAI guidelines:
- Current maturity of long-term borrowing = portion of a long-term loan due within 12 months
- This SHOULD appear in Note 10 (Other Current Liabilities), NOT in Note 5 (Short-term borrowings)
- The system must ask the user to specify the current maturity amount for each long-term loan

**Columns:** Current year | Prior year

**Validation:** Total Note 10 = BS "Other current liabilities"

---

## Balance Sheet Notes — Assets (Notes 11 to 18)

---

### Note 11 — Property, Plant and Equipment and Intangible Assets

**Applicable when:** Any fixed asset or intangible asset exists.

**Structure:** Two separate schedules:
1. Tangible Assets (GAAP term: Property, Plant and Equipment)
2. Intangible Assets

Each schedule is a reconciliation matrix: Gross Block rows × Asset Class columns.

**Tangible Asset Classes (columns):**
Freehold Land | Buildings | Plant & Equipment | Office Equipment | Furniture & Fixtures | Vehicles | Others (specify)

**Intangible Asset Classes (columns):**
Goodwill | Brands/Trademarks | Computer Software | Mining Rights | Masthead & Publishing Title | Copyrights/Patents | Recipes/Formulae/Models/Designs | Licenses & Franchise | Others

**Rows (per asset class):**
- GROSS BLOCK:
  - At 1 April 20X0 (prior year opening — from prior-year engagement or user entry)
  - Additions
  - Deductions/Adjustments
  - At 31 March 20X1 / At 1 April 20X1 (prior year closing / current year opening — auto from above)
  - Additions (current year)
  - Deductions/Adjustments (current year)
  - At 31 March 20X2 (current year closing — auto)
- DEPRECIATION/AMORTIZATION:
  - At 1 April 20X1 (opening accumulated depreciation)
  - Charge for current year
  - Deductions/Adjustments
  - At 31 March 20X2 (closing accumulated — auto)
- NET BLOCK:
  - At 31 March 20X1 (prior year net — auto: gross 20X1 - depn 20X1)
  - At 31 March 20X2 (current year net — auto: gross 20X2 - depn 20X2)
- CAPITAL WORK IN PROGRESS (separate mini-schedule):
  - Opening balance
  - Add: Additions
  - Less: Capitalized
  - Closing balance
- INTANGIBLE ASSETS UNDER DEVELOPMENT (separate mini-schedule, same structure as CWIP)

**Lease assets:** Any asset on finance lease must be separately tagged (note in each class).

**Data source:** User enters gross block movements and depreciation charge. Opening balances auto-populated from prior-year engagement or user entry.

**Validation:**
- Sum of all asset classes' net block (31 March 20X2) = BS PPE + BS Intangibles
- Depreciation charge (all classes combined) = Note 25 total
- No negative gross block (deductions cannot exceed additions + opening)

---

### Note 12 — Investments (Non-Current and Current)

**Applicable when:** Any investment balance exists.

**Structure:** Two sub-tables:
1. Non-Current Investments
2. Current Investments

**Each sub-table shows:** Face Value | Numbers/Units/Shares | Book Value (current year) | Numbers/Units | Book Value (prior year)

**Non-Current Investment categories (trade-quoted):**
- Investments in Other Entities
- Investments in partnership firms (with footnote: firm name, partner names, total capital, each partner's share %)
- (less provision for diminution)

**Non-Current Investment categories (trade-unquoted):** Same items, unquoted

**Other Investments (non-current):**
- Preference shares | Equity instruments | Government/trust securities | Debentures/bonds | Mutual funds | Investment property | Others

**Aggregate disclosures (mandatory):**
- Aggregate amount of quoted investments + market value
- Aggregate amount of unquoted investments
- Aggregate provision for diminution in value

**Current Investments:** Same classification, valued at lower of cost or market value.

**Validation:** Total Non-Current = BS "Non-current investments"; Total Current = BS "Current investments"

---

### Note 13 — Loans and Advances (Long-Term and Short-Term)

**Applicable when:** Any loan or advance exists.

**Structure:** Four columns (Long-Term CY, Long-Term PY, Short-Term CY, Short-Term PY)

**Secured sub-table:**
- Capital advances (good / doubtful / less provision)
- Loans/advances to partners or relatives of partners
- Other loans and advances:
  - Prepaid expenses
  - Advance tax and TDS [net of provision for income tax — state gross advance tax]
  - GST input credit receivable
  - Security deposits
  - Balance with government authorities
  - Others

**Unsecured sub-table:** Same items.

**Total (Secured + Unsecured).**

**Validation:**
- Long-term total = BS "Long-term loans and advances"
- Short-term total = BS "Short-term loans and advances"

---

### Note 14 — Other Non-Current Assets

**Applicable when:** Any other non-current asset (outside PPE, investments, loans) exists.

**Items:**
- Security deposits (long-term)
- Prepaid expenses (long-term)
- Others (specify)

**Validation:** Total = BS "Other non-current assets"

---

### Note 15 — Inventories

**Applicable when:** Any inventory balance exists.

**Items:**
- Raw materials
- Work-in-progress
- Finished goods
- Stock-in-trade (goods acquired for trading)
- Stores and spares
- Loose tools
- Others (specify)
- Note: Goods in transit to be disclosed under relevant sub-head

**Valuation method:** Must be disclosed per AS 2. The chosen valuation method (FIFO, weighted average, specific identification) is captured in Note 2 (accounting policies).

**Columns:** Current year | Prior year

**Validation:**
- Total = BS "Inventories"
- Closing inventory per Note 15 CY must match Note 22 (Changes in Inventories) closing figure

---

### Note 16 — Trade Receivables

**Applicable when:** Any trade receivable balance exists.

**Two sections based on overdue period:**

**Section 1 — Outstanding < 6 months from due date:**
- Secured, considered good
- Unsecured, considered good
- Doubtful
- Less: Allowance for doubtful receivables

**Section 2 — Outstanding > 6 months from due date:**
- Secured, considered good
- Unsecured, considered good
- Doubtful
- Less: Allowance for doubtful receivables

**Unbilled receivables** (shown separately)

**Data source for ageing:**
- If Tally or Zoho Books bill-wise data is available: auto-classify based on due dates
- If not available: user enters amounts in < 6 months and > 6 months buckets

**Columns:** Current year | Prior year

**Validation:**
- Total (net of allowances) = BS "Trade receivables"
- Allowance for doubtful debts in Note 16 = provision in trial balance (or user-entered provision)

---

### Note 17 — Cash and Bank Balances

**Applicable when:** Any cash or bank balance exists (always applicable for operating entities).

**Section A — Cash and Cash Equivalents:**
- On current accounts (bank)
- Cash credit account (debit balance — these are short-term borrowings in spirit but shown here if they appear as asset in TB)
- Fixed deposits with original maturity < 3 months
- Cheques, drafts on hand
- Cash on hand
- Total (I)

**Section B — Other Bank Balances:**
- Earmarked bank deposits
- Deposits with original maturity > 3 months but < 12 months from reporting date
- Margin money or deposits under lien
- Others (specify)
- Total (II)

**Total Cash and Bank Balances = (I + II)**

**Columns:** Current year | Prior year

**Validation:** Total (I + II) = BS "Cash and bank balances"

---

### Note 18 — Other Current Assets

**Applicable when:** Any current asset outside other categories exists.

**Items (user specifies nature):**
- Interest accrued but not due on deposits
- Interest accrued and due on deposits
- Others (specify nature — e.g., insurance claim receivable, recoverable from employees)

**Columns:** Current year | Prior year

**Validation:** Total = BS "Other current assets"

---

## P&L Notes (Notes 19 to 26)

---

### Note 19 — Revenue from Operations

**Applicable when:** The entity has revenue from operations. Always applicable for operating entities.

**Items:**
- Sale of products (less excise duty if applicable — for most entities, excise duty is no longer applicable post-GST; retain line but leave blank)
- Sale of services
- Grants or donations received (applicable for trusts, societies, AOPs)
- Other operating revenue

**Revenue from operations (Gross) — Less: Excise duty = Revenue from operations (Net)**

**Columns:** Current year | Prior year

**For finance/NBFC-type entities:** Revenue includes interest income and other financial services income.

**Validation:** Total Note 19 = P&L "Revenue from operations"

---

### Note 20 — Other Income

**Applicable when:** Any non-operating income exists.

**Items:**
- Interest income
- Dividend income
- Net gain on sale of investments
- Other non-operating income (specify)

**Columns:** Current year | Prior year

**Validation:** Total Note 20 = P&L "Other income"

---

### Note 21 — Cost of Material Consumed / Purchases of Stock-in-Trade

**Applicable when:** Entity has manufacturing (cost of material) or trading activities (purchases of stock-in-trade).

**Section A — Cost of Material Consumed:**
- Raw material consumed: Opening + Purchases - Closing = Consumption
- Packing material consumed (same formula)
- Other materials / purchased components (same formula)
- Total (A)

**Section B — Purchases of Stock-in-Trade:**
- List by product/category (user specifies)
- Total (B)

**Columns:** Current year | Prior year

**Validation:**
- Opening inventory per Note 21 = closing inventory from prior year Note 15 (raw materials)
- Closing inventory per Note 21 = Note 15 current year raw materials closing
- P&L "Cost of Material Consumed" = Note 21 Total A
- P&L "Purchases of Stock-in-Trade" = Note 21 Total B

---

### Note 22 — Changes in Inventories of Finished Goods, WIP, and Stock-in-Trade

**Applicable when:** Entity has inventory of finished goods, WIP, or stock-in-trade.

**Items:**
- Inventories at beginning: Stock-in-trade | WIP | Finished goods = (I)
- Inventories at end: Stock-in-trade | WIP | Finished goods = (II)
- (Increase)/Decrease = (I) + (II)

**Note:** A net decrease in inventory is an expense (positive). A net increase is a negative expense (income effect).

**Validation:**
- Opening figures = prior year closing from Note 15
- Closing figures = current year Note 15
- Total = P&L "Changes in inventories..."

---

### Note 23 — Employee Benefits Expense

**Applicable when:** Entity has any employee-related expense.

**Items:**
- Salaries, wages, bonus, and other allowances
- Contribution to provident and other funds
- Gratuity expenses
- Staff welfare expenses

**Including contract labour** (shown as sub-item or separate line)

**Columns:** Current year | Prior year

**Validation:** Total Note 23 = P&L "Employee benefits expense"

---

### Note 24 — Finance Costs

**Applicable when:** Entity has any finance-related expense.

**Items:**
- Interest expense (other than on partners'/members' capital):
  - On bank loans
  - On assets on finance lease
- Interest on partners'/members' capital (applicable for partnerships and AOPs)
- Other borrowing costs
- Loss on foreign exchange transactions treated as finance cost (net)

**Validation:** Total Note 24 = P&L "Finance costs"

---

### Note 25 — Depreciation and Amortization Expense

**Applicable when:** Entity has PPE or intangible assets.

**Items:**
- On tangible assets (Refer Note 11)
- On intangible assets (Refer Note 11)

**Columns:** Current year | Prior year

**Data source:** Auto-derived from Note 11 depreciation row totals.

**Validation:**
- Total Note 25 = P&L "Depreciation and amortization expense"
- Total Note 25 = Sum of depreciation rows in Note 11 tangible + intangible

---

### Note 26 — Other Expenses

**Applicable when:** Always (if any expenses not classified in Notes 21–25 exist).

**Items (standard list; user may add lines as needed):**
- Consumption of stores and spare parts
- Power and fuel
- Rent
- Repairs and maintenance — Buildings
- Repairs and maintenance — Machinery
- Insurance
- Rent, rates and taxes (excluding taxes on income)
- Labour charges
- Travelling expenses
- Auditor's remuneration (Note below required)
- Printing and stationery
- Communication expenses
- Legal and professional charges
- Advertisement and publicity
- Business promotion expenses
- Commission
- Clearing and forwarding charges
- Loss on sale of PPE
- Loss on foreign exchange transactions (net)
- Loss on cancellation of forward contracts
- Loss on sale of investments (net)
- Provision for diminution in value of investments
- Provision for doubtful debts
- Miscellaneous expenses

**Mandatory threshold disclosure rule (AS requirement):**
Any single item exceeding 1% of revenue from operations OR ₹1,00,000 (whichever is higher) must be separately disclosed. System must flag these automatically.

**Auditor's remuneration sub-note (when applicable):**
If "Auditor's remuneration" line is non-zero, a sub-note must be added:
- Statutory audit fee
- Tax audit fee
- Other services
- Reimbursement of expenses

**Columns:** Current year | Prior year

**Validation:** Total Note 26 = P&L "Other expenses"

---

## Additional Notes (Note 27 onwards)

These notes are added sequentially after Note 26 when applicable.

---

### Note 27 — Contingent Liabilities and Commitments

**Applicable when:** Any contingent liability or commitment exists.

**NOT shown in Balance Sheet.** These appear only in notes.

**Items:**
- Claims against the entity not acknowledged as debts
- Guarantees given
- Other money for which the entity is contingently liable

**Also show Commitments (if any):**
- Capital commitments (net of advances)
- Other commitments

**Data source:** Fully manual user entry. System provides free-text fields per category.

**Columns:** Current year | Prior year

---

### Note 28 — Related Party Disclosures (AS 18)

**Applicable when:**
- Entity is a Large entity, OR
- Entity is an MSME with turnover > ₹50 crore OR borrowings > ₹10 crore

**NOT applicable when:** MSME with turnover ≤ ₹50 crore AND borrowings ≤ ₹10 crore (AS 18 fully exempt).

**Data source:** Fully manual user entry.

**Required disclosures:**
- List of related parties and their relationship (e.g., proprietor/partner/key managerial person, entities where KMP has significant influence)
- Nature and amount of each transaction with each related party during the year
- Outstanding balances at year-end
- Provisions for doubtful debts related to related parties
- Write-offs during the year

---

### Note 29 — Events After the Reporting Period (AS 4)

**Applicable when:** Material events occurred between year-end and date of financial statements.

**Data source:** Fully manual user entry.

**Types:**
- Adjusting events (affect the financial statements — balance sheet figures are revised)
- Non-adjusting events (disclosed but do not change figures)

---

### Note 30 — Segment Reporting (AS 17)

**Applicable when:** Large entity with reportable segments.

**NOT applicable for:** All MSMEs (AS 17 is fully exempt for MSMEs).

---

## Face Statement Applicability Rules

### Balance Sheet Face — Row Visibility Rules

| Row | Show When | Hide When |
|-----|-----------|-----------|
| Partners' Capital Account (i) | Partnership, HUF, AOP | Proprietorship, Trust, Society |
| Partners' Current Account (ii) | Partnership with current accounts | All others |
| Reserves and Surplus | Any reserve/surplus | Zero in both years |
| Long-term borrowings | Any LT borrowing | Zero in both years |
| Deferred tax liabilities | DTL exists + applicable | MSME availing AS 22 exemption |
| Other long-term liabilities | Any OTL | Zero in both years |
| Long-term provisions | Any LT provision | Zero in both years |
| Short-term borrowings | Any ST borrowing | Zero in both years |
| Trade payables | Any trade payable | Zero in both years |
| Other current liabilities | Any OCL | Zero in both years |
| Short-term provisions | Any ST provision | Zero in both years |
| PPE | Any fixed asset | Zero in both years |
| Intangible assets | Any intangible | Zero in both years |
| CWIP | Any CWIP | Zero in both years |
| Intangibles under development | Any IUD | Zero in both years |
| Non-current investments | Any investment | Zero in both years |
| Deferred tax assets | DTA exists + applicable | MSME availing AS 22 exemption |
| LT loans & advances | Any | Zero in both years |
| Other non-current assets | Any | Zero in both years |
| Current investments | Any | Zero in both years |
| Inventories | Any inventory | Zero in both years |
| Trade receivables | Any receivable | Zero in both years |
| Cash and bank balances | Always | Never hidden |
| ST loans & advances | Any | Zero in both years |
| Other current assets | Any | Zero in both years |

### P&L Face — Row Visibility Rules

| Row | Show When | Hide When |
|-----|-----------|-----------|
| Cost of Material Consumed | Manufacturing | Zero in both years |
| Purchases of Stock-in-Trade | Trading | Zero in both years |
| Changes in Inventories | Inventory exists | Zero in both years |
| Partners' remuneration | Partnership only | All non-partnerships |
| Deferred tax charge | DT applicable | MSME with AS 22 exemption |
| Profit from discontinuing operations | Large entity only | All MSMEs |
| Exceptional items | User flags items | No exceptional items |
| Extraordinary items | User flags items | No extraordinary items |
