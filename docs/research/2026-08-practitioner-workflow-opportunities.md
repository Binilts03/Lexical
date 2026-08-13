# Practitioner workflow opportunities for Lexical

**Research date:** 13 August 2026  
**Audience:** Product and engineering  
**Scope:** Indian CA firms preparing annual financial statements for non-corporate entities (NCEs) and LLPs. This report stays inside Lexical's financial-statement-preparation boundary; it does not propose ERP, bookkeeping, tax, GST, payroll, statutory-filing, or audit-report generation features.

## Executive recommendation

Lexical's next release should not add more fields to the active engagement screen. Its largest gap is portfolio control: a firm with many clients cannot see, triage, assign, or follow up all engagements from one backend-authoritative queue. The second gap is riskier: the system needs an explicit service-context and reporting-framework decision before it can safely decide which sign-off, evidence, format, deadline, and UDIN prompts apply.

The recommended order is:

1. Add a firm-wide portfolio queue plus service-context/framework eligibility gate.
2. Strengthen existing review with version-bound sign-offs and stale-approval invalidation.
3. Expose an explainable roll-forward/comparative change set.
4. Add evidence references and structured information requests without turning Lexical into a document repository.
5. Add engagement milestones, release dossiers, and governed firm templates.

Only the underlying financial-reporting requirements are mandatory. Portfolio dashboards, queues, reminders, collaboration UX, and product-level four-eyes controls are implementation choices unless a separate audit, assurance, review, or related-services engagement makes professional standards applicable.

## Current Lexical baseline and observed gaps

This assessment is gap-based against the current repository rather than a generic feature list.

Lexical already has:

- permanent client entities with multiple annual engagements;
- assigned processor and reviewer roles;
- an engagement workflow (`DRAFT -> IN_REVIEW -> APPROVED -> EXPORTED`) and append-only workflow events;
- note- and section-level submit/approve/return actions;
- immutable normalized source revisions, classification review, blockers, and export hashes;
- prior-engagement selection, roll-forward preview/application, and comparative-source review;
- final signing fields, UDIN capture, export gating, and reopen-for-correction;
- backend authority for tenant, engagement, preparation, validation, approval, and export state.

The main gaps are:

- the Dashboard reports counts and the currently selected engagement, not a cross-client work queue;
- engagement rows lack target dates, ageing, last activity, unresolved-blocker counts, and a concise next action;
- the legal constitution exists, but there is no durable, reviewable service-context/applicability assessment explaining why the NCE or LLP framework applies;
- workflow events are engagement-level history, not version-bound prepared/reviewed sign-offs on a specific source, note, or output state;
- there is no first-class evidence-reference or structured client-information-request model;
- roll-forward logic is extensive, but the user does not get one persistent carry-forward decision ledger showing what was copied, reset, changed, or needs reconfirmation;
- firm templates are mutable text values without versions, approvals, or effective dates;
- no backend compliance-milestone model distinguishes internal delivery targets from external statutory dates.

## What is actually mandatory

### Financial-reporting requirements

The latest ICAI applicability announcement phases the NCE and LLP Guidance Notes as follows: periods beginning on or after 1 April 2025 for entities whose turnover exceeds ₹5 crore, and periods beginning on or after 1 April 2026 for all entities. This is now a portfolio-wide applicability rule, not an optional format preference. [ICAI applicability announcement, 31 March 2026](https://www.icai.org/post/23950)

The NCE Guidance Note does **not** cover LLPs, and it does not displace a format specifically prescribed by a statute, regulator, or other authority. ICAI publishes a separate LLP Guidance Note. Lexical therefore needs a framework-eligibility decision, not a single format with terminology substitutions. [ICAI Guidance Note directory](https://www.icai.org/post/guidance-notes), [NCE Guidance Note, scope and objective](https://resource.cdn.icai.org/75516asb61093-a.pdf), [LLP Guidance Note](https://resource.cdn.icai.org/75517asb61093-b.pdf)

For NCE statements, face items must cross-reference related notes; the presentation should balance excessive detail against over-aggregation; the selected rounding unit must be used uniformly; and, except for the first financial statements after incorporation, immediately preceding-period comparatives are required for every item shown, including notes. [NCE Guidance Note, general instructions](https://resource.cdn.icai.org/75516asb61093-a.pdf)

The ICAI FAQ confirms that comparative figures must use the prescribed format, permits omission of a line only when both current and previous values are nil and true and fair presentation is unaffected, and allows additional or substituted line items when relevant. [ICAI FAQ on the NCE Guidance Note, questions 7–9](https://resource.cdn.icai.org/86963asb-aps1419-faq-gn-of-fs-of-nces.pdf)

MSME classification and transition evidence must be durable. ICAI's current criteria use five conditions, including preceding-year turnover and maximum borrowings. An MSME taking exemptions must disclose its status; loss of MSME status triggers current-period application plus transition disclosures; a Large-to-MSME entity must remain MSME for two consecutive years before using relaxations; and selective exemptions must be disclosed. [ICAI FAQ on the NCE Guidance Note, question 10 and additional requirements](https://resource.cdn.icai.org/86963asb-aps1419-faq-gn-of-fs-of-nces.pdf)

For an LLP, section 34 of the LLP Act requires preparation of the Statement of Account and Solvency within six months after financial-year end and signature by designated partners; section 35 requires the annual return within 60 days after year end. Lexical should track these as external milestones when the client is an LLP, but must not imply that it files either form. [Limited Liability Partnership Act, 2008, sections 34–35](https://www.indiacode.nic.in/bitstream/123456789/2023/1/A2009-06.pdf), [MCA LLP Form 11 instruction kit](https://www.mca.gov.in/content/dam/mca-aem-forms/instructionkits/InstructionKit_LLPFormNo%2011.pdf)

### Conditional professional obligations

Preparation of the statements is management's responsibility; an auditor examines compliance while performing an attest function. Lexical must not label every preparation engagement as an audit or imply assurance merely because CA details are present. [NCE Guidance Note, compliance with Accounting Standards and audit](https://resource.cdn.icai.org/75516asb61093-a.pdf)

If Lexical is used as part of an audit file, SA 230 requires timely documentation sufficient for an experienced auditor to understand the work, evidence, significant matters, conclusions, preparer/reviewer identity, and timing. Final audit-file assembly is ordinarily completed within 60 days after the auditor's report, and the amended retention period is ordinarily no shorter than seven years. Those are audit-file requirements, not blanket requirements for every Lexical engagement. [ICAI SA 230](https://kb.icai.org/pdfs/PDFFile5b3b4ec0607a15.03386623.pdf), [ICAI amendment to SA 230 retention](https://www.icai.org/post/announcement-on-amendment-to-sa-230-retention-period-for-engagement-documentation-working-papers-28-05-2010)

ICAI deferred mandatory SQM 1 and SQM 2 on 31 March 2026; SQC 1 continues until a further announcement. Lexical should therefore version professional-rule content and not hard-code SQM 1/SQM 2 as presently mandatory. [ICAI announcement on SQM 1/SQM 2 deferral](https://www.icai.org/post/announcement-on-deferment-of-effective-date-of-sqm-1-and-sqm-2)

UDIN is mandatory for documents covered by ICAI's phased attest/certification mandate, not for an unsigned internal draft. The current sixth-edition FAQ also retains the 60-day generation window while warning that a regulator may require it sooner. Lexical should prompt and validate UDIN based on the service/output context and signing date; it should not generate or fabricate one. [ICAI FAQs on UDIN, sixth edition, January 2026](https://resource.cdn.icai.org/90857faqudin2026.pdf)

## Ranked opportunities

Ratings use **Value** for practitioner benefit, **Risk** for regulatory/professional exposure if the capability is absent, and **Complexity** for implementation effort within the current architecture.

| Rank | Opportunity | Requirement status | Value | Risk | Complexity | Backend-authoritative data needed |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Firm-wide portfolio control tower | Optional product capability | Very high | Medium | Medium | computed next action, stage, target date, overdue state, blocker/review counts, last activity, assignees, framework, period, source freshness |
| 2 | Service-context and reporting-framework eligibility gate | Mandatory facts; product gate is implementation | High | High | Medium | service context, framework, applicability phase, turnover basis, exclusion answers, decision reason/source/version, assessor and timestamp |
| 3 | Version-bound preparation/review sign-offs | Conditional professional requirement; strong product control | High | High | Medium | target type/id, content hash/version, prepared/reviewed role and user, timestamp, dependency, invalidation event/reason |
| 4 | Explainable roll-forward and comparative change control | Comparatives mandatory; workflow is implementation | Very high | High | Medium | prior/current links, field-level carry/reset/reconfirm decisions, old/new hashes, decision owner, evidence expiry, completion status |
| 5 | Evidence-reference spine | Conditional for audit/assurance use; optional for preparation-only | High | High | Medium | target reference, evidence type, external locator or generated artifact, hash, period, provenance, obtained/reviewed metadata, retention class |
| 6 | Structured information-request and resolution queue | Optional product capability | High | Low | Medium | request, target note/field, owner, client contact, due date, status, response summary, acceptance/rejection, linked evidence reference |
| 7 | Rule-aware engagement milestones | LLP dates mandatory; other targets may be internal | High | Medium | Medium | rule source/version, trigger date, computed date, override reason, responsibility, status, evidence of completion |
| 8 | Immutable release dossier and controlled reopen | Conditional retention; product integrity control | High | High | Medium | released-state hash, source/export manifests, approvals, signing facts, UDIN, release timestamp, retention date, reopen/supersession link |
| 9 | Governed firm templates and disclosure-policy versions | Optional product capability | Medium | Medium | Medium | template version, effective period, constitution/framework applicability, author, approver, status, change reason, engagements using it |

## Opportunity detail

### 1. Firm-wide portfolio control tower

This is the largest day-to-day gap for a practitioner with many unlike clients. Replace the count-only dashboard with one queryable portfolio table backed by a server-computed projection. Default views should be `My work`, `Awaiting client`, `Ready for review`, `Returned`, `Blocked`, `Due soon`, and `Overdue`. Each row should answer only five questions: client/period, owner, present stage, next required action, and target date.

The backend should derive `next_action_code` from authoritative state; the browser must not infer it from scattered fields. Drill-down should open the exact source, note, validation, or finalisation target. Firm admins need the whole tenant; processors and reviewers need assigned work only.

A mature working-paper pattern is to synchronize engagement metadata and due dates into dashboards and use completion status for at-a-glance progression. This is evidence of a useful workflow pattern, not a compliance authority. [Caseware Cloud integration documentation](https://documentation.caseware.com/2019/WorkingPapers/zh/Content/Setup/Environments-Configuration/CaseWare-Cloud/Cloud-Integration.htm), [Caseware workflow-panel documentation](https://documentation.caseware.com/latest/Audit/en_us/Content/User_Client_File_Setup/c_Work_Flow_Panel_Work_Flow_Panel.htm)

**Smallest useful release:** portfolio endpoint, filters, row-level next action, target date, and overdue calculation. Avoid calendars, Gantt charts, utilization accounting, or billing in the first release.

### 2. Service context and reporting-framework eligibility

Add a short, reviewable setup decision before source import:

- service context: management preparation, compilation/related service, or preparation supporting a separate audit;
- constitution and framework candidate: NCE or LLP;
- statutory/regulatory/special-purpose format exclusion;
- reporting period and turnover applicability phase;
- whether CA signing/attestation and UDIN are expected;
- decision source, version, rationale, assessor, and review state.

The result must drive the output schema, language, required signatories, deadlines, disclosures, and professional prompts. It must not expose a free-form “pick a format” switch. If an excluded format applies, stop with a clear reason rather than generating an almost-right statement.

**Acceptance test:** the same firm can concurrently hold a partnership NCE, an LLP, and an excluded entity without sharing framework decisions or output terminology.

### 3. Version-bound preparation and review sign-offs

The present note workflow records statuses and events, but a durable sign-off should identify exactly what was reviewed. Add prepared-by/reviewed-by records for source confirmation, classifications, each applicable note or review bundle, comparatives, and final release. Bind each sign-off to a canonical content hash. A later material change should preserve the old sign-off, mark it stale, identify the invalidating event, and return only affected areas to review.

Do not add more reviewer buttons to every page. Provide one reviewer queue ordered by unresolved/high-risk deltas, with the ability to inspect the changed fields and underlying evidence.

Role-dependent sign-offs, post-sign-off change flags, and read-only states are established workflow patterns in commercial working-paper software. They support this recommendation but do not make Lexical's exact implementation mandatory. [Caseware role and sign-off documentation](https://documentation.caseware.com/2023/WorkingPapers/nl/Content/Engagements/Review-Signoff/Roles/About-Roles.htm), [Caseware role options](https://documentation.caseware.com/2023/WorkingPapers/en/Content/Setup/Environments-Configuration/Interface/Options.htm)

### 4. Explainable roll-forward and comparative control

Keep the current preview/apply engine, but persist an accountant-readable decision ledger:

- copied unchanged;
- copied but requires current-year confirmation;
- reset because it is period-specific;
- not copied because source evidence cannot carry forward;
- changed by current source;
- missing current-year support;
- comparative re-presented or manually amended.

The roll-forward preview should summarise deltas by note and risk, not display the full prior engagement again. Current-year source evidence must never be implied by a prior-year sign-off. The current backend already strips current-source evidence and reopens prior-year mappings for review; surface and persist those decisions instead of inventing a second roll-forward engine.

**Acceptance test:** every current comparative number can be traced either to an approved prior engagement, an independently reviewed comparative source version, or an explicitly approved amendment.

### 5. Evidence-reference spine, not a document repository

Create references that can attach to a ledger mapping, note row, disclosure decision, validation override, signing fact, or review comment. A reference may point to a generated Lexical artifact or an external firm-controlled document system and should store a safe label, type, period, immutable digest when available, provenance, and preparer/reviewer metadata.

Preserve the architecture rule that uploaded source bytes are ephemeral. Do not silently turn Lexical into an audit-file or general file-storage system. If external URLs are supported, allowlisted schemes, tenant isolation, access logging, and expiring provider links are required. A later dedicated evidence store should be a separate security and retention decision.

Annotations and cross-references from a financial statement item to supporting material are a proven working-paper pattern. [Caseware annotation and document-reference documentation](https://documentation.caseware.com/2022/WorkingPapers/en/Content/Engagements/Review-Signoff/Annotation/About-Annotation.htm)

### 6. Structured information requests and collaboration

Convert free-form “please provide” comments into a small request object linked to a note, field, or blocker. Required states are `OPEN`, `RESPONDED`, `ACCEPTED`, `DECLINED`, and `CANCELLED`; retain actor and timestamp history. Start with an internal queue and exportable request list. A client portal, messaging inbox, and stored attachments are separate later decisions.

Accepted responses should resolve a request only; they must not directly overwrite canonical financial data. A processor applies the information, and normal validation/review rules continue.

Secure queries with status tracking, client responses, and explicit accept/decline are an established workflow pattern. [Caseware Queries workflow documentation](https://documentation.caseware.com/2019/WorkingPapers/zh/Content/Setup/Environments-Configuration/CaseWare-Cloud/Work-Queries.htm)

### 7. Rule-aware engagement milestones

Maintain two visibly different date classes:

- **External statutory/professional milestone:** calculated from a versioned rule, such as the LLP preparation and annual-return dates or a conditional UDIN deadline.
- **Firm target:** a user-set delivery, review, or client-information date.

Every calculated date should retain its rule source, version, trigger facts, and manual-override reason. Lexical should show “tracking only—filing occurs outside Lexical” for MCA and other external dates. Do not add GST, income-tax, payroll, or general secretarial calendars.

### 8. Immutable release dossier and controlled reopen

The existing hashes and reopen transition are a strong base. Package them into a release dossier visible to the practitioner: exact source revision, classification version, canonical-state hash, validation result, sign-offs, final export hashes, signing facts, UDIN if applicable, and supersession history. A reopen should create a new working version while preserving the released dossier.

Where the engagement is used as an audit file, support policy-driven assembly and retention metadata consistent with SA 230/SQC 1. For preparation-only engagements, use the firm's declared retention policy rather than presenting seven years as universally mandatory.

### 9. Governed firm templates

Replace mutable tenant-wide text blobs with effective-dated versions. A template change should not silently change an in-progress or released engagement. New engagements select the applicable approved version by framework, constitution, period, and policy election; adopting a later version requires an explicit preview and decision.

This is also the correct mechanism for future ICAI changes: update versioned rule/template packs and show affected engagements in the portfolio queue rather than adding another global setting.

## Delivery sequence

### Release A — portfolio and applicability

- service-context/framework assessment;
- backend portfolio projection and role-scoped filters;
- target dates, ageing, next action, and blocker/review counts;
- ICAI applicability-phase and LLP milestone rules with source/version metadata.

### Release B — review integrity

- content-version hashes for review targets;
- prepared/reviewed sign-offs and dependency checks;
- stale-sign-off invalidation and delta reviewer queue;
- release dossier assembled from existing source/state/export hashes.

### Release C — continuity and collaboration

- persistent roll-forward decision ledger;
- evidence references without uploaded-file retention;
- structured requests and internal/client-facing status views;
- governed firm-template versions.

Each release should keep the current progressive-disclosure UX: backend state decides what matters, and the user sees only their queue, next action, exceptions, and the evidence needed for that decision.

## Explicit non-goals

- ERP posting, journal entry, bookkeeping, or reconciliation workspace;
- tax computation, GST, payroll, or statutory return filing;
- generation of audit, compilation, or tax-audit reports;
- automatic UDIN generation;
- a general-purpose CRM, practice billing, timesheet, or document-management system;
- retaining raw ERP uploads by accident;
- generic AI-generated accounting conclusions without deterministic rule provenance and accountant approval.

## Decision summary

The strongest product direction is **portfolio-first, exception-led financial-statement preparation**. Lexical should become much better at telling each practitioner which engagement needs attention, why, by when, and what changed—while keeping the existing backend authoritative and the frontend calm. The product should not expand sideways into ERP, filing, tax, or a full audit platform.
