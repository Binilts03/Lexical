# Master Product Requirements Document
## Lexical
### Version 1.0 — Developer Handoff

---

## 1. Product Summary

**What this product is:** A cloud-based SaaS application for Chartered Accountants and tax practitioners to prepare ICAI Guidance Note–compliant financial statements for non-corporate entities (NCEs). The product starts from accounting data exported from Tally or other ERPs and ends at a print-ready, ICAI-compliant Excel workbook and PDF.

**What this product is NOT:** An ERP, a bookkeeping system, a GST filing tool, a payroll tool, an inventory management system, or a tax computation tool.

**Regulatory basis:** ICAI Guidance Note on Financial Statements of Non-Corporate Entities. ICAI's 31 March 2026 announcement phases applicability for periods beginning on or after 1 April 2025 for entities above the stated turnover threshold and 1 April 2026 for all covered entities. The authoritative sources are the Guidance Note, current ICAI applicability announcements/FAQ, and the official illustrative format.

---

## 2. Entity Scope

### 2.1 In-Scope Entity Types
All of the following are in scope as defined by the ICAI FAQ:

| ID | Entity Type | Notes |
|----|-------------|-------|
| P | Sole Proprietorship | Single owner, single capital account |
| H | Hindu Undivided Family (HUF) | Karta + coparceners structure |
| PR | Registered Partnership Firm | Partnership deed registered |
| PU | Unregistered Partnership Firm | Partnership deed not registered |
| AP | Association of Persons (AOP) | Includes Body of Individuals |
| RW | Resident Welfare Association | AOP sub-type |
| SR | Registered Society | Registered under any law |
| TR | Trust (Registered) | Private or public, registered |
| TU | Trust (Unregistered) | Private or public, unregistered |
| SC | Statutory Corporation / Autonomous Body | Unless format specifically prescribed by statute |
| OT | Other Business/Professional Entity | Any entity engaged in commercial/professional activities |

### 2.2 Out-of-Scope (Do NOT accept these)
- LLPs (Limited Liability Partnerships) — separate Guidance Note exists
- Companies (Schedule III of Companies Act applies)
- Entities where a statute or regulator prescribes a specific format (e.g., Maharashtra Public Trust Rules format, Government of India Ministry of Finance uniform accounts)
- Entities where ICAI has issued specific guidance: Educational Institutions, Political Parties, Not-for-Profit Organisations (NPOs use ICAI Technical Guide for NPOs)
- Any entity required to follow Ind AS

### 2.3 Terminology Adjustment by Entity Type
The system must use the correct terminology per entity type:

| Entity Type | "Owners' Funds" becomes | "Partners' Capital" becomes |
|-------------|------------------------|----------------------------|
| Proprietorship | Proprietor's Funds | Proprietor's Capital |
| Partnership | Partners' Funds | Partners' Capital |
| HUF | HUF Funds | HUF Capital |
| AOP / RWA | Members' Funds | Members' Capital |
| Trust | Trust Corpus / Trustee Funds | N/A |
| Society | Society Funds | N/A |

The system must substitute terminology throughout all output based on entity type. Note: "Partners' remuneration" in the P&L face statement is only applicable for partnerships. The face P&L row "Partners' remuneration" is hidden for non-partnership entities.

---

## 3. MSME Classification (for AS Applicability Only)

**Critical note:** MSME classification in this product is SOLELY for determining which Accounting Standards apply. It is NOT the same as the MSMED Act definition used for trade payable disclosures.

### 3.1 MSME Criteria (ICAI revised criteria, effective 1 April 2024)

An entity is an MSME if ALL of the following conditions are met for the immediately preceding accounting year:

| Condition | Threshold |
|-----------|-----------|
| Securities NOT listed or in process of listing | Any stock exchange, India or overseas |
| NOT a bank, financial institution, or insurance company | — |
| Turnover (excluding other income) | Does NOT exceed ₹250 crore |
| Borrowings at any time during the year | Does NOT exceed ₹50 crore |
| NOT a holding or subsidiary of a non-MSME | — |

An entity that does not meet all five conditions is a **Large Entity**.

**First-year rule:** If the entity is in its first year of existence, use current year figures (or projected figures if the year is not yet complete) to determine classification.

**Transition rules:**
- MSME → Large: Apply full AS from current period. Prior year figures need not be restated merely for this reason.
- Large → MSME: Entity must remain MSME for two consecutive years before qualifying for exemptions/relaxations.

### 3.2 AS Applicability by Entity Category

**Large entities:** Comply in full with ALL AS issued by ICAI (AS 1 through AS 29).

**MSMEs:** The following AS are NOT applicable in their entirety:
- AS 3 (Cash Flow Statements) — cash flow is optional for MSMEs but encouraged
- AS 17 (Segment Reporting)
- AS 20 (Earnings Per Share)
- AS 24 (Discontinuing Operations)
- AS 18 (Related Party Disclosures) — NOT applicable if turnover ≤ ₹50 crore AND borrowings ≤ ₹10 crore AND not holding/subsidiary of larger MSME
- AS 28 (Impairment of Assets) — NOT applicable under same thresholds as AS 18

**MSMEs — partial relaxations:**
- AS 10 (PPE): Need not comply with para 87 (encouraged disclosures)
- AS 11 (Foreign Exchange): Need not comply with para 44 (encouraged disclosures)
- AS 15 (Employee Benefits): May not comply with actuarial method for defined benefit plans; may use simplified method
- AS 19 (Leases): Need not comply with specific disclosure paragraphs
- AS 22 (Deferred Tax): May not recognise deferred tax; only current tax required
- AS 26 (Intangible Assets): Reduced disclosure requirements
- AS 28 (Impairment): If applicable, may use reasonable estimate instead of present value technique
- AS 29 (Provisions): Need not comply with paras 66–67 (disclosure requirements)

**System must:**
1. Ask the user the five MSME criteria questions during entity profiling
2. Auto-determine MSME / Large status
3. Show/hide or adjust note disclosure requirements based on this status
4. If MSME status changes year-over-year, note it in Note 2 (accounting policies)

---

## 4. Technology Stack

### 4.1 Decisions (Non-negotiable for This Document)

| Layer | Technology | Rationale |
|-------|-----------|-----------|
| Frontend | React 18+ with TypeScript | Widest talent pool, mature ecosystem, strong form handling |
| Backend | Python 3.11+ with FastAPI | Best for financial data processing, openpyxl/lxml ecosystem, async support |
| Database | PostgreSQL 16+ | Relational integrity, JSONB for flexible note data, mature |
| Authentication | JWT with refresh tokens | Industry standard; support OAuth2 (Google) as option |
| File Storage | S3-compatible (AWS S3 or MinIO for self-hosted) | Generated outputs only; uploaded source bytes are never retained |
| Background Jobs | Celery + Redis | For async report generation |
| Deployment | Docker containers, cloud-hosted (AWS/GCP/Azure) | No local installation |
| Frontend Build | Vite | Fast build tooling for React |
| CSS | Tailwind CSS | Utility-first, consistent UI |
| Excel Processing | openpyxl (Python) | Industry standard, supports formulas |
| PDF Generation | WeasyPrint (Python) | HTML/CSS to PDF, A4 support, portrait/landscape |
| XML Parsing | lxml (Python) | For Tally XML parsing |

### 4.2 Deployment Model
- **Fully cloud-based SaaS** — no local installation by any user
- **Multi-tenant** — multiple CA firms, each with their own isolated data
- **Tenant isolation** — all data access queries MUST include tenant_id scoping; row-level security in PostgreSQL
- **Zero cross-tenant data leakage** — each CA firm's client data is invisible to all other firms

### 4.3 Pricing Model
- **Single flat subscription per CA firm** — one price, no confusing tiers
- Unlimited entities/clients per firm
- Unlimited users per firm
- Unlimited engagements
- Billed monthly or annually
- Trial period of 30 days (no credit card required)
- Similar to how Tally/Zoho pricing is structured: buy once for the firm, use across all clients

---

## 5. Account Structure

### 5.1 Hierarchy
```
SaaS Platform (Anthropic/Developer)
└── CA Firm Account (Tenant)
    ├── Firm Admin (manages users, settings)
    ├── Users (Processors, Reviewers)
    └── Client Entities
        └── Engagements (one per financial year per entity)
            └── Financial Statements (current year + comparative)
```

### 5.2 Entity vs. Engagement Distinction
- **Client Entity** = the NCE being reported on (e.g., "M/s. Ram Traders, Proprietorship"). Persists forever.
- **Engagement** = one financial year's work for that entity (e.g., "M/s. Ram Traders — FY 2024-25"). Created fresh each year but roll-forward from prior engagement.
- Two different entities are NEVER the same. Data MUST NOT cross between entities.
- Roll-forward is ONLY within the same entity, from one engagement year to the next.

### 5.3 Firm Admin Responsibilities
- Create/invite users
- Assign roles to users
- Assign users to client entities
- Manage subscription and billing
- Access all engagements across all clients
- Cannot delete completed/approved financial statements without audit log entry

---

## 6. User Roles

### 6.1 Role Definitions

| Role | Name | Description |
|------|------|-------------|
| `firm_admin` | Firm Administrator | Manages firm-level settings, users, clients. Can act as both processor and reviewer. |
| `processor` | Processor | Creates and edits engagement data. Imports trial balance. Fills note data. Submits for review. Cannot approve. |
| `reviewer` | Reviewer | Reviews completed drafts. Can override validation errors with documented reason. Approves for final export. Cannot edit primary data after approval. |

### 6.2 Action Matrix

| Action | Firm Admin | Reviewer | Processor |
|--------|-----------|----------|-----------|
| Create client entity | ✅ | ✅ | ❌ |
| Create engagement | ✅ | ✅ | ❌ |
| Import trial balance | ✅ | ✅ | ✅ |
| Fill note data | ✅ | ✅ | ✅ |
| Submit for review | ✅ | ✅ | ✅ |
| Override validation error | ✅ | ✅ | ❌ |
| Approve for export | ✅ | ✅ | ❌ |
| Export draft (watermarked) | ✅ | ✅ | ✅ |
| Export final (clean) | ✅ | ✅ | ❌ |
| Manage users | ✅ | ❌ | ❌ |
| View all engagements | ✅ | Own assigned | Own assigned |

### 6.3 Engagement Status Flow
```
DRAFT → IN_REVIEW → APPROVED → EXPORTED
         ↑_______________↓ (reviewer sends back for correction)
```
Any edit after APPROVED resets status to DRAFT.

---

## 7. Preprocessing Disclaimer (Mandatory Display)

The following notice MUST appear prominently in the UI during the import step, and MUST be included as a watermark/footnote in draft exports:

> **Important Notice to Preparers:**
> This engine prepares financial statements from accounting data exported from your ERP or accounting software. The quality and accuracy of the financial statements are directly dependent on the completeness and correctness of the source data. 
> **All books of account must be finalised, all year-end adjustments must be passed, all ledger balances must be verified and reconciled BEFORE importing data into this system.** Importing unfinalized or unadjusted data will produce sub-optimal or incorrect output. The CA firm is responsible for verifying the source data before importing.

---

## 8. Financial Year and Period Rules

Each engagement must select one financial statement basis: `ACTUAL`, `PROVISIONAL`, or `PROJECTED`. This basis is independent of the `DRAFT`/`FINAL` review and export mode. Provisional outputs must state that balances remain subject to finalisation and year-end adjustments. Projected outputs must state that they use user-supplied assumptions and projected balances and that actual results may differ. Lexical must not invent assumptions or silently convert actual balances into projections.

For `ACTUAL` engagements, the preprocessing finalisation requirement applies in full. For `PROVISIONAL` and `PROJECTED` engagements, source balances must still be complete, verified, and reconciled for their selected basis, while the output must retain the applicable limitation notice.

### 8.1 Standard Periods
- **Default financial year:** 1 April to 31 March (Indian standard)
- **Non-standard periods:** Supported. The system must allow custom "From" and "To" dates for entities not following April-March year.
- **Short first year:** An entity that commenced operations mid-year may have a period shorter than 12 months. The system must support this. Comparatives for such entities are ZERO (no prior year).

### 8.2 Comparative Period Rules
- **Established entity (Year 2+):** Current year column + Previous year column are both required.
- **First year (no prior existence):** Current year column only. Previous year column shown as blank/zero. System must NOT flag this as a validation error.
- **First year using this system (entity existed before):** User enters comparative figures manually in a separate "Comparative Input" screen. These figures are locked after entry and can only be changed by a Reviewer.
- **Tally XML import with PY data:** If the Tally XML export includes PY data, the system auto-populates the comparative column and asks the user to confirm.

### 8.3 Zero Comparatives
- For entities in their first year of existence, all comparative columns are zero.
- Zero comparative values must NOT be shown in the output if both current year AND comparative are zero (per ICAI FAQ Q8: can be omitted if nil in both periods).
- Zero comparative values WHERE the current year has a value MUST be shown (even if zero).

---

## 9. Rounding Rules

### 9.1 Rounding Options (user selects ONE per engagement)

| Total Income | Permissible Rounding Bases |
|-------------|---------------------------|
| Less than ₹100 crore | Nearest hundreds, nearest thousands, nearest millions, or decimals thereof |
| ₹100 crore or more | Nearest lakhs, nearest millions, nearest crores, or decimals thereof |

User-facing options to present:
- "Amount in full figures (₹)" 
- "Amount in hundreds (₹ in hundreds)"
- "Amount in thousands (₹ in thousands)"
- "Amount in lakhs (₹ in lakhs)"
- "Amount in crores (₹ in crores)"

The system must validate that the selected rounding basis is appropriate for the entity's total income.

### 9.2 Rounding Residual Difference
When rounding creates a net residual (typically ≤ 1 unit at the selected rounding scale), the system MUST:
1. Calculate the residual after rounding all items in the Balance Sheet
2. Add a "Rounding off difference" line item in the Balance Sheet (in Other current liabilities or Other current assets, as appropriate)
3. The residual amount must be the minimum needed to balance the Balance Sheet
4. Document the residual in the engagement log

### 9.3 Consistency Rule
Once a rounding basis is selected, it applies to ALL sheets, ALL notes, and ALL statements in the engagement without exception.

---

## 10. Cash Flow Statement

- **Default:** Not included (per ICAI: MSMEs need not prepare cash flow; it is "where applicable")
- **User election:** A checkbox "Include Cash Flow Statement" is available in engagement settings
- **If included:** Must follow AS 3. The system accepts user-entered cash flow data or guides the user through preparation using the indirect method (deriving from changes in BS/P&L).
- **If MSME:** System shows a note: "Cash Flow Statement not mandatory for MSMEs. You have elected to include it." User can still include if they choose.
- **If Large entity:** System prompts: "AS 3 requires cash flow for large entities. Do you want to prepare it?" User can decline with a reason (which must be disclosed in notes).

---

## 11. Additional Disclosures (Beyond Notes 1–26)

The following disclosures are required by applicable AS but are not numbered 1–26 in the ICAI format. They must be added as numbered notes AFTER Note 26, using the next available number:

| Disclosure | AS Reference | Applicable When | Suggested Note Label |
|-----------|-------------|----------------|----------------------|
| Contingent Liabilities and Commitments | AS 29 | When contingent liabilities exist | Note 27 (or merged into related note) |
| Related Party Disclosures | AS 18 | Large entities; and MSMEs above ₹50cr/₹10cr thresholds | Note 28 (or next available) |
| Events after the Reporting Period | AS 4 | When material events exist after year-end | Note 29 (or as part of Note 2) |
| Prior Period Items and Changes in Accounting Policies | AS 5 | When such items exist | Part of Note 2 or separate note |
| Segment Information | AS 17 | Large entities only | Note 30 (or next available) |
| Going Concern | AS 1 | When doubts exist | Part of Note 2 (accounting policies) |

**Numbering rule:** The system assigns sequential numbers starting from 27 for additional notes. The user can reorder these or merge them. The note reference on the face of the financial statements must be updated accordingly.

**Contingent liabilities detail:** These are NOT recognised in the Balance Sheet. They appear ONLY in notes. The system must accept free-text disclosure of:
- Claims against the entity not acknowledged as debts
- Guarantees given
- Other contingent amounts

---

## 12. Signatory Block Requirements

The following data is required for every engagement and must appear in the final output:

**Entity signatories:**
- Name of proprietor / each partner / Karta / authorized signatory
- Designation (Proprietor / Partner / Karta / Trustee / etc.)
- Place of signing
- Date of signing

**CA firm details:**
- Name of CA who prepared/certified the statements
- CA membership number (6-digit ICAI number)
- Firm name (if applicable)
- Firm registration number (if applicable — 6-digit ICAI firm number)
- Place of signing (same as entity or different)
- Date of signing

**UDIN:** The system provides a field to enter UDIN (Unique Document Identification Number). It is not generated by the system — it is obtained separately by the CA from the ICAI UDIN portal and entered here. The field is optional for draft exports and mandatory for final exports.

**Audit report / compilation report:** NOT part of this product's output. The product prepares the financial statements only. The CA prepares the auditor's/compilation report separately.

---

## 13. Session Save / Restore and Roll-Forward

### 13.1 Auto-Save
- All data entered is auto-saved to the database every 30 seconds and on every field blur.
- No manual "Save" button needed.

### 13.2 Roll-Forward
When a new engagement is created for an entity that has a prior engagement:
1. The system automatically copies the following from the prior year:
   - All accounting policies (Note 2) — user confirms or edits
   - Entity information (Note 1) — user confirms or edits
   - Depreciation asset register (Note 11) — prior year closing block becomes current year opening block
   - Partner/proprietor details (Note 3) — prior year closing balances become opening balances
   - Signatory block data — user confirms
   - Firm/CA details
   - Ledger classification mappings (all accepted mappings from prior year are pre-applied to matching ledger names)
2. The system does NOT copy:
   - Trial balance data (must be re-imported)
   - Current year note values
   - MSME status (re-evaluated each year)
   - Rounding basis (re-confirmed each year, though prior year value is suggested)

### 13.3 Ledger Mapping Memory
The system remembers ALL confirmed ledger-to-note mappings at the entity level. When a trial balance is imported:
- Ledgers with the same name as a previously mapped ledger are auto-mapped
- The user only reviews NEW or CHANGED ledgers

---

## 14. Scope Boundaries (Explicit Exclusions)

The system must NEVER:
- Create, modify, or suggest journal entries
- Process GST returns or GST computations (GST payable/receivable in the trial balance is treated as a current liability/asset balance only)
- Compute TDS, advance tax, or income tax
- Handle payroll computations
- Maintain an inventory system
- Create or modify vouchers
- Access Tally or any ERP directly (all data is imported by file upload)
- Compute partner remuneration or interest on capital (these must be pre-computed in the ERP or entered by the user)
- Access any external API except its own backend
