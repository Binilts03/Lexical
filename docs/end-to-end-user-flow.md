---
kind: doc
type: analysis
domain: []
status: adopted
links:
  - ARCHITECTURE.md
  - BACKEND_REMEDIATION_CAPSTONE_AUDIT_REPORT.md
  - BACKEND_WORKBENCH_CONTRACT.md
---

# End-to-end accountant user flow

This document describes the implemented frontend workflow on
`bhadraksh/changes` at commit `a23a196` (2026-07-27). That branch is six
commits ahead of `main` and is not yet merged into `main`.

## What changed in this branch

### Authentication and tenant isolation

- The access token now stays in React memory. The refresh token is handled by
  the backend as an HttpOnly cookie, and the frontend reads the CSRF cookie for
  mutating requests.
- The Vite development proxy keeps authentication requests same-origin.
- Concurrent session-refresh requests share one refresh operation, preventing
  React Strict Mode and parallel API calls from racing refresh-token rotation.
- Tenant identity is derived from the authenticated user on the backend.
  Frontend requests no longer send tenant IDs as workflow inputs.

### Financial-statement and ingestion correctness

- Tally trial-balance XML parsing now covers additional official Tally shapes,
  preserves report-group context, merges ledger-master data, records the
  balance convention, and reconciles subgroup totals.
- Unknown or unmapped ledgers are shown explicitly as unclassified instead of
  being hidden behind balance-sheet plugs or heuristic statement mappings.
- Statement and note values are rounded to two decimals before totals are
  calculated.
- A standalone Tally trial balance can complete successfully even when opening
  balances are absent. The missing-opening-balance cue is informational and
  leads to prior-year/manual input rather than an import failure.
- Re-importing replaces current source data and invalidates source-derived note
  approvals; the frontend asks for confirmation first.

### Workflow and output controls

- The authoritative engagement lifecycle is `DRAFT -> IN_REVIEW -> APPROVED ->
  EXPORTED`.
- Approval rechecks current validation blockers. Exported engagements cannot
  be edited in place.
- Draft and final export readiness, blockers, stale-output status, approval
  events, and prior-year statement totals are included in the engagement
  payload.
- Final output generation excludes the memo sheet, uses stable note numbering,
  and records export hashes for staleness checks.
- The backend supports reopening an `EXPORTED` engagement to `DRAFT`, but the
  current frontend has no reopen button.

### Frontend workflow

- Sign-up creates only the firm administrator account. Client entities,
  reporting-period engagements, and reviewer assignments are created later in
  their own authenticated workspace flows.
- Data Ingestion presents Tally, Zoho Books, and Excel as equal source-system choices, with provider-specific inputs revealed after selection, plus a preprocessing notice,
  status/error/warning summary, and an imported trial-balance table.
- Review Points exposes classification approvals and overrides.
- User Data presents missing-information, prior-year, and capital-movement
  status cards beside a split-pane note editor.
- Draft Preview provides a required-statement readiness checklist and enables
  draft generation/submission only when the backend reports the draft ready.
- Approval & Final separates reviewer action, signing details, blockers, final
  generation and download.

### Database and verification

- Migrations add role constraints, hot-path and active-session indexes, and the
  ingestion balance convention.
- API error translation is centralized, engagement listing avoids an N+1
  query, worker job claiming is concurrency-safe on PostgreSQL, and billing
  mutations enforce configuration and trial state.
- The branch adds focused backend, frontend, migration, ingestion, export, and
  browser-flow coverage. The capstone report records backend and frontend
  regression gates plus a live upload of the sanitized Tally fixture.

## Primary user flow

The primary users are the firm administrator/processor and, when enabled for an
engagement, a reviewer.

```mermaid
flowchart TD
    A["Login or create workspace"] --> B["Add or select client entity"]
    B --> C["Create or load annual engagement"]
    C --> D0["Step 1: Data Ingestion"]
    D0 --> D{"Import method"}
    D -->|"XML"| E["Choose file and Process XML"]
    D -->|"Zoho"| F["Authorize, enter organization/code, and Import"]
    E --> G["Backend validates, normalizes, classifies, and rebuilds engagement state"]
    F --> G
    G --> H{"Blocking import or classification issues?"}
    H -->|"Yes"| I["Review Points: approve or override classifications; correct source if needed"]
    I --> D0
    H -->|"No"| J["Step 2: User Data"]
    J --> K["Select each applicable note, complete missing fields, save, and review note status"]
    K --> L["Step 3: Draft Preview"]
    L --> M{"All statements and draft blockers cleared?"}
    M -->|"No"| J
    M -->|"Yes"| N["Generate draft Excel/PDF and submit for approval"]
    N --> O["Engagement becomes IN_REVIEW"]
    O --> P{"Reviewer decision"}
    P -->|"Return with comment"| Q["Engagement returns to DRAFT"]
    Q --> J
    P -->|"Approve"| R["Engagement becomes APPROVED"]
    R --> S["Enter and save entity/CA signing details"]
    S --> T{"Final blockers cleared?"}
    T -->|"No"| S
    T -->|"Yes"| U["Generate final Excel or supported PDF"]
    U --> V["Engagement becomes EXPORTED"]
    V --> W["Download output"]
```

## Interaction-by-interaction result

| Step | User and frontend location | User interaction | Result visible to the user | Authoritative system result |
| --- | --- | --- | --- | --- |
| 1 | New firm admin, `/signup` | Enter firm/admin identity and credentials; select **Create account** | User enters the authenticated **Clients** workspace with a focused add-client action | Tenant and firm-admin user are created atomically; there are zero clients and zero engagements |
| 2 | Returning user, `/login` | Enter email/password and select **Sign in** | Workbench opens on **Data Ingestion** and accessible engagements load | Short-lived access session is restored in memory; refresh/CSRF cookies maintain the session |
| 3 | Firm admin/reviewer, **Clients** then **Create engagement** | Add a distinct legal client using name and constitution, then create a reporting-period engagement for that client | The Clients register keeps legal entities separate from their annual engagements; opening an engagement shows its real context | Backend creates a tenant-scoped entity first, then an engagement keyed to that exact entity; switching clears stale local files and export selection |
| 4A | Processor, **Engagements -> Data Ingestion** (`/upload`) | Select **Tally**, choose the ordinary or NCE XML format, upload the export, and analyse it | Import status, error/warning counts, source filename/date, and the trial-balance rows/totals appear | Source is analysed, normalized, confirmed, classified, and persisted without retaining the original file |
| 4B | Processor, **Engagements -> Data Ingestion** (`/upload`) | Select **Zoho Books**, authorize Zoho, enter organization/code, and import | The same source status and trial-balance result appear | Connected import is persisted and classified for the selected period |
| 4C | Processor, **Engagements -> Data Ingestion** (`/upload`) | Select **Excel**, upload a structured trial-balance workbook, and analyse it | The same review and confirmation flow appears | Workbook values are normalized and confirmed without executing formulas, macros, or external links |
| 5 | Processor/reviewer, **Review Points** | For each flagged ledger, document a reason and **Approve**, or choose a note/subclassification and **Override** | Review-point count falls and validation messages update | Classification confirmation/override is persisted against the backend ledger ID |
| 6 | Processor, **Engagements -> User Data** (`/workflow/user-data`) | Review status cards; select a note; complete manual disclosure fields; **Save user data**; optionally submit a note for review | Missing-information and note status update; autofilled and manual data remain visibly separated | Manual note payload and note lifecycle are saved in engagement state |
| 7 | Reviewer, **User Data** or **Draft Preview** note editor | **Approve note** or enter a comment and **Return note** | Note status/comment changes | Note moves to `APPROVED` or `CHANGES_REQUESTED`; returned work loops to the processor |
| 8 | Processor, **Engagements -> Draft Preview** (`/workflow/draft-preview`) | Review the Balance Sheet, P&L, Cash Flow checklist and notes; confirm NCE format when required | Readiness badge shows how many statements are ready; blockers explain what remains | Backend `ready_for_draft` is the gate; special-format entities require explicit NCE confirmation |
| 9 | Processor, **Draft Preview** | Select **Generate draft Excel/PDF**, then **Submit draft for approval** | Draft file becomes available and the workflow shows submission | Draft export is generated; engagement moves `DRAFT -> IN_REVIEW` |
| 10A | Reviewer, **Approvals -> Open approval workflow** or **Approval & Final** (`/output`) | Enter reviewer comments and **Return to processor** | Processor sees the comment and can resume corrections | Comment is recorded; engagement moves `IN_REVIEW -> DRAFT` |
| 10B | Reviewer, **Approval & Final** (`/output`) | Select **Approve draft** | Reviewer banner shows approved status or a validation error | Backend re-evaluates blockers, then moves `IN_REVIEW -> APPROVED` only when valid |
| 11 | Processor/reviewer, **Approval & Final** | Enter entity signatory and CA/auditor details; select **Save signing details** | Final blockers update | Compliance/signing profile is persisted and included in final-readiness validation |
| 12 | Authorized user, **Approval & Final** | Select **Generate final Excel** or supported **Generate final PDF** | Last generated filename appears; **Download output** becomes available | Final artifact is generated and hashed; engagement moves `APPROVED -> EXPORTED` |
| 13 | Authorized user, **Approval & Final** | Select **Download output** | Browser downloads the selected financial-statement artifact | Export remains immutable; any later correction requires the backend reopen transition before edits |

## Gates and alternate paths

- The user cannot process/import without an active engagement.
- A second import prompts before replacing source data. Confirmation invalidates
  source-derived approvals so stale approvals cannot survive changed numbers.
- Import `ERROR`/`HARD_BLOCK` items block the happy path. Warnings and
  informational opening-balance cues remain visible but are not presented as a
  failed import.
- Classification items requiring review should be resolved in **Review Points**
  before draft approval.
- Draft buttons remain disabled until `ready_for_draft` is true. PDF is also
  disabled when the selected reporting framework supports Excel only.
- Returning an engagement requires reviewer comments. Approval performs a fresh
  server-side validation instead of trusting an older frontend state.
- Final generation remains disabled until approval, signing, and other
  `final_blockers` are cleared.
- `EXPORTED` is immutable. The backend reopen capability is not currently
  reachable from the frontend, so post-export corrections require an API/admin
  operation until a reopen control is added.
