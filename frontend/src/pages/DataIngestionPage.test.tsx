import { render, screen } from "@testing-library/react";
import type { EngagementState } from "../api/types";
import "../test/setup";
import { DataIngestionPage } from "./DataIngestionPage";

describe("DataIngestionPage", () => {
  it("offers supporting-schedule guidance only after a trial balance is confirmed", () => {
    const { rerender } = render(<DataIngestionPage {...props(state(false))} />);
    expect(screen.queryByRole("heading", { name: "Recommended supporting schedules" })).not.toBeInTheDocument();

    rerender(<DataIngestionPage {...props(state(true))} />);
    expect(screen.getByRole("heading", { name: "Recommended supporting schedules" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Enter supporting details in User Data" })).toHaveAttribute("href", "/workflow/user-data");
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

function state(imported: boolean): EngagementState {
  return {
    basis_details: { actual: { balances_finalised: false } },
    classification: { mappings: [], unclassified_balance: 0 },
    entity: { comparative_period: { end: "2025-03-31", source: "NONE", start: "2024-04-01" }, constitution: "PARTNERSHIP", name: "Demo Entity" },
    meta: { engagement_id: "engagement", entity_id: "entity", statement_basis: "ACTUAL", status: "DRAFT", tenant_id: "tenant" },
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
