import { useEffect, useState, type ReactNode } from "react";
import { FolderOpen, LayoutDashboard, LogOut, Menu, Settings, Users } from "lucide-react";
import type { BillingPlanCode, BillingStatusResponse, ClassificationOverridePayload, EngagementStateUpdatePayload } from "../../api/types";
import { ClientRail } from "../ClientRail";
import { SectionPage, type BackendStatus } from "../../pages/SectionPage";
import type { AppSection } from "../../routes";
import { defaultClientForm, financialYearLabel, periodLabel, type ClientEngagement, type Stage } from "../../workflow/model";
import type { manualFieldIssues } from "../../workflow/notes";

interface WorkbenchShellProps {
  activeClient: ClientEngagement | null;
  activeSection: AppSection;
  activeStage: Stage;
  archivedClients: ClientEngagement[];
  backendStatus: BackendStatus;
  billing: BillingStatusResponse | null;
  busy: boolean;
  canPrepare: boolean;
  canManageClients: boolean;
  canReview: boolean;
  classificationReviewCount: number;
  clientForm: Parameters<typeof ClientRail>[0]["clientForm"];
  clients: ClientEngagement[];
  entities: Parameters<typeof SectionPage>[0]["entities"];
  error: string | null;
  firm: Parameters<typeof ClientRail>[0]["firm"];
  manualIssues: ReturnType<typeof manualFieldIssues>;
  onArchiveEngagement: Parameters<typeof SectionPage>[0]["onArchiveEngagement"];
  onRestoreEngagement: Parameters<typeof SectionPage>[0]["onRestoreEngagement"];
  onApproveClassification: (ledgerId: string, reason: string) => Promise<void>;
  onCreateClient: () => Promise<boolean>;
  onCreateEntity: Parameters<typeof SectionPage>[0]["onCreateEntity"];
  onCreateTeamUser: Parameters<typeof SectionPage>[0]["onCreateTeamUser"];
  onOpenManualIssue: (noteKey?: string, field?: string, focus?: string) => void;
  onNavigateSection: (section: AppSection) => void;
  onNavigateStage: (stage: Stage) => void;
  onOverrideClassification: (ledgerId: string, payload: ClassificationOverridePayload) => Promise<void>;
  onOverrideValidation: Parameters<typeof SectionPage>[0]["onOverrideValidation"];
  onSaveFirmTemplates: (templates: Record<string, string>) => Promise<void>;
  onUpdateState: (payload: EngagementStateUpdatePayload) => Promise<boolean | void>;
  onUpdateAssignment: Parameters<typeof SectionPage>[0]["onUpdateAssignment"];
  onUpdateEntity: Parameters<typeof SectionPage>[0]["onUpdateEntity"];
  onUpdateTeamUser: Parameters<typeof SectionPage>[0]["onUpdateTeamUser"];
  onStartPayment: (plan: BillingPlanCode) => Promise<void>;
  onSelectClient: (engagementId: string) => void;
  onSignOut: () => void;
  validationIssueCount: number;
  runStatus: string;
  setClientForm: Parameters<typeof ClientRail>[0]["setClientForm"];
  setTeamForm: Parameters<typeof ClientRail>[0]["setTeamForm"];
  showRunError: boolean;
  stageContent: ReactNode;
  state: Parameters<typeof SectionPage>[0]["state"];
  teamForm: Parameters<typeof ClientRail>[0]["teamForm"];
  users: Parameters<typeof SectionPage>[0]["users"];
}

export function WorkbenchShell({
  activeClient,
  activeSection,
  activeStage,
  archivedClients,
  backendStatus,
  billing,
  busy,
  canPrepare,
  canManageClients,
  canReview,
  classificationReviewCount,
  clientForm,
  clients,
  entities,
  error,
  firm,
  manualIssues,
  onArchiveEngagement,
  onRestoreEngagement,
  onApproveClassification,
  onCreateClient,
  onCreateEntity,
  onCreateTeamUser,
  onOpenManualIssue,
  onNavigateSection,
  onNavigateStage,
  onOverrideClassification,
  onOverrideValidation,
  onSaveFirmTemplates,
  onUpdateState,
  onUpdateAssignment,
  onUpdateEntity,
  onUpdateTeamUser,
  onStartPayment,
  onSelectClient,
  onSignOut,
  validationIssueCount,
  runStatus,
  setClientForm,
  setTeamForm,
  showRunError,
  stageContent,
  state,
  teamForm,
  users,
}: WorkbenchShellProps) {
  const [setupOpen, setSetupOpen] = useState(false);
  const [previousClientCount, setPreviousClientCount] = useState(clients.length);
  const [navCollapsed, setNavCollapsed] = useState(false);
  const [showMobileNav, setShowMobileNav] = useState(() => globalThis.matchMedia?.("(max-width: 780px)").matches ?? false);
  const [setupReturnTarget, setSetupReturnTarget] = useState<HTMLElement | null>(null);
  const [setupWasOpen, setSetupWasOpen] = useState(setupOpen);
  const userName = firm.adminName || firm.adminEmail || "Signed-in user";
  const userDetail = firm.adminEmail && firm.adminEmail !== userName ? firm.adminEmail : firm.firmName;
  const avatarLabel = initials(userName);
  const menuItems: Array<{ badge?: number; icon: ReactNode; section: AppSection; label: string }> = [
    { icon: <LayoutDashboard size={17} />, label: "Dashboard", section: "dashboard" },
    { badge: entities.filter((entity) => entity.is_active !== false).length, icon: <Users size={17} />, label: "Clients", section: "clients" },
    { icon: <FolderOpen size={17} />, label: "Engagements", section: "engagements" },
    { icon: <Settings size={17} />, label: "Settings", section: "settings" },
  ];
  const inEngagementWorkspace = activeSection === "engagements" || activeSection === "mapping" || activeSection === "validation";
  const openSetup = () => {
    setSetupReturnTarget(document.activeElement instanceof HTMLElement ? document.activeElement : null);
    setSetupOpen(true);
  };
  const openEntityEngagement = (entity: Parameters<typeof SectionPage>[0]["entities"][number]) => {
    setClientForm({
      ...defaultClientForm,
      address: entity.address ?? "",
      clientName: entity.name,
      constitution: entity.constitution,
      entityId: entity.entity_id,
      natureOfBusiness: entity.nature_of_business ?? "",
      pan: entity.pan ?? "",
    });
    openSetup();
  };
  const engagementSteps = [
    { active: false, badge: 0, description: "Entity and team", label: "Setup", onClick: openSetup },
    { active: activeSection === "engagements" && activeStage === "Data Ingestion", badge: 0, description: "Imports and evidence", label: "Sources", onClick: () => onNavigateStage("Data Ingestion") },
    { active: activeSection === "mapping", badge: classificationReviewCount, description: "Ledger classification", label: "Mapping", onClick: () => onNavigateSection("mapping") },
    { active: activeSection === "engagements" && activeStage === "User Data", badge: manualIssues.length, description: "Notes and schedules", label: "Prepare", onClick: () => onNavigateStage("User Data") },
    { active: activeSection === "validation", badge: validationIssueCount, description: "Checks and blockers", label: "Validate", onClick: () => onNavigateSection("validation") },
    { active: activeSection === "engagements" && activeStage === "Draft Preview", badge: 0, description: "Statements and notes", label: "Review", onClick: () => onNavigateStage("Draft Preview") },
    { active: activeSection === "engagements" && activeStage === "Approval & Final", badge: 0, description: "Approval and outputs", label: "Finalise", onClick: () => onNavigateStage("Approval & Final") },
  ];

  useEffect(() => {
    const mediaQuery = globalThis.matchMedia?.("(max-width: 780px)");
    if (!mediaQuery) return;

    const syncMobileNav = () => setShowMobileNav(mediaQuery.matches);
    syncMobileNav();
    mediaQuery.addEventListener("change", syncMobileNav);
    return () => mediaQuery.removeEventListener("change", syncMobileNav);
  }, []);

  useEffect(() => {
    if (previousClientCount === 0 && clients.length > 0) setSetupOpen(false);
    setPreviousClientCount(clients.length);
  }, [clients.length]);

  useEffect(() => {
    if (setupWasOpen && !setupOpen) {
      window.requestAnimationFrame(() => setupReturnTarget?.focus());
    }
    setSetupWasOpen(setupOpen);
  }, [setupOpen]);

  return (
    <div className={`${setupOpen ? "app-shell" : "app-shell setup-closed"}${navCollapsed ? " nav-collapsed" : ""}`}>
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <aside className="app-nav">
        <div className="nav-brand">
          <div>
            <strong><span>Lex</span>ical</strong>
            <small>Developed by CA Binil Thomas Scaria</small>
          </div>
          <button aria-label={navCollapsed ? "Expand navigation" : "Collapse navigation"} className="nav-menu-button" onClick={() => setNavCollapsed((current) => !current)} type="button">
            <Menu aria-hidden="true" size={20} />
          </button>
        </div>
        <nav className="side-menu" aria-label="Application">
          {menuItems.map((item) => (
            <button
              aria-label={item.label}
              aria-current={activeSection === item.section ? "page" : undefined}
              className={activeSection === item.section ? "side-link selected" : "side-link"}
              key={item.section}
              onClick={() => onNavigateSection(item.section)}
              title={item.label}
              type="button"
            >
              {item.icon}
              <span className="side-link-label">{item.label}</span>
              {item.badge ? <span aria-hidden="true" className="side-link-badge">{item.badge}</span> : null}
            </button>
          ))}
        </nav>
        <button className="collapse-button" onClick={() => setNavCollapsed((current) => !current)} type="button">
          {navCollapsed ? "Expand" : "Collapse"}
        </button>
      </aside>

      <section className="app-main">
        <header className="context-strip">
          <div className="context-actions">
            <span className="user-chip" title={userDetail || userName}>
              <span className="avatar">{avatarLabel}</span>
              <span>
                <strong>{userName}</strong>
                {userDetail ? <small>{userDetail}</small> : null}
              </span>
            </span>
            <button aria-label="Sign out" className="icon-button" disabled={busy} onClick={onSignOut} type="button"><LogOut size={16} /></button>
            {canManageClients ? <button className="setup-menu" onClick={() => entities.some((entity) => entity.is_active !== false) ? openSetup() : onNavigateSection("clients")} type="button"><Settings aria-hidden="true" size={16} />{entities.some((entity) => entity.is_active !== false) ? "New engagement" : "Add client"}</button> : null}
          </div>
          <dl className="context-facts">
            <div>
              <dt>Firm</dt>
              <dd>{firm.firmName || "Firm not set"}</dd>
            </div>
            <div>
              <dt>Client</dt>
              <dd>{activeClient?.clientName || "No engagement selected"}</dd>
            </div>
            {activeClient ? <><div>
              <dt>Period</dt>
              <dd>
                {periodLabel(activeClient)}{" "}
                <span>{financialYearLabel(activeClient.periodStart, activeClient.periodEnd)}</span>
              </dd>
            </div>
            <div>
              <dt>Processor</dt>
              <dd>{activeClient?.processorName || "Unassigned"}</dd>
            </div>
            <div>
              <dt>Reviewer</dt>
              <dd>{activeClient?.reviewerName || "Not required"}</dd>
            </div></> : null}
          </dl>
          <p aria-live="polite" className={showRunError ? "run-status error" : "run-status"}>
            {backendStatus === "offline" ? "The service is temporarily unavailable. Refresh the page or try again shortly." : runStatus}
          </p>
          {showMobileNav ? (
            <nav aria-label="Mobile application sections" className="mobile-section-nav">
              {menuItems.map((item) => (
                <button
                  aria-current={activeSection === item.section ? "page" : undefined}
                  className={activeSection === item.section ? "mobile-section-link selected" : "mobile-section-link"}
                  key={item.section}
                  onClick={() => onNavigateSection(item.section)}
                  type="button"
                >
                  {item.label}
                  {item.badge ? <span aria-hidden="true">{item.badge}</span> : null}
                </button>
              ))}
            </nav>
          ) : null}
        </header>

        <div className="workbench-layout">
          <main className="main-pane" id="main-content" tabIndex={-1}>
            {inEngagementWorkspace && !activeClient ? (
              <section className="section-page empty-workspace" aria-label="No engagement selected">
                <div className="panel">
                  <h2>No engagement selected</h2>
                  <p className="muted">Add a client first, then create a reporting-period engagement when you are ready to begin preparation.</p>
                  <button className="primary" onClick={() => onNavigateSection("clients")} type="button">{entities.length ? "Choose a client" : "Add first client"}</button>
                </div>
              </section>
            ) : inEngagementWorkspace ? (
              <>
                <nav aria-label="Engagement workflow" className="stage-tabs engagement-spine">
                  {engagementSteps.map((step, index) => (
                    <button
                      aria-current={step.active ? "step" : undefined}
                      aria-description={step.badge ? `${step.badge} open item${step.badge === 1 ? "" : "s"}` : undefined}
                      aria-expanded={step.label === "Setup" ? setupOpen : undefined}
                      aria-label={step.label}
                      title={step.description}
                      key={step.label}
                      onClick={step.onClick}
                      type="button"
                    >
                      <span>{index + 1}</span>
                      <strong>{step.label}</strong>
                      {step.badge ? <em aria-hidden="true">{step.badge}</em> : null}
                    </button>
                  ))}
                </nav>
                <div className="stage-content">
                  {activeSection === "engagements" ? stageContent : (
                    <SectionPage
                      activeClient={activeClient}
                      activeSection={activeSection}
                      archivedClients={archivedClients}
                      billing={billing}
                      busy={busy}
                      canPrepare={canPrepare}
                      canManageClients={canManageClients}
                      canReview={canReview}
                      clients={clients}
                      entities={entities}
                      manualIssues={manualIssues}
                      onApproveClassification={onApproveClassification}
                      onArchiveEngagement={onArchiveEngagement}
                      onRestoreEngagement={onRestoreEngagement}
                      onCreateTeamUser={onCreateTeamUser}
                      onCreateEntity={onCreateEntity}
                      onOpenEntityEngagement={openEntityEngagement}
                      onOpenManualIssue={onOpenManualIssue}
                      onOpenSection={onNavigateSection}
                      onOpenWorkflow={onNavigateStage}
                      onOverrideClassification={onOverrideClassification}
                      onOverrideValidation={onOverrideValidation}
                      onSaveFirmTemplates={onSaveFirmTemplates}
                      onStartPayment={onStartPayment}
                      onSelectClient={onSelectClient}
                      onUpdateAssignment={onUpdateAssignment}
                      onUpdateEntity={onUpdateEntity}
                      onUpdateTeamUser={onUpdateTeamUser}
                      reviewPointCount={validationIssueCount}
                      state={state}
                      users={users}
                    />
                  )}
                </div>
              </>
            ) : (
              <SectionPage
                activeClient={activeClient}
                activeSection={activeSection}
                archivedClients={archivedClients}
                billing={billing}
                busy={busy}
                canPrepare={canPrepare}
                canManageClients={canManageClients}
                canReview={canReview}
                clients={clients}
                entities={entities}
                manualIssues={manualIssues}
                onApproveClassification={onApproveClassification}
                onArchiveEngagement={onArchiveEngagement}
                onRestoreEngagement={onRestoreEngagement}
                onCreateTeamUser={onCreateTeamUser}
                onCreateEntity={onCreateEntity}
                onOpenEntityEngagement={openEntityEngagement}
                onOpenManualIssue={onOpenManualIssue}
                onOpenSection={onNavigateSection}
                onOpenWorkflow={onNavigateStage}
                onOverrideClassification={onOverrideClassification}
                onOverrideValidation={onOverrideValidation}
                onSaveFirmTemplates={onSaveFirmTemplates}
                onStartPayment={onStartPayment}
                onSelectClient={onSelectClient}
                onUpdateAssignment={onUpdateAssignment}
                onUpdateEntity={onUpdateEntity}
                onUpdateTeamUser={onUpdateTeamUser}
                reviewPointCount={validationIssueCount}
                state={state}
                users={users}
              />
            )}
          </main>

          {setupOpen && canManageClients ? <ClientRail
            busy={busy}
            clientForm={clientForm}
            entities={entities}
            error={error}
            firm={firm}
            onClose={() => setSetupOpen(false)}
            onCreateClient={onCreateClient}
            setClientForm={setClientForm}
            setTeamForm={setTeamForm}
            teamForm={teamForm}
            users={users}
          /> : null}
        </div>
      </section>
    </div>
  );
}

function initials(value: string) {
  return value
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("") || "CA";
}
