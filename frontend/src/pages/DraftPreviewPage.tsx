import { FileSpreadsheet, FileText, Send } from "lucide-react";
import type { EngagementState } from "../api/types";
import { Alert, Facts, Page } from "../components/Primitives";
import { NoteEditor } from "../components/NoteEditor";
import { money } from "../workflow/format";
import type { VisibleNote } from "../workflow/notes";

export function DraftPreviewPage({
  busy,
  canUseBackend,
  error,
  manualInputs,
  notes,
  onChooseNote,
  onCreateExport,
  onSave,
  onSubmit,
  selectedNote,
  setManualInputs,
  state,
}: {
  busy: boolean;
  canUseBackend: boolean;
  error: string | null;
  manualInputs: Record<string, string>;
  notes: VisibleNote[];
  onChooseNote: (key: string) => void;
  onCreateExport: (format: "XLSX" | "PDF", mode: "DRAFT" | "FINAL") => void;
  onSave: () => void;
  onSubmit: () => void;
  selectedNote: VisibleNote | undefined;
  setManualInputs: (setter: (current: Record<string, string>) => Record<string, string>) => void;
  state: EngagementState | null;
}) {
  return (
    <Page title="Draft Preview">
      {error ? <Alert tone="error">{error}</Alert> : null}
      <div className="statement-grid">
        <StatementCard title="Balance Sheet" rows={statementRows(state?.statements.balance_sheet, balanceSheetLabels)} />
        <StatementCard title="Profit & Loss" rows={statementRows(state?.statements.profit_and_loss, profitLossLabels)} />
        <StatementCard title="Cash Flow" rows={statementRows(state?.statements.cash_flow, cashFlowLabels)} />
      </div>
      <section className="panel">
        <h3>Notes to financial statements</h3>
        <NoteEditor
          busy={busy}
          manualInputs={manualInputs}
          notes={notes}
          onChooseNote={onChooseNote}
          onSave={onSave}
          saveLabel="Save note edits"
          selectedNote={selectedNote}
          setManualInputs={setManualInputs}
          state={state}
        />
      </section>
      <div className="action-row">
        <button disabled={busy || !canUseBackend || !state?.export.ready_for_draft} onClick={() => onCreateExport("XLSX", "DRAFT")} type="button">
          <FileSpreadsheet aria-hidden="true" size={16} />
          Generate draft Excel
        </button>
        <button disabled={busy || !canUseBackend || !state?.export.ready_for_draft} onClick={() => onCreateExport("PDF", "DRAFT")} type="button">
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

const balanceSheetLabels = {
  current_assets_total_cy: "Current assets",
  current_liabilities_total_cy: "Current liabilities",
  non_current_assets_total_cy: "Non-current assets",
  non_current_liabilities_total_cy: "Non-current liabilities",
  owners_funds_total_cy: "Owners' funds",
  total_assets_cy: "Total assets",
  total_liabilities_cy: "Total liabilities",
  balance_difference_cy: "Balance difference",
};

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
