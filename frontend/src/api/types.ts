export type UserRole = "firm_admin" | "processor" | "reviewer" | string;
export type SourceAnalysisPurpose = "CURRENT_TRIAL_BALANCE" | "PRIOR_FINANCIAL_STATEMENTS";
export type SourceAnalysisFormat = "TALLY_XML" | "TALLY_NCE_XML" | "XLSX" | "PDF";
export type SourceAnalysisSeverity = "HARD_BLOCK" | "REVIEW_REQUIRED" | "INFORMATION";

export interface SourceAnalysisPeriod {
  start?: string | null;
  end?: string | null;
  label: string;
}

export interface SourceAnalysisIssue {
  code: string;
  severity: SourceAnalysisSeverity;
  message: string;
}

export interface SourceAnalysisLedger {
  row_id: string;
  ledger_name: string;
  parent_group?: string | null;
  opening_balance?: string | null;
  closing_balance: string;
}

export interface SourceAnalysisFact {
  fact_id: string;
  statement: string;
  target_code: string;
  target_label: string;
  proposed_amount: string;
  source_label?: string | null;
  source_location?: string | null;
  confidence?: Record<string, string>;
  validation_status?: SourceAnalysisSeverity;
}

export interface SourceAnalysisResponse {
  analysis_token: string;
  analysis: {
    purpose: SourceAnalysisPurpose;
    source_format: SourceAnalysisFormat;
    expected_period?: SourceAnalysisPeriod | null;
    selected_period?: SourceAnalysisPeriod | null;
    ignored_period_labels: string[];
    period_expansion_confirmation_required?: boolean;
    entity?: { name?: string | null; match_status?: string | null } | null;
    currency?: string | null;
    unit?: string | null;
    issues: SourceAnalysisIssue[];
    tb_summary?: {
      debit_total: string;
      credit_total: string;
      difference: string;
      is_tallied: boolean;
      ledger_count: number;
    } | null;
    ledgers: SourceAnalysisLedger[];
    facts: SourceAnalysisFact[];
    unmapped_lines: Array<{
      fact_id: string;
      source_label: string;
      source_location: string;
      proposed_amount: string;
    }>;
    available_targets: Array<{
      target_code: string;
      target_label: string;
      statement: string;
    }>;
    sheets: Array<{ name: string; state: string }>;
    raw_file_retained: false;
    expires_at: string;
  };
}

export interface SourceAnalysisCommitPayload {
  analysis_token: string;
  declaration: string;
  ledger_decisions: Array<{
    row_id: string;
    accepted: boolean;
    reason?: string | null;
  }>;
  fact_decisions: Array<{
    fact_id: string;
    accepted_amount: string | null;
    excluded: boolean;
    target_code?: string | null;
    reason?: string | null;
  }>;
  period_expansion_confirmed?: boolean;
}

export type ComparativeSourceVersionStatus = "PREPARER_CONFIRMED" | "SUBMITTED" | "REVIEWER_APPROVED" | "CHANGES_REQUESTED" | "SUPERSEDED";

export interface ComparativeSourceVersion {
  version_id: string;
  version_number: number;
  status: ComparativeSourceVersionStatus;
  source_format: string;
  currency: string;
  presentation_unit: string;
  normalized_revision_sha256: string;
  period_start: string;
  period_end: string;
  expected_period: { start: string; end: string };
  selected_period: { start: string; end: string };
  prepared_by: string;
  prepared_at?: string | null;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  review_comment?: string | null;
  facts: Array<{ fact_id: string; key: string; amount: string }>;
  edits: Array<{
    fact_id: string;
    action: string;
    target_code?: string;
    proposed_amount?: string;
    accepted_amount?: string;
    reason: string;
  }>;
  validations: SourceAnalysisIssue[];
  review_items: ComparativeReviewItem[];
  exceptions: ComparativeReviewItem[];
  completeness: {
    is_complete: boolean;
    missing_targets: string[];
  };
  raw_file_retained: false;
}

export interface ComparativeReviewItem {
  fact_id: string;
  target_code: string | null;
  target_label: string | null;
  accepted_amount: string | null;
  proposed_amount?: string | null;
  action: "ACCEPTED" | "AMOUNT_EDITED" | "MAPPED" | "EXCLUDED";
  edited: boolean;
  excluded: boolean;
  reason: string | null;
}

export interface UserCreatePayload {
  email: string;
  name: string;
  password?: string;
  role: UserRole;
  tenant_id?: string;
}

export interface EngagementCreatePayload {
  entity_id: string;
  period_start: string;
  period_end: string;
  processor_id?: string;
  reviewer_id?: string;
}

export interface ComparativeBalancesPayload {
  by_ledger_id?: Record<string, string | null>;
  by_ledger_name?: Record<string, string | null>;
}

export interface EngagementStateUpdatePayload {
  comparative_source?: "NONE" | "PRIOR_ENGAGEMENT" | "MANUAL_ENTRY" | "ZERO_FIRST_YEAR";
  comparative_balances?: ComparativeBalancesPayload;
  rounding_basis?: string;
  is_first_year?: boolean;
  msme_criteria?: {
    securities_not_listed: boolean;
    not_bank_fi_insurance: boolean;
    turnover_crore: number;
    borrowings_crore: number;
    not_holding_subsidiary_of_non_msme: boolean;
  };
  as22_deferred_tax_exemption_availed?: boolean;
  cash_flow_included?: boolean;
  cash_flow_decline_reason?: string | null;
  cash_flow_statement?: Record<string, unknown>;
  nce_format_confirmed?: boolean;
  msme_exemptions_availed?: string[];
  preparation_profile?: {
    ownership?: {
      model?: "PROPRIETOR" | "PARTNERS" | "KARTA" | "TRUSTEES" | "MEMBERS" | "OWNERS";
      has_current_accounts?: boolean;
    };
    operations?: {
      sells_goods?: boolean;
      provides_services?: boolean;
      has_inventory?: boolean;
      manufactures_goods?: boolean;
    };
  };
  firm_templates?: Record<string, string>;
  source_confirmation?: {
    balances_finalised?: boolean;
    reconciliation_reference?: string;
  };
  note_1?: Record<string, unknown>;
  note_2?: Record<string, unknown>;
  schedules?: Record<string, unknown>;
}

export interface ZohoImportPayload {
  code: string;
  organization_id: string;
  period_start: string;
  period_end: string;
  state: string;
}

export interface PriorEngagementCandidate {
  engagement_id: string;
  period_start: string;
  period_end: string;
  status: string;
  is_recommended: boolean;
}

export interface TrialBalanceSummary {
  debit_total_cy: number | string;
  credit_total_cy: number | string;
  difference_cy: number | string;
  is_tallied: boolean;
  ledger_count: number;
  source_channel: string | null;
  normalized_revision_sha256: string | null;
}

export interface TrialBalanceLedger {
  ledger_id?: string;
  ledger_name: string;
  tally_parent_group?: string | null;
  tally_primary_group?: string | null;
  opening_balance_cy?: number | string | null;
  closing_balance_cy: number | string;
  closing_balance_py?: number | string | null;
  is_control_account?: boolean;
  account_code?: string | null;
}

export interface ImportIssue {
  code: string;
  severity: string;
  message: string;
  difference?: number | null;
  remediation?: RemediationTarget;
}

export interface RemediationTarget {
  surface: "SOURCES" | "MAPPING" | "PREPARATION" | "FINALISE";
  focus: string;
  label: string;
  note_key?: string;
  field_key?: string;
  schedule_key?: string;
  row_id?: string;
}

export interface ValidationCheck {
  code?: string;
  check_id?: string;
  check_name?: string;
  severity?: string;
  status: string;
  message?: string;
  override_reason?: string | null;
}

export interface Blocker {
  code: string;
  severity: string;
  message: string;
  remediation?: RemediationTarget;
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
  ledger_id: string;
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
    prior_engagement_id?: string | null;
    assigned_processor_id?: string | null;
    assigned_reviewer_id?: string | null;
  };
  entity: {
    name: string;
    constitution: string;
    signatories?: Array<{
      name?: string | null;
      designation?: string | null;
      place?: string | null;
      date?: string | null;
    }>;
    ca_details?: {
      ca_name?: string | null;
      membership_number?: string | null;
      firm_registration_number?: string | null;
      place?: string | null;
      date?: string | null;
      udin?: string | null;
    };
    nature_of_business?: string;
    nce_format_confirmed?: boolean;
    rounding_basis?: string;
    rounding_display_label?: string;
    special_format_required?: boolean;
    comparative_period?: {
      start?: string | null;
      end?: string | null;
      source?: string;
      review_status?: ComparativeSourceVersionStatus | null;
    };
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
    import_log: Array<Record<string, unknown>>;
    trial_balance_summary: TrialBalanceSummary;
    trial_balance: TrialBalanceLedger[];
    stock_summary: Array<Record<string, unknown>>;
    trade_payables_billwise: Array<Record<string, unknown>>;
    trade_receivables_billwise: Array<Record<string, unknown>>;
    comparative_source_version?: ComparativeSourceVersion | null;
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
  source_confirmation?: {
    balances_finalised?: boolean;
    reconciliation_reference?: string;
  };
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
  normalized_sha256_hex: string;
  raw_file_retained: false;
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
  is_active: boolean;
}

export interface EntityResponse {
  entity_id: string;
  tenant_id: string;
  name: string;
  constitution: string;
  nature_of_business?: string | null;
  pan?: string | null;
  address?: string | null;
  is_active: boolean;
}

export interface EngagementResponse {
  engagement_id: string;
  tenant_id: string;
  entity_id: string;
  period_start: string;
  period_end: string;
  status: string;
  created_by: string;
  assigned_processor_id?: string | null;
  assigned_reviewer_id?: string | null;
  approved_by?: string | null;
  approved_at?: string | null;
  is_active: boolean;
}

export interface EngagementListItemResponse extends EngagementResponse {
  entity_name: string;
  constitution: string;
  assigned_processor_name?: string | null;
  assigned_reviewer_name?: string | null;
}

export interface WorkflowEventResponse {
  event_id: string;
  engagement_id: string;
  action: string;
  actor_id: string;
  processor_id?: string | null;
  reviewer_id?: string | null;
  comment?: string | null;
  created_at?: string | null;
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

// Structured note-schedule payloads edited in NoteEditor and sent under
// `schedules.note_{n}` in engagement-state PUT requests.

export interface Note3Partner {
  name: string;
  profit_share_pct?: number | null;
  opening_balance?: number | null;
  capital_introduced?: number | null;
  remuneration?: number | null;
  interest?: number | null;
  withdrawals?: number | null;
  share_of_profit_loss?: number | null;
  closing_balance?: number | null;
  py_opening_balance?: number | null;
  py_capital_introduced?: number | null;
  py_remuneration?: number | null;
  py_interest?: number | null;
  py_withdrawals?: number | null;
  py_share_of_profit_loss?: number | null;
  py_closing_balance?: number | null;
}

export interface Note3OwnerAccount {
  partners: Note3Partner[];
  total_closing_cy?: number | null;
  total_closing_py?: number | null;
}

export interface BorrowingRow {
  lender_name: string;
  classification: "long_term" | "short_term" | "";
  security_status: "secured" | "unsecured" | "";
  borrowing_kind?: string;
  lender_type?: string;
  amount_cy: number | "";
  amount_py?: number | null;
  security_terms?: string;
  repayment_terms?: string;
  guaranteed_by_owners_amount?: number | "";
  current_maturity_amount_cy?: number | "";
}

export interface DeferredTaxCategoryRow {
  opening_cy: number | "";
  charge_benefit_cy: number | "";
  closing_cy?: number | null;
}

export interface DeferredTaxSection {
  expenses_allowable_on_payment?: DeferredTaxCategoryRow;
  provision_for_doubtful_debts?: DeferredTaxCategoryRow;
  depreciation_timing_difference?: DeferredTaxCategoryRow;
  others?: DeferredTaxCategoryRow;
}

export interface DeferredTaxSchedule {
  assets?: DeferredTaxSection;
  liabilities?: DeferredTaxSection;
}

export interface PpeBlock {
  gross_block_opening_cy: number | "";
  gross_block_additions_cy: number | "";
  gross_block_deductions_cy: number | "";
  depn_opening_cy: number | "";
  depn_charge_cy: number | "";
  depn_deductions_cy: number | "";
}

export interface PpeSection {
  freehold_land?: PpeBlock;
  buildings?: PpeBlock;
  plant_and_equipment?: PpeBlock;
  office_equipment?: PpeBlock;
  furniture_and_fixtures?: PpeBlock;
  vehicles?: PpeBlock;
  [key: string]: PpeBlock | undefined;
}

export interface CwipRow {
  opening_cy: number | "";
  additions_cy: number | "";
  capitalized_cy: number | "";
  closing_cy?: number | null;
  opening_py?: number | null;
  additions_py?: number | null;
  capitalized_py?: number | null;
  closing_py?: number | null;
}

export interface InventoryCategory {
  current_year: number | "";
  previous_year?: number | null;
}

export interface InventoryBreakup {
  categories: Record<string, InventoryCategory>;
  items?: Array<{
    item_name: string;
    stock_group?: string | null;
    category: string;
    closing_value?: number;
    opening_value?: number | null;
  }>;
  other_description?: string;
  total_cy?: number;
  total_py?: number | null;
}

export interface ReceivableSection {
  secured_considered_good: number | "";
  unsecured_considered_good: number | "";
  doubtful: number | "";
}

export interface ReceivablesAgeing {
  not_due_over_six_months?: ReceivableSection;
  over_six_months?: ReceivableSection;
}

export interface AmountRow {
  description: string;
  amount_cy: number | "";
  amount_py?: number | null;
}

export interface ContingentLiabilitiesDetails {
  applicable: boolean;
  no_items?: boolean;
  claims_not_acknowledged?: AmountRow[];
  guarantees_given?: AmountRow[];
  other_contingent_liabilities?: AmountRow[];
  capital_commitments?: AmountRow[];
  other_commitments?: AmountRow[];
}

export interface RelatedParty {
  name: string;
  relationship: string;
}

export interface RelatedPartyTransaction {
  party_name: string;
  nature: string;
  amount_cy: number | "";
  amount_py?: number | null;
}

export interface RelatedPartyDetails {
  applicable: boolean;
  as18_exempt?: boolean;
  as18_exemption_basis?: string;
  no_transactions?: boolean;
  parties?: RelatedParty[];
  transactions?: RelatedPartyTransaction[];
  outstanding_balances?: AmountRow[];
  doubtful_debt_provisions?: AmountRow[];
  write_offs?: AmountRow[];
}

export interface ReportingEvent {
  description: string;
  financial_effect: string;
  amount_cy?: number | null;
}

export interface EventsAfterReportingPeriod {
  applicable: boolean;
  no_events?: boolean;
  adjusting_events?: ReportingEvent[];
  non_adjusting_events?: ReportingEvent[];
}

export interface SegmentRow {
  name: string;
  revenue_cy: number | "";
  result_cy: number | "";
  assets_cy: number | "";
  liabilities_cy: number | "";
}

export interface SegmentInformation {
  applicable: boolean;
  as17_exempt?: boolean;
  as17_exemption_basis?: string;
  primary_basis?: string;
  segments?: SegmentRow[];
}

export interface StructuredSchedule {
  note_3a?: Note3OwnerAccount;
  note_3b?: Note3OwnerAccount;
  borrowings?: BorrowingRow[];
  deferred_tax_schedule?: DeferredTaxSchedule;
  msmed_details?: {
    no_amounts_due: boolean;
    principal_outstanding?: number | "";
    interest_outstanding?: number | "";
    interest_paid?: number | "";
    payments_beyond_appointed_day?: number | "";
    interest_accrued_unpaid?: number | "";
    further_interest_due?: number | "";
  };
  tangible_assets?: PpeSection;
  intangible_assets?: PpeSection;
  cwip?: CwipRow;
  intangible_assets_under_development?: CwipRow;
  inventory_breakup?: InventoryBreakup;
  ageing?: ReceivablesAgeing;
  allowance_for_doubtful_receivables?: number | "";
  contingent_liabilities_details?: ContingentLiabilitiesDetails;
  related_party_details?: RelatedPartyDetails;
  events_after_reporting_period?: EventsAfterReportingPeriod;
  segment_information?: SegmentInformation;
}
