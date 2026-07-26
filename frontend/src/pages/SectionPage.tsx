import { useEffect, useState } from "react";
import type { BillingPlanCode, BillingStatusResponse, ClassificationMapping, ClassificationOverridePayload, EngagementState, GeneratedExportState, ReviewFinding } from "../api/types";
import type { ClientEngagement, Stage } from "../workflow/model";
import { periodLabel } from "../workflow/model";
import type { manualFieldIssues } from "../workflow/notes";
import type { AppSection } from "../routes";
import { humanize } from "../workflow/format";

export type BackendStatus = "checking" | "online" | "offline";
type TextAreaValueEvent = { currentTarget: { value: string } };

interface SectionPageProps {
  activeClient: ClientEngagement | null;
  activeSection: AppSection;
  backendStatus: BackendStatus;
  billing: BillingStatusResponse | null;
  busy: boolean;
  clients: ClientEngagement[];
  exports: GeneratedExportState[];
  manualIssues: ReturnType<typeof manualFieldIssues>;
  onApproveClassification: (ledgerId: string, reason: string) => Promise<void>;
  onLoadClient: (engagementId?: string) => Promise<void>;
  onOpenWorkflow: (stage: Stage) => void;
  onOverrideClassification: (ledgerId: string, payload: ClassificationOverridePayload) => Promise<void>;
  onSaveFirmTemplates: (templates: Record<string, string>) => Promise<void>;
  onStartPayment: (plan: BillingPlanCode) => Promise<void>;
  onSelectClient: (engagementId: string) => void;
  reviewPointCount: number;
  state: EngagementState | null;
}

export function SectionPage({
  activeClient,
  activeSection,
  backendStatus,
  billing,
  busy,
  clients,
  exports,
  manualIssues,
  onApproveClassification,
  onLoadClient,
  onOpenWorkflow,
  onOverrideClassification,
  onSaveFirmTemplates,
  onStartPayment,
  onSelectClient,
  reviewPointCount,
  state,
}: SectionPageProps) {
  const [classificationForms, setClassificationForms] = useState<Record<string, { icaiNote: string; reason: string; subclassification: string }>>({});
  const [firmTemplates, setFirmTemplates] = useState<Record<string, string>>(state?.firm_templates ?? {});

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
          <FactCard label="Backend" value={backendStatusLabel[backendStatus]} tone={backendStatus === "online" ? "ok" : backendStatus === "offline" ? "danger" : "neutral"} />
          <FactCard label="Clients" value={String(clients.length)} />
          <FactCard label="Active engagement" value={activeClient?.clientName ?? "None selected"} />
          <FactCard label="Workflow status" value={statusLabel(state?.workflow?.status ?? state?.meta.status)} />
        </div>
        <div className="panel">
          <h3>Next actions</h3>
          <div className="action-row">
            <button className="primary" onClick={() => onOpenWorkflow("Data Ingestion")} type="button">Open data ingestion</button>
            <button onClick={() => onOpenWorkflow("User Data")} type="button">Open user data</button>
            <button onClick={() => onOpenWorkflow("Draft Preview")} type="button">Open draft preview</button>
          </div>
        </div>
      </section>
    );
  }

  if (activeSection === "clients") {
    return (
      <section className="section-page" aria-label="Clients">
        <PageTitle title="Clients" description="Client engagements available for this firm." />
        <div className="panel">
          <table className="compact-table" aria-label="Client engagements">
            <thead>
              <tr>
                <th>Client</th>
                <th>Period</th>
                <th>Processor</th>
                <th>Reviewer</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {clients.map((client) => (
                <tr key={client.engagementId}>
                  <td>{client.clientName}</td>
                  <td>{periodLabel(client)}</td>
                  <td>{client.processorName || "Unassigned"}</td>
                  <td>{client.reviewerName || "Not required"}</td>
                  <td>{statusLabel(client.status, "Draft")}</td>
                  <td>
                    <button
                      onClick={() => {
                        onSelectClient(client.engagementId);
                        void onLoadClient(client.engagementId);
                      }}
                      type="button"
                    >
                      Open
                    </button>
                  </td>
                </tr>
              ))}
              {!clients.length ? (
                <tr>
                  <td colSpan={6}>No clients found. Add a client in Engagement Setup.</td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </section>
    );
  }

  if (activeSection === "tasks") {
    return (
      <section className="section-page" aria-label="My Tasks">
        <PageTitle title="My Tasks" description="Manual disclosures and empty notes that need processor input." />
        <IssueList empty="No pending manual note inputs." items={manualIssues.map((issue) => issue.message)} />
      </section>
    );
  }

  if (activeSection === "review-points") {
    const classificationReviews = state?.classification.mappings.filter((item) => item.requires_review || !item.confirmed) ?? [];
    const reviewFindings = state?.validations.review_findings ?? [];
    const points = [
      ...(state?.validations.hard_blockers ?? []).map((item) => item.message),
      ...(state?.validations.warnings ?? []).map((item) => item.message),
    ];
    return (
      <section className="section-page" aria-label="Review Points">
        <PageTitle title="Review Points" description={`${reviewPointCount} engine review point${reviewPointCount === 1 ? "" : "s"} for this engagement.`} />
        <ReviewFindingsPanel items={reviewFindings} />
        <ClassificationReviewPanel
          forms={classificationForms}
          items={classificationReviews}
          onApprove={onApproveClassification}
          onChangeForm={(ledgerId, form) => setClassificationForms((current) => ({ ...current, [ledgerId]: { ...current[ledgerId], ...form } }))}
          onOverride={onOverrideClassification}
        />
        <IssueList empty="No validation blockers or warnings loaded." items={points} />
      </section>
    );
  }

  if (activeSection === "approvals") {
    return (
      <section className="section-page" aria-label="Approvals">
        <PageTitle title="Approvals" description="Reviewer decisions for the active engagement." />
        <div className="panel">
          <dl className="detail-list">
            <div><dt>Status</dt><dd>{statusLabel(state?.workflow?.status ?? state?.meta.status)}</dd></div>
            <div><dt>Processor submitted</dt><dd>{String(state?.workflow?.processor_submitted_at ?? "Pending")}</dd></div>
            <div><dt>Reviewer approved</dt><dd>{String(state?.workflow?.reviewer_approved_at ?? "Pending")}</dd></div>
          </dl>
          <button onClick={() => onOpenWorkflow("Approval & Final")} type="button">Open approval workflow</button>
        </div>
      </section>
    );
  }

  if (activeSection === "documents" || activeSection === "reports") {
    return (
      <section className="section-page" aria-label={activeSection === "documents" ? "Documents" : "Reports"}>
        <PageTitle title={activeSection === "documents" ? "Documents" : "Reports"} description="Draft and final files generated by the engine." />
        <ExportList exports={exports} />
      </section>
    );
  }

  return (
    <section className="section-page" aria-label="Settings">
      <PageTitle title="Settings" description="Runtime status for this local workstation." />
      <div className="panel">
        <dl className="detail-list">
          <div><dt>Backend</dt><dd>{backendStatusLabel[backendStatus]}</dd></div>
          <div><dt>Selected client</dt><dd>{activeClient?.clientName ?? "None selected"}</dd></div>
        </dl>
      </div>
      <div className="panel">
        <h3>Lexical subscription</h3>
        <dl className="detail-list">
          <div><dt>Status</dt><dd>{billing ? humanize(billing.subscription_status) : "Loading"}</dd></div>
          <div><dt>Access through</dt><dd>{billing?.subscription_ends_at ? new Date(billing.subscription_ends_at).toLocaleDateString("en-IN") : "Trial period"}</dd></div>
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

const REVIEW_NOTE_OPTIONS = [
  "NOTE_3A_CAPITAL",
  "NOTE_3B_CURRENT",
  "NOTE_5_LT_BORROWINGS",
  "NOTE_9_TRADE_PAYABLES",
  "NOTE_10_OTHER_CURRENT_LIABILITIES",
  "NOTE_11_PPE",
  "NOTE_13_LOANS_AND_ADVANCES",
  "NOTE_14_OR_17_DEPOSITS_REVIEW",
  "NOTE_15_INVENTORIES",
  "NOTE_16_TRADE_RECEIVABLES",
  "NOTE_17_CASH_AND_BANK",
  "NOTE_26_OTHER_EXPENSES",
];

function ClassificationReviewPanel({
  forms,
  items,
  onApprove,
  onChangeForm,
  onOverride,
}: {
  forms: Record<string, { icaiNote?: string; reason?: string; subclassification?: string }>;
  items: ClassificationMapping[];
  onApprove: (ledgerId: string, reason: string) => Promise<void>;
  onChangeForm: (ledgerId: string, form: Partial<{ icaiNote: string; reason: string; subclassification: string }>) => void;
  onOverride: (ledgerId: string, payload: ClassificationOverridePayload) => Promise<void>;
}) {
  return (
    <div className="panel">
      <h3>Classification Review</h3>
      {items.length ? (
        <table className="compact-table review-table" aria-label="Classification review queue">
          <thead>
            <tr>
              <th>Ledger</th>
              <th>Amount</th>
              <th>Suggested note</th>
              <th>Source</th>
              <th>Response</th>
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
                    {!hasLedgerReference ? <small>Missing ledger reference</small> : null}
                  </td>
                  <td>{formatAmount(item.closing_balance)}</td>
                  <td>{item.icai_note}</td>
                  <td>{item.classification_source}</td>
                  <td>
                    <label className="sr-only" htmlFor={`classification-reason-${rowKey}`}>Review response for {item.ledger_name}</label>
                    <input
                      id={`classification-reason-${rowKey}`}
                      onChange={(event: { target: { value: string } }) => onChangeForm(rowKey, { reason: event.target.value })}
                      placeholder="Document reviewer response"
                      value={reason}
                    />
                    <label className="sr-only" htmlFor={`classification-note-${rowKey}`}>Classification note for {item.ledger_name}</label>
                    <input
                      id={`classification-note-${rowKey}`}
                      list="classification-note-options"
                      onChange={(event: { target: { value: string } }) => onChangeForm(rowKey, { icaiNote: event.target.value })}
                      value={selectedNote}
                    />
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
                      <button disabled={!hasLedgerReference || !reason.trim()} onClick={() => ledgerId && void onApprove(ledgerId, reason.trim())} type="button">Approve {item.ledger_name}</button>
                      <button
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
                        Apply classification
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : (
        <p className="empty-state">No classification review points.</p>
      )}
      <datalist id="classification-note-options">
        {REVIEW_NOTE_OPTIONS.map((note) => <option key={note} value={note} />)}
      </datalist>
    </div>
  );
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

function ExportList({ exports }: { exports: GeneratedExportState[] }) {
  return (
    <div className="panel">
      <table className="compact-table" aria-label="Generated outputs">
        <thead>
          <tr>
            <th>File</th>
            <th>Mode</th>
            <th>Format</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {exports.map((item) => (
            <tr key={item.export_id}>
              <td>{item.file_name}</td>
              <td>{humanize(item.mode)}</td>
              <td>{item.format}</td>
              <td>{humanize(item.status)}</td>
            </tr>
          ))}
          {!exports.length ? (
            <tr>
              <td colSpan={4}>No generated outputs loaded for the active engagement.</td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}

const backendStatusLabel: Record<BackendStatus, string> = {
  checking: "Checking",
  offline: "Offline",
  online: "Online",
};
