import type { EngagementState } from "../api/types";
import { cleanRecord, humanize } from "./format";

export function visibleNotes(state: EngagementState | null) {
  return state ? Object.entries(state.note_review).filter(([key]) => state.applicability[key] !== false) : [];
}

export type VisibleNote = ReturnType<typeof visibleNotes>[number];

export function getNotePayload(state: EngagementState | null, key: string) {
  if (!state) return undefined;
  return state.notes[key];
}

export function missingManualFields(note: Record<string, unknown> | undefined) {
  const missing = note?.missing_manual_fields;
  return Array.isArray(missing) ? missing.map(String) : [];
}

export function manualFields(note: Record<string, unknown> | undefined) {
  const fields = note?.manual_fields;
  return fields && typeof fields === "object" && !Array.isArray(fields) ? fields as Record<string, unknown> : {};
}

export function editableTopLevelNoteFields(
  state: EngagementState | null,
  noteKey: string,
  noteNumber: number,
  payload: Record<string, unknown>,
) {
  const fields = new Set(missingManualFields(payload));
  for (const blocker of state?.validations.hard_blockers ?? []) {
    if (blocker.remediation?.note_key === noteKey && blocker.remediation.field_key) fields.add(blocker.remediation.field_key);
  }
  if (noteNumber === 1) {
    fields.add("address");
    fields.add("principal_activity");
  } else {
    fields.add("basis_of_preparation");
    for (const [key, value] of Object.entries(payload)) {
      if (typeof value === "string" && value.trim() && !NOTE_METADATA_FIELDS.has(key)) fields.add(key);
    }
  }
  return {
    ...manualFields(payload),
    ...Object.fromEntries(Array.from(fields, (field) => [field, payload[field] ?? ""])),
  };
}

const NOTE_METADATA_FIELDS = new Set([
  "brief_about_entity",
  "constitution_text",
  "missing_manual_fields",
  "msme_disclosure",
  "pan",
  "registration_details_narrative",
  "reporting_period_text",
  "required_manual_fields",
  "title",
  "validation_errors",
  "visible",
]);

export function hasAutofillData(note: Record<string, unknown> | undefined) {
  return autofillEntries(note).length > 0;
}

export function autofillEntries(note: Record<string, unknown> | undefined) {
  return Object.entries(note ?? {}).filter(([key, value]) => {
    if (["hidden_reason", "manual_fields", "missing_manual_fields", "required_manual_fields", "title", "validation_errors", "visible"].includes(key)) return false;
    if (key.startsWith("source_") || key.endsWith("_count")) return false;
    if (value == null || value === "") return false;
    if (typeof value === "number" && value === 0 && /(_cy|_py)$/.test(key)) return false;
    if (Array.isArray(value)) return value.length > 0;
    if (typeof value === "object") return Object.keys(value).length > 0;
    return true;
  });
}

export function autofilledNoteCount(state: EngagementState | null) {
  if (!state) return 0;
  return Object.keys(state.note_review).filter((key) => state.applicability[key] !== false && hasAutofillData(getNotePayload(state, key))).length;
}

export function notAutofilledNotes(state: EngagementState | null) {
  if (!state) return [];
  return visibleNotes(state).filter(([key]) => !hasAutofillData(getNotePayload(state, key)));
}

export function manualFieldIssues(state: EngagementState | null) {
  if (!state) return [];
  const missingFields = visibleNotes(state).flatMap(([key, note]) =>
    missingManualFields(getNotePayload(state, key)).map((field) => ({
      code: `NOTE_${note.note_number}_${field.toUpperCase()}`,
      field,
      message: `Note ${note.note_number} needs ${humanize(field)}.`,
      noteKey: key,
      severity: "INFO",
    })),
  );
  const emptyNotes = notAutofilledNotes(state).map(([key, note]) => ({
    code: `NOTE_${note.note_number}_NOT_AUTOFILLED`,
    field: undefined,
    message: `Note ${note.note_number} has no imported data mapped to it. Add the disclosure manually if it is applicable.`,
    noteKey: key,
    severity: "INFO",
  }));
  return [...missingFields, ...emptyNotes];
}

// ---------------------------------------------------------------------------
// Structured schedule shapes accepted by the backend
// ---------------------------------------------------------------------------

export interface Note3Partner {
  name: string;
  profit_share_pct?: number | string;
  opening_balance?: number | string;
  capital_introduced?: number | string;
  remuneration?: number | string;
  interest?: number | string;
  withdrawals?: number | string;
  share_of_profit_loss?: number | string;
  closing_balance?: number | string;
  py_opening_balance?: number | string | null;
  py_capital_introduced?: number | string | null;
  py_remuneration?: number | string | null;
  py_interest?: number | string | null;
  py_withdrawals?: number | string | null;
  py_share_of_profit_loss?: number | string | null;
  py_closing_balance?: number | string | null;
}

export interface Note3Account {
  partners: Note3Partner[];
  total_closing_cy?: number | string;
  total_closing_py?: number | string | null;
}

export interface BorrowingRow {
  lender_name: string;
  classification: "long_term" | "short_term";
  security_status: "secured" | "unsecured";
  borrowing_kind?: string;
  lender_type?: string;
  amount_cy?: number | string;
  amount_py?: number | string | null;
  security_terms?: string;
  repayment_terms?: string;
  guaranteed_by_owners_amount?: number | string;
  current_maturity_amount_cy?: number | string;
}

export interface DeferredTaxRow {
  opening_cy?: number | string;
  charge_benefit_cy?: number | string;
  closing_cy?: number | string;
}

export type DeferredTaxSection = Record<string, DeferredTaxRow>;

export interface DeferredTaxSchedule {
  assets?: DeferredTaxSection;
  liabilities?: DeferredTaxSection;
}

export interface MsmedDetails {
  no_amounts_due?: boolean;
  principal_outstanding?: number | string;
  interest_outstanding?: number | string;
  interest_paid?: number | string;
  payments_beyond_appointed_day?: number | string;
  interest_accrued_unpaid?: number | string;
  further_interest_due?: number | string;
}

export interface PpeBlock {
  gross_block_opening_cy?: number | string;
  gross_block_additions_cy?: number | string;
  gross_block_deductions_cy?: number | string;
  depn_opening_cy?: number | string;
  depn_charge_cy?: number | string;
  depn_deductions_cy?: number | string;
}

export interface AssetWorking {
  asset_name: string;
  asset_number?: string | null;
  asset_kind: "tangible" | "intangible";
  asset_class: string;
  other_class_name?: string;
  purchase_date?: string | null;
  addition_date?: string | null;
  disposal_date?: string | null;
  depreciation_method: "SLM" | "WDV";
  depreciation_rate_percent?: number | string;
  residual_value?: number | string;
  gross_block_opening_cy?: number | string;
  gross_block_additions_cy?: number | string;
  gross_block_deductions_cy?: number | string;
  depn_opening_cy?: number | string;
  calculated_depn_charge_cy?: number | string;
  depn_charge_override_cy?: number | string | null;
  depn_deductions_cy?: number | string;
  has_leased_assets?: boolean;
  override_reason?: string;
  working_reference?: string;
  current_value_reference?: number | string | null;
  source?: string;
}

export interface LeaseWorking {
  lease_name: string;
  lessor_name?: string;
  interest_rate_percent?: number | string;
  opening_liability_cy?: number | string;
  new_obligations_cy?: number | string;
  finance_charge_cy?: number | string;
  payments_cy?: number | string;
  closing_liability_cy?: number | string;
  current_maturity_cy?: number | string;
  non_current_liability_cy?: number | string;
  repayment_terms?: string;
  working_reference?: string;
}

export interface PayableWorking {
  party_name: string;
  bill_number?: string;
  bill_date?: string | null;
  due_date?: string | null;
  ageing_bucket?: string;
  is_msme?: boolean;
  outstanding_amount?: number | string;
  working_reference?: string;
}

export interface ReceivableWorking {
  party_name: string;
  bill_number?: string;
  bill_date?: string | null;
  due_date?: string | null;
  ageing_bucket?: "not_due_over_six_months" | "over_six_months" | string;
  is_secured?: boolean;
  is_doubtful?: boolean;
  is_unbilled?: boolean;
  allowance_amount?: number | string;
  outstanding_amount?: number | string;
  working_reference?: string;
}

export type PpeSchedule = Record<string, PpeBlock>;

export interface CwipBlock {
  opening_cy?: number | string;
  additions_cy?: number | string;
  capitalized_cy?: number | string;
  closing_cy?: number | string;
}

export interface InventoryCategory {
  current_year?: number | string;
  previous_year?: number | string | null;
}

export interface InventoryItem {
  item_name: string;
  stock_group?: string | null;
  category: string;
  closing_value?: number | string;
  opening_value?: number | string | null;
}

export interface InventoryBreakup {
  categories: Record<string, InventoryCategory>;
  items?: InventoryItem[];
  other_description?: string;
  total_cy?: number | string;
  total_py?: number | string | null;
}

export interface ReceivableSection {
  secured_considered_good?: number | string;
  unsecured_considered_good?: number | string;
  doubtful?: number | string;
}

export interface ReceivableAgeing {
  not_due_over_six_months?: ReceivableSection;
  over_six_months?: ReceivableSection;
}

export interface AmountRow {
  description: string;
  amount_cy?: number | string;
  amount_py?: number | string | null;
}

export interface RelatedParty {
  name: string;
  relationship: string;
}

export interface RelatedPartyTransaction {
  party_name: string;
  nature: string;
  amount_cy?: number | string;
  amount_py?: number | string | null;
}

export interface EventRow {
  description: string;
  financial_effect: string;
  amount_cy?: number | string | null;
}

export interface SegmentRow {
  name: string;
  revenue_cy?: number | string;
  result_cy?: number | string;
  assets_cy?: number | string;
  liabilities_cy?: number | string;
}

export interface ContingentLiabilitiesDetails {
  applicable?: boolean;
  no_items?: boolean;
  claims_not_acknowledged?: AmountRow[];
  guarantees_given?: AmountRow[];
  other_contingent_liabilities?: AmountRow[];
  capital_commitments?: AmountRow[];
  other_commitments?: AmountRow[];
}

export interface RelatedPartyDetails {
  applicable?: boolean;
  as18_exempt?: boolean;
  as18_exemption_basis?: string;
  no_transactions?: boolean;
  parties?: RelatedParty[];
  transactions?: RelatedPartyTransaction[];
  outstanding_balances?: AmountRow[];
  doubtful_debt_provisions?: AmountRow[];
  write_offs?: AmountRow[];
}

export interface EventsAfterReportingPeriod {
  applicable?: boolean;
  no_events?: boolean;
  adjusting_events?: EventRow[];
  non_adjusting_events?: EventRow[];
}

export interface SegmentInformation {
  applicable?: boolean;
  as17_exempt?: boolean;
  as17_exemption_basis?: string;
  primary_basis?: string;
  segments?: SegmentRow[];
}

export type StructuredSchedule =
  | { note_3a?: Note3Account; note_3b?: Note3Account }
  | { borrowings?: BorrowingRow[]; lease_workings?: LeaseWorking[]; manual_fields?: Record<string, string> }
  | { deferred_tax_schedule?: DeferredTaxSchedule }
  | { msmed_details?: MsmedDetails; payable_workings?: PayableWorking[] }
  | { tangible_assets?: PpeSchedule; intangible_assets?: PpeSchedule; asset_workings?: AssetWorking[]; cwip?: CwipBlock; intangible_assets_under_development?: CwipBlock }
  | { inventory_breakup?: InventoryBreakup }
  | { ageing?: ReceivableAgeing; receivable_workings?: ReceivableWorking[]; allowance_for_doubtful_receivables?: number | string }
  | { contingent_liabilities_details?: ContingentLiabilitiesDetails }
  | { related_party_details?: RelatedPartyDetails }
  | { events_after_reporting_period?: EventsAfterReportingPeriod }
  | { segment_information?: SegmentInformation }
  | Record<string, unknown>;

const STRUCTURED_NOTE_KEYS: Record<string, string[]> = {
  note_3: ["note_3a", "note_3b"],
  note_5: ["borrowings", "lease_workings"],
  note_6: ["deferred_tax_schedule"],
  note_9: ["msmed_details", "payable_workings"],
  note_11: ["tangible_assets", "intangible_assets", "asset_workings", "cwip", "intangible_assets_under_development"],
  note_15: ["inventory_breakup"],
  note_16: ["ageing", "receivable_workings", "allowance_for_doubtful_receivables"],
  note_27: ["contingent_liabilities_details"],
  note_28: ["related_party_details"],
  note_29: ["events_after_reporting_period"],
  note_30: ["segment_information"],
};

export function hasStructuredSchedule(noteKey: string) {
  return noteKey in STRUCTURED_NOTE_KEYS;
}

export function structuredScheduleKeys(noteKey: string): string[] {
  return STRUCTURED_NOTE_KEYS[noteKey] ?? [];
}

export function structuredScheduleFromPayload(noteKey: string, payload: Record<string, unknown> | undefined): StructuredSchedule | undefined {
  if (!payload) return undefined;
  const keys = structuredScheduleKeys(noteKey);
  if (keys.length === 0) return undefined;
  const result: Record<string, unknown> = {};
  for (const key of keys) {
    if (key in payload) {
      result[key] = noteKey === "note_16" && key === "ageing" && isRecord(payload[key]) && isRecord(payload[key].sections)
        ? payload[key].sections
        : payload[key];
    }
  }
  if (Object.keys(result).length === 0) return undefined;
  return result as StructuredSchedule;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

export function emptyStructuredSchedule(noteKey: string): StructuredSchedule | undefined {
  if (!hasStructuredSchedule(noteKey)) return undefined;
  switch (noteKey) {
    case "note_3":
      return { note_3a: { partners: [] }, note_3b: { partners: [] } };
    case "note_5":
      return { borrowings: [], lease_workings: [] };
    case "note_6":
      return {
        deferred_tax_schedule: {
          assets: {
            expenses_allowable_on_payment: {},
            provision_for_doubtful_debts: {},
            depreciation_timing_difference: {},
            others: {},
          },
          liabilities: {
            depreciation_timing_difference: {},
            others: {},
          },
        },
      };
    case "note_9":
      return { msmed_details: { no_amounts_due: true }, payable_workings: [] };
    case "note_11":
      return { tangible_assets: {}, asset_workings: [] };
    case "note_15":
      return {
        inventory_breakup: {
          categories: Object.fromEntries([
            "raw_materials",
            "work_in_progress",
            "finished_goods",
            "stock_in_trade",
            "stores_and_spares",
            "loose_tools",
            "others",
          ].map((category) => [category, { current_year: "", previous_year: null }])),
        },
      };
    case "note_16":
      return {
        receivable_workings: [],
        ageing: {
          not_due_over_six_months: { secured_considered_good: "", unsecured_considered_good: "", doubtful: "" },
          over_six_months: { secured_considered_good: "", unsecured_considered_good: "", doubtful: "" },
        },
      };
    case "note_27":
      return { contingent_liabilities_details: { applicable: false, no_items: true } };
    case "note_28":
      return { related_party_details: { applicable: false, as18_exempt: false, no_transactions: true } };
    case "note_29":
      return { events_after_reporting_period: { applicable: false, no_events: true } };
    case "note_30":
      return { segment_information: { applicable: false, as17_exempt: false } };
    default:
      return undefined;
  }
}

export function noteUpdatePayload(
  noteKey: string,
  noteNumber: number,
  manualInput: Record<string, string>,
  structuredSchedule?: StructuredSchedule,
) {
  const cleanInputs = cleanRecord(manualInput);
  if (noteNumber === 1) return { note_1: cleanInputs };
  if (noteNumber === 2) return { note_2: cleanInputs };
  const schedule: Record<string, unknown> = { manual_fields: cleanInputs };
  if (structuredSchedule) {
    for (const [key, value] of Object.entries(structuredSchedule)) {
      if (value !== undefined && value !== null) {
        schedule[key] = value;
      }
    }
  }
  return { schedules: { [noteKey]: schedule } };
}
