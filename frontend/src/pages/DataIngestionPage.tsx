import { AlertCircle, CheckCircle2, Link2, TriangleAlert, UploadCloud } from "lucide-react";
import { useState } from "react";
import type { EngagementState, TallyPackageFiles } from "../api/types";
import { Alert, Field, FileField, IssueList, Page } from "../components/Primitives";
import { money } from "../workflow/format";
import { sourceProcessed, statementBasisImportNotice } from "../workflow/model";

type ImportMethod = "xml" | "zoho";

export function DataIngestionPage({
  busy,
  canUseBackend,
  error,
  files,
  onAuthorizeZoho,
  onImportZoho,
  onPickFile,
  onProcessXml,
  setZohoForm,
  state,
  zohoForm,
}: {
  busy: boolean;
  canUseBackend: boolean;
  error: string | null;
  files: TallyPackageFiles;
  onAuthorizeZoho: () => void;
  onImportZoho: () => void;
  onPickFile: (role: keyof TallyPackageFiles, fileList: FileList | null) => void;
  onProcessXml: () => void;
  setZohoForm: (setter: (current: { authorizationCode: string; authorizationState: string; authorizationUrl: string; organizationId: string }) => { authorizationCode: string; authorizationState: string; authorizationUrl: string; organizationId: string }) => void;
  state: EngagementState | null;
  zohoForm: { authorizationCode: string; authorizationState: string; authorizationUrl: string; organizationId: string };
}) {
  const [importMethod, setImportMethod] = useState<ImportMethod>("xml");
  const importLog = state?.source_data.import_log ?? [];
  const latestImport = importLog[importLog.length - 1];
  const latestImportAt = typeof latestImport?.imported_at === "string" ? latestImport.imported_at : null;
  const hasXmlFile = Object.values(files).some(Boolean);
  const hasSourceData = sourceProcessed(state);
  const noticeText = statementBasisImportNotice(state?.meta.statement_basis);

  return (
    <Page title="Data Ingestion">
      {error ? <Alert tone="error">{error}</Alert> : null}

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
            <FileField fileName={files.ledger_master?.name} label="Choose XML file" onChange={(value) => onPickFile("ledger_master", value)} />
            {hasXmlFile || hasSourceData ? (
              <button className="primary" disabled={busy || !canUseBackend || !hasXmlFile} onClick={onProcessXml} type="button">
                <UploadCloud aria-hidden="true" size={16} />
                {hasSourceData ? "Re-import XML" : "Process XML"}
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
                <button className="reimport-button" disabled={busy || !canUseBackend} onClick={onAuthorizeZoho} type="button">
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
                  disabled={busy || !canUseBackend || !zohoForm.organizationId || !zohoForm.authorizationCode || !zohoForm.authorizationState}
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
      <TrialBalanceTable state={state} />
    </Page>
  );
}

function ImportNotice({ text }: { text: string }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <div className="import-notice">
      <AlertCircle aria-hidden="true" size={14} />
      <span>
        <strong>Before importing:</strong> Ensure balances are finalised and reconciled.
        {expanded ? (
          <> {text} <button className="notice-toggle" onClick={() => setExpanded(false)} type="button">Show less</button></>
        ) : (
          <> <button className="notice-toggle" onClick={() => setExpanded(true)} type="button">Learn more ↓</button></>
        )}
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
        <button type="button">View Import Log</button>
      </section>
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
        <label className="amount-toggle">
          <span>Show amounts in:</span>
          <select aria-label="Show amounts in" defaultValue="INR">
            <option>INR</option>
          </select>
        </label>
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

function formatImportDate(value: string) {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat("en-IN", {
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    month: "short",
    year: "numeric",
  }).format(parsed);
}
