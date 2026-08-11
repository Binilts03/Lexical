import { useEffect, useMemo, useRef, useState } from "react";
import { EngineApi } from "./api/client";
import type { BillingPlanCode, BillingStatusResponse, ClassificationOverridePayload, EngagementState, EngagementStateUpdatePayload, EntityResponse, ExportResponse, PriorEngagementCandidate, RemediationTarget, SourceAnalysisCommitPayload, SourceAnalysisFormat, SourceAnalysisPurpose, SourceAnalysisResponse, UserResponse, WorkbenchConfig, WorkflowEventResponse } from "./api/types";
import { WorkbenchShell } from "./components/workbench/WorkbenchShell";
import { ApprovalFinalPage } from "./pages/ApprovalFinalPage";
import { AuthPage, type AuthForm } from "./pages/AuthPage";
import { DataIngestionPage } from "./pages/DataIngestionPage";
import { DraftPreviewPage } from "./pages/DraftPreviewPage";
import type { BackendStatus } from "./pages/SectionPage";
import { UserDataPage } from "./pages/UserDataPage";
import { isKnownPath, pushRoute, replaceRoute, routeFromPath, sectionPaths, stagePaths, type AppRoute, type AppSection } from "./routes";
import { cleanRecord, errorMessage, stringMap } from "./workflow/format";
import {
  apiBaseUrl,
  clientConfig,
  defaultClientForm,
  defaultCompliance,
  defaultTeamForm,
  emptyFirm,
  type ClientEngagement,
  type Stage,
} from "./workflow/model";
import { editableTopLevelNoteFields, emptyStructuredSchedule, getNotePayload, manualFieldIssues, manualFields, noteUpdatePayload, structuredScheduleFromPayload, type StructuredSchedule, visibleNotes } from "./workflow/notes";
import { loadFirm, persistFirm } from "./workflow/storage";
import { openRazorpayCheckout } from "./workflow/razorpay";

type Feedback = { message: string; scope: "client" | Stage };
type PendingReimport = "zoho" | null;
type ZohoForm = { authorizationCode: string; authorizationState: string; authorizationUrl: string; organizationId: string };

export function App() {
  const [route, setRoute] = useState<AppRoute>(() => routeFromPath(window.location.pathname));
  const activeSection = route.section;
  const activeStage = route.stage;
  const [backendStatus, setBackendStatus] = useState<BackendStatus>("checking");
  const [billing, setBilling] = useState<BillingStatusResponse | null>(null);
  const [accessToken, setAccessToken] = useState("");
  const [csrfToken, setCsrfToken] = useState(() => csrfTokenFromCookie());
  const [sessionChecked, setSessionChecked] = useState(false);
  const [firm, setFirm] = useState(loadFirm);
  const [clients, setClients] = useState<ClientEngagement[]>([]);
  const [archivedClients, setArchivedClients] = useState<ClientEngagement[]>([]);
  const [entities, setEntities] = useState<EntityResponse[]>([]);
  const [users, setUsers] = useState<UserResponse[]>([]);
  const [selectedEngagementId, setSelectedEngagementId] = useState(() => localStorage.getItem("nce.selectedEngagementId") ?? "");
  const [clientForm, setClientForm] = useState(defaultClientForm);
  const [teamForm, setTeamForm] = useState(defaultTeamForm);
  const [authForm, setAuthForm] = useState<AuthForm>({ email: "", password: "" });
  const [state, setState] = useState<EngagementState | null>(null);
  const [priorCandidates, setPriorCandidates] = useState<PriorEngagementCandidate[]>([]);
  const [rollForwardPreview, setRollForwardPreview] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("Select or create a client engagement to begin.");
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [lastExport, setLastExport] = useState<ExportResponse | null>(null);
  const [workflowEvents, setWorkflowEvents] = useState<WorkflowEventResponse[]>([]);
  const [selectedNoteKey, setSelectedNoteKey] = useState("note_1");
  const [manualInputs, setManualInputs] = useState<Record<string, string>>({});
  const [structuredSchedule, setStructuredSchedule] = useState<StructuredSchedule | undefined>(undefined);
  const [pendingReimport, setPendingReimport] = useState<PendingReimport>(null);
  const [reviewerComments, setReviewerComments] = useState("");
  const [noteReviewComment, setNoteReviewComment] = useState("");
  const [compliance, setCompliance] = useState(defaultCompliance);
  const [zohoForm, setZohoForm] = useState<ZohoForm>({ authorizationCode: "", authorizationState: "", authorizationUrl: "", organizationId: "" });
  const clientLoadInFlight = useRef(false);
  const noteSwitchInFlight = useRef(false);
  const complianceBaseline = useRef(defaultCompliance);
  const complianceEngagementId = useRef("");

  const activeClient = clients.find((client) => client.engagementId === selectedEngagementId) ?? clients[0] ?? null;
  const onTokensRefreshed = (tokens: { access_token: string; csrf_token: string }) => {
    setAccessToken(tokens.access_token);
    setCsrfToken(tokens.csrf_token);
  };
  const clearSession = () => {
    // Access token lives in React state (in memory); refresh token lives in
    // an HttpOnly cookie managed by the backend. Only firm metadata and the
    // selected engagement ID are persisted to localStorage.
    localStorage.removeItem("nce.selectedEngagementId");
    localStorage.removeItem("nce.firm");
    setAccessToken("");
    setCsrfToken("");
    setFirm(emptyFirm);
    setClients([]);
    setArchivedClients([]);
    setEntities([]);
    setUsers([]);
    setSelectedEngagementId("");
    setState(null);
    setPriorCandidates([]);
    setRollForwardPreview(null);
    setLastExport(null);
    setWorkflowEvents([]);
    setBilling(null);
    setManualInputs({});
    setReviewerComments("");
    setNoteReviewComment("");
    setStatus("Signed out.");
  };

  const config = useMemo<WorkbenchConfig>(
    () => clientConfig(activeClient, firm, accessToken, csrfToken, onTokensRefreshed, clearSession),
    [accessToken, activeClient, csrfToken, firm],
  );
  const api = useMemo(() => new EngineApi(config), [config]);
  const notes = visibleNotes(state);
  const selectedNote = notes.find(([key]) => key === selectedNoteKey) ?? notes[0];
  const canUseBackend = Boolean(activeClient?.tenantId && activeClient.engagementId && config.currentUserId);
  const canPrepare = Boolean(firm.role === "firm_admin" || (firm.role === "processor" && activeClient?.processorId === firm.userId));
  const canReview = Boolean(firm.role === "firm_admin" || (activeClient?.reviewerId === firm.userId && firm.role === "reviewer"));
  const manualIssues = manualFieldIssues(state);
  const classificationReviewCount = state?.classification.mappings.filter((mapping) => mapping.requires_review || !mapping.confirmed).length ?? 0;
  const validationIssueCount = (state?.validations.hard_blockers.length ?? 0) + (state?.validations.warnings.length ?? 0) + (state?.validations.review_findings?.length ?? 0);

  function adoptLoadedEngagementState(nextState: EngagementState) {
    const nextCompliance = complianceFromState(nextState);
    setState(nextState);
    setCompliance(nextCompliance);
    complianceEngagementId.current = nextState.meta.engagement_id;
    complianceBaseline.current = nextCompliance;
  }

  useEffect(() => {
    const onPopState = () => setRoute(routeFromPath(window.location.pathname));
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    const draft = noteDraftFromState(state, selectedNoteKey);
    setSelectedNoteKey(draft.noteKey);
    setManualInputs(draft.manualInputs);
    setStructuredSchedule(draft.structuredSchedule);
    setPendingReimport(null);
    setReviewerComments("");
    setNoteReviewComment("");
    setZohoForm(emptyZohoForm());
  }, [state?.meta.engagement_id]);

  useEffect(() => {
    const nextCompliance = complianceFromState(state);
    const engagementId = state?.meta.engagement_id ?? "";
    setCompliance((current) => (
      engagementId !== complianceEngagementId.current || sameDraft(current, complianceBaseline.current)
        ? nextCompliance
        : current
    ));
    complianceEngagementId.current = engagementId;
    complianceBaseline.current = nextCompliance;
  }, [state?.entity.ca_details, state?.entity.signatories, state?.meta.engagement_id]);

  useEffect(() => {
    if (!sessionChecked) return;
    if (!accessToken && window.location.pathname === "/") {
      replaceRoute("/login");
      setRoute(routeFromPath("/login"));
      return;
    }
    if (!accessToken && !route.publicPage) {
      replaceRoute("/login");
      setRoute(routeFromPath("/login"));
      return;
    }
    if (accessToken && route.publicPage) {
      replaceRoute(stagePaths["Data Ingestion"]);
      setRoute({ publicPage: null, section: "engagements", stage: "Data Ingestion" });
      return;
    }
    if (accessToken && !isKnownPath(window.location.pathname)) {
      replaceRoute(stagePaths["Data Ingestion"]);
      setRoute({ publicPage: null, section: "engagements", stage: "Data Ingestion" });
    }
  }, [accessToken, route.publicPage, sessionChecked]);

  useEffect(() => {
    if (!csrfToken) {
      setSessionChecked(true);
      return;
    }
    new EngineApi(clientConfig(null, firm, "", csrfToken, onTokensRefreshed, clearSession))
      .refreshSession()
      .then((tokens) => restoreSession(tokens.access_token, tokens.csrf_token))
      .catch(() => clearSession())
      .finally(() => setSessionChecked(true));
  }, []);

  useEffect(() => {
    let cancelled = false;
    setBackendStatus("checking");
    new EngineApi(clientConfig(null, firm, accessToken, csrfToken, onTokensRefreshed, clearSession))
      .health()
      .then(() => {
        if (!cancelled) setBackendStatus("online");
      })
      .catch(() => {
        if (!cancelled) setBackendStatus("offline");
      });
    return () => {
      cancelled = true;
    };
  }, [accessToken, csrfToken, firm.tenantId, firm.userId]);

  async function restoreSession(token: string, csrf = csrfToken) {
    const authApi = new EngineApi(clientConfig(null, firm, token, csrf, onTokensRefreshed, clearSession));
    const user = await authApi.currentUser();
    const nextFirm = {
      adminEmail: user.email,
      adminName: user.name,
      adminPassword: "",
      firmName: user.firm_name,
      role: user.role,
      tenantId: user.tenant_id,
      userId: user.user_id,
    };
    persistFirm(nextFirm);
    setFirm(nextFirm);
    const scopedApi = new EngineApi(clientConfig(null, nextFirm, token, csrf, onTokensRefreshed, clearSession));
    const [nextClients, billingStatus, nextEntities, nextUsers] = await Promise.all([
      refreshEngagements(scopedApi, user.tenant_id, user.user_id),
      scopedApi.getBillingStatus(),
      scopedApi.listEntities(true),
      user.role === "firm_admin" ? scopedApi.listUsers(undefined, true) : Promise.resolve([]),
    ]);
    setBilling(billingStatus);
    setEntities(nextEntities);
    setUsers(nextUsers);
    const preferredEngagementId = localStorage.getItem("nce.selectedEngagementId");
    const selectedClient = nextClients.find((client) => client.engagementId === preferredEngagementId) ?? nextClients[0];
    if (selectedClient) {
      setSelectedEngagementId(selectedClient.engagementId);
      localStorage.setItem("nce.selectedEngagementId", selectedClient.engagementId);
      const engagementApi = new EngineApi(clientConfig(selectedClient, nextFirm, token, csrf, onTokensRefreshed, clearSession));
      const [nextState, candidates, events] = await Promise.all([
        engagementApi.getState(),
        engagementApi.getPriorEngagementCandidates(),
        engagementApi.getWorkflowEvents(),
      ]);
      adoptLoadedEngagementState(nextState);
      setPriorCandidates(candidates);
      setWorkflowEvents(events);
    }
  }

  async function run(scope: Feedback["scope"], label: string, action: () => Promise<void>) {
    setBusy(true);
    setFeedback(null);
    setStatus(`${label}...`);
    try {
      await action();
      setStatus(`${label} completed.`);
      return true;
    } catch (caught) {
      setFeedback({ message: `${label} failed. ${errorMessage(caught)}`, scope });
      setStatus(`${label} failed.`);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function createClientEngagement() {
    await run("client", "Create client engagement", async () => {
      const tenantId = firm.tenantId || (await new EngineApi(clientConfig(null, firm, accessToken, csrfToken, onTokensRefreshed, clearSession)).createTenant(firm.firmName)).tenant_id;
      const adminApi = new EngineApi(clientConfig(null, { ...firm, tenantId }, accessToken, csrfToken, onTokensRefreshed, clearSession));
      const adminId =
        firm.userId ||
        (
          await adminApi.createUser({
            email: firm.adminEmail,
            name: firm.adminName,
            password: firm.adminPassword,
            role: "firm_admin",
            tenant_id: tenantId,
          })
        ).user_id;
      const tokenResponse = accessToken ? null : await adminApi.login(firm.adminEmail, firm.adminPassword);
      const nextAccessToken = tokenResponse?.access_token ?? accessToken;
      const nextCsrfToken = tokenResponse?.csrf_token ?? csrfToken;
      if (tokenResponse) {
        setAccessToken(tokenResponse.access_token);
        setCsrfToken(tokenResponse.csrf_token);
      }
      const scopedApi = new EngineApi({
        accessToken: nextAccessToken,
        apiBaseUrl,
        currentUserId: adminId,
        engagementId: "",
        onAuthCleared: clearSession,
        onTokensRefreshed,
        csrfToken: nextCsrfToken,
        tenantId,
      });
      const currentUser = {
        name: firm.adminName || firm.adminEmail || "Signed-in user",
        user_id: adminId,
      };
      const reviewer = teamForm.reviewerRequired
        ? teamForm.reviewerId
          ? users.find((user) => user.user_id === teamForm.reviewerId) ?? null
          : await scopedApi.createUser({
            email: teamForm.reviewerEmail,
            name: teamForm.reviewerName,
            password: teamForm.reviewerPassword,
            role: "reviewer",
          })
        : null;
      const entity = clientForm.entityId
        ? entities.find((item) => item.entity_id === clientForm.entityId)
        : await scopedApi.createEntity({
            address: clientForm.address || undefined,
            constitution: clientForm.constitution,
            name: clientForm.clientName,
            nature_of_business: clientForm.natureOfBusiness || undefined,
            pan: clientForm.pan || undefined,
          });
      if (!entity) throw new Error("Select a valid client entity.");
      const engagement = await scopedApi.createEngagement({
        entity_id: entity.entity_id,
        period_end: clientForm.periodEnd,
        period_start: clientForm.periodStart,
        statement_basis: clientForm.statementBasis,
      });
      const engagementApi = new EngineApi({
        accessToken: nextAccessToken,
        apiBaseUrl,
        currentUserId: adminId,
        engagementId: engagement.engagement_id,
        onAuthCleared: clearSession,
        onTokensRefreshed,
        csrfToken: nextCsrfToken,
        tenantId,
      });
      const processor = users.find((user) => user.user_id === teamForm.processorId) ?? currentUser;
      await engagementApi.assignEngagement({
        comment: reviewer ? "Initial processor and reviewer assignment from frontend setup." : "Initial processor assignment from frontend setup.",
        processor_id: processor.user_id,
        ...(reviewer ? { reviewer_id: reviewer.user_id } : {}),
      });
      const nextFirm = { ...firm, adminPassword: "", role: "firm_admin", tenantId, userId: adminId };
      const nextClient: ClientEngagement = {
        clientName: entity.name,
        constitution: entity.constitution,
        engagementId: engagement.engagement_id,
        entityId: entity.entity_id,
        periodEnd: engagement.period_end,
        periodStart: engagement.period_start,
        processorId: processor.user_id,
        processorName: processor.name,
        reviewerId: reviewer?.user_id,
        reviewerName: reviewer?.name ?? "",
        statementBasis: engagement.statement_basis,
        tenantId,
        userId: adminId,
      };
      const nextClients = [nextClient, ...clients.filter((client) => client.engagementId !== nextClient.engagementId)];
      persistFirm(nextFirm);
      setFirm(nextFirm);
      setBilling(await engagementApi.getBillingStatus());
      setClients(nextClients);
      setSelectedEngagementId(nextClient.engagementId);
      localStorage.setItem("nce.selectedEngagementId", nextClient.engagementId);
      setClientForm(defaultClientForm);
      setTeamForm(defaultTeamForm);
      await Promise.all([
        refreshEngagements(engagementApi, tenantId, adminId),
        refreshFirmResources(engagementApi),
      ]);
      adoptLoadedEngagementState(await engagementApi.getState());
      setPriorCandidates([]);
      setRollForwardPreview(null);
      setRoute({ publicPage: null, section: "engagements", stage: "Data Ingestion" });
      pushRoute(stagePaths["Data Ingestion"]);
    });
  }

  async function signIn() {
    await run("client", "Sign in", async () => {
      if (!authForm.email.trim() || !authForm.password) throw new Error("Email and password are required.");
      const authApi = new EngineApi(clientConfig(null, firm, "", "", onTokensRefreshed, clearSession));
      const tokens = await authApi.login(authForm.email.trim(), authForm.password);
      setAccessToken(tokens.access_token);
      setCsrfToken(tokens.csrf_token);
      await restoreSession(tokens.access_token, tokens.csrf_token);
      setAuthForm({ email: "", password: "" });
      setRoute({ publicPage: null, section: "engagements", stage: "Data Ingestion" });
      pushRoute(stagePaths["Data Ingestion"]);
    });
  }

  async function signOut() {
    try {
      await api.logout();
    } catch {
      // Local sign-out must still work if the API is temporarily unreachable.
    } finally {
      clearSession();
      pushRoute("/login");
      setRoute(routeFromPath("/login"));
    }
  }

  function navigateSection(section: AppSection) {
    const stage = section === "engagements" ? activeStage : route.stage;
    setRoute({ publicPage: null, section, stage });
    pushRoute(section === "engagements" ? stagePaths[stage] : sectionPaths[section]);
  }

  function navigateStage(stage: Stage) {
    setRoute({ publicPage: null, section: "engagements", stage });
    pushRoute(stagePaths[stage]);
  }

  async function refreshEngagements(sourceApi = api, tenantId = firm.tenantId, userId = firm.userId) {
    if (!tenantId || !userId) return [];
    const backendEngagements = await sourceApi.listEngagements(true);
    const allClients: ClientEngagement[] = backendEngagements.map((engagement) => ({
      clientName: engagement.entity_name,
      constitution: engagement.constitution,
      engagementId: engagement.engagement_id,
      entityId: engagement.entity_id,
      isActive: engagement.is_active,
      periodEnd: engagement.period_end,
      periodStart: engagement.period_start,
      processorId: engagement.assigned_processor_id ?? undefined,
      processorName: engagement.assigned_processor_name ?? "",
      reviewerId: engagement.assigned_reviewer_id ?? undefined,
      reviewerName: engagement.assigned_reviewer_name ?? "",
      statementBasis: engagement.statement_basis,
      status: engagement.status,
      tenantId,
      userId,
    }));
    const nextClients = allClients.filter((client) => client.isActive !== false);
    setClients(nextClients);
    setArchivedClients(allClients.filter((client) => client.isActive === false));
    if (!selectedEngagementId && nextClients[0]) {
      setSelectedEngagementId(nextClients[0].engagementId);
      localStorage.setItem("nce.selectedEngagementId", nextClients[0].engagementId);
    }
    return nextClients;
  }

  async function refreshFirmResources(sourceApi = api, role = firm.role) {
    const [entityResponse, userResponse] = await Promise.all([
      sourceApi.listEntities(true),
      role === "firm_admin" ? sourceApi.listUsers(undefined, true) : Promise.resolve([]),
    ]);
    setEntities(entityResponse);
    setUsers(userResponse);
    return { entities: entityResponse, users: userResponse };
  }

  async function loadSelectedClient(engagementId = activeClient?.engagementId) {
    if (clientLoadInFlight.current) return;
    const client = clients.find((item) => item.engagementId === engagementId) ?? activeClient;
    if (!client) return;
    clientLoadInFlight.current = true;
    try {
      await run("client", "Load selected client", async () => {
        const clientApi = new EngineApi(clientConfig(client, firm, accessToken, csrfToken, onTokensRefreshed, clearSession));
        const [nextState, candidates, events] = await Promise.all([
          clientApi.getState(),
          clientApi.getPriorEngagementCandidates(),
          clientApi.getWorkflowEvents(),
        ]);
        setSelectedEngagementId(client.engagementId);
        localStorage.setItem("nce.selectedEngagementId", client.engagementId);
        adoptLoadedEngagementState(nextState);
        setPriorCandidates(candidates);
        setWorkflowEvents(events);
        setRollForwardPreview(null);
        setLastExport(null);
      });
    } finally {
      clientLoadInFlight.current = false;
    }
  }

  function selectClient(engagementId: string) {
    if (engagementId === activeClient?.engagementId) return;
    void loadSelectedClient(engagementId);
  }

  async function updateClientEntity(entityId: string, payload: Parameters<EngineApi["updateEntity"]>[1]) {
    await run("client", "Update client", async () => {
      await api.updateEntity(entityId, payload);
      await Promise.all([refreshFirmResources(), refreshEngagements()]);
      if (activeClient?.entityId === entityId) setState(await api.getState());
    });
  }

  async function archiveEngagement(engagementId: string) {
    await run("client", "Archive engagement", async () => {
      await api.updateEngagement(engagementId, { is_active: false });
      const nextClients = await refreshEngagements();
      const next = nextClients[0];
      setSelectedEngagementId(next?.engagementId ?? "");
      if (next) {
        localStorage.setItem("nce.selectedEngagementId", next.engagementId);
        const nextApi = new EngineApi(clientConfig(next, firm, accessToken, csrfToken, onTokensRefreshed, clearSession));
        const [nextState, candidates, events] = await Promise.all([
          nextApi.getState(),
          nextApi.getPriorEngagementCandidates(),
          nextApi.getWorkflowEvents(),
        ]);
        adoptLoadedEngagementState(nextState);
        setPriorCandidates(candidates);
        setWorkflowEvents(events);
      } else {
        localStorage.removeItem("nce.selectedEngagementId");
        setState(null);
        setCompliance(defaultCompliance);
        complianceEngagementId.current = "";
        complianceBaseline.current = defaultCompliance;
      }
    });
  }

  async function restoreEngagement(engagementId: string) {
    await run("client", "Restore engagement", async () => {
      await api.updateEngagement(engagementId, { is_active: true });
      await refreshEngagements();
    });
  }

  async function updateAssignment(engagementId: string, processorId: string | null, reviewerId: string | null) {
    await run("client", "Update assignment", async () => {
      const target = clients.find((client) => client.engagementId === engagementId);
      if (!target) throw new Error("Engagement not found.");
      const targetApi = new EngineApi(clientConfig(target, firm, accessToken, csrfToken, onTokensRefreshed, clearSession));
      await targetApi.assignEngagement({ processor_id: processorId, reviewer_id: reviewerId, comment: "Assignment updated from engagement management." });
      await refreshEngagements();
      if (engagementId === activeClient?.engagementId) {
        const events = await targetApi.getWorkflowEvents();
        setWorkflowEvents(events);
      }
    });
  }

  async function createTeamUser(payload: { email: string; name: string; password?: string; role: "processor" | "reviewer" }) {
    await run("client", "Add team member", async () => {
      await api.createUser(payload);
      await refreshFirmResources();
    });
  }

  async function updateTeamUser(userId: string, payload: Parameters<EngineApi["updateUser"]>[1]) {
    await run("client", payload.is_active === false ? "Deactivate team member" : "Update team member", async () => {
      await api.updateUser(userId, payload);
      await refreshFirmResources();
    });
  }

  async function overrideValidation(code: string, reason: string) {
    await run("client", "Record validation override", async () => {
      setState(await api.overrideValidation(code, reason));
    });
  }

  async function reopenExportedEngagement() {
    await run("Approval & Final", "Reopen engagement", async () => {
      await api.reopenEngagement();
      const [nextState, events] = await Promise.all([api.getState(), api.getWorkflowEvents()]);
      setState(nextState);
      setWorkflowEvents(events);
      await refreshEngagements();
    });
  }

  async function analyzeSource(
    file: File,
    purpose: SourceAnalysisPurpose,
    sourceFormat: SourceAnalysisFormat,
    positiveValuesRepresent?: "DEBIT" | "CREDIT",
    preprocessingAcknowledged = false,
  ): Promise<SourceAnalysisResponse> {
    setBusy(true);
    setFeedback(null);
    setStatus("Analyse source...");
    try {
      const analysis = await api.analyzeSource(
        file,
        purpose,
        sourceFormat,
        positiveValuesRepresent,
        preprocessingAcknowledged,
      );
      setStatus("Source analysis completed. Review the proposed figures before confirming.");
      return analysis;
    } catch (caught) {
      setFeedback({ message: `Analyse source failed. ${errorMessage(caught)} The server retained no file; your browser selection is still available for retry.`, scope: "Data Ingestion" });
      setStatus("Analyse source failed.");
      throw caught;
    } finally {
      setBusy(false);
    }
  }

  async function commitSourceAnalysis(payload: SourceAnalysisCommitPayload) {
    setBusy(true);
    setFeedback(null);
    setStatus("Confirm source analysis...");
    try {
      setState(await api.commitSourceAnalysis(payload));
      setStatus("Source analysis confirmed.");
    } catch (caught) {
      setFeedback({ message: `Confirm source analysis failed. ${errorMessage(caught)}`, scope: "Data Ingestion" });
      setStatus("Confirm source analysis failed.");
      throw caught;
    } finally {
      setBusy(false);
    }
  }

  async function authorizeZoho() {
    await run("Data Ingestion", "Prepare Zoho authorization", async () => {
      const authorization = await api.getZohoAuthorizeUrl();
      setZohoForm((current) => ({ ...current, authorizationState: authorization.state, authorizationUrl: authorization.authorize_url }));
      window.open(authorization.authorize_url, "_blank", "noopener,noreferrer");
    });
  }

  async function importZoho(force = false) {
    await run("Data Ingestion", "Import Zoho source", async () => {
      if (!activeClient) throw new Error("Select or create a client engagement before importing from Zoho.");
      if (!zohoForm.organizationId.trim() || !zohoForm.authorizationCode.trim() || !zohoForm.authorizationState.trim()) {
        throw new Error("Zoho organization, authorization code, and authorization state are required.");
      }
      if (state?.source_data.trial_balance_summary.ledger_count && !force) {
        setPendingReimport("zoho");
        return;
      }
      setPendingReimport(null);
      await api.importZoho({
        code: zohoForm.authorizationCode.trim(),
        organization_id: zohoForm.organizationId.trim(),
        period_end: activeClient.periodEnd,
        period_start: activeClient.periodStart,
        state: zohoForm.authorizationState.trim(),
      });
      await api.generateClassifications();
      setState(await api.getState());
    });
  }

  function confirmReimport() {
    if (pendingReimport === "zoho") void importZoho(true);
  }

  async function submitComparativeSourceVersion(comment: string) {
    const versionId = state?.source_data.comparative_source_version?.version_id;
    if (!versionId) return;
    await run("Data Ingestion", "Submit comparative figures", async () => {
      await api.submitComparativeSourceVersion(versionId, comment);
      setState(await api.getState());
    });
  }

  async function reviewComparativeSourceVersion(approve: boolean, comment: string) {
    const versionId = state?.source_data.comparative_source_version?.version_id;
    if (!versionId) return;
    await run("Data Ingestion", approve ? "Approve comparative figures" : "Return comparative figures", async () => {
      if (approve) await api.approveComparativeSourceVersion(versionId, comment);
      else await api.returnComparativeSourceVersion(versionId, comment);
      setState(await api.getState());
    });
  }

  async function saveManualData(advanceToNext = false) {
    if (!selectedNote) return;
    let nextState: EngagementState | null = null;
    const saved = await run(activeStage, "Save user data", async () => {
      nextState = await api.updateState(noteUpdatePayload(selectedNote[0], selectedNote[1].note_number, manualInputs, structuredSchedule));
      setState(nextState);
    });
    if (saved && advanceToNext && nextState) {
      const nextIssue = manualFieldIssues(nextState)[0];
      if (nextIssue) openManualIssue(nextIssue.noteKey, nextIssue.field);
      else setStatus("All outstanding preparation information is complete.");
    }
    return saved;
  }

  async function createExport(exportFormat: "XLSX" | "PDF", mode: "DRAFT" | "FINAL") {
    await run(activeStage, `Generate ${mode.toLowerCase()} ${exportFormat}`, async () => {
      setLastExport(await api.createExport(exportFormat, mode));
      setState(await api.getState());
    });
  }

  async function submitNoteForReview(noteNumber: number) {
    return run(activeStage, "Submit note for review", async () => {
      setState(await api.submitNote(noteNumber, noteReviewComment));
      setNoteReviewComment("");
    });
  }

  async function submitReadyNotesForReview() {
    return run(activeStage, "Submit ready notes for review", async () => {
      setState(await api.submitReadyNotes("All objectively complete notes are ready for review."));
    });
  }

  async function approveNoteForReview(noteNumber: number) {
    await run(activeStage, "Approve note", async () => {
      setState(await api.approveNote(noteNumber, noteReviewComment));
      setNoteReviewComment("");
    });
  }

  async function returnNoteForReview(noteNumber: number, reason: string) {
    await run(activeStage, "Return note", async () => {
      setState(await api.returnNote(noteNumber, reason));
      setNoteReviewComment("");
    });
  }

  async function confirmNceFormatApplies() {
    await run(activeStage, "Confirm NCE format", async () => {
      setState(await api.updateState({ nce_format_confirmed: true }));
    });
  }

  async function saveFirmTemplates(firmTemplates: Record<string, string>) {
    await run("client", "Save firm templates", async () => {
      setState(await api.updateState({ firm_templates: firmTemplates }));
    });
  }

  async function generateMrl() {
    await run("Approval & Final", "Generate MRL", async () => {
      downloadTextFile(
        "management-representation-letter.txt",
        await api.generateMrl(),
      );
    });
  }

  async function approveClassification(ledgerId: string, reason: string) {
    await run("client", "Approve classification", async () => {
      await api.approveClassification(ledgerId, reason);
      setState(await api.getState());
    });
  }

  async function overrideClassification(ledgerId: string, payload: ClassificationOverridePayload) {
    await run("client", "Update classification", async () => {
      await api.overrideClassification(ledgerId, payload);
      setState(await api.getState());
    });
  }

  async function updateEngagementState(payload: EngagementStateUpdatePayload) {
    return run(activeStage, "Update engagement state", async () => {
      setState(await api.updateState(payload));
    });
  }

  async function previewPriorEngagement(priorEngagementId: string) {
    await run("User Data", "Preview prior-year roll-forward", async () => {
      setRollForwardPreview(await api.previewRollForward(priorEngagementId));
    });
  }

  async function applyPriorEngagement(priorEngagementId: string) {
    await run("User Data", "Apply prior-year roll-forward", async () => {
      await api.executeRollForward(priorEngagementId);
      const [nextState, candidates] = await Promise.all([
        api.getState(),
        api.getPriorEngagementCandidates(),
      ]);
      setState(nextState);
      setPriorCandidates(candidates);
      setRollForwardPreview(null);
    });
  }

  async function startPayment(plan: BillingPlanCode) {
    await run("client", "Razorpay checkout", async () => {
      const order = await api.createBillingOrder(plan);
      const result = await openRazorpayCheckout(order);
      await api.verifyBillingPayment(result);
      setBilling(await api.getBillingStatus());
    });
  }

  async function chooseNote(key: string) {
    if (key === selectedNote?.[0]) return true;
    if (noteSwitchInFlight.current) return false;
    let nextState = state;
    const canonicalDraft = noteDraftFromState(state, selectedNoteKey);
    const dirty = !sameDraft(manualInputs, canonicalDraft.manualInputs)
      || !sameDraft(structuredSchedule, canonicalDraft.structuredSchedule);
    if (dirty && selectedNote) {
      noteSwitchInFlight.current = true;
      let savedState: EngagementState | null = null;
      const saved = await run(activeStage, "Save note before switching", async () => {
        savedState = await api.updateState(noteUpdatePayload(selectedNote[0], selectedNote[1].note_number, manualInputs, structuredSchedule));
        setState(savedState);
      });
      noteSwitchInFlight.current = false;
      if (!saved) return false;
      nextState = savedState;
    }
    const draft = noteDraftFromState(nextState, key);
    setSelectedNoteKey(draft.noteKey);
    setManualInputs(draft.manualInputs);
    setStructuredSchedule(draft.structuredSchedule);
    setNoteReviewComment("");
    return true;
  }

  async function openManualIssue(noteKey?: string, field?: string, focus = "manual_field") {
    if (noteKey && !(await chooseNote(noteKey))) return;
    navigateStage("User Data");
    let attempts = 0;
    const focusInput = () => {
      const target = field && noteKey
        ? document.getElementById(`manual-field-${noteKey}-${field}`)
        : focus === "note_schedule" && noteKey
          ? document.getElementById(`structured-schedule-${noteKey}`)
          : focus === "entity_profile"
            ? document.getElementById("engagement-profile")
            : focus === "preparation_summary"
              ? document.getElementById("preparation-summary")
              : document.querySelector(".note-detail input, .note-detail textarea, .note-detail select, .note-detail button");
      if (target instanceof HTMLElement) {
        if (typeof target.scrollIntoView === "function") {
          target.scrollIntoView({ behavior: "smooth", block: "center" });
        }
        target.focus({ preventScroll: true });
        return;
      }
      attempts += 1;
      if (attempts < 30) window.requestAnimationFrame(focusInput);
    };
    window.requestAnimationFrame(focusInput);
  }

  function openRemediation(target?: RemediationTarget) {
    if (!target) return navigateSection("validation");
    if (target.surface === "MAPPING") return navigateSection("mapping");
    if (target.surface === "SOURCES") return navigateStage("Data Ingestion");
    if (target.surface === "FINALISE") return navigateStage("Approval & Final");
    void openManualIssue(target.note_key, target.field_key, target.focus);
  }

  if (!sessionChecked) return null;

  if (!accessToken) {
    return (
      <AuthPage
        authForm={authForm}
        busy={busy}
        clientForm={clientForm}
        error={feedback?.scope === "client" ? feedback.message : null}
        firm={firm}
        mode={route.publicPage === "signup" ? "signup" : "login"}
        onCreateClient={createClientEngagement}
        onOpenLogin={() => {
          setRoute(routeFromPath("/login"));
          pushRoute("/login");
        }}
        onOpenSignup={() => {
          setRoute(routeFromPath("/signup"));
          pushRoute("/signup");
        }}
        onSignIn={signIn}
        setAuthForm={setAuthForm}
        setClientForm={setClientForm}
        setFirm={setFirm}
        setTeamForm={setTeamForm}
        teamForm={teamForm}
      />
    );
  }

  return (
    <>
      {pendingReimport ? (
        <div className="confirm-layer" role="dialog" aria-modal="true" aria-labelledby="reimport-title">
          <div className="confirm-panel">
            <h2 id="reimport-title">Replace imported source data?</h2>
            <p>Re-importing will replace the current trial balance and invalidate source-derived note approvals.</p>
            <div className="action-row">
              <button onClick={() => setPendingReimport(null)} type="button">Cancel</button>
              <button className="primary" onClick={confirmReimport} type="button">Replace source data</button>
            </div>
          </div>
        </div>
      ) : null}
      <WorkbenchShell
        activeClient={activeClient}
        activeSection={activeSection}
        activeStage={activeStage}
        backendStatus={backendStatus}
        billing={billing}
        busy={busy}
        canPrepare={canPrepare}
        canReview={canReview}
        classificationReviewCount={classificationReviewCount}
        clientForm={clientForm}
        clients={clients}
        archivedClients={archivedClients}
        entities={entities}
        error={feedback?.scope === "client" ? feedback.message : null}
        firm={firm}
        manualIssues={manualIssues}
        onArchiveEngagement={archiveEngagement}
        onRestoreEngagement={restoreEngagement}
        onCreateClient={createClientEngagement}
        onCreateTeamUser={createTeamUser}
        onApproveClassification={approveClassification}
        onOpenManualIssue={openManualIssue}
        onNavigateSection={navigateSection}
        onNavigateStage={navigateStage}
        onOverrideClassification={overrideClassification}
        onOverrideValidation={overrideValidation}
        onSaveFirmTemplates={saveFirmTemplates}
        onUpdateState={updateEngagementState}
        onUpdateAssignment={updateAssignment}
        onUpdateEntity={updateClientEntity}
        onUpdateTeamUser={updateTeamUser}
        onStartPayment={startPayment}
        onSelectClient={selectClient}
        onSignOut={() => void signOut()}
        validationIssueCount={validationIssueCount}
        runStatus={status}
        setClientForm={setClientForm}
        setFirm={setFirm}
        setTeamForm={setTeamForm}
        showRunError={Boolean(feedback)}
        state={state}
        teamForm={teamForm}
        users={users}
        stageContent={
          <>
        {activeStage === "Data Ingestion" ? (
          <DataIngestionPage
            busy={busy}
            canPrepare={canPrepare}
            canReview={canReview}
            canUseBackend={canUseBackend}
            error={feedback?.scope === "Data Ingestion" ? feedback.message : null}
            onAnalyzeSource={analyzeSource}
            onAuthorizeZoho={authorizeZoho}
            onApplyPrior={applyPriorEngagement}
            onCommitSourceAnalysis={commitSourceAnalysis}
            onImportZoho={() => void importZoho()}
            onOpenPreparation={() => navigateStage("User Data")}
            onPreviewPrior={previewPriorEngagement}
            onReviewComparativeSourceVersion={reviewComparativeSourceVersion}
            onSubmitComparativeSourceVersion={submitComparativeSourceVersion}
            onUpdateState={updateEngagementState}
            priorCandidates={priorCandidates}
            rollForwardPreview={rollForwardPreview}
            setZohoForm={setZohoForm}
            state={state}
            zohoForm={zohoForm}
          />
        ) : null}

        {activeStage === "User Data" ? (
          <UserDataPage
            busy={busy}
            canPrepare={canPrepare}
            canReview={canReview}
            canUseBackend={canUseBackend}
            error={feedback?.scope === "User Data" ? feedback.message : null}
            manualInputs={manualInputs}
            notes={notes}
            onChooseNote={chooseNote}
            onOpenIssue={openManualIssue}
            onApproveNote={approveNoteForReview}
            onReturnNote={returnNoteForReview}
            onSave={saveManualData}
            onSaveAndNext={() => saveManualData(true)}
            onSubmitNote={submitNoteForReview}
            onSubmitReadyNotes={submitReadyNotesForReview}
            onUpdateState={updateEngagementState}
            reviewComment={noteReviewComment}
            selectedNote={selectedNote}
            setReviewComment={setNoteReviewComment}
            setManualInputs={setManualInputs}
            setStructuredSchedule={setStructuredSchedule}
            state={state}
            structuredSchedule={structuredSchedule}
          />
        ) : null}

        {activeStage === "Draft Preview" ? (
          <DraftPreviewPage
            busy={busy}
            canPrepare={canPrepare}
            canUseBackend={canUseBackend}
            error={feedback?.scope === "Draft Preview" ? feedback.message : null}
            notes={notes}
            onConfirmNceFormat={confirmNceFormatApplies}
            onCreateExport={createExport}
            onOpenPreparation={() => navigateStage("User Data")}
            onOpenRemediation={openRemediation}
            onOpenSources={() => navigateStage("Data Ingestion")}
            onSubmit={() =>
              run("Draft Preview", "Submit draft for approval", async () => {
                await api.submitEngagementForReview();
                setState(await api.getState());
              })
            }
            state={state}
          />
        ) : null}

        {activeStage === "Approval & Final" ? (
          <ApprovalFinalPage
            busy={busy}
            canPrepare={canPrepare}
            canReview={canReview}
            canGenerateFinal={canReview}
            canUseBackend={canUseBackend}
            compliance={compliance}
            error={feedback?.scope === "Approval & Final" ? feedback.message : null}
            lastExport={lastExport}
            onApprove={() =>
              run("Approval & Final", "Approve draft", async () => {
                await api.approveEngagement();
                setState(await api.getState());
              })
            }
            onCreateExport={createExport}
            onDownload={() => run("Approval & Final", "Download output", async () => {
              if (lastExport) downloadBlobFile(lastExport.file_name, await api.downloadExport(lastExport.export_id));
            })}
            onGenerateMrl={generateMrl}
            onOpenRemediation={openRemediation}
            onReopen={reopenExportedEngagement}
            onReturn={() =>
              run("Approval & Final", "Return to processor", async () => {
                if (reviewerComments.trim()) await api.addEngagementComment(reviewerComments);
                await api.returnEngagementToDraft();
                setState(await api.getState());
              })
            }
            onSaveCompliance={() =>
              run("Approval & Final", "Save final signing details", async () => {
                await api.upsertComplianceProfile(cleanRecord(compliance));
                const nextState = await api.getState();
                const nextCompliance = complianceFromState(nextState);
                setState(nextState);
                setCompliance(nextCompliance);
                complianceBaseline.current = nextCompliance;
              })
            }
            reviewerComments={reviewerComments}
            setCompliance={setCompliance}
            setReviewerComments={setReviewerComments}
            state={state}
            workflowEvents={workflowEvents}
          />
        ) : null}
          </>
        }
      />
    </>
  );
}

function csrfTokenFromCookie(): string {
  return document.cookie
    .split(";")
    .map((item) => item.trim())
    .find((item) => item.startsWith("nce.csrf_token="))
    ?.split("=", 2)[1] ?? "";
}

function complianceFromState(state: EngagementState | null) {
  const signatory = state?.entity.signatories?.[0];
  const ca = state?.entity.ca_details;
  return {
    ...defaultCompliance,
    ca_membership_number: ca?.membership_number ?? "",
    ca_name: ca?.ca_name ?? "",
    ca_signing_date: ca?.date ?? "",
    ca_signing_place: ca?.place ?? "",
    entity_signatory_designation: signatory?.designation ?? "",
    entity_signatory_name: signatory?.name ?? "",
    entity_signing_date: signatory?.date ?? "",
    entity_signing_place: signatory?.place ?? "",
    firm_registration_number: ca?.firm_registration_number ?? "",
    udin: ca?.udin ?? "",
  };
}

function noteDraftFromState(state: EngagementState | null, preferredKey: string) {
  const notes = visibleNotes(state);
  const selected = notes.find(([key]) => key === preferredKey) ?? notes[0];
  if (!selected) return { manualInputs: {}, noteKey: "note_1", structuredSchedule: undefined };
  const [noteKey, note] = selected;
  const payload = getNotePayload(state, noteKey) ?? {};
  const initialInputs = note.note_number === 1 || note.note_number === 2
    ? editableTopLevelNoteFields(state, noteKey, note.note_number, payload)
    : manualFields(payload);
  return {
    manualInputs: stringMap(initialInputs),
    noteKey,
    structuredSchedule: structuredScheduleFromPayload(noteKey, payload) ?? emptyStructuredSchedule(noteKey),
  };
}

function emptyZohoForm(): ZohoForm {
  return { authorizationCode: "", authorizationState: "", authorizationUrl: "", organizationId: "" };
}

function sameDraft(left: unknown, right: unknown) {
  return JSON.stringify(left) === JSON.stringify(right);
}

function downloadTextFile(fileName: string, content: string) {
  downloadBlobFile(fileName, new Blob([content], { type: "text/plain;charset=utf-8" }));
}

function downloadBlobFile(fileName: string, content: Blob) {
  const url = URL.createObjectURL(content);
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  link.click();
  URL.revokeObjectURL(url);
}
