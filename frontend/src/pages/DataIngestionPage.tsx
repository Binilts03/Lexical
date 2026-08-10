import { AlertCircle, CheckCircle2, Link2, TriangleAlert, UploadCloud } from "lucide-react";
import { useEffect, useState } from "react";
import type { EngagementState, EngagementStateUpdatePayload, PriorEngagementCandidate, TallyPackageFiles } from "../api/types";
import { ComparativePanel } from "../components/ComparativePanel";
import { Alert, Field, FileField, IssueList, Page } from "../components/Primitives";
import { money } from "../workflow/format";
import { sourceProcessed, statementBasisImportNotice } from "../workflow/model";

type ImportMethod = "xml" | "zoho";
type TallySource = "trial_balance" | "nce_xml";

export function DataIngestionPage({
  busy,
  canPrepare,
  canReview,
  canUseBackend,
  error,
  files,
  onAuthorizeZoho,
  onApplyPrior,
  onImportZoho,
  onPickFile,
  onPreviewPrior,
  onProcessXml,
  onUpdateState,
  priorCandidates,
  rollForwardPreview,
  setZohoForm,
  state,
  zohoForm,
}: {
  busy: boolean;
  canPrepare: boolean;
  canReview: boolean;
  canUseBackend: boolean;
  error: string | null;
  files: TallyPackageFiles;
  onAuthorizeZoho: () => void;
  onApplyPrior: (priorEngagementId: string) => Promise<void>;
  onImportZoho: () => void;
  onPickFile: (role: keyof TallyPackageFiles, fileList: FileList | null) => void;
  onPreviewPrior: (priorEngagementId: string) => Promise<void>;
  onProcessXml: () => void;
  onUpdateState: (payload: EngagementStateUpdatePayload) => Promise<void>;
  priorCandidates: PriorEngagementCandidate[];
  rollForwardPreview: Record<string, unknown> | null;
  setZohoForm: (setter: (current: { authorizationCode: string; authorizationState: string; authorizationUrl: string; organizationId: string }) => { authorizationCode: string; authorizationState: string; authorizationUrl: string; organizationId: string }) => void;
  state: EngagementState | null;
  zohoForm: { authorizationCode: string; authorizationState: string; authorizationUrl: string; organizationId: string };
}) {
  const [importMethod, setImportMethod] = useState<ImportMethod>("xml");
  const [showSupportingFiles, setShowSupportingFiles] = useState(false);
  const [tallySource, setTallySource] = useState<TallySource>("trial_balance");
  const importLog = state?.source_data.import_log ?? [];
  const latestImport = importLog[importLog.length - 1];
  const latestImportAt = typeof latestImport?.imported_at === "string" ? latestImport.imported_at : null;
  const hasPrimaryXml = Boolean(files.trial_balance || files.nce_xml);
  const hasSourceData = sourceProcessed(state);
  const noticeText = statementBasisImportNotice(state?.meta.statement_basis);
  const supportingNeeds = supportingFileNeeds(state);
  const engagementLoaded = state !== null;

  return (
    <Page title="Sources">
      {error ? <Alert tone="error">{error}</Alert> : null}
      {!engagementLoaded ? <Alert>Loading the selected engagement before source inputs become available.</Alert> : null}
      {!canPrepare && canUseBackend ? <Alert>This engagement is read-only for your account. Only its assigned processor can import or change source data.</Alert> : null}

      <BasisWorkflow busy={busy} canPrepare={canPrepare && engagementLoaded} onUpdateState={onUpdateState} state={state} />
      {/* Collapsible notice — compact by default */}
      <ImportNotice text={noticeText} />

      {/* Method switcher — radio/tab toggle instead of two equal cards */}
      <section className="panel import-method-panel">
        <p className="import-method-label">How would you like to import?</p>
        <div className="import-method-tabs" role="radiogroup" aria-label="Import method">
          <label className={`import-tab ${importMethod === "xml" ? "active" : ""}`}>
            <input
              checked={importMethod === "xml"}
              name="import-method"
              type="radio"
              value="xml"
              onChange={() => setImportMethod("xml")}
            />
            <UploadCloud aria-hidden="true" size={18} />
            <span>Upload XML File</span>
            <small>From Tally or accounting software</small>
          </label>
          <label className={`import-tab ${importMethod === "zoho" ? "active" : ""}`}>
            <input
              checked={importMethod === "zoho"}
              name="import-method"
              type="radio"
              value="zoho"
              onChange={() => setImportMethod("zoho")}
            />
            <Link2 aria-hidden="true" size={18} />
            <span>Import from Zoho Books</span>
            <small>Direct secure connection</small>
          </label>
        </div>

        {/* Conditional form area below tabs */}
        {importMethod === "xml" ? (
          <div className="import-form-area">
            <div className="source-choice-heading">
              <span>1</span>
              <div>
                <h3>Choose the source you actually have</h3>
                <p>For most Tally users, select the ordinary Trial Balance export. Do not upload every XML option.</p>
              </div>
            </div>
            <div className="tally-source-options" role="radiogroup" aria-label="Tally XML source type">
              <label className={tallySource === "trial_balance" ? "source-option selected" : "source-option"}>
                <input checked={tallySource === "trial_balance"} name="tally-source" onChange={() => { setTallySource("trial_balance"); onPickFile("nce_xml", null); }} type="radio" />
                <strong>Ordinary Trial Balance XML</strong>
                <span>Recommended. Use the XML exported from Tally's standard Trial Balance report.</span>
              </label>
              <label className={tallySource === "nce_xml" ? "source-option selected" : "source-option"}>
                <input checked={tallySource === "nce_xml"} name="tally-source" onChange={() => { setTallySource("nce_xml"); onPickFile("trial_balance", null); }} type="radio" />
                <strong>Tally NCE add-on XML</strong>
                <span>Choose this only when the client uses the optional Tally NCE add-on export.</span>
              </label>
            </div>
            <div className="primary-file-step">
              <span>2</span>
              <div>
                <h3>Select the primary file</h3>
                {tallySource === "trial_balance" ? (
                  <FileField fileName={files.trial_balance?.name} label="Select Trial Balance XML" onChange={(value) => onPickFile("trial_balance", value)} />
                ) : (
                  <FileField fileName={files.nce_xml?.name} label="Select Tally NCE XML" onChange={(value) => onPickFile("nce_xml", value)} />
                )}
              </div>
            </div>
            {supportingNeeds.length ? (
              <div className="supporting-file-prompt" role="alert">
                <TriangleAlert aria-hidden="true" size={18} />
                <div>
                  <strong>Additional files are needed for detailed schedules</strong>
                  <p>{supportingNeeds.map((need) => need.reason).join(" ")}</p>
                  <button onClick={() => setShowSupportingFiles(true)} type="button">Add the requested supporting files</button>
                </div>
              </div>
            ) : null}
            <button className="supporting-files-toggle" aria-expanded={showSupportingFiles} onClick={() => setShowSupportingFiles((current) => !current)} type="button">
              {showSupportingFiles ? "Hide supporting files" : "Add optional supporting files"}
            </button>
            {showSupportingFiles ? (
              <div className="supporting-files-panel">
                <p>Attach only files that apply. When adding support after an import, select the primary file again and re-import the package.</p>
                <div className="source-package-grid">
                  <FileField fileName={files.ledger_master?.name} label="Ledger master XML" onChange={(value) => onPickFile("ledger_master", value)} />
                  <FileField fileName={files.bills_receivable?.name} label="Bills receivable XML" onChange={(value) => onPickFile("bills_receivable", value)} />
                  <FileField fileName={files.bills_payable?.name} label="Bills payable XML" onChange={(value) => onPickFile("bills_payable", value)} />
                  <FileField fileName={files.stock_summary?.name} label="Stock summary XML" onChange={(value) => onPickFile("stock_summary", value)} />
                </div>
              </div>
            ) : null}
            {hasPrimaryXml || hasSourceData ? (
              <button className="primary" disabled={busy || !canUseBackend || !canPrepare || !engagementLoaded || !hasPrimaryXml} onClick={onProcessXml} type="button">
                <UploadCloud aria-hidden="true" size={16} />
                {hasSourceData ? "Re-import and replace source" : "Import and classify balances"}
              </button>
            ) : null}
            <SourceCardStatus
              fileName={state?.source_data.trial_balance_summary.primary_file_name}
              importedAt={latestImportAt}
              title="XML source"
            />
          </div>
        ) : (
          <div className="import-form-area">
            <div className="zoho-step">
              <div className="zoho-step-num">1</div>
              <div>
                <strong>Authorize Zoho Books</strong>
                <p>Opens a secure Zoho authorization page in a new tab.</p>
                <button className="reimport-button" disabled={busy || !canUseBackend || !canPrepare} onClick={onAuthorizeZoho} type="button">
                  Authorize Zoho →
                </button>
                {zohoForm.authorizationUrl ? (
                  <a className="zoho-auth-link" href={zohoForm.authorizationUrl} rel="noreferrer" target="_blank">
                    Re-open authorization page
                  </a>
                ) : null}
              </div>
            </div>
            <div className="zoho-step">
              <div className="zoho-step-num">2</div>
              <div className="zoho-import-fields">
                <strong>Enter credentials</strong>
                <div className="two-col">
                  <Field label="Zoho organization ID" value={zohoForm.organizationId} onChange={(value) => setZohoForm((current) => ({ ...current, organizationId: value }))} />
                  <Field label="Authorization code" value={zohoForm.authorizationCode} onChange={(value) => setZohoForm((current) => ({ ...current, authorizationCode: value }))} />
                </div>
                <button
                  className="primary"
                  disabled={busy || !canUseBackend || !canPrepare || !zohoForm.organizationId || !zohoForm.authorizationCode || !zohoForm.authorizationState}
                  onClick={onImportZoho}
                  type="button"
                >
                  {hasSourceData ? "Re-import from Zoho" : "Import from Zoho"}
                </button>
              </div>
            </div>
            <SourceCardStatus
              fileName={hasSourceData ? "Zoho Books Import" : undefined}
              importedAt={latestImportAt}
              title="Zoho Books Import"
            />
          </div>
        )}
      </section>

      <SourceSummary state={state} />
      <ComparativePanel
        busy={busy}
        canPrepare={canPrepare && engagementLoaded}
        canReview={canReview && engagementLoaded}
        onApplyPrior={onApplyPrior}
        onPreviewPrior={onPreviewPrior}
        onUpdateState={onUpdateState}
        priorCandidates={priorCandidates}
        rollForwardPreview={rollForwardPreview}
        state={state}
      />
      <TrialBalanceTable state={state} />
    </Page>
  );
}

function BasisWorkflow({ busy, canPrepare, onUpdateState, state }: { busy: boolean; canPrepare: boolean; onUpdateState: (payload: EngagementStateUpdatePayload) => Promise<void>; state: EngagementState | null }) {
  const basis = state?.meta.statement_basis ?? "ACTUAL";
  const stored = state?.basis_details?.[basis.toLowerCase()] ?? {};
  const [saveMessage, setSaveMessage] = useState("");
  const [details, setDetails] = useState({
    adjustmentStatus: String(stored.adjustment_status ?? "NONE"),
    assumptions: Array.isArray(stored.assumptions) ? stored.assumptions.join("\n") : "",
    balancesFinalised: Boolean(stored.balances_finalised),
    limitation: String(stored.limitation_statement ?? ""),
    methodology: String(stored.methodology ?? ""),
    outstandingAdjustments: Array.isArray(stored.outstanding_adjustments) ? stored.outstanding_adjustments.join("\n") : "",
    projectionHorizon: String(stored.projection_horizon ?? ""),
    reconciliationReference: String(stored.reconciliation_reference ?? ""),
  });
  useEffect(() => {
    const next = state?.basis_details?.[basis.toLowerCase()] ?? {};
    setDetails({
      adjustmentStatus: String(next.adjustment_status ?? "NONE"),
      assumptions: Array.isArray(next.assumptions) ? next.assumptions.join("\n") : "",
      balancesFinalised: Boolean(next.balances_finalised),
      limitation: String(next.limitation_statement ?? ""),
      methodology: String(next.methodology ?? ""),
      outstandingAdjustments: Array.isArray(next.outstanding_adjustments) ? next.outstanding_adjustments.join("\n") : "",
      projectionHorizon: String(next.projection_horizon ?? ""),
      reconciliationReference: String(next.reconciliation_reference ?? ""),
    });
    setSaveMessage("");
  }, [basis, state?.basis_details]);
  const changeDetails = (change: Partial<typeof details>) => {
    setDetails((current) => ({ ...current, ...change }));
    setSaveMessage("");
  };
  const saveDetails = async () => {
    await onUpdateState({ basis_details: basisPayload(basis, details) });
    setSaveMessage(basis === "ACTUAL" ? "Source status saved." : basis === "PROVISIONAL" ? "Provisional details saved." : "Projection details saved.");
  };
  const content = basis === "PROJECTED"
    ? {
        label: "Projected statements",
        title: "Describe how the projected figures were prepared",
        description: "Enter the forecast period, method, and assumptions used. Lexical uses your projected balances and does not invent assumptions.",
      }
    : basis === "PROVISIONAL"
      ? {
          label: "Provisional statements",
          title: "Record what is still provisional",
          description: "Identify any year-end adjustments that are still pending and state the limitation that must appear with the statements.",
        }
      : {
          label: "Actual statements",
          title: "Confirm that the imported balances are final",
          description: "This confirmation tells Lexical that all year-end entries are posted and the reporting-period trial balance is ready for statement preparation. It does not alter any amount.",
        };

  return (
    <section className={`basis-workflow basis-${basis.toLowerCase()}`} aria-label={content.label}>
      <div className="basis-copy">
        <span className="basis-label">Statement basis: {content.label}</span>
        <h3>{content.title}</h3>
        <p>{content.description}</p>
      </div>
      <div className="basis-inputs">
        {basis === "ACTUAL" ? <><label className="check-row"><input checked={details.balancesFinalised} onChange={(event: { target: { checked: boolean } }) => changeDetails({ balancesFinalised: event.target.checked })} type="checkbox" />Yes, all year-end entries are posted and the trial balance is final</label><Field help="Optional. Enter your firm's working-paper number, file name, or review reference so another accountant can trace this confirmation." label="Where was this checked?" value={details.reconciliationReference} onChange={(value) => changeDetails({ reconciliationReference: value })} /></> : null}
        {basis === "PROVISIONAL" ? <><label className="field"><span>Are year-end adjustments still pending?</span><select value={details.adjustmentStatus} onChange={(event: { target: { value: string } }) => changeDetails({ adjustmentStatus: event.target.value })}><option value="NONE">No pending adjustments identified</option><option value="OUTSTANDING">Yes, adjustments remain outstanding</option></select></label>{details.adjustmentStatus === "OUTSTANDING" ? <label className="field"><span>List each pending adjustment</span><textarea value={details.outstandingAdjustments} onChange={(event: { target: { value: string } }) => changeDetails({ outstandingAdjustments: event.target.value })} /></label> : null}<label className="field"><span>Statement limitation shown to readers</span><textarea value={details.limitation} onChange={(event: { target: { value: string } }) => changeDetails({ limitation: event.target.value })} /></label></> : null}
        {basis === "PROJECTED" ? <><Field label="Projection period" value={details.projectionHorizon} onChange={(value) => changeDetails({ projectionHorizon: value })} /><label className="field"><span>How were the figures projected?</span><textarea value={details.methodology} onChange={(event: { target: { value: string } }) => changeDetails({ methodology: event.target.value })} /></label><label className="field"><span>Key assumptions, one per line</span><textarea value={details.assumptions} onChange={(event: { target: { value: string } }) => changeDetails({ assumptions: event.target.value })} /></label><label className="field"><span>Statement limitation shown to readers</span><textarea value={details.limitation} onChange={(event: { target: { value: string } }) => changeDetails({ limitation: event.target.value })} /></label></> : null}
        <div className="save-row">
          <button className="primary" disabled={busy || !canPrepare || (basis === "ACTUAL" && !details.balancesFinalised)} onClick={() => void saveDetails()} type="button">{basis === "ACTUAL" ? "Save source confirmation" : basis === "PROVISIONAL" ? "Save provisional details" : "Save projection details"}</button>
          {saveMessage ? <span className="inline-save-confirmation"><CheckCircle2 aria-hidden="true" size={15} />{saveMessage}</span> : null}
        </div>
      </div>
    </section>
  );
}

function basisPayload(basis: string, details: { adjustmentStatus: string; assumptions: string; balancesFinalised: boolean; limitation: string; methodology: string; outstandingAdjustments: string; projectionHorizon: string; reconciliationReference: string }): Record<string, Record<string, unknown>> {
  if (basis === "PROJECTED") return { projected: { assumptions: evidenceLines(details.assumptions), limitation_statement: details.limitation, methodology: details.methodology, projection_horizon: details.projectionHorizon } };
  if (basis === "PROVISIONAL") return { provisional: { adjustment_status: details.adjustmentStatus, limitation_statement: details.limitation, outstanding_adjustments: evidenceLines(details.outstandingAdjustments) } };
  return { actual: { balances_finalised: details.balancesFinalised, reconciliation_reference: details.reconciliationReference } };
}

function evidenceLines(value: string) {
  return value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
}

function ImportNotice({ text }: { text: string }) {
  return (
    <div className="import-notice">
      <AlertCircle aria-hidden="true" size={14} />
      <span>
        <strong>Important Notice to Preparers:</strong> This engine prepares financial statements from accounting data exported from your ERP or accounting software. The quality and accuracy of the financial statements are directly dependent on the completeness and correctness of the source data. All books of account must be finalised, all year-end adjustments must be passed, and all ledger balances must be verified and reconciled before importing data into this system. Importing unfinalised or unadjusted data will produce sub-optimal or incorrect output. The CA firm is responsible for verifying the source data before importing. {text}
      </span>
    </div>
  );
}

function SourceCardStatus({ fileName, importedAt, title }: { fileName?: string | null; importedAt: string | null; title: string }) {
  if (!fileName) return null;
  return (
    <div className="source-status-inline">
      <CheckCircle2 aria-hidden="true" size={16} />
      <div>
        <strong>{fileName || title}</strong>
        <span>{importedAt ? `Imported on ${formatImportDate(importedAt)}` : "Imported source data is available."}</span>
      </div>
    </div>
  );
}

function SourceSummary({ state }: { state: EngagementState | null }) {
  const [showLog, setShowLog] = useState(false);
  const allIssues = state?.validations.import_issues ?? [];
  const errors = allIssues.filter((issue) => issue.severity === "HARD_BLOCK" || issue.severity === "ERROR");
  const warnings = allIssues.filter((issue) => issue.severity === "WARNING");
  const processed = sourceProcessed(state);
  const hasErrors = errors.length > 0;

  const tileClass = hasErrors ? "status-tile error" : processed ? "status-tile success" : "status-tile neutral";
  const statusLabel = hasErrors ? "Import Failed" : processed ? "Import Successful" : "No import processed";
  const statusDesc = hasErrors
    ? "The source file was received, but processing found blocking errors."
    : processed
      ? "Trial balance imported with no blocking errors."
      : "Upload XML or import from Zoho to populate notes.";

  return (
    <>
      <section className="ingestion-status-row">
        <div className={tileClass}>
          {hasErrors ? <AlertCircle aria-hidden="true" size={20} /> : <CheckCircle2 aria-hidden="true" size={20} />}
          <div>
            <strong>{statusLabel}</strong>
            <span>{statusDesc}</span>
          </div>
        </div>
        <div className="count-tile">
          <AlertCircle aria-hidden="true" size={20} /> <strong>{errors.length}</strong> Errors
        </div>
        <div className="count-tile">
          <TriangleAlert aria-hidden="true" size={20} /> <strong>{warnings.length}</strong> Warnings
        </div>
        <button aria-expanded={showLog} onClick={() => setShowLog((current) => !current)} type="button">{showLog ? "Hide import log" : "View import log"}</button>
      </section>
      {showLog ? <ImportLog entries={state?.source_data.import_log ?? []} /> : null}
      {allIssues.length ? <IssueList empty="No import errors or warnings." issues={allIssues} /> : null}
    </>
  );
}

function TrialBalanceTable({ state }: { state: EngagementState | null }) {
  const rows = state?.source_data.trial_balance ?? [];
  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <h3>Imported Trial Balance</h3>
          <p>Source: {state?.source_data.trial_balance_summary.primary_file_name ?? "Not imported"}</p>
        </div>
        <span className="amount-toggle">Amounts in INR</span>
      </div>
      {!rows.length ? <p className="muted">Imported trial balance will appear here after XML or Zoho processing.</p> : null}
      <div className="table-wrap">
        <table aria-label="Imported trial balance">
          <thead>
            <tr>
              <th>#</th>
              <th>Particulars</th>
              <th>Account Code</th>
              <th>Debit (INR)</th>
              <th>Credit (INR)</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => {
              const closing = Number(row.closing_balance_cy ?? 0);
              return (
                <tr key={row.ledger_id ?? row.ledger_name}>
                  <td>{index + 1}</td>
                  <td>{row.ledger_name}</td>
                  <td>{row.account_code ?? "-"}</td>
                  <td>{closing < 0 ? money(Math.abs(closing)) : "-"}</td>
                  <td>{closing > 0 ? money(closing) : "-"}</td>
                </tr>
              );
            })}
            {rows.length ? (
              <tr className="total-row">
                <td />
                <td />
                <td>Total</td>
                <td>{money(state?.source_data.trial_balance_summary.debit_total_cy)}</td>
                <td>{money(state?.source_data.trial_balance_summary.credit_total_cy)}</td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ImportLog({ entries }: { entries: Array<Record<string, unknown> & { source_files?: Array<Record<string, unknown>> }> }) {
  return (
    <section className="panel" aria-label="Import log">
      <h3>Import evidence</h3>
      {!entries.length ? <p className="empty-state">No import attempts recorded for this engagement.</p> : null}
      {entries.map((entry, index) => {
        const files = entry.source_files ?? [];
        return (
          <div className="import-log-entry" key={String(entry.ingestion_id ?? index)}>
            <div className="panel-heading"><strong>{String(entry.source_channel ?? "Source import")}</strong><span>{formatImportDate(String(entry.imported_at ?? entry.created_at ?? ""))}</span></div>
            <dl className="detail-list"><div><dt>Status</dt><dd>{String(entry.status ?? "Unknown")}</dd></div><div><dt>Package hash</dt><dd className="hash-value">{String(entry.sha256_hex ?? entry.source_package_sha256 ?? "Not recorded")}</dd></div></dl>
            {files.length ? <table className="compact-table"><thead><tr><th>Role</th><th>File</th><th>SHA-256</th><th>Bytes</th></tr></thead><tbody>{files.map((file, fileIndex) => <tr key={String(file.source_file_id ?? fileIndex)}><td>{String(file.role ?? file.file_role ?? "Source")}</td><td>{String(file.file_name ?? "Unnamed file")}</td><td className="hash-value">{String(file.sha256_hex ?? "Not recorded")}</td><td>{String(file.byte_size ?? "-")}</td></tr>)}</tbody></table> : <p className="muted">No per-file evidence was returned for this import.</p>}
          </div>
        );
      })}
    </section>
  );
}

function supportingFileNeeds(state: EngagementState | null) {
  if (!sourceProcessed(state)) return [];
  const mappings = state?.classification.mappings ?? [];
  const needs: Array<{ role: keyof TallyPackageFiles; reason: string }> = [];
  const hasMappedBalance = (note: string) => mappings.some((item) => item.icai_note.startsWith(note) && Math.abs(Number(item.closing_balance)) > 0.01);
  if ((state?.validations.import_issues ?? []).some((issue) => issue.code === "TALLY_TRIAL_BALANCE_OPENING_BALANCES_REQUIRED")) {
    needs.push({ role: "ledger_master", reason: "Add Ledger master XML to supply opening balances and parent groups that are absent from the Trial Balance export." });
  }
  if (hasMappedBalance("NOTE_16") && !(state?.source_data.trade_receivables_billwise ?? []).length) {
    needs.push({ role: "bills_receivable", reason: "Add Bills receivable XML to prepare the trade-receivable ageing and party details." });
  }
  if (hasMappedBalance("NOTE_9") && !(state?.source_data.trade_payables_billwise ?? []).length) {
    needs.push({ role: "bills_payable", reason: "Add Bills payable XML to prepare creditor and MSME details." });
  }
  const inventoryApplies = state?.entity.preparation_profile?.operations?.has_inventory === true || hasMappedBalance("NOTE_15");
  if (inventoryApplies && !(state?.source_data.stock_summary ?? []).length) {
    needs.push({ role: "stock_summary", reason: "Add Stock summary XML because this entity has inventory but no item-wise stock details were imported." });
  }
  return needs;
}

function formatImportDate(value: string) {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat("en-IN", {
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    month: "2-digit",
    year: "numeric",
  }).format(parsed);
}
