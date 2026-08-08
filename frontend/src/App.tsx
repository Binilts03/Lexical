import { useEffect, useMemo, useState } from "react";
import { EngineApi } from "./api/client";
import type { BillingPlanCode, BillingStatusResponse, ClassificationOverridePayload, EngagementState, ExportResponse, TallyPackageFiles, WorkbenchConfig } from "./api/types";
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
import { emptyStructuredSchedule, getNotePayload, manualFieldIssues, manualFields, noteUpdatePayload, structuredScheduleFromPayload, type StructuredSchedule, visibleNotes } from "./workflow/notes";
import { loadFirm, persistFirm } from "./workflow/storage";
import { openRazorpayCheckout } from "./workflow/razorpay";

// Shared across React StrictMode remounts so only one /auth/refresh attempt
// runs at a time; the second mount waits for the first instead of racing it.
let sessionRestorePromise: Promise<void> | null = null;

type Feedback = { message: string; scope: "client" | Stage };
type PendingReimport = "xml" | "zoho" | null;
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
  const [selectedEngagementId, setSelectedEngagementId] = useState(() => localStorage.getItem("nce.selectedEngagementId") ?? "");
  const [clientForm, setClientForm] = useState(defaultClientForm);
  const [teamForm, setTeamForm] = useState(defaultTeamForm);
  const [authForm, setAuthForm] = useState<AuthForm>({ email: "", password: "" });
  const [state, setState] = useState<EngagementState | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("Select or create a client engagement to begin.");
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [files, setFiles] = useState<TallyPackageFiles>({});
  const [lastExport, setLastExport] = useState<ExportResponse | null>(null);
  const [selectedNoteKey, setSelectedNoteKey] = useState("note_1");
  const [manualInputs, setManualInputs] = useState<Record<string, string>>({});
  const [structuredSchedule, setStructuredSchedule] = useState<StructuredSchedule | undefined>(undefined);
  const [pendingReimport, setPendingReimport] = useState<PendingReimport>(null);
  const [reviewerComments, setReviewerComments] = useState("");
  const [noteReviewComment, setNoteReviewComment] = useState("");
  const [compliance, setCompliance] = useState(defaultCompliance);
  const [zohoForm, setZohoForm] = useState<ZohoForm>({ authorizationCode: "", authorizationState: "", authorizationUrl: "", organizationId: "" });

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
    setSelectedEngagementId("");
    setState(null);
    setLastExport(null);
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
  const manualIssues = manualFieldIssues(state);
  const classificationReviewCount = state?.classification.mappings.filter((mapping) => mapping.requires_review || !mapping.confirmed).length ?? 0;
  const reviewPointCount = (state?.validations.hard_blockers.length ?? 0) + (state?.validations.warnings.length ?? 0) + (state?.validations.review_findings?.length ?? 0) + classificationReviewCount;
  const exportCount = state?.export.exports?.length ?? 0;

  useEffect(() => {
    const onPopState = () => setRoute(routeFromPath(window.location.pathname));
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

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
    if (!firm.tenantId || !firm.userId || !accessToken) return;
    void refreshEngagements(new EngineApi(clientConfig(null, firm, accessToken, csrfToken, onTokensRefreshed, clearSession)), firm.tenantId, firm.userId).catch(() => undefined);
  }, [accessToken, csrfToken, firm.tenantId, firm.userId]);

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
      tenantId: user.tenant_id,
      userId: user.user_id,
    };
    persistFirm(nextFirm);
    setFirm(nextFirm);
    const scopedApi = new EngineApi(clientConfig(null, nextFirm, token, csrf, onTokensRefreshed, clearSession));
    await Promise.all([
      refreshEngagements(scopedApi, user.tenant_id, user.user_id),
      scopedApi.getBillingStatus().then(setBilling),
    ]);
  }

  async function run(scope: Feedback["scope"], label: string, action: () => Promise<void>) {
    setBusy(true);
    setFeedback(null);
    setStatus(`${label}...`);
    try {
      await action();
      setStatus(`${label} completed.`);
    } catch (caught) {
      setFeedback({ message: `${label} failed. ${errorMessage(caught)}`, scope });
      setStatus(`${label} failed.`);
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
        ? await scopedApi.createUser({
            email: teamForm.reviewerEmail,
            name: teamForm.reviewerName,
            password: teamForm.reviewerPassword,
            role: "reviewer",
            tenant_id: tenantId,
          })
        : null;
      const entity = await scopedApi.createEntity({
        constitution: clientForm.constitution,
        name: clientForm.clientName,
        nature_of_business: clientForm.natureOfBusiness || undefined,
      });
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
      await engagementApi.assignEngagement({
        comment: reviewer ? "Initial processor and reviewer assignment from frontend setup." : "Initial processor assignment from frontend setup.",
        processor_id: currentUser.user_id,
        ...(reviewer ? { reviewer_id: reviewer.user_id } : {}),
      });
      const nextFirm = { ...firm, adminPassword: "", tenantId, userId: adminId };
      const nextClient: ClientEngagement = {
        clientName: entity.name,
        constitution: entity.constitution,
        engagementId: engagement.engagement_id,
        entityId: entity.entity_id,
        periodEnd: engagement.period_end,
        periodStart: engagement.period_start,
        processorId: currentUser.user_id,
        processorName: currentUser.name,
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
      await refreshEngagements(engagementApi, tenantId, adminId);
      setState(await engagementApi.getState());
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
    if (!tenantId || !userId) return;
    const backendEngagements = await sourceApi.listEngagements();
    const nextClients: ClientEngagement[] = backendEngagements.map((engagement) => ({
      clientName: engagement.entity_name,
      constitution: engagement.constitution,
      engagementId: engagement.engagement_id,
      entityId: engagement.entity_id,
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
    setClients(nextClients);
    if (!selectedEngagementId && nextClients[0]) {
      setSelectedEngagementId(nextClients[0].engagementId);
      localStorage.setItem("nce.selectedEngagementId", nextClients[0].engagementId);
    }
  }

  async function loadSelectedClient(engagementId = activeClient?.engagementId) {
    const client = clients.find((item) => item.engagementId === engagementId) ?? activeClient;
    if (!client) return;
    await run("client", "Load selected client", async () => {
      const clientApi = new EngineApi(clientConfig(client, firm, accessToken, csrfToken, onTokensRefreshed, clearSession));
      setSelectedEngagementId(client.engagementId);
      localStorage.setItem("nce.selectedEngagementId", client.engagementId);
      setState(await clientApi.getState());
    });
  }

  function selectClient(engagementId: string) {
    setSelectedEngagementId(engagementId);
    localStorage.setItem("nce.selectedEngagementId", engagementId);
    setState(null);
    setLastExport(null);
    setFiles({});
  }

  function pickFile(role: keyof TallyPackageFiles, fileList: FileList | null) {
    const [file] = Array.from(fileList ?? []);
    setFiles((current) => ({ ...current, [role]: file }));
  }

  async function processXmlPackage(force = false) {
    await run("Data Ingestion", "Process XML source", async () => {
      if (state?.source_data.trial_balance_summary.ledger_count && !force) {
        setPendingReimport("xml");
        return;
      }
      setPendingReimport(null);
      const ingestion = await api.uploadTallyPackage(files);
      try {
        await api.processIngestion(ingestion.ingestion_id);
        await api.generateClassifications();
      } finally {
        setState(await api.getState());
        setFiles({});
      }
    });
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
    if (pendingReimport === "xml") void processXmlPackage(true);
    if (pendingReimport === "zoho") void importZoho(true);
  }

  async function saveManualData() {
    if (!selectedNote) return;
    await run(activeStage, "Save user data", async () => {
      setState(await api.updateState(noteUpdatePayload(selectedNote[0], selectedNote[1].note_number, manualInputs, structuredSchedule)));
    });
  }

  async function createExport(exportFormat: "XLSX" | "PDF", mode: "DRAFT" | "FINAL") {
    await run(activeStage, `Generate ${mode.toLowerCase()} ${exportFormat}`, async () => {
      setLastExport(await api.createExport(exportFormat, mode));
      setState(await api.getState());
    });
  }

  async function submitNoteForReview(noteNumber: number) {
    await run(activeStage, "Submit note for review", async () => {
      setState(await api.submitNote(noteNumber, noteReviewComment));
      setNoteReviewComment("");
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

  async function updateEngagementState(payload: Record<string, unknown>) {
    await run(activeStage, "Update engagement state", async () => {
      setState(await api.updateState(payload));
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

  function chooseNote(key: string) {
    setSelectedNoteKey(key);
    const noteNum = state?.note_review?.[key]?.note_number;
    const payload = getNotePayload(state, key);
    let initialInputs: Record<string, unknown> = {};
    if (noteNum === 1 || noteNum === 2) {
      initialInputs = { ...payload };
    } else {
      initialInputs = { ...manualFields(payload) };
    }
    setManualInputs(stringMap(initialInputs));
    setStructuredSchedule(structuredScheduleFromPayload(key, payload) ?? emptyStructuredSchedule(key));
    setNoteReviewComment("");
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
        clientForm={clientForm}
        clients={clients}
        error={feedback?.scope === "client" ? feedback.message : null}
        exportCount={exportCount}
        exports={state?.export.exports ?? []}
        firm={firm}
        manualIssues={manualIssues}
        onCreateClient={createClientEngagement}
        onApproveClassification={approveClassification}
        onLoadClient={loadSelectedClient}
        onNavigateSection={navigateSection}
        onNavigateStage={navigateStage}
        onOverrideClassification={overrideClassification}
        onSaveFirmTemplates={saveFirmTemplates}
        onUpdateState={updateEngagementState}
        onStartPayment={startPayment}
        onSelectClient={selectClient}
        onSignOut={() => void signOut()}
        reviewPointCount={reviewPointCount}
        runStatus={status}
        setClientForm={setClientForm}
        setFirm={setFirm}
        setTeamForm={setTeamForm}
        showRunError={Boolean(feedback)}
        state={state}
        teamForm={teamForm}
        stageContent={
          <>
        {activeStage === "Data Ingestion" ? (
          <DataIngestionPage
            busy={busy}
            canUseBackend={canUseBackend}
            error={feedback?.scope === "Data Ingestion" ? feedback.message : null}
            files={files}
            onAuthorizeZoho={authorizeZoho}
            onImportZoho={() => void importZoho()}
            onPickFile={pickFile}
            onProcessXml={() => void processXmlPackage()}
            setZohoForm={setZohoForm}
            state={state}
            zohoForm={zohoForm}
          />
        ) : null}

        {activeStage === "User Data" ? (
          <UserDataPage
            busy={busy}
            canUseBackend={canUseBackend}
            error={feedback?.scope === "User Data" ? feedback.message : null}
            manualInputs={manualInputs}
            notes={notes}
            onChooseNote={chooseNote}
            onApproveNote={approveNoteForReview}
            onReturnNote={returnNoteForReview}
            onSave={saveManualData}
            onSubmitNote={submitNoteForReview}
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
            canUseBackend={canUseBackend}
            error={feedback?.scope === "Draft Preview" ? feedback.message : null}
            manualInputs={manualInputs}
            notes={notes}
            onChooseNote={chooseNote}
            onApproveNote={approveNoteForReview}
            onConfirmNceFormat={confirmNceFormatApplies}
            onCreateExport={createExport}
            onReturnNote={returnNoteForReview}
            onSave={saveManualData}
            onSubmit={() =>
              run("Draft Preview", "Submit draft for approval", async () => {
                await api.submitEngagementForReview();
                setState(await api.getState());
              })
            }
            onSubmitNote={submitNoteForReview}
            reviewComment={noteReviewComment}
            selectedNote={selectedNote}
            setReviewComment={setNoteReviewComment}
            setManualInputs={setManualInputs}
            setStructuredSchedule={setStructuredSchedule}
            state={state}
            structuredSchedule={structuredSchedule}
          />
        ) : null}

        {activeStage === "Approval & Final" ? (
          <ApprovalFinalPage
            busy={busy}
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
                setState(await api.getState());
              })
            }
            reviewerComments={reviewerComments}
            setCompliance={setCompliance}
            setReviewerComments={setReviewerComments}
            state={state}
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
