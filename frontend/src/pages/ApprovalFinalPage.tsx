import { CheckCircle2, Download, FileSpreadsheet, FileText, RotateCcw, Save } from "lucide-react";
import type { Dispatch, SetStateAction } from "react";
import type { EngagementState, ExportResponse, RemediationTarget, WorkflowEventResponse } from "../api/types";
import { Alert, Field, Page, RemediationList } from "../components/Primitives";
import { humanize } from "../workflow/format";
import { displayDate, isPdfSupported, normaliseIndianDateInput, reportingFrameworkLabel, statementBasisLabel, type ComplianceFields } from "../workflow/model";

export function ApprovalFinalPage({
  busy,
  canPrepare,
  canReview,
  canGenerateFinal,
  canUseBackend,
  compliance,
  error,
  lastExport,
  onApprove,
  onCreateExport,
  onDownload,
  onGenerateMrl,
  onOpenRemediation,
  onReopen,
  onReturn,
  onSaveCompliance,
  reviewerComments,
  setCompliance,
  setReviewerComments,
  state,
  workflowEvents,
}: {
  busy: boolean;
  canPrepare: boolean;
  canReview: boolean;
  canGenerateFinal: boolean;
  canUseBackend: boolean;
  compliance: ComplianceFields;
  error: string | null;
  lastExport: ExportResponse | null;
  onApprove: () => void;
  onCreateExport: (format: "XLSX" | "PDF", mode: "DRAFT" | "FINAL") => void;
  onDownload: () => void;
  onGenerateMrl: () => void;
  onOpenRemediation: (target?: RemediationTarget) => void;
  onReopen: () => void;
  onReturn: () => void;
  onSaveCompliance: () => void;
  reviewerComments: string;
  setCompliance: Dispatch<SetStateAction<ComplianceFields>>;
  setReviewerComments: (value: string) => void;
  state: EngagementState | null;
  workflowEvents: WorkflowEventResponse[];
}) {
  const pdfSupported = isPdfSupported(state);
  const readyForFinal = Boolean(state?.export.ready_for_final);
  const engagementStatus = state?.meta.status ? humanize(state.meta.status) : null;
  const workflowStatus = state?.workflow?.status ?? state?.meta.status;
  const reviewActionAvailable = workflowStatus === "IN_REVIEW" && canReview;
  const basis = statementBasisLabel(state?.meta.statement_basis);
  const finalBlockers = state?.export.final_blockers ?? [];

  // Determine reviewer action status for the banner
  const isBlocked = !readyForFinal;
  const bannerClass = isBlocked ? "af-status-banner blocked" : "af-status-banner ready";

  return (
    <Page title="Finalise">
      {error ? <Alert tone="error">{error}</Alert> : null}

      {/* Reviewer action — single status banner instead of 3 floating labels */}
      <section className="panel">
        <h3>Reviewer action</h3>
        <div className={bannerClass}>
          <div className="af-banner-info">
            <div className="af-banner-row">
              <span className="af-banner-label">Engagement status</span>
              <strong className="af-banner-val">{engagementStatus ?? <em className="muted">Not loaded</em>}</strong>
            </div>
            <div className="af-banner-row">
              <span className="af-banner-label">Final output</span>
              <strong className={`af-banner-val ${readyForFinal ? "text-ok" : "text-blocked"}`}>
                {readyForFinal ? "Ready" : "Blocked"}
              </strong>
            </div>
            {lastExport && (
              <div className="af-banner-row">
                <span className="af-banner-label">Last generated file</span>
                <strong className="af-banner-val">{lastExport.file_name}</strong>
              </div>
            )}
          </div>
        </div>
        {canReview ? <><label className="field">
          <span>Reviewer comments</span>
          <textarea
            placeholder="Add comments for the processor (required to return)…"
            value={reviewerComments}
            onChange={(event: { target: { value: string } }) => setReviewerComments(event.target.value)}
          />
        </label>
        <div className="action-row">
          <button disabled={busy || !canUseBackend || !reviewActionAvailable || !reviewerComments.trim()} onClick={onReturn} type="button">
            <RotateCcw aria-hidden="true" size={16} />
            Return to processor
          </button>
          <button className="primary" disabled={busy || !canUseBackend || !reviewActionAvailable} onClick={onApprove} type="button">
            <CheckCircle2 aria-hidden="true" size={16} />
            Approve draft
          </button>
        </div>
        {!reviewActionAvailable ? <p className="af-gate-hint">Reviewer actions become available after the processor submits the draft.</p> : null}
        {workflowStatus === "EXPORTED" && canReview ? <button disabled={busy} onClick={onReopen} type="button"><RotateCcw aria-hidden="true" size={16} />Reopen for correction</button> : null}
        </> : <p className="af-gate-hint">Independent review is assigned to another user. Submit the draft from Review, then return here to monitor its status.</p>}
      </section>

      {/* Final signing details — two logical groups instead of one cramped row */}
      <section className="panel">
        <h3>Final signing details</h3>
        <div className="af-signing-section">
          <p className="af-signing-group-label">Entity signatory</p>
          <div className="field-grid af-signing-row">
            <Field label="Entity signatory" value={compliance.entity_signatory_name} onChange={(value) => setCompliance((current) => ({ ...current, entity_signatory_name: value }))} />
            <Field label="Designation" value={compliance.entity_signatory_designation} onChange={(value) => setCompliance((current) => ({ ...current, entity_signatory_designation: value }))} />
            <Field label="Signing place" value={compliance.entity_signing_place} onChange={(value) => setCompliance((current) => ({ ...current, entity_signing_place: value }))} />
            <Field label="Signing date" placeholder="dd/mm/yyyy" value={displayDate(compliance.entity_signing_date)} onChange={(value) => setCompliance((current) => ({ ...current, entity_signing_date: normaliseIndianDateInput(value) }))} />
          </div>
        </div>
        <div className="af-signing-divider" />
        <div className="af-signing-section">
          <p className="af-signing-group-label">CA / Auditor details</p>
          <div className="field-grid af-signing-row">
            <Field label="CA name" value={compliance.ca_name} onChange={(value) => setCompliance((current) => ({ ...current, ca_name: value }))} />
            <Field label="Membership number" value={compliance.ca_membership_number} onChange={(value) => setCompliance((current) => ({ ...current, ca_membership_number: value }))} />
            <Field label="Firm registration number" value={compliance.firm_registration_number} onChange={(value) => setCompliance((current) => ({ ...current, firm_registration_number: value }))} />
            <Field label="UDIN" value={compliance.udin} onChange={(value) => setCompliance((current) => ({ ...current, udin: value }))} />
            <Field label="CA signing place" value={compliance.ca_signing_place} onChange={(value) => setCompliance((current) => ({ ...current, ca_signing_place: value }))} />
            <Field label="CA signing date" placeholder="dd/mm/yyyy" value={displayDate(compliance.ca_signing_date)} onChange={(value) => setCompliance((current) => ({ ...current, ca_signing_date: normaliseIndianDateInput(value) }))} />
          </div>
        </div>
        <div className="action-row">
          <button className="primary" disabled={busy || !canUseBackend || !canPrepare} onClick={onSaveCompliance} type="button">
            <Save aria-hidden="true" size={16} />
            Save signing details
          </button>
        </div>
      </section>

      {/* Final output with readiness gate */}
      <section className="panel">
        <h3>Final {basis.toLowerCase()} output</h3>
        {finalBlockers.length > 0 ? (
          <>
            <p className="af-gate-hint">Complete the following to unlock final output generation:</p>
            <RemediationList blockers={finalBlockers} onOpen={onOpenRemediation} />
          </>
        ) : !readyForFinal ? (
          <p className="af-gate-hint">
            Final output is blocked. Ensure the draft is approved and signing details are saved.
          </p>
        ) : (
          <p className="muted">Ready to generate final output.</p>
        )}
        <div className="action-row">
          <button disabled={busy || !canUseBackend || !canGenerateFinal || !readyForFinal} onClick={() => onCreateExport("XLSX", "FINAL")} type="button">
            <FileSpreadsheet aria-hidden="true" size={16} />
            Generate final {basis.toLowerCase()} Excel
          </button>
          <button
            disabled={busy || !canUseBackend || !canGenerateFinal || !readyForFinal || !pdfSupported}
            onClick={() => onCreateExport("PDF", "FINAL")}
            type="button"
            title={!pdfSupported ? `${reportingFrameworkLabel(state)} supports Excel export only.` : undefined}
          >
            <FileText aria-hidden="true" size={16} />
            Generate final {basis.toLowerCase()} PDF
          </button>
          <button disabled={busy || !canUseBackend} onClick={onGenerateMrl} type="button">
            <FileText aria-hidden="true" size={16} />
            Generate MRL
          </button>
          <button disabled={busy || !lastExport} onClick={onDownload} type="button">
            <Download aria-hidden="true" size={16} />
            Download output
          </button>
        </div>
      </section>

      <section className="panel">
        <h3>Workflow history</h3>
        <table className="compact-table" aria-label="Workflow history">
          <thead><tr><th>When</th><th>Action</th><th>Comment</th></tr></thead>
          <tbody>
            {workflowEvents.map((event) => <tr key={event.event_id}><td>{event.created_at ? new Date(event.created_at).toLocaleString("en-IN", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "-"}</td><td>{humanize(event.action)}</td><td>{event.comment || "-"}</td></tr>)}
            {!workflowEvents.length ? <tr><td colSpan={3}>No workflow events recorded.</td></tr> : null}
          </tbody>
        </table>
      </section>
    </Page>
  );
}
