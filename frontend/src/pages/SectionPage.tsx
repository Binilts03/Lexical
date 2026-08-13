import { useEffect, useState } from "react";
import type { BillingPlanCode, BillingStatusResponse, Blocker, ClassificationMapping, ClassificationOverridePayload, EngagementState, EntityResponse, ImportIssue, ReviewFinding, UserResponse } from "../api/types";
import type { ClientEngagement, Stage } from "../workflow/model";
import { constitutionOptions, periodLabel } from "../workflow/model";
import type { manualFieldIssues } from "../workflow/notes";
import type { AppSection } from "../routes";
import { humanize } from "../workflow/format";

export type BackendStatus = "checking" | "online" | "offline";
type TextAreaValueEvent = { currentTarget: { value: string } };

interface SectionPageProps {
  activeClient: ClientEngagement | null;
  canManageClients: boolean;
  activeSection: AppSection;
  archivedClients: ClientEngagement[];
  billing: BillingStatusResponse | null;
  busy: boolean;
  clients: ClientEngagement[];
  entities: EntityResponse[];
  canPrepare: boolean;
  canReview: boolean;
  manualIssues: ReturnType<typeof manualFieldIssues>;
  onApproveClassification: (ledgerId: string, reason: string) => Promise<void>;
  onArchiveEngagement: (engagementId: string) => Promise<void>;
  onRestoreEngagement: (engagementId: string) => Promise<void>;
  onCreateTeamUser: (payload: { email: string; name: string; password?: string; role: "processor" | "reviewer" }) => Promise<void>;
  onCreateEntity: (payload: { address?: string; constitution: string; name: string; nature_of_business?: string; pan?: string }) => Promise<boolean>;
  onOpenManualIssue: (noteKey?: string, field?: string, focus?: string) => void;
  onOpenSection: (section: AppSection) => void;
  onOpenWorkflow: (stage: Stage) => void;
  onOpenEntityEngagement: (entity: EntityResponse) => void;
  onOverrideClassification: (ledgerId: string, payload: ClassificationOverridePayload) => Promise<void>;
  onOverrideValidation: (code: string, reason: string) => Promise<void>;
  onSaveFirmTemplates: (templates: Record<string, string>) => Promise<void>;
  onStartPayment: (plan: BillingPlanCode) => Promise<void>;
  onSelectClient: (engagementId: string) => void;
  onUpdateAssignment: (engagementId: string, processorId: string | null, reviewerId: string | null) => Promise<void>;
  onUpdateEntity: (entityId: string, payload: Partial<Pick<EntityResponse, "name" | "constitution" | "nature_of_business" | "pan" | "address" | "is_active">>) => Promise<void>;
  onUpdateTeamUser: (userId: string, payload: { name?: string; role?: string; is_active?: boolean }) => Promise<void>;
  reviewPointCount: number;
  state: EngagementState | null;
  users: UserResponse[];
}

export function SectionPage({
  activeClient,
  canManageClients,
  activeSection,
  archivedClients,
  billing,
  busy,
  clients,
  entities,
  canPrepare,
  canReview,
  manualIssues,
  onApproveClassification,
  onArchiveEngagement,
  onRestoreEngagement,
  onCreateTeamUser,
  onCreateEntity,
  onOpenManualIssue,
  onOpenSection,
  onOpenWorkflow,
  onOpenEntityEngagement,
  onOverrideClassification,
  onOverrideValidation,
  onSaveFirmTemplates,
  onStartPayment,
  onSelectClient,
  onUpdateAssignment,
  onUpdateEntity,
  onUpdateTeamUser,
  reviewPointCount,
  state,
  users,
}: SectionPageProps) {
  const [classificationForms, setClassificationForms] = useState<Record<string, { icaiNote: string; reason: string; subclassification: string }>>({});
  const [mappingQuery, setMappingQuery] = useState("");
  const [mappingView, setMappingView] = useState<"decisions" | "all">("decisions");
  const [firmTemplates, setFirmTemplates] = useState<Record<string, string>>(state?.firm_templates ?? {});
  const [validationOverride, setValidationOverride] = useState({ code: "", reason: "" });
  const [teamDraft, setTeamDraft] = useState({ email: "", name: "", password: "", role: "processor" as "processor" | "reviewer" });

  useEffect(() => {
    setFirmTemplates(state?.firm_templates ?? {});
  }, [state?.firm_templates]);

  const updateFirmTemplate = (key: string, value: string) => {
    setFirmTemplates((current) => ({ ...current, [key]: value }));
  };

  if (activeSection === "dashboard") {
    return (
      <section className="section-page" aria-label="Dashboard">
        <PageTitle title="Dashboard" description="Current firm workload from the engine state." />
        <div className="section-grid">
          <FactCard label="Clients" value={String(entities.filter((entity) => entity.is_active !== false).length)} />
          <FactCard label="Engagements" value={String(clients.length)} />
          {activeClient ? <FactCard label="Active engagement" value={activeClient.clientName} /> : null}
          {activeClient ? <FactCard label="Workflow status" value={statusLabel(state?.workflow?.status ?? state?.meta.status)} /> : null}
        </div>
        {!activeClient ? (
          <div className="panel empty-workspace">
            <h3>{canManageClients ? "Start with your first client" : "No engagement assigned"}</h3>
            <p className="muted">{canManageClients ? "Add the legal entity first. Reporting periods and source data are created only when you start an engagement for that client." : "Ask your firm administrator to assign an engagement when it is ready for you."}</p>
            {canManageClients ? <button className="primary" onClick={() => onOpenSection("clients")} type="button">Add first client</button> : null}
          </div>
        ) : (
          <div className="panel">
            <h3>Action queue</h3>
            <p className="muted">Each item opens the page and input needed to resolve it.</p>
            <div className="dashboard-action-list">
              {manualIssues.slice(0, 8).map((issue) => <button key={issue.code} onClick={() => onOpenManualIssue(issue.noteKey, issue.field)} type="button"><span>{issue.message}</span><strong>Enter information</strong></button>)}
              {reviewPointCount ? <button onClick={() => onOpenSection("validation")} type="button"><span>{reviewPointCount} validation check{reviewPointCount === 1 ? "" : "s"} need attention.</span><strong>Review checks</strong></button> : null}
              {!state?.source_data.trial_balance_summary.ledger_count ? <button onClick={() => onOpenWorkflow("Data Ingestion")} type="button"><span>No source balances have been imported.</span><strong>Import balances</strong></button> : null}
              {!manualIssues.length && !reviewPointCount && state?.source_data.trial_balance_summary.ledger_count ? <p className="empty-state">No immediate actions. Continue to Review when preparation is complete.</p> : null}
            </div>
          </div>
        )}
      </section>
    );
  }

  if (activeSection === "clients") {
    return (
      <section className="section-page" aria-label="Clients">
        <PageTitle title="Clients" description="Maintain legal entity details, reporting periods, and accountable team assignments." />
        <ClientManagement
          busy={busy}
          canManageClients={canManageClients}
          archivedClients={archivedClients}
          clients={clients}
          entities={entities}
          onCreateEntity={onCreateEntity}
          onArchiveEngagement={onArchiveEngagement}
          onRestoreEngagement={onRestoreEngagement}
          onOpenEntityEngagement={onOpenEntityEngagement}
          onSelectClient={onSelectClient}
          onUpdateAssignment={onUpdateAssignment}
          onUpdateEntity={onUpdateEntity}
          users={users}
        />
      </section>
    );
  }

  if (activeSection === "mapping") {
    const mappings = state?.classification.mappings ?? [];
    const decisionCount = mappings.filter((item) => item.requires_review || !item.confirmed).length;
    const visibleMappings = mappings.filter((item) => {
      const matchesView = mappingView === "all" || item.requires_review || !item.confirmed;
      const matchesQuery = !mappingQuery.trim() || `${item.ledger_name} ${item.icai_note}`.toLowerCase().includes(mappingQuery.trim().toLowerCase());
      return matchesView && matchesQuery;
    });
    return (
      <section className="section-page" aria-label="Ledger mapping">
        <PageTitle title="Ledger mapping" description={`${mappings.length} imported ledger${mappings.length === 1 ? "" : "s"}. ${decisionCount} need${decisionCount === 1 ? "s" : ""} a decision. Select any row to correct an incorrect mapping.`} />
        <div className="mapping-toolbar">
          <div className="mapping-view-switch" aria-label="Mapping view">
            <button aria-pressed={mappingView === "decisions"} onClick={() => setMappingView("decisions")} type="button">Needs decision <span>{decisionCount}</span></button>
            <button aria-pressed={mappingView === "all"} onClick={() => setMappingView("all")} type="button">All ledgers <span>{mappings.length}</span></button>
          </div>
          <label className="field"><span className="sr-only">Search ledger mappings</span><input aria-label="Search ledger mappings" onChange={(event: { target: { value: string } }) => setMappingQuery(event.target.value)} placeholder="Search ledger or note" type="search" value={mappingQuery} /></label>
        </div>
        <ClassificationReviewPanel
          canPrepare={canPrepare}
          canReview={canReview}
          forms={classificationForms}
          items={visibleMappings}
          onApprove={onApproveClassification}
          onChangeForm={(ledgerId, form) => setClassificationForms((current) => ({ ...current, [ledgerId]: { ...current[ledgerId], ...form } }))}
          onOverride={onOverrideClassification}
        />
      </section>
    );
  }

  if (activeSection === "validation") {
    const reviewFindings = state?.validations.review_findings ?? [];
    const blockers = state?.validations.hard_blockers ?? [];
    const warnings = state?.validations.warnings ?? [];
    const openIssue = (item: Blocker | ImportIssue) => {
      const target = item.remediation;
      if (!target) return onOpenWorkflow("Data Ingestion");
      if (target.surface === "MAPPING") return onOpenSection("mapping");
      if (target.surface === "SOURCES") return onOpenWorkflow("Data Ingestion");
      if (target.surface === "FINALISE") return onOpenWorkflow("Approval & Final");
      return onOpenManualIssue(target.note_key, target.field_key, target.focus);
    };
    return (
      <section className="section-page" aria-label="Validation">
        <PageTitle title="Validation" description="A read-only quality gate. It checks the imported balances, mappings, required disclosures, and approval state; it never changes your figures." />
        <div className="validation-guide" aria-label="Validation result meanings">
          <FactCard label="Hard blocks" value={`${blockers.length} must be fixed`} tone={blockers.length ? "danger" : "ok"} />
          <FactCard label="Warnings" value={`${warnings.length} need judgement`} />
          <FactCard label="Draft output" value={state?.export.ready_for_draft ? "Ready" : "Not ready"} tone={state?.export.ready_for_draft ? "ok" : "danger"} />
          <FactCard label="Final output" value={state?.export.ready_for_final ? "Ready" : "Not ready"} tone={state?.export.ready_for_final ? "ok" : "danger"} />
        </div>
        <div className="panel validation-explainer">
          <p><strong>Hard block:</strong> a correctness or completeness failure that prevents the affected draft, review, approval, or final output.</p>
          <p><strong>Warning:</strong> a matter requiring accountant judgement. It remains visible but only blocks when the governing validation rule says it must.</p>
        </div>
        <ValidationActionList blockers={blockers} warnings={warnings} onOpen={openIssue} />
        <ReviewFindingsPanel items={reviewFindings} />
        {(state?.validations.override_policy.allowed_codes.length ?? 0) > 0 ? <details className="panel validation-override">
          <summary>Document an allowed professional override</summary>
          <p className="muted">Only policy-listed judgement matters can be overridden. Source integrity, balancing, and other non-overridable categories remain hard blocks.</p>
          <div className="field-grid"><label className="field"><span>Validation code</span><select value={validationOverride.code} onChange={(event: { target: { value: string } }) => setValidationOverride((current) => ({ ...current, code: event.target.value }))}><option value="">Select allowed code</option>{(state?.validations.override_policy.allowed_codes ?? []).map((code) => <option key={code} value={code}>{humanize(code)}</option>)}</select></label><label className="field"><span>Accountant rationale</span><textarea value={validationOverride.reason} onChange={(event: TextAreaValueEvent) => setValidationOverride((current) => ({ ...current, reason: event.currentTarget.value }))} /></label></div>
          <button className="primary" disabled={busy || !validationOverride.code || !validationOverride.reason.trim()} onClick={() => void onOverrideValidation(validationOverride.code, validationOverride.reason.trim()).then(() => setValidationOverride({ code: "", reason: "" }))} type="button">Record override</button>
        </details> : null}
      </section>
    );
  }

  return (
    <section className="section-page" aria-label="Settings">
      <PageTitle title="Settings" description="Manage your firm, team, subscription, and output preferences." />
      <div className="panel">
        <dl className="detail-list">
          <div><dt>Selected client</dt><dd>{activeClient?.clientName ?? "None selected"}</dd></div>
        </dl>
      </div>
      <div className="panel">
        <h3>Lexical subscription</h3>
        <dl className="detail-list">
          <div><dt>Status</dt><dd>{billing ? humanize(billing.subscription_status) : "Loading"}</dd></div>
          <div><dt>Access through</dt><dd>{billing?.subscription_ends_at ? new Date(billing.subscription_ends_at).toLocaleDateString("en-IN", { day: "2-digit", month: "2-digit", year: "numeric" }) : "Trial period"}</dd></div>
        </dl>
        {!billing?.enabled ? <p className="muted">Razorpay billing is not configured for this deployment.</p> : null}
        <div className="action-row">
          {billing?.plans.map((plan) => (
            <button disabled={busy || !billing.can_purchase} key={plan.code} onClick={() => void onStartPayment(plan.code)} type="button">
              Pay {formatCurrency(plan.amount, plan.currency)} · {plan.label}
            </button>
          ))}
        </div>
        {billing?.enabled && !billing.can_purchase ? <p className="muted">Only the firm administrator can purchase or renew the subscription.</p> : null}
      </div>
      <div className="panel">
        <h3>Team access</h3>
        <p className="muted">Processors prepare engagements; reviewers perform independent review. Firm administrators manage assignments and access.</p>
        <div className="field-grid">
          <label className="field"><span>Name</span><input value={teamDraft.name} onChange={(event: { target: { value: string } }) => setTeamDraft((current) => ({ ...current, name: event.target.value }))} /></label>
          <label className="field"><span>Email</span><input type="email" value={teamDraft.email} onChange={(event: { target: { value: string } }) => setTeamDraft((current) => ({ ...current, email: event.target.value }))} /></label>
          <label className="field"><span>Temporary password</span><input minLength={12} type="password" value={teamDraft.password} onChange={(event: { target: { value: string } }) => setTeamDraft((current) => ({ ...current, password: event.target.value }))} /></label>
          <label className="field"><span>Role</span><select value={teamDraft.role} onChange={(event: { target: { value: "processor" | "reviewer" } }) => setTeamDraft((current) => ({ ...current, role: event.target.value }))}><option value="processor">Processor</option><option value="reviewer">Reviewer</option></select></label>
        </div>
        <button className="primary" disabled={busy || !teamDraft.name.trim() || !teamDraft.email.trim() || teamDraft.password.length < 12} onClick={() => void onCreateTeamUser({ ...teamDraft }).then(() => setTeamDraft({ email: "", name: "", password: "", role: "processor" }))} type="button">Add team member</button>
        <table className="compact-table" aria-label="Firm team members">
          <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Access</th></tr></thead>
          <tbody>{users.map((user) => <tr key={user.user_id}><td>{user.name}</td><td>{user.email}</td><td>{humanize(user.role)}</td><td><button disabled={busy || (user.is_active && user.role === "firm_admin")} onClick={() => void onUpdateTeamUser(user.user_id, { is_active: !user.is_active })} type="button">{user.is_active ? "Deactivate" : "Restore"}</button></td></tr>)}</tbody>
        </table>
      </div>
      <div className="panel">
        <h3>Firm Templates</h3>
        <div className="field-grid">
          <label className="field">
            <span>Accounting policies</span>
            <textarea value={firmTemplates.accounting_policies ?? ""} onChange={(event: TextAreaValueEvent) => updateFirmTemplate("accounting_policies", event.currentTarget.value)} />
          </label>
          <label className="field">
            <span>Note wording</span>
            <textarea value={firmTemplates.note_wording ?? ""} onChange={(event: TextAreaValueEvent) => updateFirmTemplate("note_wording", event.currentTarget.value)} />
          </label>
          <label className="field">
            <span>Footer/signature block</span>
            <textarea value={firmTemplates.footer_signature_block ?? ""} onChange={(event: TextAreaValueEvent) => updateFirmTemplate("footer_signature_block", event.currentTarget.value)} />
          </label>
          <label className="field">
            <span>Grouping preferences</span>
            <textarea value={firmTemplates.grouping_preferences ?? ""} onChange={(event: TextAreaValueEvent) => updateFirmTemplate("grouping_preferences", event.currentTarget.value)} />
          </label>
        </div>
        <button className="primary" onClick={() => void onSaveFirmTemplates(firmTemplates)} type="button">Save firm templates</button>
      </div>
    </section>
  );
}

const REVIEW_NOTE_OPTIONS: Array<[string, string]> = [
  ["NOTE_3A_CAPITAL", "Note 3A - Capital"],
  ["NOTE_3B_CURRENT", "Note 3B - Current accounts"],
  ["NOTE_4_RESERVES", "Note 4 - Reserves"],
  ["NOTE_4_UNDISTRIBUTED_SURPLUS", "Note 4 - Undistributed surplus"],
  ["NOTE_5_BORROWINGS", "Note 5 - Borrowings"],
  ["NOTE_5_LT_BORROWINGS", "Note 5 - Long-term borrowings"],
  ["NOTE_5_ST_BORROWINGS", "Note 5 - Short-term borrowings"],
  ["NOTE_7_OTHER_LONG_TERM_LIABILITIES", "Note 7 - Other long-term liabilities"],
  ["NOTE_8_PROVISIONS", "Note 8 - Provisions"],
  ["NOTE_9_TRADE_PAYABLES", "Note 9 - Trade payables"],
  ["NOTE_10_OTHER_CURRENT_LIABILITIES", "Note 10 - Other current liabilities"],
  ["NOTE_11_PPE", "Note 11 - Property, plant and equipment"],
  ["NOTE_11_CWIP", "Note 11 - Capital work in progress"],
  ["NOTE_11_INTANGIBLES", "Note 11 - Intangible assets"],
  ["NOTE_12_INVESTMENTS", "Note 12 - Investments"],
  ["NOTE_13_LOANS_AND_ADVANCES", "Note 13 - Loans and advances"],
  ["NOTE_14_OTHER_ASSETS", "Note 14 - Other assets"],
  ["NOTE_15_INVENTORIES", "Note 15 - Inventories"],
  ["NOTE_16_TRADE_RECEIVABLES", "Note 16 - Trade receivables"],
  ["NOTE_17_CASH_AND_BANK", "Note 17 - Cash and bank balances"],
  ["NOTE_18_OTHER_CURRENT_ASSETS", "Note 18 - Other current assets"],
  ["NOTE_19_REVENUE_FROM_OPERATIONS", "Note 19 - Revenue from operations"],
  ["NOTE_20_OTHER_INCOME", "Note 20 - Other income"],
  ["NOTE_21_COST_OF_MATERIALS", "Note 21 - Cost of materials"],
  ["NOTE_23_EMPLOYEE_BENEFITS", "Note 23 - Employee benefits"],
  ["NOTE_24_FINANCE_COSTS", "Note 24 - Finance costs"],
  ["NOTE_25_DEPRECIATION_AND_AMORTIZATION", "Note 25 - Depreciation and amortisation"],
  ["NOTE_26_OTHER_EXPENSES", "Note 26 - Other expenses"],
];

function ClassificationReviewPanel({
  canPrepare,
  canReview,
  forms,
  items,
  onApprove,
  onChangeForm,
  onOverride,
}: {
  canPrepare: boolean;
  canReview: boolean;
  forms: Record<string, { icaiNote?: string; reason?: string; subclassification?: string }>;
  items: ClassificationMapping[];
  onApprove: (ledgerId: string, reason: string) => Promise<void>;
  onChangeForm: (ledgerId: string, form: Partial<{ icaiNote: string; reason: string; subclassification: string }>) => void;
  onOverride: (ledgerId: string, payload: ClassificationOverridePayload) => Promise<void>;
}) {
  return (
    <div className="panel">
      <h3>Ledger classifications</h3>
      <p className="muted">A processor can correct any mapping. A correction is then marked for independent reviewer approval.</p>
      {!canPrepare && !canReview ? <p className="role-notice">This engagement is not assigned to you. You can inspect mappings but cannot change or approve them.</p> : null}
      {items.length ? (
        <table className="compact-table review-table" aria-label="Classification review queue">
          <thead>
            <tr>
              <th>Ledger</th>
              <th>Amount</th>
              <th>Current mapping</th>
              <th>Status</th>
              <th>Correction and reason</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const ledgerId = item.ledger_id;
              const rowKey = ledgerId ?? item.ledger_name;
              const form = forms[rowKey] ?? {};
              const reason = form.reason ?? "";
              const selectedNote = form.icaiNote ?? item.icai_note;
              const hasLedgerReference = Boolean(ledgerId);
              return (
                <tr key={rowKey}>
                  <td>
                    <strong>{item.ledger_name}</strong>
                    <small>{item.reason}</small>
                    {(item.requires_review || !item.confirmed) ? <small className="mapping-review-explanation">{mappingReviewExplanation(item)}</small> : null}
                    {!hasLedgerReference ? <small>Missing ledger reference</small> : null}
                  </td>
                  <td>{formatAmount(item.closing_balance)}</td>
                  <td>{REVIEW_NOTE_OPTIONS.find(([value]) => value === item.icai_note)?.[1] ?? humanize(item.icai_note)}</td>
                  <td><span className={item.requires_review || !item.confirmed ? "mapping-status pending" : "mapping-status confirmed"}>{item.requires_review || !item.confirmed ? "Needs decision" : "Confirmed"}</span><small>{humanize(item.classification_source)}</small></td>
                  <td>
                    <label className="sr-only" htmlFor={`classification-reason-${rowKey}`}>Review response for {item.ledger_name}</label>
                    <input
                      id={`classification-reason-${rowKey}`}
                      onChange={(event: { target: { value: string } }) => onChangeForm(rowKey, { reason: event.target.value })}
                      placeholder="Why is this mapping correct or being changed?"
                      value={reason}
                    />
                    <label className="sr-only" htmlFor={`classification-note-${rowKey}`}>Classification note for {item.ledger_name}</label>
                    <select
                      id={`classification-note-${rowKey}`}
                      onChange={(event: { target: { value: string } }) => onChangeForm(rowKey, { icaiNote: event.target.value })}
                      value={selectedNote}
                    >
                      <option value="">Select financial statement note</option>
                      {REVIEW_NOTE_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select>
                    <label className="sr-only" htmlFor={`classification-sub-${rowKey}`}>Sub-classification for {item.ledger_name}</label>
                    <input
                      id={`classification-sub-${rowKey}`}
                      onChange={(event: { target: { value: string } }) => onChangeForm(rowKey, { subclassification: event.target.value })}
                      placeholder="Optional sub-classification"
                      value={form.subclassification ?? item.icai_subclassification ?? ""}
                    />
                  </td>
                  <td>
                    <div className="table-actions">
                      {canReview && (item.requires_review || !item.confirmed) ? <button disabled={!hasLedgerReference || !reason.trim()} onClick={() => ledgerId && void onApprove(ledgerId, reason.trim())} type="button">Approve mapping</button> : null}
                      {canPrepare ? <button
                        disabled={!hasLedgerReference || !reason.trim() || !selectedNote.trim()}
                        onClick={() =>
                          ledgerId && void onOverride(ledgerId, {
                            icai_note: selectedNote.trim(),
                            icai_subclassification: (form.subclassification ?? item.icai_subclassification ?? "").trim() || null,
                            reason: reason.trim(),
                          })
                        }
                        type="button"
                      >
                        Save correction
                      </button>
                      : null}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : (
        <p className="empty-state">No imported ledgers are available. Import a trial balance in Sources first.</p>
      )}
    </div>
  );
}

function mappingReviewExplanation(item: ClassificationMapping) {
  const amountText = formatAmount(item.closing_balance);
  const nature = humanize(item.balance_nature || "balance").toLowerCase();
  if (!item.icai_note || item.icai_note === "UNCLASSIFIED") {
    return `${amountText} ${nature} balance has no reliable ICAI destination. Select the note that reflects what the ledger represents.`;
  }
  const destination = REVIEW_NOTE_OPTIONS.find(([value]) => value === item.icai_note)?.[1] ?? humanize(item.icai_note);
  if (item.classification_source === "KEYWORD") {
    return `${amountText} ${nature} balance was suggested from words in the ledger name, not supporting evidence. Confirm whether ${destination} is correct.`;
  }
  if (item.classification_source === "TALLY_GROUP") {
    return `${amountText} ${nature} balance inherits its suggestion from the Tally group. Confirm the group is specific enough for ${destination}.`;
  }
  if (item.classification_source === "PRIOR_YEAR") {
    return `${amountText} ${nature} balance follows last year's mapping. Confirm the ledger's nature and use have not changed.`;
  }
  if (item.confidence === "LOW" || item.confidence === "MEDIUM") {
    return `${amountText} ${nature} balance has only ${item.confidence.toLowerCase()}-confidence support for ${destination}; accountant judgement is required.`;
  }
  return `${amountText} ${nature} balance needs explicit confirmation before it can flow to ${destination}.`;
}

function ReviewFindingsPanel({ items }: { items: ReviewFinding[] }) {
  return (
    <div className="panel">
      <h3>Review Findings</h3>
      {items.length ? (
        <table className="compact-table" aria-label="Review findings">
          <thead>
            <tr>
              <th>Severity</th>
              <th>Category</th>
              <th>Source</th>
              <th>Finding</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.code}>
                <td>{item.severity}</td>
                <td>{item.category}</td>
                <td>{item.source}</td>
                <td>{item.message}</td>
                <td>{item.action}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="empty-state">No deterministic review findings.</p>
      )}
    </div>
  );
}

function ValidationActionList({
  blockers,
  onOpen,
  warnings,
}: {
  blockers: Blocker[];
  onOpen: (item: Blocker | ImportIssue) => void;
  warnings: ImportIssue[];
}) {
  const items = [
    ...blockers.map((item) => ({ ...item, kind: "Hard block" })),
    ...warnings.map((item) => ({ ...item, kind: "Warning" })),
  ];
  return (
    <div className="panel">
      <h3>Items to resolve</h3>
      {items.length ? (
        <ul className="validation-action-list">
          {items.map((item, index) => (
            <li key={`${item.code}-${index}`}>
              <div>
                <span className={item.kind === "Hard block" ? "validation-kind blocker" : "validation-kind warning"}>{item.kind}</span>
                <strong>{humanize(item.code)}</strong>
                <p>{item.message}</p>
              </div>
              <button onClick={() => onOpen(item)} type="button">{item.remediation?.label ?? "Open source findings"}</button>
            </li>
          ))}
        </ul>
      ) : <p className="empty-state">No validation blockers or warnings. The validation gate is clear.</p>}
    </div>
  );
}

function formatAmount(value: string | number) {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return String(value);
  return amount.toLocaleString("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
}

function formatCurrency(amount: number, currency: string) {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency }).format(amount / 100);
}

function statusLabel(value: string | null | undefined, fallback = "No state loaded") {
  return value ? humanize(value) : fallback;
}

function PageTitle({ description, title }: { description: string; title: string }) {
  return (
    <div className="page-title">
      <h2>{title}</h2>
      <p>{description}</p>
    </div>
  );
}

function FactCard({ label, tone = "neutral", value }: { label: string; tone?: "neutral" | "ok" | "danger"; value: string }) {
  return (
    <div className={`fact-card ${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function IssueList({ empty, items }: { empty: string; items: string[] }) {
  return (
    <div className="panel">
      {items.length ? (
        <ul className="issue-list">
          {items.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}
        </ul>
      ) : (
        <p className="empty-state">{empty}</p>
      )}
    </div>
  );
}

function ClientManagement({
  archivedClients,
  busy,
  canManageClients,
  clients,
  entities,
  onCreateEntity,
  onArchiveEngagement,
  onRestoreEngagement,
  onOpenEntityEngagement,
  onSelectClient,
  onUpdateAssignment,
  onUpdateEntity,
  users,
}: Pick<SectionPageProps, "archivedClients" | "busy" | "canManageClients" | "clients" | "entities" | "onArchiveEngagement" | "onCreateEntity" | "onOpenEntityEngagement" | "onRestoreEngagement" | "onSelectClient" | "onUpdateAssignment" | "onUpdateEntity" | "users">) {
  const [editingId, setEditingId] = useState("");
  const [draft, setDraft] = useState({ address: "", constitution: "PROPRIETORSHIP", name: "", nature_of_business: "", pan: "" });
  const [showClientForm, setShowClientForm] = useState(entities.length === 0);
  const [newClient, setNewClient] = useState({ constitution: "PROPRIETORSHIP", name: "" });
  const activeUsers = users.filter((user) => user.is_active !== false);
  const processors = activeUsers.filter((user) => user.role === "firm_admin" || user.role === "processor");
  const reviewers = activeUsers.filter((user) => user.role === "reviewer");
  const edit = (entity: EntityResponse) => {
    setEditingId(entity.entity_id);
    setDraft({ address: entity.address ?? "", constitution: entity.constitution, name: entity.name, nature_of_business: entity.nature_of_business ?? "", pan: entity.pan ?? "" });
  };
  return (
    <>
      <div className="panel">
        <div className="panel-heading"><div><h3>Legal entities</h3><p>Each client is a separate legal entity and can own multiple annual engagements.</p></div>{canManageClients ? <button className="primary" onClick={() => setShowClientForm(true)} type="button">Add client</button> : null}</div>
        {canManageClients && showClientForm ? <form className="client-create-form" onSubmit={(event: { preventDefault: () => void }) => {
          event.preventDefault();
          if (!newClient.name.trim()) return;
          void onCreateEntity({ constitution: newClient.constitution, name: newClient.name.trim() }).then((created) => {
            if (created) {
              setNewClient({ constitution: "PROPRIETORSHIP", name: "" });
              setShowClientForm(false);
            }
          });
        }}>
          <label className="field"><span>Legal name</span><input autoFocus value={newClient.name} onChange={(event: { target: { value: string } }) => setNewClient((current) => ({ ...current, name: event.target.value }))} /></label>
          <label className="field"><span>Constitution</span><select value={newClient.constitution} onChange={(event: { target: { value: string } }) => setNewClient((current) => ({ ...current, constitution: event.target.value }))}>{constitutionOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <div className="action-row"><button className="primary" disabled={busy || !newClient.name.trim()} type="submit">Save client</button>{entities.length ? <button onClick={() => setShowClientForm(false)} type="button">Cancel</button> : null}</div>
          <p className="muted">PAN, address, and business details can be added later from Edit.</p>
        </form> : null}
        <table className="compact-table" aria-label="Client entities">
          <thead><tr><th>Legal name</th><th>Constitution</th><th>PAN</th><th>Business</th><th>Action</th></tr></thead>
          <tbody>
            {entities.map((entity) => editingId === entity.entity_id ? (
              <tr key={entity.entity_id}>
                <td><input aria-label="Legal name" value={draft.name} onChange={(event: { target: { value: string } }) => setDraft((current) => ({ ...current, name: event.target.value }))} /></td>
                <td><select aria-label="Constitution" value={draft.constitution} onChange={(event: { target: { value: string } }) => setDraft((current) => ({ ...current, constitution: event.target.value }))}>{constitutionOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></td>
                <td><input aria-label="PAN" maxLength={10} value={draft.pan} onChange={(event: { target: { value: string } }) => setDraft((current) => ({ ...current, pan: event.target.value.toUpperCase() }))} /></td>
                <td><input aria-label="Nature of business" value={draft.nature_of_business} onChange={(event: { target: { value: string } }) => setDraft((current) => ({ ...current, nature_of_business: event.target.value }))} /></td>
                <td><div className="table-actions"><button disabled={busy || !draft.name.trim()} onClick={() => void onUpdateEntity(entity.entity_id, draft).then(() => setEditingId(""))} type="button">Save</button><button onClick={() => setEditingId("")} type="button">Cancel</button></div></td>
              </tr>
            ) : (
              <tr key={entity.entity_id}><td><strong>{entity.name}</strong><small className="table-subline">{entity.is_active ? entity.address || "Address not recorded" : "Archived client"}</small></td><td>{humanize(entity.constitution)}</td><td>{entity.pan || "Not recorded"}</td><td>{entity.nature_of_business || "Not recorded"}</td><td><div className="table-actions">{canManageClients ? (entity.is_active ? <><button onClick={() => onOpenEntityEngagement(entity)} type="button">Create engagement</button><button onClick={() => edit(entity)} type="button">Edit</button><button disabled={busy} onClick={() => void onUpdateEntity(entity.entity_id, { is_active: false })} type="button">Archive</button></> : <button disabled={busy} onClick={() => void onUpdateEntity(entity.entity_id, { is_active: true })} type="button">Restore</button>) : <span>View only</span>}</div></td></tr>
            ))}
            {!entities.length ? <tr><td colSpan={5}>No client entities found.</td></tr> : null}
          </tbody>
        </table>
      </div>
      <div className="panel">
        <h3>Engagements</h3>
        <table className="compact-table" aria-label="Client engagements">
          <thead><tr><th>Client and period</th><th>Processor</th><th>Reviewer</th><th>Status</th><th>Action</th></tr></thead>
          <tbody>
            {[...clients, ...archivedClients].map((client) => (
              <tr key={client.engagementId}>
                <td><strong>{client.clientName}</strong><small className="table-subline">{periodLabel(client)}</small></td>
                <td>{canManageClients ? <select aria-label={`Processor for ${client.clientName}`} disabled={client.isActive === false} value={client.processorId ?? ""} onChange={(event: { target: { value: string } }) => void onUpdateAssignment(client.engagementId, event.target.value || null, client.reviewerId ?? null)}><option value="">Unassigned</option>{processors.map((user) => <option key={user.user_id} value={user.user_id}>{user.name}</option>)}</select> : client.processorName || "Unassigned"}</td>
                <td>{canManageClients ? <select aria-label={`Reviewer for ${client.clientName}`} disabled={client.isActive === false} value={client.reviewerId ?? ""} onChange={(event: { target: { value: string } }) => void onUpdateAssignment(client.engagementId, client.processorId ?? null, event.target.value || null)}><option value="">Not assigned</option>{reviewers.map((user) => <option key={user.user_id} value={user.user_id}>{user.name}</option>)}</select> : client.reviewerName || "Not assigned"}</td>
                <td>{client.isActive === false ? "Archived" : statusLabel(client.status, "Draft")}</td>
                <td><div className="table-actions">{client.isActive === false ? (canManageClients ? <button disabled={busy} onClick={() => void onRestoreEngagement(client.engagementId)} type="button">Restore</button> : <span>Archived</span>) : <><button disabled={busy} onClick={() => onSelectClient(client.engagementId)} type="button">Open</button>{canManageClients ? <button disabled={busy || client.status !== "DRAFT"} onClick={() => void onArchiveEngagement(client.engagementId)} type="button">Archive</button> : null}</>}</div></td>
              </tr>
            ))}
            {!clients.length ? <tr><td colSpan={5}>No active engagements. Create one from a client entity.</td></tr> : null}
          </tbody>
        </table>
      </div>
    </>
  );
}
