import { FileSpreadsheet, FileText, Send } from "lucide-react";
import type { EngagementState } from "../api/types";
import { Alert, Facts, Page } from "../components/Primitives";
import { NoteEditor } from "../components/NoteEditor";
import { money } from "../workflow/format";
import { isPdfSupported, ownersFundsLabel, reportingFrameworkLabel, statementBasisLabel } from "../workflow/model";
import type { VisibleNote } from "../workflow/notes";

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
  state,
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
  state: EngagementState | null;
}) {
  const needsNceConfirmation = Boolean(state?.entity.special_format_required && !state.entity.nce_format_confirmed);
  const pdfSupported = isPdfSupported(state);
  const basis = statementBasisLabel(state?.meta.statement_basis);

  return (
    <Page title="Draft Preview">
      {error ? <Alert tone="error">{error}</Alert> : null}
      {needsNceConfirmation ? (
        <section className="panel">
          <Alert tone="warning">This entity may have a specific statutory or NPO format. Confirm that the ICAI NCE format applies before final export.</Alert>
          <div className="action-row">
            <button disabled={busy || !canUseBackend} onClick={onConfirmNceFormat} type="button">
              Confirm NCE format applies
            </button>
          </div>
        </section>
      ) : null}
      <div className="statement-grid">
        <StatementCard title={`${basis} Balance Sheet`} rows={statementRows(state?.statements.balance_sheet, balanceSheetLabels(ownersFundsLabel(state)))} />
        <StatementCard title={`${basis} Profit & Loss`} rows={statementRows(state?.statements.profit_and_loss, profitLossLabels)} />
        <StatementCard title={`${basis} Cash Flow`} rows={statementRows(state?.statements.cash_flow, cashFlowLabels)} />
      </div>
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
          state={state}
        />
      </section>
      <div className="action-row">
        <button disabled={busy || !canUseBackend || !state?.export.ready_for_draft} onClick={() => onCreateExport("XLSX", "DRAFT")} type="button">
          <FileSpreadsheet aria-hidden="true" size={16} />
          Generate draft Excel
        </button>
        <button disabled={busy || !canUseBackend || !state?.export.ready_for_draft || !pdfSupported} onClick={() => onCreateExport("PDF", "DRAFT")} type="button" title={!pdfSupported ? `${reportingFrameworkLabel(state)} supports Excel export only.` : undefined}>
          <FileText aria-hidden="true" size={16} />
          Generate draft PDF
        </button>
        <button disabled={busy || !canUseBackend || !state?.export.ready_for_draft} onClick={onSubmit} type="button">
          <Send aria-hidden="true" size={16} />
          Submit draft for approval
        </button>
      </div>
    </Page>
  );
}

function StatementCard({ rows, title }: { rows: Array<[string, string]>; title: string }) {
  return (
    <section className="panel statement-card">
      <h3>{title}</h3>
      <Facts rows={rows.length ? rows : [["Status", "Not prepared"]]} />
    </section>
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
