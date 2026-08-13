import { AlertCircle, CheckCircle2, TriangleAlert, UploadCloud } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type {
  EngagementState,
  EngagementStateUpdatePayload,
  PriorEngagementCandidate,
  SourceAnalysisCommitPayload,
  SourceAnalysisFormat,
  SourceAnalysisPurpose,
  SourceAnalysisResponse,
} from "../api/types";
import { ComparativePanel } from "../components/ComparativePanel";
import { Alert, Field, FileField, IssueList, Page } from "../components/Primitives";
import { SourceAnalysisReview } from "../components/SourceAnalysisReview";
import { money } from "../workflow/format";
import { sourceProcessed } from "../workflow/model";

type CurrentSourceChoice = "" | "TALLY" | "ZOHO" | "XLSX";

export function DataIngestionPage({
  busy,
  canPrepare,
  canReview,
  canUseBackend,
  error,
  onAnalyzeSource,
  onAuthorizeZoho,
  onApplyPrior,
  onCommitSourceAnalysis,
  onImportZoho,
  onOpenPreparation,
  onPreviewPrior,
  onReviewComparativeSourceVersion,
  onSubmitComparativeSourceVersion,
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
  onAnalyzeSource: (file: File, purpose: SourceAnalysisPurpose, sourceFormat: SourceAnalysisFormat, positiveValuesRepresent?: "DEBIT" | "CREDIT", preprocessingAcknowledged?: boolean) => Promise<SourceAnalysisResponse>;
  onAuthorizeZoho: () => void;
  onApplyPrior: (priorEngagementId: string) => Promise<void>;
  onCommitSourceAnalysis: (payload: SourceAnalysisCommitPayload) => Promise<void>;
  onImportZoho: () => void;
  onOpenPreparation: () => void;
  onPreviewPrior: (priorEngagementId: string) => Promise<void>;
  onReviewComparativeSourceVersion: (approve: boolean, comment: string) => Promise<void>;
  onSubmitComparativeSourceVersion: (comment: string) => Promise<void>;
  onUpdateState: (payload: EngagementStateUpdatePayload) => Promise<boolean | void>;
  priorCandidates: PriorEngagementCandidate[];
  rollForwardPreview: Record<string, unknown> | null;
  setZohoForm: (setter: (current: { authorizationCode: string; authorizationState: string; authorizationUrl: string; organizationId: string }) => { authorizationCode: string; authorizationState: string; authorizationUrl: string; organizationId: string }) => void;
  state: EngagementState | null;
  zohoForm: { authorizationCode: string; authorizationState: string; authorizationUrl: string; organizationId: string };
}) {
  const sourcePurpose: SourceAnalysisPurpose = "CURRENT_TRIAL_BALANCE";
  const [sourceChoice, setSourceChoice] = useState<CurrentSourceChoice>("");
  const [tallyFormat, setTallyFormat] = useState<"TALLY_XML" | "TALLY_NCE_XML">("TALLY_XML");
  const [sourceFile, setSourceFile] = useState<File | null>(null);
  const [sourceFileInputKey, setSourceFileInputKey] = useState(0);
  const [sourceAnalysis, setSourceAnalysis] = useState<SourceAnalysisResponse | null>(null);
  const [positiveValuesRepresent, setPositiveValuesRepresent] = useState<"" | "DEBIT" | "CREDIT">("");
  const [limitationsAcknowledged, setLimitationsAcknowledged] = useState(false);
  const analysisRequestId = useMemo(() => ({ current: 0 }), []);
  const importLog = state?.source_data.import_log ?? [];
  const latestImport = importLog[importLog.length - 1];
  const latestImportAt = typeof latestImport?.imported_at === "string" ? latestImport.imported_at : null;
  const hasSourceData = sourceProcessed(state);
  const noticeText = "Import only finalised, verified, and reconciled balances with all year-end adjustments posted.";
  const supportingNeeds = supportingFileNeeds(state);
  const engagementLoaded = state !== null;

  useEffect(() => {
    analysisRequestId.current += 1;
    setSourceFile(null);
    setSourceAnalysis(null);
    setLimitationsAcknowledged(false);
    setSourceFileInputKey((current) => current + 1);
  }, [state?.meta.engagement_id, sourceChoice, tallyFormat]);

  async function analyzeCurrentSource() {
    if (!sourceFile || sourceChoice === "ZOHO") return;
    const file = sourceFile;
    const sourceFormat: SourceAnalysisFormat = sourceChoice === "TALLY" ? tallyFormat : "XLSX";
    const requestId = ++analysisRequestId.current;
    setSourceAnalysis(null);
    try {
      const response = await onAnalyzeSource(file, sourcePurpose, sourceFormat, positiveValuesRepresent || undefined, limitationsAcknowledged);
      if (requestId === analysisRequestId.current) {
        setSourceFile(null);
        setSourceFileInputKey((current) => current + 1);
        setSourceAnalysis(response);
      }
    } catch {
      // The parent displays the API error; keep the local file available for retry.
    }
  }

  async function commitCurrentSource(payload: SourceAnalysisCommitPayload) {
    try {
      await onCommitSourceAnalysis(payload);
      setSourceAnalysis(null);
    } catch {
      // Keep the in-memory analysis available so the preparer can retry confirmation.
    }
  }

  return (
    <Page title="Sources">
      {error ? <Alert tone="error">{error}</Alert> : null}
      {!engagementLoaded ? <Alert>Loading the selected engagement before source inputs become available.</Alert> : null}
      {!canPrepare && canUseBackend ? <Alert>This engagement is read-only for your account. Only its assigned processor can import or change source data.</Alert> : null}

      <SourceFinalisation busy={busy} canPrepare={canPrepare && engagementLoaded} onUpdateState={onUpdateState} state={state} />
      {/* Collapsible notice — compact by default */}
      <ImportNotice text={noticeText} />

      {/* Method switcher — radio/tab toggle instead of two equal cards */}
      <section className="panel import-method-panel">
        <div className="source-selector-heading">
          <div><h3>Current-year trial balance</h3><p>Choose the source format exported by your accounting system.</p></div>
          <span className="period-context">Current period: {periodRange(state?.period?.start, state?.period?.end)}</span>
        </div>
        <fieldset className="choice-grid source-system-choices" disabled={busy || !canPrepare}>
          <legend>Accounting source</legend>
          <label className={sourceChoice === "TALLY" ? "choice-card selected" : "choice-card"}><input checked={sourceChoice === "TALLY"} name="current-source" onChange={() => setSourceChoice("TALLY")} type="radio" /><span><strong>Tally</strong><small>Analyse an ordinary or NCE XML export.</small></span></label>
          <label className={sourceChoice === "ZOHO" ? "choice-card selected" : "choice-card"}><input checked={sourceChoice === "ZOHO"} name="current-source" onChange={() => setSourceChoice("ZOHO")} type="radio" /><span><strong>Zoho Books</strong><small>Authorize and import directly from your organisation.</small></span></label>
          <label className={sourceChoice === "XLSX" ? "choice-card selected" : "choice-card"}><input checked={sourceChoice === "XLSX"} name="current-source" onChange={() => setSourceChoice("XLSX")} type="radio" /><span><strong>Excel</strong><small>Analyse a structured trial-balance workbook.</small></span></label>
        </fieldset>
        {sourceChoice === "TALLY" ? <label className="field"><span>Tally export format</span><select disabled={busy || !canPrepare} onChange={(event: { target: { value: string } }) => setTallyFormat(event.target.value as typeof tallyFormat)} value={tallyFormat}><option value="TALLY_XML">Ordinary Tally XML</option><option value="TALLY_NCE_XML">Tally NCE XML</option></select></label> : null}
        {sourceChoice && sourceChoice !== "ZOHO" ? (
          <div className="import-form-area">
            <div className="primary-file-step">
              <span>1</span>
              <div>
                <h3>Select a file for one-time analysis</h3>
                <FileField accept={acceptForFormat(sourceChoice === "TALLY" ? tallyFormat : "XLSX")} disabled={busy || !canPrepare} fileName={sourceFile?.name} help="The original file is discarded after analysis and must be uploaded again if this page is refreshed." key={sourceFileInputKey} label={fileLabel(sourceChoice === "TALLY" ? tallyFormat : "XLSX", sourcePurpose)} onChange={(fileList) => setSourceFile(Array.from(fileList ?? [])[0] ?? null)} />
              </div>
            </div>
            {sourceChoice === "XLSX" ? <label className="field sign-convention-field"><span>Positive signed balances represent</span><select onChange={(event: { target: { value: string } }) => setPositiveValuesRepresent(event.target.value as "" | "DEBIT" | "CREDIT")} value={positiveValuesRepresent}><option value="">Auto-detect from debit/credit columns</option><option value="DEBIT">Debit balances</option><option value="CREDIT">Credit balances</option></select><small>Use this only for a single signed-balance column.</small></label> : null}
            <label className="check-row"><input checked={limitationsAcknowledged} onChange={(event: { target: { checked: boolean } }) => setLimitationsAcknowledged(event.target.checked)} type="checkbox" /><span>{sourceAcknowledgement(sourceChoice === "TALLY" ? tallyFormat : "XLSX")}</span></label>
            <button className="primary" disabled={busy || !canUseBackend || !canPrepare || !engagementLoaded || !sourceFile || !limitationsAcknowledged} onClick={() => void analyzeCurrentSource()} type="button"><UploadCloud aria-hidden="true" size={16} />{busy ? "Analysing…" : "Analyse without retaining file"}</button>
            <SourceCardStatus available={hasSourceData} importedAt={latestImportAt} title="Confirmed normalized source" />
          </div>
        ) : sourceChoice === "ZOHO" ? (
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
              available={hasSourceData}
              importedAt={latestImportAt}
              title="Zoho Books Import"
            />
          </div>
        ) : <p className="muted">Select Tally, Zoho Books, or Excel to continue.</p>}
        {sourceAnalysis ? <SourceAnalysisReview analysisResponse={sourceAnalysis} busy={busy} onCommit={commitCurrentSource} onDiscard={() => setSourceAnalysis(null)} /> : null}
      </section>

      {hasSourceData ? (
        <section aria-labelledby="supporting-schedules-heading" className="panel supporting-schedules-panel">
          <div className="section-heading-row">
            <div><h3 id="supporting-schedules-heading">Recommended supporting schedules</h3><p className="muted">Add detail after the trial balance is confirmed. Supporting schedules enrich individual notes and never replace the primary trial balance.</p></div>
            <span className="status-pill warning">Upload support planned</span>
          </div>
          {supportingNeeds.length ? <div className="supporting-file-prompt" role="status"><TriangleAlert aria-hidden="true" size={18} /><div><strong>Details needed for this engagement</strong><ul>{supportingNeeds.map((need) => <li key={need.reason}>{need.reason}</li>)}</ul><p>Enter these details in User Data for now. Direct schedule-file analysis remains unavailable.</p></div></div> : <Alert tone="success">No additional supporting schedule has been identified from the current trial balance.</Alert>}
          <button className="button-link" onClick={onOpenPreparation} type="button">Enter supporting details in User Data</button>
        </section>
      ) : null}

      <SourceSummary state={state} />
      <ComparativePanel
        busy={busy}
        canPrepare={canPrepare && engagementLoaded}
        canReview={canReview && engagementLoaded}
        onAnalyzeSource={onAnalyzeSource}
        onApplyPrior={onApplyPrior}
        onCommitSourceAnalysis={onCommitSourceAnalysis}
        onPreviewPrior={onPreviewPrior}
        onReviewComparativeSourceVersion={onReviewComparativeSourceVersion}
        onSubmitComparativeSourceVersion={onSubmitComparativeSourceVersion}
        onUpdateState={onUpdateState}
        priorCandidates={priorCandidates}
        rollForwardPreview={rollForwardPreview}
        state={state}
      />
      <TrialBalanceTable state={state} />
    </Page>
  );
}

function SourceFinalisation({ busy, canPrepare, onUpdateState, state }: { busy: boolean; canPrepare: boolean; onUpdateState: (payload: EngagementStateUpdatePayload) => Promise<boolean | void>; state: EngagementState | null }) {
  const stored = state?.source_confirmation ?? {};
  const [saveMessage, setSaveMessage] = useState("");
  const [details, setDetails] = useState({
    balancesFinalised: Boolean(stored.balances_finalised),
    reconciliationReference: String(stored.reconciliation_reference ?? ""),
  });
  useEffect(() => {
    const next = state?.source_confirmation ?? {};
    setDetails({
      balancesFinalised: Boolean(next.balances_finalised),
      reconciliationReference: String(next.reconciliation_reference ?? ""),
    });
    setSaveMessage("");
  }, [state?.source_confirmation]);
  const changeDetails = (change: Partial<typeof details>) => {
    setDetails((current) => ({ ...current, ...change }));
    setSaveMessage("");
  };
  const saveDetails = async () => {
    setSaveMessage("");
    const saved = await onUpdateState({ source_confirmation: { balances_finalised: details.balancesFinalised, reconciliation_reference: details.reconciliationReference } });
    if (saved === false) return;
    setSaveMessage("Source status saved.");
  };

  return (
    <section className="source-finalisation" aria-label="Source finalisation">
      <div className="source-finalisation-copy">
        <span className="source-finalisation-label">Source confirmation</span>
        <h3>Confirm that the imported balances are final</h3>
        <p>This confirmation tells Lexical that all year-end entries are posted and the reporting-period trial balance is ready for statement preparation. It does not alter any amount.</p>
      </div>
      <div className="source-finalisation-inputs">
        <label className="check-row"><input checked={details.balancesFinalised} onChange={(event: { target: { checked: boolean } }) => changeDetails({ balancesFinalised: event.target.checked })} type="checkbox" />Yes, all year-end entries are posted and the trial balance is final</label>
        <Field help="Optional. Enter your firm's working-paper number, file name, or review reference so another accountant can trace this confirmation." label="Where was this checked?" value={details.reconciliationReference} onChange={(value) => changeDetails({ reconciliationReference: value })} />
        <div className="save-row">
          <button className="primary" disabled={busy || !canPrepare || !details.balancesFinalised} onClick={() => void saveDetails()} type="button">Save source confirmation</button>
          {saveMessage ? <span className="inline-save-confirmation"><CheckCircle2 aria-hidden="true" size={15} />{saveMessage}</span> : null}
        </div>
      </div>
    </section>
  );
}

function ImportNotice({ text }: { text: string }) {
  return (
    <div className="import-notice">
      <AlertCircle aria-hidden="true" size={14} />
      <details>
        <summary><strong>Before importing: use the final, reconciled trial balance</strong></summary>
        <p>Post all applicable year-end entries and resolve known ledger differences before analysis. Lexical proposes figures for your review; your firm remains responsible for confirming the source and accepted amounts. {text}</p>
      </details>
    </div>
  );
}

function SourceCardStatus({ available, importedAt, title }: { available: boolean; importedAt: string | null; title: string }) {
  if (!available) return null;
  return (
    <div className="source-status-inline">
      <CheckCircle2 aria-hidden="true" size={16} />
      <div>
        <strong>{title}</strong>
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
    ? "The source analysis found blocking errors and no figures were confirmed."
    : processed
      ? "Trial balance imported with no blocking errors."
      : "Analyse a trial balance source or import from Zoho to populate notes.";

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
          <p>Source: {state?.source_data.trial_balance_summary.source_channel ?? "Not imported"}</p>
        </div>
        <span className="amount-toggle">Amounts in INR</span>
      </div>
      {!rows.length ? <p className="muted">The confirmed trial balance will appear here after source analysis or Zoho processing.</p> : null}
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
              const closing = signedDecimal(row.closing_balance_cy ?? 0);
              return (
                <tr key={row.ledger_id ?? row.ledger_name}>
                  <td>{index + 1}</td>
                  <td>{row.ledger_name}</td>
                  <td>{row.account_code ?? "-"}</td>
                  <td>{closing.sign < 0 ? money(closing.magnitude) : "-"}</td>
                  <td>{closing.sign > 0 ? money(closing.magnitude) : "-"}</td>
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

function ImportLog({ entries }: { entries: Array<Record<string, unknown>> }) {
  return (
    <section className="panel" aria-label="Import log">
      <h3>Import evidence</h3>
      {!entries.length ? <p className="empty-state">No import attempts recorded for this engagement.</p> : null}
      {entries.map((entry, index) => {
        return (
          <div className="import-log-entry" key={String(entry.import_id ?? index)}>
            <div className="panel-heading"><strong>{String(entry.source_format ?? entry.format ?? "Source import")}</strong><span>{formatImportDate(String(entry.confirmed_at ?? entry.imported_at ?? ""))}</span></div>
            <dl className="detail-list"><div><dt>Purpose</dt><dd>{String(entry.source_purpose ?? "Current trial balance")}</dd></div><div><dt>Normalized revision</dt><dd className="hash-value">{String(entry.normalized_revision_sha256 ?? "Legacy normalized record")}</dd></div><div><dt>Parser version</dt><dd>{String(entry.parser_version ?? "Not recorded")}</dd></div><div><dt>Original file</dt><dd>{entry.raw_file_retained === true ? "Retention exception recorded" : "Not retained"}</dd></div></dl>
          </div>
        );
      })}
    </section>
  );
}

function signedDecimal(value: number | string) {
  const match = /^([+-]?)(\d+(?:\.\d+)?)$/.exec(String(value).trim());
  if (!match || /^0+(?:\.0+)?$/.test(match[2])) return { magnitude: "0", sign: 0 };
  return { magnitude: match[2], sign: match[1] === "-" ? -1 : 1 };
}

function supportingFileNeeds(state: EngagementState | null) {
  if (!sourceProcessed(state)) return [];
  const mappings = state?.classification.mappings ?? [];
  const needs: Array<{ reason: string }> = [];
  const hasMappedBalance = (note: string) => mappings.some((item) => item.icai_note.startsWith(note) && Math.abs(Number(item.closing_balance)) > 0.01);
  if ((state?.validations.import_issues ?? []).some((issue) => issue.code === "TALLY_TRIAL_BALANCE_OPENING_BALANCES_REQUIRED")) {
    needs.push({ reason: "Ledger master detail is needed to supply opening balances and parent groups absent from the Trial Balance export." });
  }
  if (hasMappedBalance("NOTE_16") && !(state?.source_data.trade_receivables_billwise ?? []).length) {
    needs.push({ reason: "Bills receivable detail is needed to prepare the trade-receivable ageing and party details." });
  }
  if (hasMappedBalance("NOTE_9") && !(state?.source_data.trade_payables_billwise ?? []).length) {
    needs.push({ reason: "Bills payable detail is needed to prepare creditor and MSME details." });
  }
  const inventoryApplies = state?.entity.preparation_profile?.operations?.has_inventory === true || hasMappedBalance("NOTE_15");
  if (inventoryApplies && !(state?.source_data.stock_summary ?? []).length) {
    needs.push({ reason: "Stock summary detail is needed because this entity has inventory but no item-wise stock details were imported." });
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

function acceptForFormat(format: SourceAnalysisFormat) {
  if (format === "XLSX") return ".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  if (format === "PDF") return ".pdf,application/pdf";
  return ".xml,application/xml,text/xml";
}

function fileLabel(format: SourceAnalysisFormat, purpose: SourceAnalysisPurpose) {
  const subject = purpose === "PRIOR_FINANCIAL_STATEMENTS" ? "previous financial statements" : "trial balance";
  if (format === "XLSX") return `Select ${subject} Excel workbook`;
  if (format === "TALLY_NCE_XML") return `Select ${subject} Tally NCE XML`;
  return `Select ${subject} XML`;
}

function sourceAcknowledgement(format: SourceAnalysisFormat) {
  if (format === "XLSX") return "I understand that Lexical reads values and clearly identified ledger columns only; it does not run formulas, macros, or external links.";
  return "I confirm this is the intended accounting export. Lexical will analyse it once and will not retain the original file.";
}

function periodRange(start?: string | null, end?: string | null) {
  if (!start || !end) return "Not available";
  return `${formatPeriodDate(start)} to ${formatPeriodDate(end)}`;
}

function formatPeriodDate(value: string) {
  const parsed = new Date(`${value}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" }).format(parsed);
}
