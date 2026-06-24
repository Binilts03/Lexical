import type { EngagementState, ExportResponse } from "../api/types";
import type { ClientEngagement, Stage } from "../workflow/model";
import { periodLabel } from "../workflow/model";
import type { manualFieldIssues } from "../workflow/notes";
import type { AppSection } from "../routes";

export type BackendStatus = "checking" | "online" | "offline";

interface SectionPageProps {
  activeClient: ClientEngagement | null;
  activeSection: AppSection;
  apiBaseUrl: string;
  backendStatus: BackendStatus;
  clients: ClientEngagement[];
  exports: ExportResponse[];
  manualIssues: ReturnType<typeof manualFieldIssues>;
  onLoadClient: (engagementId?: string) => Promise<void>;
  onOpenWorkflow: (stage: Stage) => void;
  onSelectClient: (engagementId: string) => void;
  reviewPointCount: number;
  state: EngagementState | null;
}

export function SectionPage({
  activeClient,
  activeSection,
  apiBaseUrl,
  backendStatus,
  clients,
  exports,
  manualIssues,
  onLoadClient,
  onOpenWorkflow,
  onSelectClient,
  reviewPointCount,
  state,
}: SectionPageProps) {
  if (activeSection === "dashboard") {
    return (
      <section className="section-page" aria-label="Dashboard">
        <PageTitle title="Dashboard" description="Current firm workload from the engine state." />
        <div className="section-grid">
          <FactCard label="Backend" value={backendStatusLabel[backendStatus]} tone={backendStatus === "online" ? "ok" : backendStatus === "offline" ? "danger" : "neutral"} />
          <FactCard label="Clients" value={String(clients.length)} />
          <FactCard label="Active engagement" value={activeClient?.clientName ?? "None selected"} />
          <FactCard label="Workflow status" value={state?.workflow?.status ?? state?.meta.status ?? "No state loaded"} />
        </div>
        <div className="panel">
          <h3>Next actions</h3>
          <div className="action-row">
            <button onClick={() => onOpenWorkflow("Data Ingestion")} type="button">Open data ingestion</button>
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
                  <td>{client.status ?? "Draft"}</td>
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
    const points = [
      ...(state?.validations.hard_blockers ?? []).map((item) => item.message),
      ...(state?.validations.warnings ?? []).map((item) => item.message),
    ];
    return (
      <section className="section-page" aria-label="Review Points">
        <PageTitle title="Review Points" description={`${reviewPointCount} validation issue${reviewPointCount === 1 ? "" : "s"} from the engine.`} />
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
            <div><dt>Status</dt><dd>{state?.workflow?.status ?? state?.meta.status ?? "No state loaded"}</dd></div>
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
          <div><dt>Engine API</dt><dd>{apiBaseUrl}</dd></div>
          <div><dt>Selected client</dt><dd>{activeClient?.clientName ?? "None selected"}</dd></div>
        </dl>
      </div>
    </section>
  );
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

function ExportList({ exports }: { exports: ExportResponse[] }) {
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
              <td>{item.mode}</td>
              <td>{item.export_format}</td>
              <td>{item.status}</td>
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
