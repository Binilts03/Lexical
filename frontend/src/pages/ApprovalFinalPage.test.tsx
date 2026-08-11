import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { EngagementState, RemediationTarget } from "../api/types";
import "../test/setup";
import { defaultCompliance } from "../workflow/model";
import { ApprovalFinalPage } from "./ApprovalFinalPage";

describe("ApprovalFinalPage", () => {
  it("opens the exact remediation target from a final-output blocker", async () => {
    const user = userEvent.setup();
    const remediation: RemediationTarget = {
      focus: "classification_mapping",
      label: "Review ledger mapping",
      surface: "MAPPING",
    };
    const engagementState = state();
    engagementState.export.final_blockers = [{ code: "CLASSIFICATION_REVIEW_REQUIRED", message: "One ledger mapping needs a decision.", remediation, severity: "ERROR" }];
    const onOpenRemediation = vi.fn();
    render(<ApprovalFinalPage {...props(engagementState)} onOpenRemediation={onOpenRemediation} />);

    expect(screen.getByText("One ledger mapping needs a decision.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Review ledger mapping" }));

    expect(onOpenRemediation).toHaveBeenCalledWith(remediation);
  });
});

function props(engagementState: EngagementState) {
  return {
    busy: false,
    canGenerateFinal: false,
    canPrepare: true,
    canReview: false,
    canUseBackend: true,
    compliance: defaultCompliance,
    error: null,
    lastExport: null,
    onApprove: vi.fn(),
    onCreateExport: vi.fn(),
    onDownload: vi.fn(),
    onGenerateMrl: vi.fn(),
    onOpenRemediation: vi.fn(),
    onReopen: vi.fn(),
    onReturn: vi.fn(),
    onSaveCompliance: vi.fn(),
    reviewerComments: "",
    setCompliance: vi.fn(),
    setReviewerComments: vi.fn(),
    state: engagementState,
    workflowEvents: [],
  };
}

function state(): EngagementState {
  return {
    entity: { constitution: "PARTNERSHIP", name: "Demo Entity" },
    export: { final_blockers: [], ready_for_draft: true, ready_for_final: false },
    meta: { engagement_id: "engagement", entity_id: "entity", statement_basis: "ACTUAL", status: "DRAFT", tenant_id: "tenant" },
    workflow: { status: "DRAFT" },
  } as unknown as EngagementState;
}
