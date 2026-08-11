import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { EngagementState, SourceAnalysisResponse } from "../api/types";
import "../test/setup";
import { ComparativePanel } from "./ComparativePanel";

describe("ComparativePanel", () => {
  it("shows the authoritative previous period and fails closed when it is missing", async () => {
    const user = userEvent.setup();
    renderPanel(stateWithPeriod(null));

    expect(screen.getByText(/Expected immediately preceding period: Not configured/i)).toBeInTheDocument();
    expect(screen.getByText(/Configure the exact immediately preceding reporting period first/i)).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: /Upload previous financial statements/i }));
    expect(screen.getByLabelText("Select previous statements Excel workbook")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Analyse previous statements" })).toBeDisabled();
  });

  it("enables Excel analysis only for a configured prior period", async () => {
    const user = userEvent.setup();
    renderPanel(stateWithPeriod({ end: "2025-03-31", start: "2024-04-01" }));

    expect(screen.getByText(/Expected immediately preceding period: 01\/04\/2024 to 31\/03\/2025/i)).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: /Upload previous financial statements/i }));
    expect(screen.getByText(/PDF and scanned-document analysis is temporarily unavailable/i)).toBeInTheDocument();
    expect(screen.getByLabelText("Select previous statements Excel workbook")).toBeEnabled();
  });

  it("does not restore a stale upload analysis after the preparer switches method", async () => {
    const user = userEvent.setup();
    let resolveAnalysis!: (value: SourceAnalysisResponse) => void;
    const pending = new Promise<SourceAnalysisResponse>((resolve) => { resolveAnalysis = resolve; });
    const onAnalyzeSource = vi.fn().mockReturnValue(pending);
    renderPanel(stateWithPeriod({ end: "2025-03-31", start: "2024-04-01" }), { onAnalyzeSource, priorCandidates: [{ engagement_id: "prior", is_recommended: true, period_end: "2025-03-31", period_start: "2024-04-01", statement_basis: "ACTUAL", status: "DRAFT" }] });

    await user.click(screen.getByRole("radio", { name: /Upload previous financial statements/i }));
    await user.upload(screen.getByLabelText("Select previous statements Excel workbook"), new File(["sheet"], "prior.xlsx", { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
    await user.click(screen.getByRole("checkbox", { name: /reads clear values and period headings only/i }));
    await user.click(screen.getByRole("button", { name: "Analyse previous statements" }));
    await user.click(screen.getByRole("radio", { name: /Use a prior engagement/i }));
    resolveAnalysis(comparativeAnalysis());
    await pending;
    await user.click(screen.getByRole("radio", { name: /Upload previous financial statements/i }));

    expect(screen.queryByRole("heading", { name: "Review proposed import" })).not.toBeInTheDocument();
  });

  it("discards an in-flight analysis when the selected engagement changes", async () => {
    const user = userEvent.setup();
    let resolveAnalysis!: (value: SourceAnalysisResponse) => void;
    const pending = new Promise<SourceAnalysisResponse>((resolve) => { resolveAnalysis = resolve; });
    const onAnalyzeSource = vi.fn().mockReturnValue(pending);
    const firstState = stateWithPeriod({ end: "2025-03-31", start: "2024-04-01" });
    const secondState = stateWithPeriod({ end: "2025-03-31", start: "2024-04-01" });
    secondState.meta.engagement_id = "another-engagement";
    const baseProps = panelProps(firstState, { onAnalyzeSource });
    const { rerender } = render(<ComparativePanel {...baseProps} />);

    await user.click(screen.getByRole("radio", { name: /Upload previous financial statements/i }));
    await user.upload(screen.getByLabelText("Select previous statements Excel workbook"), new File(["sheet"], "prior.xlsx", { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
    await user.click(screen.getByRole("checkbox", { name: /reads clear values and period headings only/i }));
    await user.click(screen.getByRole("button", { name: "Analyse previous statements" }));
    rerender(<ComparativePanel {...panelProps(secondState, { onAnalyzeSource })} />);
    resolveAnalysis(comparativeAnalysis());
    await pending;

    expect(screen.queryByRole("heading", { name: "Review proposed import" })).not.toBeInTheDocument();
  });

  it("keeps the selected previous-statements file available for retry after analysis fails", async () => {
    const user = userEvent.setup();
    const onAnalyzeSource = vi.fn().mockRejectedValue(new Error("Service unavailable"));
    renderPanel(stateWithPeriod({ end: "2025-03-31", start: "2024-04-01" }), { onAnalyzeSource });

    await user.click(screen.getByRole("radio", { name: /Upload previous financial statements/i }));
    const file = new File(["sheet"], "prior.xlsx", { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
    await user.upload(screen.getByLabelText("Select previous statements Excel workbook"), file);
    await user.click(screen.getByRole("checkbox", { name: /reads clear values and period headings only/i }));
    await user.click(screen.getByRole("button", { name: "Analyse previous statements" }));

    expect(onAnalyzeSource).toHaveBeenCalledWith(file, "PRIOR_FINANCIAL_STATEMENTS", "XLSX", undefined, true);
    expect(screen.getByText(/prior\.xlsx/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Analyse previous statements" })).toBeEnabled();
  });

  it("clears the selected previous-statements file after analysis succeeds", async () => {
    const user = userEvent.setup();
    renderPanel(stateWithPeriod({ end: "2025-03-31", start: "2024-04-01" }), { onAnalyzeSource: vi.fn().mockResolvedValue(comparativeAnalysis()) });

    await user.click(screen.getByRole("radio", { name: /Upload previous financial statements/i }));
    await user.upload(screen.getByLabelText("Select previous statements Excel workbook"), new File(["sheet"], "prior.xlsx", { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
    await user.click(screen.getByRole("checkbox", { name: /reads clear values and period headings only/i }));
    await user.click(screen.getByRole("button", { name: "Analyse previous statements" }));

    expect(await screen.findByRole("heading", { name: "Review proposed import" })).toBeInTheDocument();
    expect(screen.queryByText(/prior\.xlsx/)).not.toBeInTheDocument();
  });

  it("blocks reviewer approval for incomplete or period-mismatched evidence", () => {
    const state = stateWithPeriod({ end: "2025-03-31", start: "2024-04-01" });
    state.source_data.comparative_source_version = {
      completeness: { is_complete: false, missing_targets: ["BALANCE_SHEET_TOTAL"] },
      currency: "INR",
      edits: [],
      exceptions: [],
      expected_period: { end: "2025-03-31", start: "2024-04-01" },
      facts: [],
      normalized_revision_sha256: "a".repeat(64),
      period_end: "2024-03-31",
      period_start: "2023-04-01",
      prepared_by: "preparer",
      presentation_unit: "RUPEES",
      raw_file_retained: false,
      review_items: [{ accepted_amount: "100.00", action: "ACCEPTED", edited: false, excluded: false, fact_id: "assets", proposed_amount: "100.00", reason: null, target_code: "BS_TOTAL_ASSETS", target_label: "Total assets" }],
      selected_period: { end: "2024-03-31", start: "2023-04-01" },
      source_format: "XLSX",
      status: "SUBMITTED",
      validations: [],
      version_id: "version",
      version_number: 1,
    };
    renderPanel(state, { canPrepare: false, canReview: true });

    expect(screen.getByText(/source period does not exactly match/i)).toBeInTheDocument();
    expect(screen.getByText(/Missing statement lines: Balance Sheet Total/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve reviewed figures" })).toBeDisabled();
    expect(screen.getByText(/Re-upload the source if the reviewer needs to inspect its visual layout again/i)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "All comparative figures" })).toHaveAttribute("tabindex", "0");
    for (const heading of screen.getAllByRole("columnheader")) expect(heading).toHaveAttribute("scope", "col");
  });

  it("submits manual comparative decimals as strings without floating-point conversion", async () => {
    const user = userEvent.setup();
    const state = stateWithPeriod({ end: "2025-03-31", start: "2024-04-01" });
    state.source_data.trial_balance = [{ closing_balance_cy: "0", ledger_id: "bank", ledger_name: "Bank" }];
    const onUpdateState = vi.fn();
    renderPanel(state, { onUpdateState });

    await user.click(screen.getByRole("radio", { name: /Enter prior-year balances/i }));
    await user.type(screen.getByLabelText("Bank prior-year debit"), "9007199254740993.25");
    await user.click(screen.getByRole("button", { name: "Save comparative figures" }));

    expect(onUpdateState).toHaveBeenLastCalledWith({
      comparative_balances: { by_ledger_id: { bank: "-9007199254740993.25" }, by_ledger_name: {} },
      comparative_source: "MANUAL_ENTRY",
      is_first_year: false,
    });
  });
});

function renderPanel(state: EngagementState, overrides: Record<string, unknown> = {}) {
  return render(<ComparativePanel {...panelProps(state, overrides)} />);
}

function panelProps(state: EngagementState, overrides: Record<string, unknown> = {}) {
  return {
    busy: false,
    canPrepare: true,
    canReview: false,
    onAnalyzeSource: vi.fn(),
    onApplyPrior: vi.fn(),
    onCommitSourceAnalysis: vi.fn(),
    onPreviewPrior: vi.fn(),
    onReviewComparativeSourceVersion: vi.fn(),
    onSubmitComparativeSourceVersion: vi.fn(),
    onUpdateState: vi.fn(),
    priorCandidates: [],
    rollForwardPreview: null,
    state,
    ...overrides,
  };
}

function stateWithPeriod(comparative: { start: string; end: string } | null): EngagementState {
  return {
    classification: { mappings: [] },
    entity: { comparative_period: { ...comparative, source: "NONE" }, constitution: "PARTNERSHIP", name: "Demo Entity" },
    meta: { engagement_id: "engagement", entity_id: "entity", statement_basis: "ACTUAL", status: "DRAFT", tenant_id: "tenant" },
    period: { end: "2026-03-31", start: "2025-04-01" },
    source_data: { import_log: [], trial_balance: [] },
  } as unknown as EngagementState;
}

function comparativeAnalysis(): SourceAnalysisResponse {
  return {
    analysis_token: "analysis",
    analysis: {
      available_targets: [], currency: "INR", expected_period: { end: "2025-03-31", label: "FY 2024-25", start: "2024-04-01" }, expires_at: new Date(Date.now() + 60_000).toISOString(), facts: [], ignored_period_labels: [], issues: [], ledgers: [], purpose: "PRIOR_FINANCIAL_STATEMENTS", raw_file_retained: false, selected_period: { end: "2025-03-31", label: "FY 2024-25", start: "2024-04-01" }, sheets: [], source_format: "XLSX", unmapped_lines: [],
    },
  };
}
