import { CheckCircle2, Download, FileSpreadsheet, FileText, RotateCcw, Save } from "lucide-react";
import type { Dispatch, SetStateAction } from "react";
import type { EngagementState, ExportResponse } from "../api/types";
import { Alert, Facts, Field, IssueList, Page } from "../components/Primitives";
import { humanize } from "../workflow/format";
import { isPdfSupported, reportingFrameworkLabel, type ComplianceFields } from "../workflow/model";

export function ApprovalFinalPage({
  busy,
  canUseBackend,
  compliance,
  error,
  lastExport,
  onApprove,
  onCreateExport,
  onDownload,
  onGenerateMrl,
  onReturn,
  onSaveCompliance,
  reviewerComments,
  setCompliance,
  setReviewerComments,
  state,
}: {
  busy: boolean;
  canUseBackend: boolean;
  compliance: ComplianceFields;
  error: string | null;
  lastExport: ExportResponse | null;
  onApprove: () => void;
  onCreateExport: (format: "XLSX" | "PDF", mode: "DRAFT" | "FINAL") => void;
  onDownload: () => void;
  onGenerateMrl: () => void;
  onReturn: () => void;
  onSaveCompliance: () => void;
  reviewerComments: string;
  setCompliance: Dispatch<SetStateAction<ComplianceFields>>;
  setReviewerComments: (value: string) => void;
  state: EngagementState | null;
}) {
  const pdfSupported = isPdfSupported(state);
  return (
    <Page title="Approval & Final">
      {error ? <Alert tone="error">{error}</Alert> : null}
      <section className="panel">
        <h3>Reviewer action</h3>
        <Facts
          rows={[
            ["Engagement status", state?.meta.status ? humanize(state.meta.status) : "Not loaded"],
            ["Final output", state?.export.ready_for_final ? "Ready" : "Blocked"],
            ["Last generated file", lastExport?.file_name ?? "None"],
          ]}
        />
        <label className="field">
          <span>Reviewer comments</span>
          <textarea value={reviewerComments} onChange={(event: { target: { value: string } }) => setReviewerComments(event.target.value)} />
        </label>
        <div className="action-row">
          <button disabled={busy || !canUseBackend || !reviewerComments.trim()} onClick={onReturn} type="button">
            <RotateCcw aria-hidden="true" size={16} />
            Return to processor
          </button>
          <button disabled={busy || !canUseBackend} onClick={onApprove} type="button">
            <CheckCircle2 aria-hidden="true" size={16} />
            Approve draft
          </button>
        </div>
      </section>
      <section className="panel">
        <h3>Final signing details</h3>
        <div className="field-grid">
          <Field label="Entity signatory" value={compliance.entity_signatory_name} onChange={(value) => setCompliance((current) => ({ ...current, entity_signatory_name: value }))} />
          <Field label="Designation" value={compliance.entity_signatory_designation} onChange={(value) => setCompliance((current) => ({ ...current, entity_signatory_designation: value }))} />
          <Field label="Entity signing place" value={compliance.entity_signing_place} onChange={(value) => setCompliance((current) => ({ ...current, entity_signing_place: value }))} />
          <Field label="Entity signing date" type="date" value={compliance.entity_signing_date} onChange={(value) => setCompliance((current) => ({ ...current, entity_signing_date: value }))} />
          <Field label="CA name" value={compliance.ca_name} onChange={(value) => setCompliance((current) => ({ ...current, ca_name: value }))} />
          <Field label="Membership number" value={compliance.ca_membership_number} onChange={(value) => setCompliance((current) => ({ ...current, ca_membership_number: value }))} />
          <Field label="Firm registration number" value={compliance.firm_registration_number} onChange={(value) => setCompliance((current) => ({ ...current, firm_registration_number: value }))} />
          <Field label="UDIN" value={compliance.udin} onChange={(value) => setCompliance((current) => ({ ...current, udin: value }))} />
          <Field label="CA signing place" value={compliance.ca_signing_place} onChange={(value) => setCompliance((current) => ({ ...current, ca_signing_place: value }))} />
          <Field label="CA signing date" type="date" value={compliance.ca_signing_date} onChange={(value) => setCompliance((current) => ({ ...current, ca_signing_date: value }))} />
        </div>
        <button disabled={busy || !canUseBackend} onClick={onSaveCompliance} type="button">
          <Save aria-hidden="true" size={16} />
          Save final signing details
        </button>
      </section>
      <section className="panel">
        <h3>Final output</h3>
        <IssueList empty="No final blockers loaded." issues={state?.export.final_blockers ?? []} />
        <div className="action-row">
          <button disabled={busy || !canUseBackend || !state?.export.ready_for_final} onClick={() => onCreateExport("XLSX", "FINAL")} type="button">
            <FileSpreadsheet aria-hidden="true" size={16} />
            Generate final Excel
          </button>
          <button disabled={busy || !canUseBackend || !state?.export.ready_for_final || !pdfSupported} onClick={() => onCreateExport("PDF", "FINAL")} type="button" title={!pdfSupported ? `${reportingFrameworkLabel(state)} supports Excel export only.` : undefined}>
            <FileText aria-hidden="true" size={16} />
            Generate final PDF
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
    </Page>
  );
}
