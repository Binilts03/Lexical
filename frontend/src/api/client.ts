import type {
  EngagementState,
  BillingOrderResponse,
  BillingPlanCode,
  BillingStatusResponse,
  BillingVerificationResponse,
  EngagementListItemResponse,
  EngagementCreatePayload,
  EngagementResponse,
  EngagementStateUpdatePayload,
  ClassificationMapping,
  ClassificationOverridePayload,
  CurrentUserResponse,
  EntityResponse,
  ExportResponse,
  TenantResponse,
  TokenResponse,
  TrialBalanceValidateResponse,
  UserRole,
  UserResponse,
  UserCreatePayload,
  WorkbenchConfig,
  WorkflowEventResponse,
  ZohoImportPayload,
  ZohoAuthorizeUrlResponse,
  ZohoConnectedImportResponse,
  PriorEngagementCandidate,
  SourceAnalysisCommitPayload,
  SourceAnalysisFormat,
  SourceAnalysisPurpose,
  SourceAnalysisResponse,
} from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly detail: unknown,
  ) {
    super(message);
  }
}

let sharedRefreshPromise: Promise<TokenResponse> | null = null;

export class EngineApi {
  private accessToken = "";
  private csrfToken = "";

  constructor(private readonly config: WorkbenchConfig) {}

  private get effectiveAccessToken() {
    return this.accessToken || this.config.accessToken;
  }

  private get effectiveCsrfToken() {
    return this.csrfToken || this.config.csrfToken || csrfTokenFromCookie();
  }

  async health(): Promise<{ status: string; service: string; schema_id: string }> {
    return this.request<{ status: string; service: string; schema_id: string }>("/health");
  }

  async login(email: string, password: string): Promise<TokenResponse> {
    return this.request<TokenResponse>("/auth/login", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
  }

  async signup(payload: { admin_name: string; email: string; firm_name: string; password: string }): Promise<TokenResponse> {
    return this.request<TokenResponse>("/auth/signup", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async logout(): Promise<void> {
    await this.request<void>("/auth/logout", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json", ...this.csrfHeaders() },
      body: JSON.stringify({}),
    });
  }

  async refreshSession(): Promise<TokenResponse> {
    return this.refreshAccessToken();
  }

  async currentUser(): Promise<CurrentUserResponse> {
    return this.request<CurrentUserResponse>("/auth/me");
  }

  async createTenant(firmName: string): Promise<TenantResponse> {
    return this.request<TenantResponse>("/engine/tenants", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ firm_name: firmName }),
    });
  }

  async createUser(payload: UserCreatePayload): Promise<UserResponse> {
    return this.request<UserResponse>("/engine/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async listUsers(role?: "processor" | "reviewer" | "firm_admin", includeInactive = false): Promise<UserResponse[]> {
    const params = new URLSearchParams();
    if (role) params.set("role", role);
    if (includeInactive) params.set("include_inactive", "true");
    const suffix = params.toString() ? `?${params.toString()}` : "";
    return this.request<UserResponse[]>(`/engine/tenants/${encodeURIComponent(this.config.tenantId)}/users${suffix}`);
  }

  async createEntity(payload: { name: string; constitution: string; nature_of_business?: string; pan?: string; address?: string }): Promise<EntityResponse> {
    return this.request<EntityResponse>("/engine/entities", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async listEntities(includeArchived = false): Promise<EntityResponse[]> {
    return this.request<EntityResponse[]>(`/engine/entities${includeArchived ? "?include_archived=true" : ""}`);
  }

  async updateEntity(entityId: string, payload: Partial<Pick<EntityResponse, "name" | "constitution" | "nature_of_business" | "pan" | "address" | "is_active">>): Promise<EntityResponse> {
    return this.request<EntityResponse>(`/engine/entities/${encodeURIComponent(entityId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async updateUser(userId: string, payload: { name?: string; role?: UserRole; is_active?: boolean }): Promise<UserResponse> {
    return this.request<UserResponse>(`/engine/tenants/${encodeURIComponent(this.config.tenantId)}/users/${encodeURIComponent(userId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async getBillingStatus(): Promise<BillingStatusResponse> {
    return this.request<BillingStatusResponse>("/billing/status");
  }

  async createBillingOrder(plan: BillingPlanCode): Promise<BillingOrderResponse> {
    return this.request<BillingOrderResponse>("/billing/orders", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...this.csrfHeaders() },
      body: JSON.stringify({ plan }),
    });
  }

  async verifyBillingPayment(payload: {
    razorpay_order_id: string;
    razorpay_payment_id: string;
    razorpay_signature: string;
  }): Promise<BillingVerificationResponse> {
    return this.request<BillingVerificationResponse>("/billing/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...this.csrfHeaders() },
      body: JSON.stringify(payload),
    });
  }

  async createEngagement(payload: EngagementCreatePayload): Promise<EngagementResponse> {
    return this.request<EngagementResponse>("/engine/engagements", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ created_by: this.config.currentUserId, ...payload }),
    });
  }

  async listEngagements(includeArchived = false): Promise<EngagementListItemResponse[]> {
    return this.request<EngagementListItemResponse[]>(`/engine/engagements${includeArchived ? "?include_archived=true" : ""}`);
  }

  async updateEngagement(engagementId: string, payload: { period_start?: string; period_end?: string; is_active?: boolean }): Promise<EngagementResponse> {
    return this.request<EngagementResponse>(`/engine/engagements/${encodeURIComponent(engagementId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async assignEngagement(payload: { processor_id?: string | null; reviewer_id?: string | null; comment?: string }): Promise<EngagementResponse> {
    return this.request<EngagementResponse>(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/assign`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async getState(): Promise<EngagementState> {
    return this.request<EngagementState>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/state`,
    );
  }

  async updateState(payload: EngagementStateUpdatePayload): Promise<EngagementState> {
    return this.request<EngagementState>(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/state`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async validateTrialBalance(rows: unknown[]): Promise<TrialBalanceValidateResponse> {
    return this.request<TrialBalanceValidateResponse>("/engine/imports/trial-balance/validate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rows }),
    });
  }

  async analyzeSource(
    file: File,
    purpose: SourceAnalysisPurpose,
    sourceFormat: SourceAnalysisFormat,
    positiveValuesRepresent?: "DEBIT" | "CREDIT",
    preprocessingAcknowledged = false,
  ): Promise<SourceAnalysisResponse> {
    const params = new URLSearchParams({
      preprocessing_acknowledged: String(preprocessingAcknowledged),
      purpose,
      source_format: sourceFormat,
    });
    if (positiveValuesRepresent) params.set("positive_values_represent", positiveValuesRepresent);
    return this.request<SourceAnalysisResponse>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/source-analysis?${params.toString()}`,
      {
        method: "POST",
        headers: { "Content-Type": sourceContentType(file, sourceFormat) },
        body: file,
      },
    );
  }

  async commitSourceAnalysis(payload: SourceAnalysisCommitPayload): Promise<EngagementState> {
    return this.request<EngagementState>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/source-analysis/commit`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    );
  }

  async submitComparativeSourceVersion(versionId: string, comment: string): Promise<unknown> {
    return this.comparativeSourceVersionAction(versionId, "submit", comment);
  }

  async approveComparativeSourceVersion(versionId: string, comment: string): Promise<unknown> {
    return this.comparativeSourceVersionAction(versionId, "approve", comment);
  }

  async returnComparativeSourceVersion(versionId: string, comment: string): Promise<unknown> {
    return this.comparativeSourceVersionAction(versionId, "return", comment);
  }

  async generateClassifications(): Promise<unknown> {
    return this.formRequest(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/classifications/generate`);
  }

  async getClassificationReviewQueue(): Promise<ClassificationMapping[]> {
    return this.request<ClassificationMapping[]>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/classifications/review-queue`,
    );
  }

  async approveClassification(ledgerId: string, reason: string): Promise<ClassificationMapping> {
    return this.request<ClassificationMapping>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/classifications/${encodeURIComponent(ledgerId)}/approve`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason }),
      },
    );
  }

  async overrideClassification(ledgerId: string, payload: ClassificationOverridePayload): Promise<ClassificationMapping> {
    return this.request<ClassificationMapping>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/classifications/${encodeURIComponent(ledgerId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    );
  }

  async createExport(exportFormat: "XLSX" | "PDF", mode: "DRAFT" | "FINAL"): Promise<ExportResponse> {
    return this.formRequest<ExportResponse>(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/exports`, {
      export_format: exportFormat,
      mode,
    });
  }

  async submitNote(noteNumber: number, comment = ""): Promise<EngagementState> {
    return this.request<EngagementState>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/notes/${noteNumber}/submit-review`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ comment }),
      },
    );
  }

  async submitReadyNotes(comment = ""): Promise<EngagementState> {
    return this.request<EngagementState>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/notes/submit-ready`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ comment }),
      },
    );
  }

  async approveNote(noteNumber: number, comment = ""): Promise<EngagementState> {
    return this.request<EngagementState>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/notes/${noteNumber}/approve`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ comment }),
      },
    );
  }

  async returnNote(noteNumber: number, reason: string): Promise<EngagementState> {
    return this.request<EngagementState>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/notes/${noteNumber}/return`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ comment: reason }),
      },
    );
  }

  async getZohoAuthorizeUrl(): Promise<ZohoAuthorizeUrlResponse> {
    return this.request<ZohoAuthorizeUrlResponse>("/engine/zoho/oauth/authorize-url", { method: "GET" });
  }

  async importZoho(payload: ZohoImportPayload): Promise<ZohoConnectedImportResponse> {
    return this.request<ZohoConnectedImportResponse>("/engine/zoho/oauth/callback-import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        engagement_id: this.config.engagementId,
        ...payload,
      }),
    });
  }

  async addEngagementComment(comment: string): Promise<unknown> {
    return this.request(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/comments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ comment }),
    });
  }

  async submitEngagementForReview(): Promise<unknown> {
    return this.request(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/submit-review`,
      { method: "POST" },
    );
  }

  async approveEngagement(): Promise<unknown> {
    return this.request(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/approve`,
      { method: "POST" },
    );
  }

  async returnEngagementToDraft(): Promise<unknown> {
    return this.request(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/return-to-draft`,
      { method: "POST" },
    );
  }

  async getWorkflowEvents(): Promise<WorkflowEventResponse[]> {
    return this.request<WorkflowEventResponse[]>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/workflow`,
    );
  }

  async reopenEngagement(): Promise<unknown> {
    return this.request(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/reopen`,
      { method: "POST" },
    );
  }

  async overrideValidation(code: string, reason: string): Promise<EngagementState> {
    return this.request<EngagementState>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/validations/${encodeURIComponent(code)}/override`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason }),
      },
    );
  }

  async previewRollForward(priorEngagementId: string): Promise<Record<string, unknown>> {
    return this.request<Record<string, unknown>>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/roll-forward/preview`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prior_engagement_id: priorEngagementId,
        }),
      },
    );
  }

  async getPriorEngagementCandidates(): Promise<PriorEngagementCandidate[]> {
    const response = await this.request<{ candidates: PriorEngagementCandidate[] }>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/roll-forward/candidates`,
    );
    return response.candidates;
  }

  async executeRollForward(priorEngagementId: string): Promise<Record<string, unknown>> {
    return this.request<Record<string, unknown>>(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/roll-forward`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prior_engagement_id: priorEngagementId,
      }),
    });
  }

  async upsertComplianceProfile(payload: Record<string, unknown>): Promise<unknown> {
    return this.request(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/compliance-profile`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async getComplianceProfile(): Promise<unknown> {
    return this.request(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/compliance-profile`,
    );
  }

  async downloadExport(exportId: string): Promise<Blob> {
    const url = `${this.config.apiBaseUrl.replace(/\/$/, "")}/engine/exports/${encodeURIComponent(exportId)}/download?engagement_id=${encodeURIComponent(this.config.engagementId)}`;
    let response = await fetch(url, { method: "GET", headers: this.authHeaders() });
    if (response.status === 401 && this.canRefresh("/engine/exports")) {
      await this.refreshAccessToken();
      response = await fetch(url, { method: "GET", headers: this.authHeaders() });
    }
    if (!response.ok) {
      const detail = await responseBody(response);
      throw new ApiError("Backend request failed", response.status, detail);
    }
    return response.blob();
  }

  private async formRequest<T>(path: string, fields: Record<string, string> = {}): Promise<T> {
    const body = new FormData();
    Object.entries(fields).forEach(([key, value]) => body.set(key, value));
    return this.request<T>(path, { method: "POST", body });
  }

  private async comparativeSourceVersionAction(versionId: string, action: "approve" | "return" | "submit", comment: string): Promise<unknown> {
    return this.request(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/comparative-source-versions/${encodeURIComponent(versionId)}/${action}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ comment }),
      },
    );
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    let response = await fetch(`${this.config.apiBaseUrl.replace(/\/$/, "")}${path}`, {
      ...init,
      headers: {
        ...(init.headers ?? {}),
        ...this.authHeaders(),
      },
    });
    if (response.status === 401 && this.canRefresh(path)) {
      await this.refreshAccessToken();
      response = await fetch(`${this.config.apiBaseUrl.replace(/\/$/, "")}${path}`, {
        ...init,
        headers: {
          ...(init.headers ?? {}),
          ...this.authHeaders(),
        },
      });
    }
    if (!response.ok) {
      const detail = await responseBody(response);
      throw new ApiError("Backend request failed", response.status, detail);
    }
    return responseBody(response) as Promise<T>;
  }

  private authHeaders(): Record<string, string> {
    if (this.effectiveAccessToken) return { Authorization: `Bearer ${this.effectiveAccessToken}` };
    return {};
  }

  private canRefresh(path: string) {
    return Boolean(this.effectiveCsrfToken && !path.startsWith("/auth/login") && !path.startsWith("/auth/logout") && !path.startsWith("/auth/refresh"));
  }

  private async refreshAccessToken(): Promise<TokenResponse> {
    if (!sharedRefreshPromise) {
      sharedRefreshPromise = (async () => {
        const response = await fetch(`${this.config.apiBaseUrl.replace(/\/$/, "")}/auth/refresh`, {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json", ...this.csrfHeaders() },
          body: JSON.stringify({}),
        });
        if (!response.ok) {
          const detail = await responseBody(response);
          throw new ApiError("Session expired", response.status, detail);
        }
        return (await responseBody(response)) as TokenResponse;
      })().finally(() => {
        sharedRefreshPromise = null;
      });
    }
    try {
      const tokens = await sharedRefreshPromise;
      this.accessToken = tokens.access_token;
      this.csrfToken = tokens.csrf_token;
      this.config.onTokensRefreshed?.(tokens);
      return tokens;
    } catch (caught) {
      this.config.onAuthCleared?.();
      throw caught;
    }
  }

  private csrfHeaders(): Record<string, string> {
    const token = this.effectiveCsrfToken;
    return token ? { "X-CSRF-Token": token } : {};
  }
}

function csrfTokenFromCookie(): string {
  const cookie = globalThis.document?.cookie ?? "";
  return cookie
    .split(";")
    .map((item) => item.trim())
    .find((item) => item.startsWith("nce.csrf_token="))
    ?.split("=", 2)[1] ?? "";
}

async function responseBody(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function sourceContentType(file: File, sourceFormat: SourceAnalysisFormat) {
  if (sourceFormat === "XLSX") return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  if (sourceFormat === "PDF") return "application/pdf";
  return file.type || "application/xml";
}
