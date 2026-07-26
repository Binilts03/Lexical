import type { EngagementState, StatementBasis, WorkbenchConfig } from "../api/types";
import type { TokenResponse } from "../api/types";

export type Stage = "Data Ingestion" | "User Data" | "Draft Preview" | "Approval & Final";

export interface ClientEngagement {
  clientName: string;
  constitution: string;
  engagementId: string;
  entityId: string;
  periodEnd: string;
  periodStart: string;
  processorId?: string;
  processorName: string;
  reviewerId?: string;
  reviewerName: string;
  statementBasis: StatementBasis;
  status?: string;
  tenantId: string;
  userId: string;
}

export interface FirmProfile {
  adminEmail: string;
  adminName: string;
  adminPassword: string;
  firmName: string;
  tenantId: string;
  userId: string;
}

export interface ComplianceFields extends Record<string, string> {
  ca_membership_number: string;
  ca_name: string;
  ca_signing_date: string;
  ca_signing_place: string;
  entity_signatory_designation: string;
  entity_signatory_name: string;
  entity_signing_date: string;
  entity_signing_place: string;
  firm_registration_number: string;
  udin: string;
}

export const workflowStages: Stage[] = ["Data Ingestion", "User Data", "Draft Preview", "Approval & Final"];

const configuredApiBaseUrl = (import.meta as unknown as { env?: { VITE_API_BASE_URL?: string } }).env?.VITE_API_BASE_URL;

// When running through the Vite dev-server proxy the base URL is empty (same
// origin). The proxy defined in vite.config.ts forwards /auth, /engine,
// /billing, and /health to http://127.0.0.1:8000.  This keeps cookies same-
// origin so document.cookie can read the CSRF token back after login.
//
// For production or explicit overrides, set VITE_API_BASE_URL.
export const apiBaseUrl = (
  configuredApiBaseUrl ?? ""
).replace(/\/$/, "");



export const emptyFirm: FirmProfile = {
  adminEmail: "",
  adminName: "",
  adminPassword: "",
  firmName: "",
  tenantId: "",
  userId: "",
};

export const defaultClientForm = {
  clientName: "",
  constitution: "PROPRIETORSHIP",
  engagementCode: "",
  natureOfBusiness: "",
  notes: "",
  periodEnd: "2026-03-31",
  periodLabel: "FY 2025-26",
  periodStart: "2025-04-01",
  statementBasis: "ACTUAL" as StatementBasis,
  workingDirectory: "",
};

export const statementBasisOptions: Array<[StatementBasis, string]> = [
  ["ACTUAL", "Actual"],
  ["PROVISIONAL", "Provisional"],
  ["PROJECTED", "Projected"],
];

export function statementBasisLabel(basis?: StatementBasis) {
  return statementBasisOptions.find(([value]) => value === basis)?.[1] ?? "Actual";
}

export function statementBasisImportNotice(basis?: StatementBasis) {
  if (basis === "PROJECTED") return "Import verified projected balances and document the assumptions used. Actual results may differ materially.";
  if (basis === "PROVISIONAL") return "Import reconciled provisional balances. The output remains subject to finalisation and year-end adjustments.";
  return "Import only finalised, verified, and reconciled balances with all year-end adjustments posted.";
}

export const constitutionOptions = [
  ["PROPRIETORSHIP", "Proprietorship"],
  ["LLP", "Limited Liability Partnership"],
  ["PARTNERSHIP_REGISTERED", "Registered Partnership"],
  ["PARTNERSHIP_UNREGISTERED", "Unregistered Partnership"],
  ["HUF", "HUF"],
  ["AOP", "AOP"],
  ["BOI", "BOI"],
  ["TRUST_REGISTERED", "Registered Trust"],
  ["TRUST_UNREGISTERED", "Unregistered Trust"],
  ["SOCIETY_REGISTERED", "Registered Society"],
  ["RESIDENT_WELFARE_ASSOC", "Resident Welfare Association"],
  ["STATUTORY_CORP", "Statutory Corporation"],
  ["OTHER", "Other NCE"],
] as const;

export function isPdfSupported(state: EngagementState | null) {
  const supported = state?.export.supported_formats;
  if (supported?.length) return supported.includes("PDF");
  return state?.entity.constitution !== "LLP";
}

export function ownersFundsLabel(state: EngagementState | null) {
  const constitution = state?.entity.constitution;
  if (constitution === "LLP" || constitution === "LIMITED_LIABILITY_PARTNERSHIP") return "Partners' funds";
  if (constitution === "PARTNERSHIP_REGISTERED" || constitution === "PARTNERSHIP_UNREGISTERED") return "Partners' funds";
  return "Owners' funds";
}

export function reportingFrameworkLabel(state: EngagementState | null) {
  if (state?.export.reporting_framework_id === "LLP_ICAI_GN") return "ICAI LLP format";
  return "ICAI NCE format";
}

export const defaultTeamForm = {
  reviewerEmail: "",
  reviewerName: "",
  reviewerPassword: "",
  reviewerRequired: false,
};

export const defaultCompliance: ComplianceFields = {
  ca_membership_number: "",
  ca_name: "",
  ca_signing_date: "",
  ca_signing_place: "",
  entity_signatory_designation: "",
  entity_signatory_name: "",
  entity_signing_date: "",
  entity_signing_place: "",
  firm_registration_number: "",
  udin: "",
};

export function clientConfig(
  client: ClientEngagement | null,
  firm: FirmProfile,
  accessToken = "",
  csrfToken = "",
  onTokensRefreshed?: (tokens: TokenResponse) => void,
  onAuthCleared?: () => void,
): WorkbenchConfig {
  return {
    accessToken,
    apiBaseUrl,
    currentUserId: client?.userId || firm.userId,
    engagementId: client?.engagementId ?? "",
    onAuthCleared,
    onTokensRefreshed,
    csrfToken,
    tenantId: client?.tenantId || firm.tenantId,
  };
}

export function canCreateClient(firm: FirmProfile, clientForm: typeof defaultClientForm, teamForm: typeof defaultTeamForm) {
  const clientReady = Boolean(clientForm.clientName && clientForm.constitution && clientForm.periodStart && clientForm.periodEnd);
  const reviewerReady = !teamForm.reviewerRequired || Boolean(teamForm.reviewerName && teamForm.reviewerEmail && teamForm.reviewerPassword);
  if (firm.tenantId && firm.userId) return Boolean(clientReady && reviewerReady);

  const firmReady = Boolean(firm.tenantId || (firm.firmName && firm.adminName && firm.adminEmail));
  return Boolean(
    firmReady &&
      (firm.tenantId || firm.adminPassword) &&
      clientReady &&
      reviewerReady,
  );
}

export function periodLabel(client: ClientEngagement) {
  return `${displayDate(client.periodStart)} - ${displayDate(client.periodEnd)}`;
}

export function financialYearLabel(start: string, end: string) {
  if (start === "2025-04-01" && end === "2026-03-31") return "FY 2025-26";
  if (start === "2024-04-01" && end === "2025-03-31") return "FY 2024-25";
  return start && end ? `FY ${start.slice(0, 4)}-${end.slice(2, 4)}` : "FY 2025-26";
}

export function displayDate(value: string) {
  if (!value) return "";
  const [year, month, day] = value.split("-");
  const monthName = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][Number(month) - 1] ?? month;
  return `${day} ${monthName} ${year}`;
}

export function sourceProcessed(state: EngagementState | null) {
  return Boolean(state?.source_data.trial_balance_summary.source_channel && state.source_data.trial_balance_summary.ledger_count);
}
