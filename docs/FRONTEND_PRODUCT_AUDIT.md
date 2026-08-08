# Frontend Product Audit and Refactor Plan

Status: implementation baseline

Date: 2026-08-08

## Decision

Substantially refactor the frontend and selectively rebuild the engagement workflow. Retain the
working React/Vite toolchain, authentication and refresh-token flow, API client transport,
backend domain services, canonical engagement state, Tally/Zoho adapters, structured schedule
editors, review endpoints, and export generators. Do not replace the backend or start a new
frontend application.

The present UI is not only a visual-design problem. Its four generic stages do not represent the
backend workflow, authoritative state is not restored after reload, some screens consume fields
that the canonical API does not return, comparative entry is incomplete, role and workflow gates
are not reflected consistently, and most orchestration is concentrated in a 755-line component.
A full rewrite would discard useful code while increasing accounting regression risk. A staged
refactor gives the best cost, correctness, and delivery profile.

## A. Current Architecture

| Concern | Current implementation | Assessment |
| --- | --- | --- |
| Frontend | React 18, TypeScript, Vite 6 | Retain |
| Routing | Custom pathname mapping and History API | Retain short term; centralise route metadata |
| State | Local React state in `App.tsx`; firm and selected engagement cached in localStorage | Refactor; server state must be restored automatically |
| API | Handwritten `EngineApi` over `fetch` | Retain transport; replace untyped payloads with explicit contracts |
| UI library | Local primitives plus Lucide icons | Retain and rationalise |
| Styling | One 3,700-line stylesheet | Split when touching feature areas; no framework dependency needed |
| Forms | Controlled React fields, many ad hoc payloads | Replace free text with domain controls and typed form models |
| Backend | FastAPI, Pydantic, SQLAlchemy, Alembic | Retain |
| Database | PostgreSQL 16 with application-layer tenant predicates | Retain |
| Storage | S3-compatible, Supabase, or local adapter | Retain |
| Authentication | Bearer access token in memory, HttpOnly refresh cookie, CSRF token cookie | Retain; fix restoration sequencing |
| Import | Tally XML package, Excel/CSV validation, Zoho OAuth callback import | Retain; expose lineage and change impact better |
| Financial statements | Canonical state assembled from classifications and note schedules | Backend remains authoritative |
| Notes | Fixed Notes 1-30 with applicability and structured schedules | Retain data model; replace giant-list interaction |
| Review | Engagement, note, and section lifecycle plus workflow events | Retain; expose context and permissions correctly |
| Output | Backend-generated XLSX/PDF and MRL support | Retain |
| Tests | Pytest API/domain tests, Vitest component tests, Playwright running-stack journey | Extend around contracts and reload behavior |

### Request lifecycle

1. A React action calls `EngineApi`.
2. The Vite proxy forwards same-origin `/auth`, `/engine`, `/billing`, and `/health` requests.
3. FastAPI validates Pydantic path, query, form, and JSON inputs.
4. Authentication resolves the user and derives the tenant from the token.
5. Workflow guards verify engagement membership, role, status, and mutability.
6. Application services persist SQLAlchemy entities and assemble canonical state.
7. JSON Schema validation protects canonical-state responses and exports.
8. React replaces its current engagement state with the server response.

## B. Backend and Frontend Contract

The backend supports more than the current engagement tabs expose: setup, source lineage,
processing jobs, classification generation and review, note/section review, validation overrides,
roll-forward, compliance, workflow history, and versioned exports.

### Confirmed contract defects

| Contract area | Evidence | Required correction |
| --- | --- | --- |
| Session restoration | Refresh restores user and engagement list but does not load the selected engagement state | Load the selected or first available engagement state after every successful restore |
| Classification mappings | Canonical state omits balance, reason, review flag, and balance nature while the UI reads them | Return the review fields in canonical mappings or use the review-queue endpoint as the screen source |
| Mutation types | `createUser`, `createEngagement`, `updateState`, Zoho import, and compliance accept `Record<string, unknown>` | Add explicit request interfaces matching Pydantic models |
| Approval sequencing | The UI enables approval while status is `DRAFT`; backend correctly returns 409 | Disable and explain actions from backend workflow state |
| Comparatives | Backend accepts prior engagement, import, and manual balances; UI only sets a source enum | Add prior candidate selection and ledger-level manual comparative entry |
| AS 22 profile | UI reads the backend field `as22_deferred_tax_availed` into a differently named form value | Use one typed adapter and test round-trip state |
| Cash flow choice | Form contains a decline reason but no explicit include/omit control | Add an explicit choice and conditionally require the reason |
| Reloaded screen | Client context returns but canonical state remains null | Treat state loading as part of selecting an engagement, not a separate hidden action |

### HTTP 422 investigation

The latest fetched branch does not produce an HTTP 422 in signup, engagement creation, Tally
upload, processing, classification generation, state update, or profile save. Those flows were
executed against PostgreSQL. Backend contract tests covering setup, state, ingestion, and
classification also pass.

The product still creates avoidable request failures:

- Pydantic and domain 422 responses are collapsed into a generic run-level message instead of
  being attached to the relevant field or schedule row.
- Buttons are enabled without checking workflow status or role. A reproduced example is approval
  from `DRAFT`, which sends an invalid request and receives HTTP 409.
- Untyped payload methods allow future schema drift to compile unnoticed.
- Structured schedule errors are known only after save even where the frontend has enough schema
  information to validate earlier.

Therefore the root corrective action is not to suppress 422 responses. It is to type every
mutation, preflight known workflow and field requirements, preserve structured backend errors,
and render them at the action or field that caused them.

## C. User Journeys

| Journey | Current state | Target behavior |
| --- | --- | --- |
| Add client | Available in signup and a persistent setup drawer | First-class client action with structured legal and business details |
| Create financial-year engagement | Combined with client creation | Create under an existing client; show duplicate-period and basis rules before submit |
| Import Tally XML | Working upload and processing path | Keep; show package contents, period checks, lineage, and affected areas |
| Connect/import Zoho | OAuth URL and callback import exist | Replace manual code/state copy fields with a complete callback experience |
| Resolve ledger mappings | Buried under Review Points | Dedicated mapping step with balances, evidence, filters, and reviewer permissions |
| Supply missing information | Mixed with all notes | Task queue deep-links to the exact field and explains why and where it appears |
| Prepare workings | Structured schedules exist for several notes | Group by accounting area: capital, borrowings, PPE, inventory, ageing, tax, disclosures |
| Complete notes | Long list plus detail | Show applicable areas, completion, derived values, manual inputs, and review state |
| Validate statements | Spread across preview and Review Points | Dedicated validation centre grouped by hard block, warning, and information |
| Update books | Confirmation and full re-import exist | Show source versions, changed ledgers, affected notes, preserved inputs, and revalidation |
| Send for review | Available from draft preview | Gate by readiness and show exactly what is being submitted |
| Resolve comments | Note comment controls and generic comments exist | Contextual threads attached to note, section, mapping, or validation |
| Finalise | Approval and signing screen exists | Role/status-driven finalisation checklist |
| Export | XLSX/PDF generation and download exist | Versioned output history, status, hash/source-change notice, and direct download |

## D. UX and UI Problems

| Severity | Location | Current behavior and impact | Recommended change |
| --- | --- | --- | --- |
| Critical | App restore | Reload restores client metadata but not canonical state; pages appear empty or disabled | Automatically load the selected engagement state |
| High | Review Points | Classification amount renders as `undefined` because the UI reads absent fields | Align canonical mapping and UI types |
| High | Workflow tabs | Mapping, workings, validation, and review are not first-class steps | Use a preparation workspace that reflects the actual accounting sequence |
| High | User Data | Manual comparative source can be selected but figures cannot be entered | Add ledger-level current/prior comparison table and prior engagement selection |
| High | Approval | Invalid actions remain enabled and fail only after a request | Gate by role, status, readiness, and required comments |
| High | Notes | Applicable notes form a very long vertical list duplicated in User Data and Draft Preview | Use accounting-area navigation and a task-driven queue; preview should be read-oriented |
| High | Missing information | Internal codes such as `NOTE_11_PPE_SCHEDULE` are primary labels | Show plain-language task, affected statement/note, owner, severity, and action |
| High | Imported books update | Re-import confirms replacement but does not show differences or affected notes | Add source-version comparison and dependency impact summary |
| Medium | Engagement drawer | Opens by default on desktop and competes with the active task | Keep closed after setup; open only for explicit client/engagement actions |
| Medium | Mobile | Context cards consume most of the first viewport and horizontal navigation is clipped | Use a compact sticky context summary and an accessible step selector |
| Medium | Dashboard | Shows backend/client counts rather than portfolio attention items | Show engagements needing mapping, information, review, or finalisation |
| Medium | Documents/Reports | Duplicate output lists | Merge into Outputs; reserve Reports for actual portfolio reporting if added |
| Medium | Settings | Says local workstation despite being a multi-tenant SaaS | Separate firm settings, templates, users, billing, and integration settings |
| Medium | Copy | Technical codes, enum values, and generic success text leak into user experience | Translate to accountant language while retaining details on demand |
| Medium | Accessibility | Hidden drawer remains in the DOM and mobile nav is a wide horizontal strip | Add inert/visibility semantics, focus management, and compact navigation |
| Low | Visual system | Large empty regions, oversized note panes, and inconsistent density increase scanning time | Use dense tables, stable column rhythm, and content-sized panels |

## E. Technical Frontend Problems

- `App.tsx` owns authentication, routing, server state, setup, import, note editing, review,
  billing, compliance, exports, and file download.
- Multiple API mutations use untyped records, defeating TypeScript at the trust boundary.
- Route metadata, workflow stages, and page behavior are split across files and string literals.
- Server state has no explicit loading/error/stale model per engagement.
- Canonical state and classification review responses are treated as interchangeable.
- The same note editor is used for preparation and preview, including edit/review controls.
- State-changing links use plain anchors in one place, causing full-page reload risk.
- `console.log` outputs the complete state update payload.
- No test covers restoring a selected engagement after refresh.
- No contract test proves frontend request payloads against backend OpenAPI schemas.
- Backend lint currently fails in recently added classification and note-schedule code.

## F. Missing Product Functionality

- Further client-portfolio reporting beyond the implemented client record, annual engagement creation, editing, assignment, and archival controls.
- Prior-engagement candidate selector and manual comparative balance grid.
- Import-version comparison and affected-note analysis.
- Dedicated mapping workbench.
- Validation deep links beyond the implemented validation centre and permitted override controls.
- Full preparation profile: ownership model, current accounts, operations, inventory categories,
  and disclosure triggers.
- Task ownership, due state, and direct navigation to missing information.
- Contextual review threads and processor responses.
- Cross-engagement audit reporting beyond the implemented engagement workflow history.
- Explicit role-aware controls.
- Source evidence drill-down inside each note and working.
- Complete Zoho callback experience.
- Portfolio attention dashboard across clients and years.
- Calculation models that consume the implemented projected-assumption and provisional-adjustment evidence without inventing accounting inputs.
- Full Tally source packages, Excel/CSV intake, source versions, hashes, and figure lineage.
- Cash-flow statement preparation and reconciliation when cash flow is included.
- Section-level note review and reviewer-permitted validation overrides.
- Rounding/presentation-basis controls and framework consequences during setup.
- Portfolio-level lifecycle reporting beyond the implemented reopen and lifecycle-event history.
- Stale-source comparison beyond the implemented version integrity metadata and per-version download.

Calculations for leases, deferred tax, provisions, and other workings must not be invented in the
frontend. Each requires an approved backend domain model and accounting acceptance criteria.

## G. Rebuild or Refactor Decision

Use a substantial refactor with selective rebuild.

Retain:

- Authentication and tenant isolation behavior.
- `EngineApi` request/refresh mechanics after typing request contracts.
- Canonical state and backend workflow guards.
- Import adapters and source persistence.
- Classification, note schedule, validation, review, compliance, and export domain services.
- Structured schedule components that match backend schedules.
- Existing tests as regression coverage.

Rebuild or refactor:

- Engagement workspace information architecture.
- App-level state restoration and orchestration.
- Mapping, comparative, task, validation, and review screens.
- Role/status/action gating.
- Note preparation versus read-only preview separation.
- Responsive context and navigation.

## H. Proposed Information Architecture

Global navigation:

1. Clients
2. Engagements
3. Tasks
4. Outputs
5. Firm settings

Engagement workspace:

1. Setup - entity, period, actual/provisional/projected basis, assignment, presentation, and applicability profile.
2. Sources - Tally/Zoho/Excel/CSV import, comparative basis, roll-forward, diagnostics, lineage, and version changes.
3. Mapping - ledger classification and unresolved mappings.
4. Prepare - outstanding information, accounting-area workings/notes, cash flow, projected assumptions, and provisional adjustments.
5. Validate - statements, reconciliations, gate-specific blockers, warnings, and allowed overrides.
6. Review - submitted revision, contextual comments, findings, and note/section approvals.
7. Finalise - compliance, signatures, UDIN, MRL, version history, and integrity-checked exports.

The default engagement page should be a concise readiness overview that answers what changed,
what is blocked, who owns the next action, and where to continue.

## I. Proposed Design System

- Calm, high-contrast, professional visual language with dense accounting tables.
- One persistent client/year/status context bar.
- `StatusPill` for lifecycle only; do not badge decorative metadata.
- `IssueRow` with severity, plain-language message, amount/difference, source, and action.
- `MoneyCell` with Indian grouping, debit/credit nature, and no `undefined` output.
- `FieldMessage` for structured backend validation details.
- `DataTable` with sticky headings, keyboard focus, filtering, and empty states.
- `WorkflowStep` with completion, blocker count, and next action.
- `SourceEvidence` showing import version, file/API source, and lineage.
- `ReviewThread` anchored to note, section, mapping, or validation.
- Content-sized panels and progressive disclosure instead of nested card grids.

The locked visual and interaction specification is in `docs/FRONTEND_DESIGN_SYSTEM.md`.

## J. Implementation Plan

### Immediate foundation

1. Restore selected engagement state after login/reload and show a real loading state.
2. Add explicit API request types and remove payload logging.
3. Align classification mapping payloads and render signed balances safely.
4. Gate workflow actions by current status/readiness and explain disabled actions.
5. Add manual comparative entry and prior-source guidance.
6. Improve structured backend error rendering.

### Workflow refactor

7. Introduce the seven-step engagement workspace and migrate existing pages incrementally.
8. Move classification review into Mapping.
9. Split preparation by accounting area and make tasks deep-linkable.
10. Build the validation centre from canonical blocker/check state.
11. Separate read-only statement/note preview from edit controls.
12. Add role-aware review and contextual comments.

### Product expansion requiring backend work

13. Persist and compare import versions and affected dependencies.
14. Add approved calculation models for remaining accounting workings.
15. Complete the Zoho redirect/callback UX.
16. Add portfolio attention queries for a useful multi-client dashboard.

## Verification Baseline

- Latest branch used: `origin/bhadraksh/changes` merged into
  `codex/comprehensive-frontend-audit` without discarding local documentation.
- Frontend: 34 tests pass; production build passes.
- Backend targeted contract tests: 90 pass.
- Browser: signup, authentication, client/engagement creation, PostgreSQL persistence, Tally XML
  import, classification generation, state update, and all major routes exercised.
- Browser console: no errors in the audited journey.
- Network: no 4xx/5xx in the valid journey; invalid approval from `DRAFT` reproduced as HTTP 409.
- Backend lint baseline: eight E501 violations and one formatting failure in upstream additions.
- Docker: PostgreSQL used successfully; MinIO console port 9001 is reserved on the host, so live
  object storage used the supported local adapter.
