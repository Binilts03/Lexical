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

    const trigger = screen.getByRole("button", { name: "Engagement Setup" });
    await user.click(trigger);
    expect(screen.queryByRole("button", { name: "Load selected engagement" })).not.toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "Engagement Setup" })).toHaveAttribute("aria-modal", "true");
    expect(screen.getByRole("button", { name: "Close engagement setup" })).toHaveFocus();

    fireEvent(screen.getByRole("dialog", { name: "Engagement Setup" }), new Event("cancel", { cancelable: true }));
    await waitFor(() => expect(trigger).toHaveFocus());
    expect(screen.queryByRole("dialog", { name: "Engagement Setup" })).not.toBeInTheDocument();

    const workflowTrigger = screen.getByRole("button", { name: "Setup" });
    await user.click(workflowTrigger);
    fireEvent(screen.getByRole("dialog", { name: "Engagement Setup" }), new Event("cancel", { cancelable: true }));
    await waitFor(() => expect(workflowTrigger).toHaveFocus());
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
    statementBasis: "ACTUAL" as const,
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
    canReview: false,
    classificationReviewCount: 0,
    clientForm: defaultClientForm,
    clients: [client],
    entities: [],
    error: null,
    firm: { ...emptyFirm, adminEmail: "admin@example.com", adminName: "Admin", firmName: "Example Firm", role: "firm_admin", tenantId: "tenant-1", userId: "user-1" },
    manualIssues: [
      { code: "MISSING_1", field: "address", message: "Address required", noteKey: "note_1" },
      { code: "MISSING_2", field: "policy", message: "Policy required", noteKey: "note_2" },
    ],
    onApproveClassification: vi.fn(),
    onArchiveEngagement: vi.fn(),
    onCreateClient: vi.fn(),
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
    setFirm: vi.fn(),
    setTeamForm: vi.fn(),
    showRunError: false,
    stageContent: <div>Stage content</div>,
    state: null,
    teamForm: defaultTeamForm,
    users: [],
    validationIssueCount: 0,
  };
}
