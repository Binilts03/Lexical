import { CheckCircle2, Circle, FileSpreadsheet, FileText, Send } from "lucide-react";
import type { EngagementState, RemediationTarget } from "../api/types";
import { Alert, Page, RemediationList } from "../components/Primitives";
import { money } from "../workflow/format";
import { isPdfSupported, ownersFundsLabel, reportingFrameworkLabel, statementBasisLabel } from "../workflow/model";
import { hasAutofillData, type VisibleNote } from "../workflow/notes";

export function DraftPreviewPage({
  busy,
  canPrepare,
  canUseBackend,
  error,
  notes,
  onConfirmNceFormat,
  onCreateExport,
  onOpenPreparation,
  onOpenRemediation,
  onOpenSources,
  onSubmit,
  state,
}: {
  busy: boolean;
  canPrepare: boolean;
  canUseBackend: boolean;
  error: string | null;
  notes: VisibleNote[];
  onConfirmNceFormat: () => void;
  onCreateExport: (format: "XLSX" | "PDF", mode: "DRAFT" | "FINAL") => void;
  onOpenPreparation: () => void;
  onOpenRemediation: (target?: RemediationTarget) => void;
  onOpenSources: () => void;
  onSubmit: () => void;
  state: EngagementState | null;
}) {
  const needsNceConfirmation = Boolean(state?.entity.special_format_required && !state.entity.nce_format_confirmed);
  const pdfSupported = isPdfSupported(state);
  const basis = statementBasisLabel(state?.meta.statement_basis);
  const readyForDraft = Boolean(state?.export.ready_for_draft);
  const draftBlockers = state?.validations.hard_blockers ?? [];

  // Build statement readiness items with blocking reason
  const dataIngested = Boolean(state?.source_data.trial_balance_summary.ledger_count);
  const bsRows = statementRows(state?.statements.balance_sheet, balanceSheetLabels(ownersFundsLabel(state)));
  const plRows = statementRows(state?.statements.profit_and_loss, profitLossLabels);
  const cfRows = statementRows(state?.statements.cash_flow, cashFlowLabels);

  const statements = [
    { title: `${basis} Balance Sheet`, rows: bsRows },
    { title: `${basis} Profit & Loss`, rows: plRows },
    ...(state?.entity.cash_flow_included ? [{ title: `${basis} Cash Flow`, rows: cfRows }] : []),
  ];
  const readyCount = statements.filter((statement) => dataIngested && statement.rows.length > 0).length;
  const allStatementsReady = readyCount === statements.length;

  return (
    <Page title="Review">
      {error ? <Alert tone="error">{error}</Alert> : null}
      {needsNceConfirmation ? (
        <section className="panel">
          <Alert tone="warning">This entity may have a specific statutory or NPO format. Confirm that the ICAI NCE format applies before final export.</Alert>
          <div className="action-row">
            <button className="primary" disabled={busy || !canUseBackend || !canPrepare} onClick={onConfirmNceFormat} type="button">
              Confirm NCE format applies
            </button>
          </div>
        </section>
      ) : null}

      <section className="panel dp-readiness-panel">
        <div className="dp-readiness-header">
          <h3>Financial Statements</h3>
          <span className={`ud-badge ${allStatementsReady ? "badge-ok" : "badge-warn"}`}>
            {allStatementsReady
              ? <><CheckCircle2 aria-hidden="true" size={12} /> All {statements.length} ready</>
              : `${readyCount} of ${statements.length} ready`}
          </span>
        </div>
        <ul className="dp-checklist">
          {statements.map(({ title, rows }) => {
            const ready = dataIngested && rows.length > 0;
            return (
              <li key={title} className={`dp-check-item ${ready ? "dp-check-ok" : "dp-check-pending"}`}>
                {ready
                  ? <CheckCircle2 aria-hidden="true" size={16} className="dp-check-icon ok" />
                  : <Circle aria-hidden="true" size={16} className="dp-check-icon pending" />}
                <div className="dp-check-body">
                  <strong>{title}</strong>
                  {!ready && (
                    <span className="dp-check-reason">
                      {!dataIngested
                        ? <>Awaiting source data. <button onClick={onOpenSources} type="button">Open Sources</button></>
                        : "Not yet prepared"}
                    </span>
                  )}
                  {ready && (
                    <div className="dp-statement-mini">
                      {rows.slice(0, 3).map(([label, val]) => (
                        <span key={label}>{label}: <strong>{val}</strong></span>
                      ))}
                      {rows.length > 3 && <span className="muted">+{rows.length - 3} more lines</span>}
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </section>

      {!readyForDraft && draftBlockers.length ? (
        <section className="panel">
          <h3>Resolve before generating the draft</h3>
          <RemediationList blockers={draftBlockers} onOpen={onOpenRemediation} />
        </section>
      ) : null}

      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Notes to financial statements</h3>
            <p>This is the review proof. Edit note data once in Prepare.</p>
          </div>
          <button onClick={onOpenPreparation} type="button">Open preparation</button>
        </div>
        <div className="table-wrap">
          <table className="compact-table note-proof-table" aria-label="Note preparation and review status">
            <thead><tr><th>Note</th><th>Disclosure</th><th>Preparation</th><th>Review</th></tr></thead>
            <tbody>
              {notes.map(([key, note]) => {
                const prepared = hasAutofillData(state?.notes[key] ?? {});
                const review = state?.note_review[key]?.status;
                return (
                  <tr key={key}>
                    <td>{note.note_number}</td>
                    <td>{note.title}</td>
                    <td>{prepared ? "Source data available" : "Information required"}</td>
                    <td>{review ? humanizeStatus(review) : "Not submitted"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <div className="dp-action-section">
        {!readyForDraft && (
          <p className="dp-gate-hint">
            {draftBlockers.length ? `${draftBlockers.length} blocking item${draftBlockers.length === 1 ? "" : "s"} must be resolved before draft generation and submission.` : "Draft output is not ready. Review validation checks before continuing."}
          </p>
        )}
        <div className="action-row">
          <button disabled={busy || !canUseBackend || !readyForDraft} onClick={() => onCreateExport("XLSX", "DRAFT")} type="button">
            <FileSpreadsheet aria-hidden="true" size={16} />
            Generate draft Excel
          </button>
          <button
            disabled={busy || !canUseBackend || !readyForDraft || !pdfSupported}
            onClick={() => onCreateExport("PDF", "DRAFT")}
            type="button"
            title={!pdfSupported ? `${reportingFrameworkLabel(state)} supports Excel export only.` : undefined}
          >
            <FileText aria-hidden="true" size={16} />
            Generate draft PDF
          </button>
          <button className="primary" disabled={busy || !canUseBackend || !canPrepare || !readyForDraft} onClick={onSubmit} type="button">
            <Send aria-hidden="true" size={16} />
            Submit draft for approval
          </button>
        </div>
      </div>
    </Page>
  );
}

function humanizeStatus(value: string) {
  return value.toLowerCase().split("_").join(" ").replace(/^./, (character: string) => character.toUpperCase());
}

function statementRows(statement: unknown, labels: Record<string, string>) {
  if (!statement || typeof statement !== "object") return [];
  return Object.entries(labels).map(([key, label]) => [label, money((statement as Record<string, unknown>)[key])] as [string, string]);
}

const balanceSheetLabels = (ownersFunds: string) => ({
  current_assets_total_cy: "Current assets",
  current_liabilities_total_cy: "Current liabilities",
  non_current_assets_total_cy: "Non-current assets",
  non_current_liabilities_total_cy: "Non-current liabilities",
  owners_funds_total_cy: ownersFunds,
  total_assets_cy: "Total assets",
  total_liabilities_cy: "Total liabilities",
  balance_difference_cy: "Balance difference",
});

const profitLossLabels = {
  profit_before_tax_cy: "Profit before tax",
  profit_loss_for_year_cy: "Profit/loss for year",
  total_expenses_cy: "Total expenses",
  total_income_cy: "Total income",
};

const cashFlowLabels = {
  financing_activities: "Financing activities",
  investing_activities: "Investing activities",
  net_change_in_cash: "Net change in cash",
  operating_activities: "Operating activities",
};
