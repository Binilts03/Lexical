import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { EngagementState, RemediationTarget } from "../api/types";
import "../test/setup";
import { DraftPreviewPage } from "./DraftPreviewPage";

describe("DraftPreviewPage", () => {
  it("opens Sources without performing a full-page navigation", async () => {
    const user = userEvent.setup();
    const onOpenSources = vi.fn();
    render(<DraftPreviewPage {...props(state())} onOpenSources={onOpenSources} />);

    await user.click(screen.getAllByRole("button", { name: "Open Sources" })[0]);

    expect(onOpenSources).toHaveBeenCalledOnce();
  });

  it("shows the authoritative draft blocker with its remediation action", async () => {
    const user = userEvent.setup();
    const remediation: RemediationTarget = {
      field_key: "principal_activity",
      focus: "manual_field",
      label: "Open Note 1 principal activity",
      note_key: "note_1",
      surface: "PREPARATION",
    };
    const engagementState = state();
    engagementState.validations.hard_blockers = [{ code: "NOTE_1_ACTIVITY_REQUIRED", message: "Principal activity is required.", remediation, severity: "ERROR" }];
    const onOpenRemediation = vi.fn();
    render(<DraftPreviewPage {...props(engagementState)} onOpenRemediation={onOpenRemediation} />);

    expect(screen.getByText("Principal activity is required.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Open Note 1 principal activity" }));

    expect(onOpenRemediation).toHaveBeenCalledWith(remediation);
  });
});

function props(engagementState: EngagementState) {
  return {
    busy: false,
    canPrepare: true,
    canUseBackend: true,
    error: null,
    notes: [],
    onConfirmNceFormat: vi.fn(),
    onCreateExport: vi.fn(),
    onOpenPreparation: vi.fn(),
    onOpenRemediation: vi.fn(),
    onOpenSources: vi.fn(),
    onSubmit: vi.fn(),
    state: engagementState,
  };
}

function state(): EngagementState {
  return {
    entity: { constitution: "PARTNERSHIP", name: "Demo Entity" },
    export: { final_blockers: [], ready_for_draft: false, ready_for_final: false },
    meta: { engagement_id: "engagement", entity_id: "entity", statement_basis: "ACTUAL", status: "DRAFT", tenant_id: "tenant" },
    source_data: { trial_balance_summary: { ledger_count: 0 } },
    statements: {},
    validations: { hard_blockers: [] },
  } as unknown as EngagementState;
}
