import { useEffect, useState, type ReactNode } from "react";
import { CheckSquare, FileText, FolderOpen, LayoutDashboard, LogOut, Menu, Settings, Users } from "lucide-react";
import type { BillingPlanCode, BillingStatusResponse, ClassificationOverridePayload, GeneratedExportState } from "../../api/types";
import { ClientRail } from "../ClientRail";
import { SectionPage, type BackendStatus } from "../../pages/SectionPage";
import type { AppSection } from "../../routes";
import { financialYearLabel, periodLabel, statementBasisLabel, workflowStages, type ClientEngagement, type Stage } from "../../workflow/model";
import type { manualFieldIssues } from "../../workflow/notes";

interface WorkbenchShellProps {
  activeClient: ClientEngagement | null;
  activeSection: AppSection;
  activeStage: Stage;
  backendStatus: BackendStatus;
  billing: BillingStatusResponse | null;
  busy: boolean;
  clientForm: Parameters<typeof ClientRail>[0]["clientForm"];
  clients: ClientEngagement[];
  error: string | null;
  exportCount: number;
  exports: GeneratedExportState[];
  firm: Parameters<typeof ClientRail>[0]["firm"];
  manualIssues: ReturnType<typeof manualFieldIssues>;
  onApproveClassification: (ledgerId: string, reason: string) => Promise<void>;
  onCreateClient: () => void;
  onLoadClient: (engagementId?: string) => Promise<void>;
  onNavigateSection: (section: AppSection) => void;
  onNavigateStage: (stage: Stage) => void;
  onOverrideClassification: (ledgerId: string, payload: ClassificationOverridePayload) => Promise<void>;
  onSaveFirmTemplates: (templates: Record<string, string>) => Promise<void>;
  onUpdateState: (payload: Record<string, unknown>) => Promise<void>;
  onStartPayment: (plan: BillingPlanCode) => Promise<void>;
  onSelectClient: (engagementId: string) => void;
  onSignOut: () => void;
  reviewPointCount: number;
  runStatus: string;
  setClientForm: Parameters<typeof ClientRail>[0]["setClientForm"];
  setFirm: Parameters<typeof ClientRail>[0]["setFirm"];
  setTeamForm: Parameters<typeof ClientRail>[0]["setTeamForm"];
  showRunError: boolean;
  stageContent: ReactNode;
  state: Parameters<typeof SectionPage>[0]["state"];
  teamForm: Parameters<typeof ClientRail>[0]["teamForm"];
}

export function WorkbenchShell({
  activeClient,
  activeSection,
  activeStage,
  backendStatus,
  billing,
  busy,
  clientForm,
  clients,
  error,
  exportCount,
  exports,
  firm,
  manualIssues,
  onApproveClassification,
  onCreateClient,
  onLoadClient,
  onNavigateSection,
  onNavigateStage,
  onOverrideClassification,
  onSaveFirmTemplates,
  onUpdateState,
  onStartPayment,
  onSelectClient,
  onSignOut,
  reviewPointCount,
  runStatus,
  setClientForm,
  setFirm,
  setTeamForm,
  showRunError,
  stageContent,
  state,
  teamForm,
}: WorkbenchShellProps) {
  const [setupOpen, setSetupOpen] = useState(() => !(globalThis.matchMedia?.("(max-width: 780px)").matches ?? false));
  const [navCollapsed, setNavCollapsed] = useState(false);
  const [showMobileNav, setShowMobileNav] = useState(() => globalThis.matchMedia?.("(max-width: 780px)").matches ?? false);
  const userName = firm.adminName || firm.adminEmail || "Signed-in user";
  const userDetail = firm.adminEmail && firm.adminEmail !== userName ? firm.adminEmail : firm.firmName;
  const avatarLabel = initials(userName);
  const menuItems: Array<{ badge?: number; icon: ReactNode; section: AppSection; label: string }> = [
    { icon: <FolderOpen size={17} />, label: "Engagements", section: "engagements" },
    { icon: <LayoutDashboard size={17} />, label: "Dashboard", section: "dashboard" },
    { badge: clients.length, icon: <Users size={17} />, label: "Clients", section: "clients" },
    { badge: exportCount, icon: <FileText size={17} />, label: "Documents", section: "documents" },
    { badge: manualIssues.length, icon: <CheckSquare size={17} />, label: "My Tasks", section: "tasks" },
    { badge: reviewPointCount, icon: <CheckSquare size={17} />, label: "Review Points", section: "review-points" },
    { icon: <CheckSquare size={17} />, label: "Approvals", section: "approvals" },
    { badge: exportCount, icon: <LayoutDashboard size={17} />, label: "Reports", section: "reports" },
    { icon: <Settings size={17} />, label: "Settings", section: "settings" },
  ];

  useEffect(() => {
    const mediaQuery = globalThis.matchMedia?.("(max-width: 780px)");
    if (!mediaQuery) return;

    const syncMobileNav = () => setShowMobileNav(mediaQuery.matches);
    syncMobileNav();
    mediaQuery.addEventListener("change", syncMobileNav);
    return () => mediaQuery.removeEventListener("change", syncMobileNav);
  }, []);

  return (
    <div className={`${setupOpen ? "app-shell" : "app-shell setup-closed"}${navCollapsed ? " nav-collapsed" : ""}`}>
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
              aria-current={activeSection === item.section ? "page" : undefined}
              className={activeSection === item.section ? "side-link selected" : "side-link"}
              key={item.section}
              onClick={() => onNavigateSection(item.section)}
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
            <button className="setup-menu" onClick={() => setSetupOpen(true)} type="button"><Settings size={16} />Engagement Setup</button>
          </div>
          <dl className="context-facts">
            <div>
              <dt>Firm</dt>
              <dd>{firm.firmName || "Firm not set"}</dd>
            </div>
            <div>
              <dt>Client</dt>
              <dd>{activeClient?.clientName || "Select or create client"}</dd>
            </div>
            <div>
              <dt>Period</dt>
              <dd>
                {activeClient ? periodLabel(activeClient) : "01 Apr 2025 - 31 Mar 2026"}{" "}
                <span>{activeClient ? financialYearLabel(activeClient.periodStart, activeClient.periodEnd) : "FY 2025-26"}</span>
              </dd>
            </div>
            <div>
              <dt>Basis</dt>
              <dd>{statementBasisLabel(activeClient?.statementBasis)}</dd>
            </div>
            <div>
              <dt>Processor</dt>
              <dd>{activeClient?.processorName || "Unassigned"}</dd>
            </div>
            <div>
              <dt>Reviewer</dt>
              <dd>{activeClient?.reviewerName || "Not required"}</dd>
            </div>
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
          <main className="main-pane">
            {activeSection === "engagements" ? (
              <>
                <nav aria-label="Preparation workflow" className="stage-tabs">
                  {workflowStages.map((stage, index) => (
                    <button aria-current={stage === activeStage ? "page" : undefined} aria-label={stage} key={stage} onClick={() => onNavigateStage(stage)} type="button">
                      <span>{index + 1}</span>
                      <strong>{stage}</strong>
                      <small>{stageSubtitles[stage]}</small>
                    </button>
                  ))}
                </nav>
                <div className="stage-content">{stageContent}</div>
              </>
            ) : (
              <SectionPage
                activeClient={activeClient}
                activeSection={activeSection}
                backendStatus={backendStatus}
                billing={billing}
                busy={busy}
                clients={clients}
                exports={exports}
                manualIssues={manualIssues}
                onApproveClassification={onApproveClassification}
                onLoadClient={onLoadClient}
                onOpenWorkflow={onNavigateStage}
                onOverrideClassification={onOverrideClassification}
                onSaveFirmTemplates={onSaveFirmTemplates}
                onStartPayment={onStartPayment}
                onSelectClient={onSelectClient}
                reviewPointCount={reviewPointCount}
                state={state}
              />
            )}
          </main>

          <ClientRail
            activeClient={activeClient}
            busy={busy}
            clientForm={clientForm}
            clients={clients}
            error={error}
            firm={firm}
            onClose={() => setSetupOpen(false)}
            onCreateClient={onCreateClient}
            onLoadClient={onLoadClient}
            onSelectClient={onSelectClient}
            setClientForm={setClientForm}
            setFirm={setFirm}
            setTeamForm={setTeamForm}
            teamForm={teamForm}
          />
        </div>
      </section>
    </div>
  );
}

const stageSubtitles: Record<Stage, string> = {
  "Approval & Final": "Approve and publish",
  "Data Ingestion": "Upload or import source data",
  "Draft Preview": "Review financial statements",
  "User Data": "Additional schedules & inputs",
};

function initials(value: string) {
  return value
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("") || "CA";
}
