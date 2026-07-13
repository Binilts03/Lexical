import { AlertCircle, CheckCircle2, Link2, TriangleAlert, UploadCloud } from "lucide-react";
import type { EngagementState, TallyPackageFiles } from "../api/types";
import { Alert, Field, FileField, IssueList, Page } from "../components/Primitives";
import { money } from "../workflow/format";
import { sourceProcessed, statementBasisImportNotice } from "../workflow/model";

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
  const importLog = state?.source_data.import_log ?? [];
  const latestImport = importLog[importLog.length - 1];
  const latestImportAt = typeof latestImport?.imported_at === "string" ? latestImport.imported_at : null;
  const hasXmlFile = Object.values(files).some(Boolean);
  const hasSourceData = sourceProcessed(state);
  return (
    <Page title="Data Ingestion">
      {error ? <Alert tone="error">{error}</Alert> : null}
      <Alert tone="warning"><strong>Important notice to preparers:</strong> {statementBasisImportNotice(state?.meta.statement_basis)}</Alert>
      <div className="ingestion-grid">
        <section className="panel source-card">
          <UploadCloud aria-hidden="true" className="source-icon" size={34} />
          <div>
            <h3>Upload XML File</h3>
            <p>Upload trial balance XML exported from your accounting software.</p>
            <FileField label="Upload XML" onChange={(value) => onPickFile("ledger_master", value)} />
          </div>
          <SourceCardStatus
            fileName={state?.source_data.trial_balance_summary.primary_file_name}
            importedAt={latestImportAt}
            title="XML source"
          />
          {hasXmlFile || hasSourceData ? (
            <button disabled={busy || !canUseBackend || !hasXmlFile} onClick={onProcessXml} type="button">
              <UploadCloud aria-hidden="true" size={16} />
              {hasSourceData ? "Re-import XML" : "Process XML"}
            </button>
          ) : null}
        </section>
        <section className="panel source-card">
          <Link2 aria-hidden="true" className="source-icon" size={34} />
          <div>
            <h3>Import from Zoho Books</h3>
            <p>Secure import directly from Zoho Books.</p>
            <button className="reimport-button" disabled={busy || !canUseBackend} onClick={onAuthorizeZoho} type="button">
              Authorize Zoho
            </button>
            {zohoForm.authorizationUrl ? (
              <a className="zoho-auth-link" href={zohoForm.authorizationUrl} rel="noreferrer" target="_blank">
                Open authorization page
              </a>
            ) : null}
          </div>
          <SourceCardStatus
            fileName={sourceProcessed(state) ? "Zoho Books Import" : undefined}
            importedAt={latestImportAt}
            title="Zoho Books Import"
          />
          <div className="zoho-import-form">
            <Field label="Zoho organization ID" value={zohoForm.organizationId} onChange={(value) => setZohoForm((current) => ({ ...current, organizationId: value }))} />
            <Field label="Authorization code" value={zohoForm.authorizationCode} onChange={(value) => setZohoForm((current) => ({ ...current, authorizationCode: value }))} />
            <button disabled={busy || !canUseBackend || !zohoForm.organizationId || !zohoForm.authorizationCode || !zohoForm.authorizationState} onClick={onImportZoho} type="button">
              {sourceProcessed(state) ? "Re-import from Zoho" : "Import from Zoho"}
            </button>
          </div>
        </section>
      </div>
      <SourceSummary state={state} />
      <TrialBalanceTable state={state} />
    </Page>
  );
}

function SourceCardStatus({ fileName, importedAt, title }: { fileName?: string | null; importedAt: string | null; title: string }) {
  if (!fileName) return null;
  return (
    <div className="source-status">
      <CheckCircle2 aria-hidden="true" size={18} />
      <div>
        <strong>{fileName || title}</strong>
        <span>{importedAt ? `Imported on ${formatImportDate(importedAt)}` : "Imported source data is available."}</span>
        <em>Successfully imported</em>
      </div>
      <button aria-label={`Clear ${title}`} type="button">
        x
      </button>
    </div>
  );
}

function SourceSummary({ state }: { state: EngagementState | null }) {
  const issues = state?.validations.import_issues ?? [];
  const warnings = state?.validations.warnings ?? [];
  const processed = sourceProcessed(state);
  const hasErrors = issues.length > 0;
  return (
    <>
      <section className="ingestion-status-row">
        <div className={hasErrors ? "status-tile error" : processed ? "status-tile success" : "status-tile neutral"}>
          {hasErrors ? <AlertCircle aria-hidden="true" size={20} /> : <CheckCircle2 aria-hidden="true" size={20} />}
          <div>
            <strong>{hasErrors ? "Import Failed" : processed ? "Import Successful" : "No import processed"}</strong>
            <span>
              {hasErrors
                ? "The source file was received, but processing found blocking errors."
                : processed
                  ? "Trial balance imported with no blocking errors."
                  : "Upload XML or import from Zoho to populate notes."}
            </span>
          </div>
        </div>
        <div className="count-tile">
          <AlertCircle aria-hidden="true" size={20} /> <strong>{issues.length}</strong> Errors
        </div>
        <div className="count-tile">
          <TriangleAlert aria-hidden="true" size={20} /> <strong>{warnings.length}</strong> Warnings
        </div>
        <button type="button">View Import Log</button>
      </section>
      {issues.length || warnings.length ? <IssueList empty="No import errors or warnings." issues={[...issues, ...warnings]} /> : null}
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
