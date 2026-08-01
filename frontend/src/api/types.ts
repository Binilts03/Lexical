export type UserRole = "firm_admin" | "processor" | "reviewer" | string;
export type StatementBasis = "ACTUAL" | "PROVISIONAL" | "PROJECTED";

export interface TrialBalanceSummary {
  debit_total_cy: number;
  credit_total_cy: number;
  difference_cy: number;
  is_tallied: boolean;
  ledger_count: number;
  source_channel: string | null;
  primary_file_name: string | null;
  primary_file_sha256: string | null;
}

export interface TrialBalanceLedger {
  ledger_id?: string;
  ledger_name: string;
  tally_parent_group?: string | null;
  tally_primary_group?: string | null;
  opening_balance_cy?: number | null;
  closing_balance_cy: number;
  closing_balance_py?: number | null;
  is_control_account?: boolean;
  account_code?: string | null;
}

export interface ImportIssue {
  code: string;
  severity: string;
  message: string;
  difference?: number | null;
}

export interface ValidationCheck {
  code: string;
  status: string;
  message?: string;
  override_reason?: string | null;
}

export interface Blocker {
  code: string;
  severity: string;
  message: string;
}

export interface ExportState {
  reporting_framework_id?: "NCE_ICAI_GN" | "LLP_ICAI_GN";
  supported_formats?: Array<"XLSX" | "PDF">;
  ready_for_draft: boolean;
  ready_for_final: boolean;
  final_blockers: Blocker[];
  exports?: GeneratedExportState[];
  version_summary?: {
    latest_export?: GeneratedExportState | null;
    source_package_changed_since_latest_export?: boolean;
    canonical_state_changed_since_latest_export?: boolean;
  };
}

export interface ExportResponse {
  export_id: string;
  tenant_id: string;
  engagement_id: string;
  export_format: "XLSX" | "PDF";
  mode: "DRAFT" | "FINAL";
  status: string;
  file_name: string;
  object_key: string;
  sha256_hex: string;
  canonical_state_sha256: string;
  source_package_sha256: string;
  byte_size: number;
  validation_summary: string;
}

export type BillingPlanCode = "MONTHLY" | "ANNUAL";

export interface BillingStatusResponse {
  enabled: boolean;
  can_purchase: boolean;
  subscription_status: string;
  subscription_ends_at?: string | null;
  plans: Array<{
    code: BillingPlanCode;
    amount: number;
    currency: string;
    label: string;
  }>;
}

export interface BillingOrderResponse {
  razorpay_order_id: string;
  key_id: string;
  amount: number;
  currency: string;
  name: string;
  description: string;
}

export interface BillingVerificationResponse {
  status: "CREATED" | "VERIFIED" | "PAID" | "FAILED";
  subscription_status: string;
  subscription_ends_at?: string | null;
}

export interface GeneratedExportState {
  export_id: string;
  format: "XLSX" | "PDF";
  mode: "DRAFT" | "FINAL";
  status: string;
  file_name: string;
  object_key: string;
  sha256_hex: string;
  canonical_state_sha256: string;
  source_package_sha256: string;
  byte_size: number;
  validation_summary: string;
  generated_by: string;
  generated_at?: string | null;
}

export interface ClassificationMapping {
  ledger_id: string | null;
  ledger_name: string;
  icai_note: string;
  icai_subclassification?: string | null;
  confidence: string;
  classification_source: string;
  confirmed: boolean;
  requires_review: boolean;
  reason: string;
  closing_balance: string | number;
  balance_nature: string;
  override_reason?: string | null;
  reviewed_by?: string | null;
}

export interface ClassificationOverridePayload {
  icai_note: string;
  icai_subclassification?: string | null;
  reason: string;
}

export interface NoteReviewState {
  note_number: number;
  title: string;
  status: "DRAFT" | "SUBMITTED" | "APPROVED" | "CHANGES_REQUESTED";
  comment?: string | null;
}

export interface ReviewFinding {
  code: string;
  category: string;
  severity: string;
  message: string;
  action: string;
  source: string;
}

export interface EngagementState {
  meta: {
    engagement_id: string;
    entity_id: string;
    tenant_id: string;
    status: string;
    statement_basis: StatementBasis;
    prior_engagement_id?: string | null;
    assigned_processor_id?: string | null;
    assigned_reviewer_id?: string | null;
  };
  entity: {
    name: string;
    constitution: string;
    nature_of_business?: string;
    nce_format_confirmed?: boolean;
    rounding_basis?: string;
    rounding_display_label?: string;
    special_format_required?: boolean;
    comparative_period?: { source?: string };
    msme_determination?: Record<string, unknown>;
    preparation_profile?: {
      complete?: boolean;
      required_questions?: string[];
      ownership?: Record<string, unknown>;
      operations?: Record<string, unknown>;
    };
    reporting_period?: {
      start?: string;
      end?: string;
      label?: string;
      is_first_year?: boolean;
    };
    cash_flow_included?: boolean;
    cash_flow_decline_reason?: string | null;
  };
  period?: {
    start?: string;
    end?: string;
    label?: string;
    comparative_start?: string | null;
    comparative_end?: string | null;
  };
  workflow?: {
    status?: string;
    current_stage?: string;
    processor_submitted_at?: string | null;
    reviewer_approved_at?: string | null;
    events?: Array<Record<string, unknown>>;
  };
  source_data: {
    import_log: Array<Record<string, unknown> & { source_files?: Array<Record<string, unknown>> }>;
    trial_balance_summary: TrialBalanceSummary;
    trial_balance: TrialBalanceLedger[];
    stock_summary: Array<Record<string, unknown>>;
    trade_payables_billwise: Array<Record<string, unknown>>;
    trade_receivables_billwise: Array<Record<string, unknown>>;
  };
  classification: {
    mappings: ClassificationMapping[];
    unclassified_balance: number;
  };
  applicability: Record<string, boolean>;
  notes: Record<string, Record<string, unknown>>;
  note_review: Record<string, NoteReviewState>;
  validations: {
    hard_blockers: Blocker[];
    warnings: ImportIssue[];
    review_findings?: ReviewFinding[];
    import_issues: ImportIssue[];
    checks: ValidationCheck[];
    override_policy: {
      allowed_codes: string[];
      reason_required: boolean;
      non_overridable_categories: string[];
    };
  };
  statements: Record<string, unknown>;
  export: ExportState;
  firm_templates?: Record<string, string>;
}

export interface ZohoAuthorizeUrlResponse {
  authorize_url: string;
  state: string;
}

export interface ZohoConnectedImportResponse {
  ingestion_id: string;
  tenant_id: string;
  engagement_id: string;
  source_channel: string;
  status: string;
  file_name: string;
  object_key: string;
  sha256_hex: string;
  byte_size: number;
  ledger_count: number;
  receivable_count: number;
  payable_count: number;
  asset_reference_count: number;
  issue_count: number;
}

export interface TenantResponse {
  tenant_id: string;
  firm_name: string;
}

export interface TokenResponse {
  access_token: string;
  csrf_token: string;
  token_type: "bearer";
  expires_in: number;
}

export interface CurrentUserResponse {
  user_id: string;
  tenant_id: string;
  firm_name: string;
  email: string;
  name: string;
  role: UserRole;
}

export interface UserResponse {
  user_id: string;
  tenant_id: string;
  email: string;
  name: string;
  role: UserRole;
}

export interface EntityResponse {
  entity_id: string;
  tenant_id: string;
  name: string;
  constitution: string;
  nature_of_business?: string | null;
}

export interface EngagementResponse {
  engagement_id: string;
  tenant_id: string;
  entity_id: string;
  period_start: string;
  period_end: string;
  statement_basis: StatementBasis;
  status: string;
  created_by: string;
  assigned_processor_id?: string | null;
  assigned_reviewer_id?: string | null;
  approved_by?: string | null;
  approved_at?: string | null;
}

export interface EngagementListItemResponse extends EngagementResponse {
  entity_name: string;
  constitution: string;
  assigned_processor_name?: string | null;
  assigned_reviewer_name?: string | null;
}

export interface WorkbenchConfig {
  apiBaseUrl: string;
  accessToken: string;
  csrfToken?: string;
  tenantId: string;
  engagementId: string;
  currentUserId: string;
  onAuthCleared?: () => void;
  onTokensRefreshed?: (tokens: TokenResponse) => void;
}

export interface TrialBalanceValidateResponse {
  rows: Array<{
    ledger_name: string;
    parent_group: string | null;
    primary_group: string | null;
    closing_balance: number;
    opening_balance: number | null;
  }>;
  summary: TrialBalanceSummary;
  issues: ImportIssue[];
}

export interface RawIngestionResponse {
  ingestion_id: string;
  tenant_id: string;
  engagement_id: string;
  source_channel: string;
  status: string;
  file_name: string;
  object_key: string;
  sha256_hex: string;
  byte_size: number;
}

export interface ProcessIngestionResponse {
  ingestion_id: string;
  status: string;
  ledgers: Array<{
    ledger_id: string;
    ledger_name: string;
    source_parent_group: string | null;
    source_account_type: string | null;
    opening_balance: string | null;
    closing_balance: string;
  }>;
}

export interface TallyPackageFiles {
  ledger_master?: File;
  nce_xml?: File;
  bills_receivable?: File;
  bills_payable?: File;
  stock_summary?: File;
}
