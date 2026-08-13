import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { EngagementState, SourceAnalysisResponse } from "../api/types";
import "../test/setup";
import { DataIngestionPage } from "./DataIngestionPage";

describe("DataIngestionPage", () => {
  it("offers supporting-schedule guidance only after a trial balance is confirmed", async () => {
    const user = userEvent.setup();
    const { rerender } = render(<DataIngestionPage {...props(state(false))} />);
    expect(screen.queryByRole("heading", { name: "Recommended supporting schedules" })).not.toBeInTheDocument();

    const importedProps = props(state(true));
    rerender(<DataIngestionPage {...importedProps} />);
    expect(screen.getByRole("heading", { name: "Recommended supporting schedules" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Enter supporting details in User Data" }));
    expect(importedProps.onOpenPreparation).toHaveBeenCalledOnce();
    expect(screen.queryByRole("option", { name: /Supporting schedule/i })).not.toBeInTheDocument();
  });

  it("renders confirmed trial-balance decimals without JavaScript number rounding", () => {
    const engagementState = state(true);
    engagementState.source_data.trial_balance = [{
      closing_balance_cy: "9007199254740993.25",
      ledger_id: "large-balance",
      ledger_name: "Large exact balance",
    }];
    render(<DataIngestionPage {...props(engagementState)} />);

    expect(screen.getByRole("table", { name: "Imported trial balance" })).toHaveTextContent("9,00,71,99,25,47,40,993.25");
  });

  it("presents Tally, Zoho Books, and Excel equally before revealing provider-specific inputs", async () => {
    const user = userEvent.setup();
    const pageProps = props(state(false));
    render(<DataIngestionPage {...pageProps} />);

    const choices = [
      screen.getByRole("radio", { name: /^Tally/ }),
      screen.getByRole("radio", { name: /^Zoho Books/ }),
      screen.getByRole("radio", { name: /^Excel/ }),
    ];
    expect(choices.every((choice) => !choice.hasAttribute("checked"))).toBe(true);
    expect(screen.queryByRole("button", { name: /Authorize Zoho/i })).not.toBeInTheDocument();

    await user.click(screen.getByRole("radio", { name: /Zoho Books/i }));
    await user.click(screen.getByRole("button", { name: /Authorize Zoho/i }));
    expect(pageProps.onAuthorizeZoho).toHaveBeenCalledOnce();
    expect(screen.queryByLabelText(/Tally export format/i)).not.toBeInTheDocument();

    await user.click(screen.getByRole("radio", { name: /Tally/i }));
    expect(screen.getByLabelText(/Tally export format/i)).toBeInTheDocument();
  });

  it("does not report a source confirmation as saved when the update fails", async () => {
    const user = userEvent.setup();
    const onUpdateState = vi.fn().mockResolvedValue(false);
    render(<DataIngestionPage {...props(state(false))} onUpdateState={onUpdateState} />);

    await user.click(screen.getByRole("checkbox", { name: /all year-end entries are posted/i }));
    await user.click(screen.getByRole("button", { name: "Save source confirmation" }));

    expect(onUpdateState).toHaveBeenCalledOnce();
    expect(screen.queryByText("Source status saved.")).not.toBeInTheDocument();
  });

  it("clears an earlier success indicator when a retry fails", async () => {
    const user = userEvent.setup();
    const onUpdateState = vi.fn().mockResolvedValueOnce(true).mockResolvedValueOnce(false);
    render(<DataIngestionPage {...props(state(false))} onUpdateState={onUpdateState} />);

    await user.click(screen.getByRole("checkbox", { name: /all year-end entries are posted/i }));
    await user.click(screen.getByRole("button", { name: "Save source confirmation" }));
    expect(await screen.findByText("Source status saved.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Save source confirmation" }));
    expect(screen.queryByText("Source status saved.")).not.toBeInTheDocument();
  });

  it("keeps the selected trial-balance file available for retry after analysis fails", async () => {
    const user = userEvent.setup();
    const onAnalyzeSource = vi.fn().mockRejectedValue(new Error("Service unavailable"));
    render(<DataIngestionPage {...props(state(false))} onAnalyzeSource={onAnalyzeSource} />);

    const file = new File(["<ENVELOPE />"], "trial-balance.xml", { type: "application/xml" });
    await user.click(screen.getByRole("radio", { name: /Tally/i }));
    await user.upload(screen.getByLabelText("Select trial balance XML"), file);
    await user.click(screen.getByRole("checkbox", { name: /intended accounting export/i }));
    await user.click(screen.getByRole("button", { name: "Analyse without retaining file" }));

    expect(onAnalyzeSource).toHaveBeenCalledWith(file, "CURRENT_TRIAL_BALANCE", "TALLY_XML", undefined, true);
    expect(screen.getByText(/trial-balance\.xml/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Analyse without retaining file" })).toBeEnabled();
  });

  it("clears the selected trial-balance file after analysis succeeds", async () => {
    const user = userEvent.setup();
    const onAnalyzeSource = vi.fn().mockResolvedValue(sourceAnalysis());
    render(<DataIngestionPage {...props(state(false))} onAnalyzeSource={onAnalyzeSource} />);

    await user.click(screen.getByRole("radio", { name: /Tally/i }));
    await user.upload(screen.getByLabelText("Select trial balance XML"), new File(["<ENVELOPE />"], "trial-balance.xml", { type: "application/xml" }));
    await user.click(screen.getByRole("checkbox", { name: /intended accounting export/i }));
    await user.click(screen.getByRole("button", { name: "Analyse without retaining file" }));

    expect(await screen.findByRole("heading", { name: "Review proposed import" })).toBeInTheDocument();
    expect(screen.queryByText(/trial-balance\.xml/)).not.toBeInTheDocument();
  });
});

function props(engagementState: EngagementState) {
  return {
    busy: false,
    canPrepare: true,
    canReview: false,
    canUseBackend: true,
    error: null,
    onAnalyzeSource: vi.fn(),
    onAuthorizeZoho: vi.fn(),
    onApplyPrior: vi.fn(),
    onCommitSourceAnalysis: vi.fn(),
    onImportZoho: vi.fn(),
    onOpenPreparation: vi.fn(),
    onPreviewPrior: vi.fn(),
    onReviewComparativeSourceVersion: vi.fn(),
    onSubmitComparativeSourceVersion: vi.fn(),
    onUpdateState: vi.fn(),
    priorCandidates: [],
    rollForwardPreview: null,
    setZohoForm: vi.fn(),
    state: engagementState,
    zohoForm: { authorizationCode: "", authorizationState: "", authorizationUrl: "", organizationId: "" },
  };
}

function sourceAnalysis(): SourceAnalysisResponse {
  return {
    analysis_token: "analysis",
    analysis: {
      available_targets: [], currency: "INR", expected_period: { end: "2026-03-31", label: "FY 2025-26", start: "2025-04-01" }, expires_at: new Date(Date.now() + 60_000).toISOString(), facts: [], ignored_period_labels: [], issues: [], ledgers: [], purpose: "CURRENT_TRIAL_BALANCE", raw_file_retained: false, selected_period: { end: "2026-03-31", label: "FY 2025-26", start: "2025-04-01" }, sheets: [], source_format: "TALLY_XML", unmapped_lines: [],
    },
  };
}

function state(imported: boolean): EngagementState {
  return {
    source_confirmation: { balances_finalised: false },
    classification: { mappings: [], unclassified_balance: 0 },
    entity: { comparative_period: { end: "2025-03-31", source: "NONE", start: "2024-04-01" }, constitution: "PARTNERSHIP", name: "Demo Entity" },
    meta: { engagement_id: "engagement", entity_id: "entity", status: "DRAFT", tenant_id: "tenant" },
    period: { end: "2026-03-31", start: "2025-04-01" },
    source_data: {
      comparative_source_version: null,
      import_log: [],
      stock_summary: [],
      trade_payables_billwise: [],
      trade_receivables_billwise: [],
      trial_balance: [],
      trial_balance_summary: { credit_total_cy: 0, debit_total_cy: 0, difference_cy: 0, is_tallied: true, ledger_count: imported ? 1 : 0, normalized_revision_sha256: imported ? "a".repeat(64) : null, source_channel: imported ? "XLSX" : null },
    },
    validations: { hard_blockers: [], import_issues: [] },
  } as unknown as EngagementState;
}
