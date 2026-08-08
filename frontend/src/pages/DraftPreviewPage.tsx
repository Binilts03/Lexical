import { CheckCircle2, Circle, FileSpreadsheet, FileText, Send } from "lucide-react";
import type { EngagementState } from "../api/types";
import { Alert, Page } from "../components/Primitives";
import { NoteEditor } from "../components/NoteEditor";
import { money } from "../workflow/format";
import { isPdfSupported, ownersFundsLabel, reportingFrameworkLabel, statementBasisLabel } from "../workflow/model";
import type { StructuredSchedule, VisibleNote } from "../workflow/notes";

export function DraftPreviewPage({
  busy,
  canUseBackend,
  error,
  manualInputs,
  notes,
  onChooseNote,
  onApproveNote,
  onConfirmNceFormat,
  onCreateExport,
  onReturnNote,
  onSave,
  onSubmit,
  onSubmitNote,
  reviewComment,
  selectedNote,
  setReviewComment,
  setManualInputs,
  setStructuredSchedule,
  state,
  structuredSchedule,
}: {
  busy: boolean;
  canUseBackend: boolean;
  error: string | null;
  manualInputs: Record<string, string>;
  notes: VisibleNote[];
  onChooseNote: (key: string) => void;
  onApproveNote: (noteNumber: number) => void;
  onConfirmNceFormat: () => void;
  onCreateExport: (format: "XLSX" | "PDF", mode: "DRAFT" | "FINAL") => void;
  onReturnNote: (noteNumber: number, reason: string) => void;
  onSave: () => void;
  onSubmit: () => void;
  onSubmitNote: (noteNumber: number) => void;
  reviewComment: string;
  selectedNote: VisibleNote | undefined;
  setReviewComment: (value: string) => void;
  setManualInputs: (setter: (current: Record<string, string>) => Record<string, string>) => void;
  setStructuredSchedule: (schedule: StructuredSchedule | undefined) => void;
  state: EngagementState | null;
  structuredSchedule: StructuredSchedule | undefined;
}) {
  const needsNceConfirmation = Boolean(state?.entity.special_format_required && !state.entity.nce_format_confirmed);
  const pdfSupported = isPdfSupported(state);
  const basis = statementBasisLabel(state?.meta.statement_basis);
  const readyForDraft = Boolean(state?.export.ready_for_draft);

  // Build statement readiness items with blocking reason
  const dataIngested = Boolean(state?.source_data.trial_balance_summary.ledger_count);
  const bsRows = statementRows(state?.statements.balance_sheet, balanceSheetLabels(ownersFundsLabel(state)));
  const plRows = statementRows(state?.statements.profit_and_loss, profitLossLabels);
  const cfRows = statementRows(state?.statements.cash_flow, cashFlowLabels);

  const statements = [
    { title: `${basis} Balance Sheet`, rows: bsRows },
    { title: `${basis} Profit & Loss`, rows: plRows },
    { title: `${basis} Cash Flow`, rows: cfRows },
  ];
  const readyCount = statements.filter((s) => s.rows.length > 0).length;

  return (
    <Page title="Draft Preview">
      {error ? <Alert tone="error">{error}</Alert> : null}
      {needsNceConfirmation ? (
        <section className="panel">
          <Alert tone="warning">This entity may have a specific statutory or NPO format. Confirm that the ICAI NCE format applies before final export.</Alert>
          <div className="action-row">
            <button className="primary" disabled={busy || !canUseBackend} onClick={onConfirmNceFormat} type="button">
              Confirm NCE format applies
            </button>
          </div>
        </section>
      ) : null}

      {/* Readiness checklist replacing 3 equal cards */}
      <section className="panel dp-readiness-panel">
        <div className="dp-readiness-header">
          <h3>Financial Statements</h3>
          <span className={`ud-badge ${readyCount === 3 ? "badge-ok" : "badge-warn"}`}>
            {readyCount === 3
              ? <><CheckCircle2 aria-hidden="true" size={12} /> All 3 ready</>
              : `${readyCount} of 3 ready`}
          </span>
        </div>
        <ul className="dp-checklist">
          {statements.map(({ title, rows }) => {
            const ready = rows.length > 0;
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
                        ? <>Awaiting data ingestion — <a href="/upload">go to Step 1 →</a></>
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

      <section className="panel">
        <h3>Notes to financial statements</h3>
        <NoteEditor
          busy={busy}
          manualInputs={manualInputs}
          notes={notes}
          onChooseNote={onChooseNote}
          onApproveNote={onApproveNote}
          onReturnNote={onReturnNote}
          onSave={onSave}
          onSubmitNote={onSubmitNote}
          reviewComment={reviewComment}
          saveLabel="Save note edits"
          selectedNote={selectedNote}
          setReviewComment={setReviewComment}
          setManualInputs={setManualInputs}
          setStructuredSchedule={setStructuredSchedule}
          state={state}
          structuredSchedule={structuredSchedule}
        />
      </section>

      {/* Bottom action area with gate message */}
      <div className="dp-action-section">
        {!readyForDraft && (
          <p className="dp-gate-hint">
            Complete all 3 statements to enable draft generation and submission.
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
          <button className="primary" disabled={busy || !canUseBackend || !readyForDraft} onClick={onSubmit} type="button">
            <Send aria-hidden="true" size={16} />
            Submit draft for approval
          </button>
        </div>
      </div>
    </Page>
  );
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
