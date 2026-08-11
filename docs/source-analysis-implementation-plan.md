# Source Analysis Implementation Plan

## Outcome

Replace durable uploaded-source storage with one authenticated, ephemeral Source Analysis module. The current release supports current trial balances from ordinary Tally XML, Tally NCE XML, and `.xlsx`, plus previous-period financial statements from structured `.xlsx`. Every PDF request currently fails closed before its body is read. Born-digital PDF parsing and scanned-PDF OCR remain benchmark-gated roadmap work until an isolated, sanitized, accountant-reviewed evaluation proves exact-period, table, sign, unit, completeness, and reconciliation safety.

Original upload bytes, filenames, raw-file hashes, extracted snippets, and ignored-period amounts must never be written to object storage, PostgreSQL, logs, traces, queues, backups, or browser persistence. Confirmed normalized accounting facts, validation results, edits, approvals, and audit events remain durable engagement records.

## Public Seam

1. `POST /engine/engagements/{engagement_id}/source-analysis`
   - Authenticated preparer action on a mutable engagement.
   - Source bytes are the raw request body, not multipart `UploadFile`.
   - Purpose, format, and any parser choices are constrained query parameters.
   - Returns a signed, expiring browser-held analysis and `raw_file_retained: false`.
   - Performs no database or object-storage write.
2. `POST /engine/engagements/{engagement_id}/source-analysis/commit`
   - Verifies tenant, engagement, actor, expiry, signature, and replay ID.
   - Revalidates normalized candidates after edits.
   - Requires the exact-date declaration and a reason for every changed or excluded fact.
   - Persists only the confirmed normalized version and invalidates affected approvals.
3. Comparative-version submit/review routes
   - The preparer submits a confirmed version.
   - A different assigned reviewer or firm administrator approves or returns it.
   - A later version supersedes the prior one and invalidates downstream readiness.

## Vertical TDD Slices

1. Exact period derivation and selection:
   - FY 2025-26 selects only 1 April 2024 through 31 March 2025.
   - FY 2023-24 labels may be reported as ignored, but their amounts never cross the parser seam.
   - Missing, duplicate, conflicting, positional, or wrong-period evidence hard-blocks prefill.
2. Safe `.xlsx` current trial balance:
   - OOXML signature and archive limits; `.xlsx` only.
   - Reject macros, embedded active content, external links, and imported formula cells.
   - Inspect all worksheets and detect one unambiguous header/table region.
   - Preserve `Decimal`; require exact Dr/Cr equality and complete normalized rows.
3. Current-source confirmation:
   - Reuse normalized-ledger persistence and classification generation.
   - Create metadata-only lineage; no object key, filename, raw hash, source-file row, or processing job.
4. Structured comparative `.xlsx`:
   - Detect entity, currency, presentation unit, statement section, and all periods before amounts.
   - Map through a finite server-owned ICAI fact registry; never accept arbitrary JSON paths.
   - Unmapped material rows require accountant mapping or explicit exclusion with reason.
5. PDF roadmap (disabled in the current release):
   - Keep rejecting the request before its body is read.
   - Before any pilot, isolate parsing, reject encrypted or active content and hostile bounds, extract only in ephemeral memory, and require confirmation for every grounded proposal.
6. Comparative confirmation and independent review:
   - Persist immutable normalized versions and edit deltas.
   - Project approved facts into comparative note/statement fields without inventing prior ledgers.
   - Block final export until the exact-period comparative version is complete and approved.
7. Accountant UI:
   - Ask evidence purpose first and source format second.
   - Keep pending analysis in React memory only.
   - Display expected/selected/ignored period labels, entity/unit checks, validations, mappings, edits, reasons, and exact-date declaration.
   - Clear the browser `File` immediately after analysis and require re-upload after refresh or failure.

## Required Accounting Gates

- Current TB: exact debit/credit equality, signed sum zero, valid signs/numbers, no blank ledger names, and every amount preserved.
- Previous statements: exact immediately preceding period, entity match, currency/unit, Balance Sheet equality, P&L arithmetic, note-to-face reconciliation where present, cash-to-Balance-Sheet reconciliation where present, unique mappings, and complete treatment of every material selected-period amount.
- Presentation-statement rounding uses the declared unit and a deterministic display-unit envelope; it never inserts a balancing plug.
- These checks establish internal consistency, not audit assurance or a true-and-fair-view conclusion.

## Persistence and Migration

- Existing `raw_ingestions` remains temporarily as metadata-only normalized lineage so current foreign keys do not require a wide rewrite. Raw-file columns become nullable and new normalized checksum/parser/purpose/confirmation fields are added.
- Add immutable comparative source versions with tenant/engagement scope, exact periods, canonical facts, validations, declarations, edit history, and preparer/reviewer audit fields.
- Retire durable file-upload and queued raw-processing routes after the Source Analysis UI lands.
- Provide a dry-run-first purge utility for legacy raw object keys. It must delete exact known objects before scrubbing their database metadata. Generated exports are out of scope and remain retained.

## Verification

- Focused domain, parser, API, persistence, migration, workflow, export, React, and browser tests.
- Explicit sentinels prove ignored-period and raw content are absent from analysis output, persistence, logs, state, and exports.
- Full backend tests, Ruff lint/format, frontend tests/build, production Compose config, and running-stack Playwright journey.
- Independent Standards and Spec reviews against this plan and the research brief before shipping.
