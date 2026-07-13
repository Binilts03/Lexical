import type {
  EngagementState,
  BillingOrderResponse,
  BillingPlanCode,
  BillingStatusResponse,
  BillingVerificationResponse,
  EngagementListItemResponse,
  EngagementResponse,
  ClassificationMapping,
  ClassificationOverridePayload,
  CurrentUserResponse,
  EntityResponse,
  ExportResponse,
  ProcessIngestionResponse,
  RawIngestionResponse,
  TallyPackageFiles,
  TenantResponse,
  TokenResponse,
  TrialBalanceValidateResponse,
  UserResponse,
  WorkbenchConfig,
  ZohoAuthorizeUrlResponse,
  ZohoConnectedImportResponse,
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

  async createUser(payload: Record<string, unknown>): Promise<UserResponse> {
    return this.request<UserResponse>("/engine/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async listUsers(role?: "processor" | "reviewer" | "firm_admin"): Promise<UserResponse[]> {
    const params = new URLSearchParams();
    if (role) params.set("role", role);
    const suffix = params.toString() ? `?${params.toString()}` : "";
    return this.request<UserResponse[]>(`/engine/tenants/${encodeURIComponent(this.config.tenantId)}/users${suffix}`);
  }

  async createEntity(payload: { name: string; constitution: string; nature_of_business?: string }): Promise<EntityResponse> {
    return this.request<EntityResponse>("/engine/entities", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tenant_id: this.config.tenantId, ...payload }),
    });
  }

  async listEntities(): Promise<EntityResponse[]> {
    return this.request<EntityResponse[]>(`/engine/entities?tenant_id=${encodeURIComponent(this.config.tenantId)}`);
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

  async createEngagement(payload: Record<string, unknown>): Promise<EngagementResponse> {
    return this.request<EngagementResponse>("/engine/engagements", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tenant_id: this.config.tenantId, created_by: this.config.currentUserId, ...payload }),
    });
  }

  async listEngagements(): Promise<EngagementListItemResponse[]> {
    return this.request<EngagementListItemResponse[]>(`/engine/engagements?tenant_id=${encodeURIComponent(this.config.tenantId)}`);
  }

  async assignEngagement(payload: { processor_id?: string; reviewer_id?: string; comment?: string }): Promise<EngagementResponse> {
    return this.request<EngagementResponse>(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/assign`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tenant_id: this.config.tenantId, ...payload }),
    });
  }

  async getState(): Promise<EngagementState> {
    return this.request<EngagementState>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/state?tenant_id=${encodeURIComponent(this.config.tenantId)}`,
    );
  }

  async updateState(payload: Record<string, unknown>): Promise<EngagementState> {
    return this.request<EngagementState>(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/state`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tenant_id: this.config.tenantId, ...payload }),
    });
  }

  async validateTrialBalance(rows: unknown[]): Promise<TrialBalanceValidateResponse> {
    return this.request<TrialBalanceValidateResponse>("/engine/imports/trial-balance/validate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rows }),
    });
  }

  async uploadTallyPackage(files: TallyPackageFiles): Promise<RawIngestionResponse> {
    const body = new FormData();
    body.set("tenant_id", this.config.tenantId);
    body.set("engagement_id", this.config.engagementId);
    body.set("imported_by", this.config.currentUserId);
    Object.entries(files).forEach(([role, file]) => {
      if (file) body.set(role, file);
    });
    return this.request<RawIngestionResponse>("/engine/ingestions/tally-package", {
      method: "POST",
      body,
    });
  }

  async processIngestion(ingestionId: string): Promise<ProcessIngestionResponse> {
    return this.formRequest<ProcessIngestionResponse>(`/engine/ingestions/${encodeURIComponent(ingestionId)}/process`, {
      engagement_id: this.config.engagementId,
    });
  }

  async enqueueIngestionProcessing(ingestionId: string): Promise<unknown> {
    return this.formRequest(`/engine/ingestions/${encodeURIComponent(ingestionId)}/processing-jobs`, {
      engagement_id: this.config.engagementId,
    });
  }

  async generateClassifications(): Promise<unknown> {
    return this.formRequest(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/classifications/generate`);
  }

  async getClassificationReviewQueue(): Promise<ClassificationMapping[]> {
    return this.request<ClassificationMapping[]>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/classifications/review-queue?tenant_id=${encodeURIComponent(this.config.tenantId)}`,
    );
  }

  async approveClassification(ledgerId: string, reason: string): Promise<ClassificationMapping> {
    return this.request<ClassificationMapping>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/classifications/${encodeURIComponent(ledgerId)}/approve`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tenant_id: this.config.tenantId, reason }),
      },
    );
  }

  async overrideClassification(ledgerId: string, payload: ClassificationOverridePayload): Promise<ClassificationMapping> {
    return this.request<ClassificationMapping>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/classifications/${encodeURIComponent(ledgerId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tenant_id: this.config.tenantId, ...payload }),
      },
    );
  }

  async createExport(exportFormat: "XLSX" | "PDF", mode: "DRAFT" | "FINAL"): Promise<ExportResponse> {
    return this.formRequest<ExportResponse>(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/exports`, {
      export_format: exportFormat,
      mode,
    });
  }

  async generateMrl(): Promise<string> {
    const params = new URLSearchParams({ tenant_id: this.config.tenantId });
    return this.request<string>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/management-representation-letter?${params.toString()}`,
      { method: "GET" },
    );
  }

  async submitNote(noteNumber: number, comment = ""): Promise<EngagementState> {
    return this.request<EngagementState>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/notes/${noteNumber}/submit-review`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tenant_id: this.config.tenantId, comment }),
      },
    );
  }

  async approveNote(noteNumber: number, comment = ""): Promise<EngagementState> {
    return this.request<EngagementState>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/notes/${noteNumber}/approve`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tenant_id: this.config.tenantId, comment }),
      },
    );
  }

  async returnNote(noteNumber: number, reason: string): Promise<EngagementState> {
    return this.request<EngagementState>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/notes/${noteNumber}/return`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tenant_id: this.config.tenantId, comment: reason }),
      },
    );
  }

  async getZohoAuthorizeUrl(): Promise<ZohoAuthorizeUrlResponse> {
    const params = new URLSearchParams({ tenant_id: this.config.tenantId });
    return this.request<ZohoAuthorizeUrlResponse>(`/engine/zoho/oauth/authorize-url?${params.toString()}`, { method: "GET" });
  }

  async importZoho(payload: Record<string, unknown>): Promise<ZohoConnectedImportResponse> {
    return this.request<ZohoConnectedImportResponse>("/engine/zoho/oauth/callback-import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tenant_id: this.config.tenantId,
        engagement_id: this.config.engagementId,
        ...payload,
      }),
    });
  }

  async addEngagementComment(comment: string): Promise<unknown> {
    return this.request(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/comments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tenant_id: this.config.tenantId, comment }),
    });
  }

  async submitEngagementForReview(): Promise<unknown> {
    return this.request(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/submit-review?tenant_id=${encodeURIComponent(this.config.tenantId)}`,
      { method: "POST" },
    );
  }

  async approveEngagement(): Promise<unknown> {
    return this.request(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/approve?tenant_id=${encodeURIComponent(this.config.tenantId)}`,
      { method: "POST" },
    );
  }

  async returnEngagementToDraft(): Promise<unknown> {
    return this.request(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/return-to-draft?tenant_id=${encodeURIComponent(this.config.tenantId)}`,
      { method: "POST" },
    );
  }

  async getWorkflowEvents(): Promise<unknown> {
    return this.request(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/workflow?tenant_id=${encodeURIComponent(this.config.tenantId)}`,
    );
  }

  async overrideValidation(code: string, reason: string): Promise<EngagementState> {
    return this.request<EngagementState>(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/validations/${encodeURIComponent(code)}/override`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tenant_id: this.config.tenantId, reason }),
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
          tenant_id: this.config.tenantId,
          prior_engagement_id: priorEngagementId,
        }),
      },
    );
  }

  async executeRollForward(priorEngagementId: string): Promise<Record<string, unknown>> {
    return this.request<Record<string, unknown>>(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/roll-forward`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tenant_id: this.config.tenantId,
        prior_engagement_id: priorEngagementId,
      }),
    });
  }

  async upsertComplianceProfile(payload: Record<string, unknown>): Promise<unknown> {
    return this.request(`/engine/engagements/${encodeURIComponent(this.config.engagementId)}/compliance-profile`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tenant_id: this.config.tenantId, ...payload }),
    });
  }

  async getComplianceProfile(): Promise<unknown> {
    return this.request(
      `/engine/engagements/${encodeURIComponent(this.config.engagementId)}/compliance-profile?tenant_id=${encodeURIComponent(this.config.tenantId)}`,
    );
  }

  async downloadExport(exportId: string): Promise<Blob> {
    const url = `${this.config.apiBaseUrl.replace(/\/$/, "")}/engine/exports/${encodeURIComponent(exportId)}/download?tenant_id=${encodeURIComponent(this.config.tenantId)}&engagement_id=${encodeURIComponent(this.config.engagementId)}`;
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
    body.set("tenant_id", this.config.tenantId);
    Object.entries(fields).forEach(([key, value]) => body.set(key, value));
    return this.request<T>(path, { method: "POST", body });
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
    const response = await fetch(`${this.config.apiBaseUrl.replace(/\/$/, "")}/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json", ...this.csrfHeaders() },
      body: JSON.stringify({}),
    });
    if (!response.ok) {
      this.config.onAuthCleared?.();
      const detail = await responseBody(response);
      throw new ApiError("Session expired", response.status, detail);
    }
    const tokens = (await responseBody(response)) as TokenResponse;
    this.accessToken = tokens.access_token;
    this.csrfToken = tokens.csrf_token;
    this.config.onTokensRefreshed?.(tokens);
    return tokens;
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
