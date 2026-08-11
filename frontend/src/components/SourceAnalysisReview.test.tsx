import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { SourceAnalysisResponse } from "../api/types";
import "../test/setup";
import { SourceAnalysisReview } from "./SourceAnalysisReview";

describe("SourceAnalysisReview", () => {
  it("requires explicit review of every current-year ledger and sends only accepted rows", async () => {
    const user = userEvent.setup();
    const onCommit = vi.fn().mockResolvedValue(undefined);
    render(<SourceAnalysisReview analysisResponse={currentTrialBalanceAnalysis()} busy={false} onCommit={onCommit} onDiscard={vi.fn()} />);

    expect(screen.getByRole("table")).toHaveTextContent("Sales");
    expect(screen.getByRole("table")).toHaveTextContent("Sundry Debtors");
    expect(screen.getByRole("button", { name: "Confirm and import source" })).toBeDisabled();
    expect(screen.getByText("0 of 2 reviewed")).toBeInTheDocument();

    await user.type(screen.getByRole("searchbox", { name: "Search ledgers" }), "sales");
    expect(screen.getByRole("table")).toHaveTextContent("Sales");
    expect(screen.getByRole("table")).not.toHaveTextContent("Sundry Debtors");
    await user.clear(screen.getByRole("searchbox", { name: "Search ledgers" }));

    await user.click(screen.getByRole("checkbox", { name: "Reviewed Sales" }));
    await user.click(screen.getByRole("checkbox", { name: "Reviewed Sundry Debtors" }));
    await user.click(screen.getByRole("checkbox", { name: /I reviewed every displayed ledger/i }));
    await user.click(screen.getByRole("button", { name: "Confirm and import source" }));

    expect(onCommit).toHaveBeenCalledWith(expect.objectContaining({
      ledger_decisions: [
        { accepted: true, reason: null, row_id: "sales" },
        { accepted: true, reason: null, row_id: "debtors" },
      ],
    }));
  });

  it("fails closed on an untallied trial balance even when issue metadata is empty", () => {
    const response = currentTrialBalanceAnalysis();
    response.analysis.tb_summary = { credit_total: "1250.75", debit_total: "1250.74", difference: "-0.01", is_tallied: false, ledger_count: 2 };
    render(<SourceAnalysisReview analysisResponse={response} busy={false} onCommit={vi.fn()} onDiscard={vi.fn()} />);

    expect(screen.getByText(/trial balance does not tally/i)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Confirm and import source" })).toBeDisabled();
  });

  it("shows only the selected comparative period and requires reasons for edits", async () => {
    const user = userEvent.setup();
    const onCommit = vi.fn().mockResolvedValue(undefined);
    render(<SourceAnalysisReview analysisResponse={comparativeAnalysis()} busy={false} onCommit={onCommit} onDiscard={vi.fn()} />);

    expect(screen.getByText(/Using 1 Apr 2024 to 31 Mar 2025\. Ignored FY 2023-24/i)).toBeInTheDocument();
    expect(screen.getByRole("table")).toHaveTextContent("Trade receivables");
    expect(screen.queryByText("999,999.00")).not.toBeInTheDocument();

    const confirm = screen.getByRole("button", { name: "Confirm previous-year figures" });
    await user.click(screen.getByRole("checkbox", { name: /I confirm these corresponding figures are for 1 April 2024 to 31 March 2025/i }));
    expect(confirm).toBeEnabled();

    const amount = screen.getByLabelText("Trade receivables accepted amount");
    await user.clear(amount);
    await user.type(amount, "1200");
    expect(confirm).toBeDisabled();
    expect(screen.getByLabelText("Trade receivables reason for change")).toHaveAttribute("aria-invalid", "true");

    await user.type(screen.getByLabelText("Trade receivables reason for change"), "Prior statements were restated");
    expect(confirm).toBeEnabled();
    await user.click(confirm);

    expect(onCommit).toHaveBeenCalledWith(expect.objectContaining({
      analysis_token: "signed-comparative-analysis",
      declaration: expect.stringContaining("1 April 2024 to 31 March 2025"),
      fact_decisions: [{
        accepted_amount: "1200",
        excluded: false,
        fact_id: "fact-receivables",
        reason: "Prior statements were restated",
        target_code: "NOTE_16",
      }],
    }));
  });

  it("never renders proposed amounts when the exact-period gate is blocked", () => {
    const response = comparativeAnalysis();
    response.analysis.selected_period = null;
    response.analysis.issues = [{ code: "COMPARATIVE_PERIOD_MISMATCH", message: "Expected FY 2024-25 but found FY 2023-24.", severity: "HARD_BLOCK" }];
    response.analysis.facts[0].proposed_amount = "999999";
    render(<SourceAnalysisReview analysisResponse={response} busy={false} onCommit={vi.fn()} onDiscard={vi.fn()} />);

    expect(screen.getByRole("alert")).toHaveTextContent("Expected FY 2024-25 but found FY 2023-24");
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.queryByText("999,999.00")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Confirm previous-year figures" })).toBeDisabled();
  });

  it("fails closed on a wrong selected period without relying on issue metadata", () => {
    const response = comparativeAnalysis();
    response.analysis.selected_period = { end: "2024-03-31", label: "FY 2023-24", start: "2023-04-01" };
    response.analysis.issues = [];
    response.analysis.facts[0].proposed_amount = "999999";
    render(<SourceAnalysisReview analysisResponse={response} busy={false} onCommit={vi.fn()} onDiscard={vi.fn()} />);

    expect(screen.getByText(/does not exactly match the expected immediately preceding period/i)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.queryByText("999,999.00")).not.toBeInTheDocument();
  });

  it("requires exact-date confirmation before showing FY-label proposals", async () => {
    const user = userEvent.setup();
    const response = comparativeAnalysis();
    response.analysis.period_expansion_confirmation_required = true;
    const onCommit = vi.fn().mockResolvedValue(undefined);
    render(<SourceAnalysisReview analysisResponse={response} busy={false} onCommit={onCommit} onDiscard={vi.fn()} />);

    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.queryByText("1,250.00")).not.toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: /source label represents 1 April 2024 to 31 March 2025/i }));
    expect(screen.getByRole("table")).toHaveTextContent("Trade receivables");
    await user.click(screen.getByRole("checkbox", { name: /I confirm these corresponding figures/i }));
    await user.click(screen.getByRole("button", { name: "Confirm previous-year figures" }));
    expect(onCommit).toHaveBeenCalledWith(expect.objectContaining({
      period_expansion_confirmed: true,
    }));
  });
});

function currentTrialBalanceAnalysis(): SourceAnalysisResponse {
  return {
    analysis_token: "signed-current-analysis",
    analysis: {
      available_targets: [],
      currency: "INR",
      entity: { match_status: "MATCH", name: "Demo Entity" },
      expected_period: { end: "2026-03-31", label: "FY 2025-26", start: "2025-04-01" },
      expires_at: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
      facts: [],
      ignored_period_labels: [],
      issues: [],
      ledgers: [
        { closing_balance: "1250.75", ledger_name: "Sales", opening_balance: "500.00", parent_group: "Sales Accounts", row_id: "sales" },
        { closing_balance: "-1250.75", ledger_name: "Sundry Debtors", opening_balance: null, parent_group: "Current Assets", row_id: "debtors" },
      ],
      purpose: "CURRENT_TRIAL_BALANCE",
      raw_file_retained: false,
      selected_period: { end: "2026-03-31", label: "FY 2025-26", start: "2025-04-01" },
      sheets: [],
      source_format: "XLSX",
      tb_summary: { credit_total: "1250.75", debit_total: "1250.75", difference: "0", is_tallied: true, ledger_count: 2 },
      unit: "FULL_RUPEES",
      unmapped_lines: [],
    },
  };
}

function comparativeAnalysis(): SourceAnalysisResponse {
  return {
    analysis_token: "signed-comparative-analysis",
    analysis: {
      currency: "INR",
      entity: { match_status: "MATCH", name: "Demo Entity" },
      expected_period: { end: "2025-03-31", label: "FY 2024-25", start: "2024-04-01" },
      expires_at: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
      available_targets: [],
      facts: [{
        fact_id: "fact-receivables",
        proposed_amount: "1250",
        source_label: "Trade receivables",
        source_location: "Balance Sheet!F24",
        statement: "BALANCE_SHEET",
        target_code: "NOTE_16",
        target_label: "Trade receivables",
      }],
      ignored_period_labels: ["FY 2023-24"],
      issues: [],
      ledgers: [],
      sheets: [],
      purpose: "PRIOR_FINANCIAL_STATEMENTS",
      raw_file_retained: false,
      selected_period: { end: "2025-03-31", label: "FY 2024-25", start: "2024-04-01" },
      source_format: "XLSX",
      tb_summary: null,
      unmapped_lines: [],
      unit: "RUPEES",
    },
  };
}
