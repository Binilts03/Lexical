import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import "../../test/setup";
import { WorkbenchShell } from "./WorkbenchShell";
import { defaultClientForm, defaultTeamForm, emptyFirm } from "../../workflow/model";

describe("WorkbenchShell accessibility", () => {
  it("exposes named navigation, a skip link, and a focus-managed setup dialog", async () => {
    const user = userEvent.setup();
    render(<WorkbenchShell {...props()} />);

    expect(screen.getByRole("link", { name: "Skip to main content" })).toHaveAttribute("href", "#main-content");
    expect(screen.getByRole("main")).toHaveAttribute("id", "main-content");
    expect(screen.getByRole("button", { name: "Dashboard" })).toHaveAttribute("title", "Dashboard");
    expect(screen.getByRole("button", { name: "Prepare" })).toHaveAccessibleDescription("2 open items");

    const trigger = screen.getByRole("button", { name: "New engagement" });
    await user.click(trigger);
    expect(screen.queryByRole("button", { name: "Load selected engagement" })).not.toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "Create engagement" })).toHaveAttribute("aria-modal", "true");
    expect(screen.getByRole("button", { name: "Close engagement setup" })).toHaveFocus();

    fireEvent(screen.getByRole("dialog", { name: "Create engagement" }), new Event("cancel", { cancelable: true }));
    await waitFor(() => expect(trigger).toHaveFocus());
    expect(screen.queryByRole("dialog", { name: "Create engagement" })).not.toBeInTheDocument();

    const workflowTrigger = screen.getByRole("button", { name: "Setup" });
    await user.click(workflowTrigger);
    fireEvent(screen.getByRole("dialog", { name: "Create engagement" }), new Event("cancel", { cancelable: true }));
    await waitFor(() => expect(workflowTrigger).toHaveFocus());
  });

  it("does not expose firm-management actions to reviewers", () => {
    const reviewerProps = props();
    render(<WorkbenchShell {...reviewerProps} canManageClients={false} firm={{ ...reviewerProps.firm, role: "reviewer" }} />);

    expect(screen.queryByRole("button", { name: "New engagement" })).not.toBeInTheDocument();
  });
});

function props(): ComponentProps<typeof WorkbenchShell> {
  const client = {
    clientName: "Example Client",
    constitution: "PARTNERSHIP",
    engagementId: "engagement-1",
    entityId: "entity-1",
    periodEnd: "2026-03-31",
    periodStart: "2025-04-01",
    processorName: "Processor",
    reviewerName: "Reviewer",
    tenantId: "tenant-1",
    userId: "user-1",
  };
  return {
    activeClient: client,
    activeSection: "engagements",
    activeStage: "User Data",
    archivedClients: [],
    backendStatus: "online",
    billing: null,
    busy: false,
    canPrepare: true,
    canManageClients: true,
    canReview: false,
    classificationReviewCount: 0,
    clientForm: defaultClientForm,
    clients: [client],
    entities: [{ address: null, constitution: "PARTNERSHIP_REGISTERED", entity_id: "entity-1", is_active: true, name: "Example Client", nature_of_business: null, pan: null, tenant_id: "tenant-1" }],
    error: null,
    firm: { ...emptyFirm, adminEmail: "admin@example.com", adminName: "Admin", firmName: "Example Firm", role: "firm_admin", tenantId: "tenant-1", userId: "user-1" },
    manualIssues: [
      { code: "MISSING_1", field: "address", message: "Address required", noteKey: "note_1" },
      { code: "MISSING_2", field: "policy", message: "Policy required", noteKey: "note_2" },
    ],
    onApproveClassification: vi.fn(),
    onArchiveEngagement: vi.fn(),
    onCreateClient: vi.fn().mockResolvedValue(true),
    onCreateEntity: vi.fn().mockResolvedValue(true),
    onCreateTeamUser: vi.fn(),
    onNavigateSection: vi.fn(),
    onNavigateStage: vi.fn(),
    onOpenManualIssue: vi.fn(),
    onOverrideClassification: vi.fn(),
    onOverrideValidation: vi.fn(),
    onRestoreEngagement: vi.fn(),
    onSaveFirmTemplates: vi.fn(),
    onSelectClient: vi.fn(),
    onSignOut: vi.fn(),
    onStartPayment: vi.fn(),
    onUpdateAssignment: vi.fn(),
    onUpdateEntity: vi.fn(),
    onUpdateState: vi.fn(),
    onUpdateTeamUser: vi.fn(),
    runStatus: "Ready",
    setClientForm: vi.fn(),
    setTeamForm: vi.fn(),
    showRunError: false,
    stageContent: <div>Stage content</div>,
    state: null,
    teamForm: defaultTeamForm,
    users: [],
    validationIssueCount: 0,
  };
}
