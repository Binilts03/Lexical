# Product, UX, and automation opportunities for Lexical

Date: 2026-08-13  
Status: research recommendation, not an implementation plan  
Scope: a multi-client financial-statement preparation workbench for chartered accountants

## Executive recommendation

Lexical should become an exception-first working-paper system, not a broader dashboard and not an autonomous accounting agent. The backend should assemble the work, derive what it safely can, and expose a small number of accountant decisions. The frontend should answer four questions in order:

1. Which client engagements need my attention?
2. What is the next unresolved decision in this engagement?
3. What evidence produced this figure or blocker?
4. What changed since preparation or review?

The smallest coherent product increment is a portfolio attention endpoint and dashboard, followed by conflict-safe saving and a unified engagement task projection. These use domain information Lexical already owns and reduce user load without introducing new accounting calculations.

AI should come last. Its first acceptable role is proposing classifications or explaining deterministic exceptions with visible evidence. It must not create balances, decide applicability, clear blockers, approve work, or generate a final output without an explicit authorised action.

## Method and product baseline

This review used Lexical's current PRD, architecture, recovered frontend audit, design system, canonical-state assembly, and React workbench. It then compared the gaps with current first-party documentation from Xero, Intuit QuickBooks, Caseware, Google Workspace, and W3C. Product documentation was accessed on 2026-08-13.

Lexical already has the right product boundary: a tenant owns permanent clients, annual engagements, source revisions, classifications, notes, validations, reviews, and outputs; it is not an ERP ([architecture](../ARCHITECTURE.md), [PRD](../handoff/00_MASTER_PRD.md)). Its design direction also already specifies a portfolio-attention dashboard and a traceable chain from source snapshot to output revision ([design system](../FRONTEND_DESIGN_SYSTEM.md#product-structure), [working-paper model](../FRONTEND_DESIGN_SYSTEM.md#working-paper-model)).

The implementation has valuable primitives that should be exposed rather than replaced:

- The canonical state already contains source hashes, classification confidence and rationale, blockers with remediation targets, deterministic review findings, note review state, export hashes, stale-output flags, and workflow events ([state assembly](../../backend/app/application/engagement_state.py#L756), [classification payload](../../backend/app/application/engagement_state.py#L2962), [export version summary](../../backend/app/application/engagement_state.py#L3020)).
- Source replacement already invalidates source-derived approvals ([source confirmation](../../backend/app/application/source_analysis.py#L485)).
- The workbench already has a stable seven-stage engagement spine and shows counts for mapping, preparation, and validation ([workbench shell](../../frontend/src/components/workbench/WorkbenchShell.tsx#L137)).
- The active-engagement dashboard has direct actions, but it only considers the selected engagement and shows at most eight manual issues plus one aggregate validation action ([dashboard](../../frontend/src/pages/SectionPage.tsx#L94)). It is not yet a firm-wide workload view.
- Notes and the entity profile still rely on explicit Save actions ([note editor](../../frontend/src/components/NoteEditor.tsx#L78), [profile form](../../frontend/src/components/EngagementProfileForm.tsx#L33)), while the PRD promises database autosave every 30 seconds and on blur with no manual Save button ([PRD autosave requirement](../handoff/00_MASTER_PRD.md#131-auto-save)).
- The backend emits `meta.updated_at`, but the frontend's `EngagementState.meta` contract does not expose it, so the browser has no revision token for stale-write detection ([backend payload](../../backend/app/application/engagement_state.py#L757), [frontend type](../../frontend/src/api/types.ts#L393)).

This makes the primary design problem orchestration and disclosure, not missing navigation chrome.

## What established products demonstrate

### Portfolio work is a filtered list, not a wall of metrics

Xero's Job Manager separates **My jobs** from **All jobs**, supports saved filters and configurable columns, and permits controlled bulk changes to assignment, state, priority, and dates. The unit of work remains a client job, while the portfolio view helps staff find the relevant subset ([Xero Job Manager](https://central.xero.com/s/article/About-the-Job-Manager)). Xero's client list likewise supports searching, filtering, ordering, column selection, current/archived separation, business structure, and staff access without merging the client and job concepts ([Xero clients and contacts](https://central.xero.com/s/article/Clients-in-Xero-HQ)).

QuickBooks Online Accountant's client overview exposes open tasks across clients, while Books Review focuses on incomplete transactions, reconciliations, unusual balances, and a visible review status rather than decorative analytics ([QuickBooks client overview](https://quickbooks.intuit.com/learn-support/en-us/help-article/manage-client/learn-clients-overview-bookkeeping-tabs-quickbooks/L5p3u06h5_US_en_US), [Books Review](https://quickbooks.intuit.com/learn-support/en-us/help-article/manage-client/month-end-reviews-finish-clients-open-tasks/L4GubaqKy_US_en_US)).

**Implication for Lexical:** one dense, filterable list of engagements needing action is more useful than aggregate cards. Counts may summarise that list but should not replace it.

### Evidence stays attached to the working-paper item

Xero Workpapers starts from a working trial balance that keeps current/prior balances, report-code mapping, variance, status, and assignee together. From an account, a user can attach evidence, add a note, open the related workpaper, or open the related transaction report in Xero ([Xero trial balances in Workpapers](https://central.xero.com/s/article/Trial-balances)). Individual workpapers carry preparer/reviewer/final-reviewer status, supporting documents, notes or queries, checklists, journals, and a link back to related transactions ([Xero workpaper packs](https://central.xero.com/s/article/Workpaper-packs-explained)).

Caseware's global annotations appear wherever the referenced account is used, and its review notes can cross-reference the related workpaper ([Caseware annotations](https://documentation.caseware.com/2025/WorkingPapers/en/Content/Engagements/Review-Signoff/Annotation/About-Annotation.htm), [Caseware review notes](https://documentation.caseware.com/latest/Audit/en_us/Content/User_Completing_and_Reporting/Issue_Notes_Review_Notes/c_Overview.htm)).

**Implication for Lexical:** do not create a separate evidence module. A figure, mapping, validation, or review finding should open one consistent evidence inspector from its point of use.

### Review status and dependencies are explicit

Xero Workpapers gives each workpaper an independent status such as awaiting information, ready for review, rework required, ready for final review, completed, or not applicable, while still retaining a pack-level status ([Xero workpaper packs](https://central.xero.com/s/article/Workpaper-packs-explained)). Caseware separates preparer and reviewer sign-offs, shows incorrect sign-offs, and clears sign-offs when the role set changes; its document sign-off report shows progress per role ([Caseware sign-off](https://documentation.caseware.com/2022/WorkingPapers/en/Content/Engagements/Review-Signoff/Roles/Sign-Off-Document.htm), [Caseware sign-off report](https://documentation.caseware.com/latest/Audit/en/Content/User_Completing_and_Reporting/Completing_and_Reporting/c_Document_SignOff_Report.htm)).

**Implication for Lexical:** engagement status, preparation completeness, review state, and gate effect must remain separate dimensions. A single generic completion percentage would hide the distinction that matters to reviewers.

### Bulk actions are narrow, previewable, and permissioned

Xero allows bulk assignment, state, priority, start-date, and due-date changes from a filtered job list, while QuickBooks' reclassification tool applies one reviewed destination to selected transactions and documents transaction types it cannot change ([Xero Job Manager](https://central.xero.com/s/article/About-the-Job-Manager), [QuickBooks reclassification](https://quickbooks.intuit.com/learn-support/en-uk/help-article/reclassify-transactions/reclassify-move-multiple-transactions-quickbooks/L249lPKyg_GB_en_GB)). Xero job templates pre-populate recurring task structures but remain editable for a particular job ([Xero practice management](https://central.xero.com/s/article/Get-started-with-Practice-Manager)).

**Implication for Lexical:** year-end bulk work should create or assign engagements using a preview and per-row eligibility checks. It should never bulk-edit financial figures or copy a prior trial balance.

### Safe assistance exposes confidence and preserves the decision

QuickBooks groups only its highest-confidence AI suggestions as “Ready to post,” displays review signals describing the evidence strength, and still lets the user review, edit, and post ([QuickBooks AI banking](https://quickbooks.intuit.com/learn-support/en-us/help-article/matching-rules/learn-updates-new-ai-powered-banking-page/L0hR7A9Zf_US_en_US)). Xero's JAX automatically reconciles only high-confidence items; lower-confidence items remain suggestions for manual review ([Xero JAX reconciliation](https://central.xero.com/s/article/About-auto-bank-reconciliation-powered-by-JAX)). Xero bank rules are user-defined and can be applied, edited, or ignored ([Xero bank rules](https://central.xero.com/s/article/About-bank-rules)).

NIST's AI Risk Management Framework calls for documented knowledge limits, defined roles for human-AI oversight, contextual interpretation of model output, and continuous measurement of validity and reliability ([NIST AI RMF Core](https://airc.nist.gov/airmf-resources/airmf/5-sec-core/)).

**Implication for Lexical:** confidence is a routing signal, not authority. In a financial-statement product, even a high-confidence suggestion should remain a proposal until an authorised accountant accepts it.

### Saving and notifications need explicit state, not optimism

Google's encrypted editor exposes `Waiting to save`, `Saving`, and `Saved` states; when edits conflict, it prevents continued editing of the stale version and offers refresh or compare while preserving the user's work ([Google encrypted-file save states](https://support.google.com/docs/answer/10519333), [Google conflict handling](https://support.google.com/docs/answer/10519035)). This is a useful interaction precedent for browser-held financial drafts even though Lexical should implement its own server revision protocol.

W3C's alert guidance says an alert should not steal focus, should not disappear before it can be understood, and should not interrupt so frequently that it harms usability. WCAG status-message guidance also warns against making live regions excessively chatty ([WAI alert pattern](https://www.w3.org/WAI/ARIA/apg/patterns/alert/), [WCAG status messages](https://www.w3.org/WAI/WCAG22/Understanding/status-messages)).

**Implication for Lexical:** autosave belongs in a quiet persistent status area. Notifications should be reserved for work that changed owner or requires action.

## Ranked opportunities

The ranking weighs user-load reduction, accounting risk, reuse of existing backend capability, and size of the first release slice.

| Rank | Opportunity | Smallest shippable slice | Measurable acceptance criteria |
| ---: | --- | --- | --- |
| **1** | **Portfolio attention dashboard** | Add one backend-authoritative workload endpoint returning the engagements visible to the current user with client, period, lifecycle state, assigned role, counts by `mapping`, `preparation`, `validation`, `review`, and `finalise`, plus one next-action remediation target. Replace the current metric cards with a dense list and four saved views: **Mine**, **Needs preparation**, **Needs review**, and **Ready to finalise**. | One request populates the list with no per-engagement fetches; a seeded 500-engagement test has constant query count and completes within 1 second in the repository test environment; every row is tenant/assignment scoped; each next action opens the correct engagement and stage; an E2E test proves two clients with different issues never share counts or actions; no technical IDs are rendered. |
| **2** | **Conflict-safe save state before autosave** | Add a monotonically increasing state revision (or equivalent strong ETag) to canonical state. Mutations must include the version they edited. Show a compact persistent status: **Unsaved**, **Saving**, **Saved at …**, **Could not save**, or **Newer changes found**. Preserve explicit Submit, Approve, Return, and Export actions. Once version checks work, autosave note/profile drafts on blur and after a short idle debounce. | Two browser sessions editing the same engagement cannot silently overwrite each other; the stale writer receives 409/412 with the current revision; its unsaved fields remain visible and can be compared or reapplied; successful blur/idle save survives reload; a failed save never displays “Saved”; status changes are announced once through `role=status`, not once per field. |
| **3** | **One canonical exception queue inside an engagement** | Project existing manual-field issues, mapping decisions, import findings, validation blockers/warnings, returned notes, and final blockers into a read-only `TaskItem` response with stable key, plain-language label, gate effect, owner role, source, and existing remediation target. Default to **Needs my action**; retain **All**, **Warnings**, and **Completed this session** filters. Do not persist a second copy of deterministic tasks. | The same underlying issue appears once; all task types have a direct action that lands on and focuses the exact correction control; after correction and refresh, the task disappears or changes state from backend evidence; red is used only for an actual hard block; a keyboard-only E2E journey resolves one source, mapping, note, and finalisation task without returning to the dashboard. |
| **4** | **Source-to-note evidence inspector** | Make mapped balances and note/statement amounts interactive. Open one right-side inspector showing source channel, import time and normalized hash, contributing ledgers and signed balances, classification source/confidence/reason, manual components with actor/time, applicable validation results, and latest output staleness. Add a backend amount-contribution projection only where the existing canonical calculation can prove it. | For every supported derived amount, displayed contributors reconcile exactly to the amount at paise precision; manual amounts are labelled and never presented as imported; changing source data marks affected reviewed content and outputs stale; inspector access is read-only for reviewers and works without retaining the original upload; unsupported lineage says “Lineage not available” rather than inventing a chain. |
| **5** | **Progressive “continue preparation” flow** | On Prepare, default the left index to applicable notes with unresolved manual fields, returned review comments, or reconciliation failures. Open the first owned item. Collapse completed and not-applicable notes under filters; keep **All notes** available. Derived facts are read-only with “Why this was determined”; ask only facts the backend cannot derive. | Initial Prepare view contains one primary working pane and one next action; a completed note leaves the default queue but remains reachable within two actions; no answered entity fact is requested again in the same engagement; setting not applicable requires the backend-defined reason/evidence; no stage is locked merely because a later gate is blocked. |
| **6** | **Anchored reviewer handoffs** | Introduce an append-only review thread scoped to `engagement`, `note`, `section`, `mapping`, or `validation`, with status **Open**, **Answered**, or **Cleared**, assignee, actor, timestamp, and optional exact remediation target. “Return” requires at least one open finding; processor answers at the same scope; reviewer clears it. Keep lifecycle transitions in the existing workflow event log. | A returned item always contains a plain-language reason and opens at the referenced evidence/control; processor responses do not overwrite reviewer text; only the assigned reviewer/admin can clear; a content change after approval invalidates the affected approval and visibly links to the change event; self-review restrictions remain enforced. |
| **7** | **Safe defaults and entity memory** | Reuse accepted exact ledger-name mappings from the same entity, prior-period presentation choices, firm wording templates, and stable entity facts as visible suggestions during roll-forward. Show a preview grouped into **Will carry**, **Needs confirmation**, and **Will not carry**. Never copy current-period balances, current note amounts, or MSME result. | Every carried value displays origin engagement and actor/time where available; the user can reject each suggested group before apply; a rejected mapping is not silently re-applied; copied data remains within the same entity; a post-apply summary lists all changed fields and validations recalculated. |
| **8** | **Keyboard-efficient navigation and accessible tables** | Add a global client/engagement search shortcut only when focus is not in an editable field, plus shortcuts for next/previous unresolved task and a discoverable shortcut dialog. Keep native HTML tables for read-only data; adopt the ARIA grid interaction model only for a genuinely editable mapping grid. Ensure remediation moves focus and announces the destination. | All core flows work with keyboard only and retain visible focus; shortcuts never consume keys inside inputs, textareas, selects, or screen-reader browse mode; automated WCAG checks have no critical violations; all pointer targets meet WCAG 2.2's 24px minimum and the existing 44px mobile rule; an interactive grid, if introduced, supports Arrow, Home/End, Enter/F2, Escape, and a single page tab stop. |
| **9** | **Previewed year-end and assignment bulk actions** | From an explicitly filtered portfolio selection, offer two operations: **Create next-period engagements** from eligible prior engagements and **Assign team**. Show an immutable preview with selected clients, derived dates, prior link, copied/suggested categories, skips, and warnings. Execute each client as its own transaction and return per-row results. | Duplicate client-period engagements are skipped; prior engagement always belongs to the same entity; no source balances or current-period note values are copied; changing assignment cannot preserve an invalid reviewer approval; retries are idempotent; success and failure counts reconcile to the preview selection. |
| **10** | **Actionable notification centre with digest-first delivery** | Add an in-app inbox sourced only from assignment, return/rework, answered finding, ready-for-review, approval, failed background job, and stale-final-output events. Group by engagement and deep-link to the action. Do not send email in the first slice; later offer opt-in immediate reviewer alerts or a daily digest. | Repeated state assembly does not create duplicate notifications; save success, navigation, and every warning do not enter the inbox; unread/read state is user-specific; opening a notification lands on the exact task; screen readers receive one status update without focus theft; no client financial amount appears in an email subject or push payload. |
| **11** | **Human-approved AI suggestions** | Pilot only on currently unclassified or low-confidence ledger mappings. Give the model normalized ledger name/group plus permitted target taxonomy, not raw uploads. Return up to three candidates with confidence band, rationale, evidence used, and “AI suggestion” provenance. An accountant must Accept or choose another mapping; the accepted result flows through the existing reviewer rules. | AI cannot mutate canonical state without a separate explicit acceptance request; no suggestion can clear a blocker, mark a note not applicable, approve, post an adjustment, or generate a final output; model/provider/version, prompt policy version, input hash, candidates, actor decision, and reason are auditable; tenant data is isolated and provider retention is disabled/contractually controlled; timeout or provider failure leaves the deterministic workflow fully usable; a measured pilot must improve median mapping-decision time without lowering reviewer acceptance accuracy before expansion. |

## Accessibility notes for the keyboard slice

W3C recommends native tables for static tabular data and the grid pattern only for truly interactive tabular widgets because a grid requires application-managed focus ([WAI table pattern](https://www.w3.org/WAI/ARIA/apg/patterns/table/), [WAI grid pattern](https://www.w3.org/WAI/ARIA/apg/patterns/grid/)). For Lexical, this means:

- Client, export, workflow-history, and read-only financial tables remain native tables.
- An editable mapping grid may use roving focus and arrow-key navigation, but only after its keyboard model is tested with screen readers.
- Search and task-navigation shortcuts are advertised in a help dialog and never override text editing.
- Remediation navigation must set focus on the field or row that resolves the issue, not merely change the route.
- Status updates use `role=status`; urgent blocking failures may use `role=alert`, but alerts never move focus.

Xero's global search is accessible from most screens with `/`, which is evidence that a single discoverable shortcut can reduce navigation load in an accounting product; Lexical should adopt the behavior only with the input-focus safeguards above ([Xero search](https://central.xero.com/s/article/Search-for-contacts-and-transactions)).

## Safe automation boundary

Automation can be divided into four levels:

| Level | Lexical policy | Examples |
| --- | --- | --- |
| Deterministic derivation | Run automatically in the backend and explain on demand | Totals, applicability from confirmed facts, blocker calculation, staleness hashes, exact prior mapping match |
| Reversible suggestion | Pre-fill visibly; user confirms or edits | Prior-period wording, exact mapping memory, period dates, assignment suggestions |
| Material accounting proposal | Show evidence and require explicit authorised acceptance plus review | Low-confidence mapping suggestion, proposed disclosure wording |
| Authoritative action | Never delegate to AI | Posting/altering source balances, approving notes, overriding blockers, deciding not-applicable without evidence, final export release |

An “AI assistant” chat panel is not a product requirement. If natural-language assistance is later added, it should answer questions from a constrained, cited evidence bundle and return links to the underlying source, calculation, or rule. It should not become another place where users must monitor state.

## Anti-features

The following should be explicitly rejected because they would recreate overload or unsafe automation:

- A dashboard of decorative totals, charts, health scores, or a single opaque completion percentage.
- One cross-client feed containing every warning and completed activity. Default views should show owned exceptions; history remains available on demand.
- A forced linear wizard that prevents users from reaching the place needed to fix a later-stage blocker.
- A generic AI chat box on every screen, unsolicited AI prose, or suggestions without evidence and provenance.
- Automatic acceptance of mappings, applicability, accounting policies, adjustments, overrides, approvals, or exports based solely on model confidence.
- Copying a prior trial balance, current-period note values, MSME result, or approval into the next engagement.
- Bulk actions without explicit selection, eligibility preview, idempotency, permission checks, and per-row outcomes.
- Toasts or emails for every autosave, warning, import row, or background calculation.
- Autosave without version checks, “last write wins,” or clearing local input after a rejected save.
- A second persisted task system duplicating deterministic blockers and note states. Persist only genuinely assigned or conversational work.
- Technical tenant/engagement IDs, internal validation codes, source hashes, or model metadata in the primary workflow. Keep them under evidence/technical details.
- Red/green-only confidence or status signalling; labels and explanations remain mandatory.
- Turning all tables into ARIA grids or adding application-wide shortcuts that conflict with native text editing and assistive technology.
- Nested vertical scroll regions, hidden overflow, or scroll-driven animation in the accounting workbench.
- Retaining raw uploaded source files merely to power search, AI, or lineage. Lineage should use confirmed normalized records and hashes.

## Recommended delivery sequence

### Release A: firm-wide orientation

Ship ranks 1 and 3 together: portfolio attention plus the canonical engagement task projection. This immediately serves practitioners with many different clients and does not require a new accounting model.

Measure:

- Median time from login to opening the first actionable item.
- Percentage of task opens that land directly on the resolving control.
- Number of navigation changes between login and first successful resolution.
- Cross-client isolation and constant-query performance at 50, 200, and 500 engagements.

### Release B: trustworthy editing

Ship rank 2 before expanding autosave. Then ship ranks 4 and 5: evidence inspector and progressive preparation.

Measure:

- Silent overwrites: target zero.
- Failed saves that preserve user input: target 100%.
- Median time to answer “where did this amount come from?” in moderated testing.
- Notes/fields shown before the first necessary action, compared with the current Prepare view.

### Release C: review throughput

Ship ranks 6, 7, and 8: anchored handoffs, visible safe defaults, and keyboard/accessibility improvements.

Measure:

- Median reviewer return-to-processor resolution time.
- Percentage of returned findings reopened because the requested correction was ambiguous.
- Acceptance/rejection rate of each default category.
- Keyboard-only completion rate for mapping, note correction, review return, and finalisation.

### Release D: practice-scale operations

Ship ranks 9 and 10 only after the portfolio/task model is stable. Add rank 11 as an opt-in measured pilot, not a default workflow.

Measure:

- Bulk operation rows previewed, succeeded, skipped, and failed; totals must always reconcile.
- Notifications opened into a completed action versus dismissed without action.
- AI suggestion acceptance by confidence band, reviewer reversal rate, time saved per decision, and provider failure fallback rate.

## Decision

Proceed with the portfolio attention dashboard, conflict-safe saving, and canonical exception projection. They have the highest user-load reduction, reuse current domain truth, and establish the foundation required for reviewer handoffs, notification deduplication, safe bulk work, and auditable AI.

Do not start with a visual dashboard redesign, a generic task-management subsystem, or AI. Those would add new surfaces before Lexical has exposed the authoritative state it already computes.
