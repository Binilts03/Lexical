import { CalendarDays, ChevronDown, X } from "lucide-react";
import { useEffect, useRef, type Dispatch, type SetStateAction } from "react";
import type { EntityResponse, UserResponse } from "../api/types";
import type { ClientEngagement, FirmProfile } from "../workflow/model";
import {
  canCreateClient,
  constitutionOptions,
  defaultClientForm,
  defaultTeamForm,
  financialYearLabel,
  statementBasisLabel,
  statementBasisOptions,
} from "../workflow/model";
import { Alert, Field } from "./Primitives";

interface ClientRailProps {
  activeClient: ClientEngagement | null;
  busy: boolean;
  clientForm: typeof defaultClientForm;
  clients: ClientEngagement[];
  entities: EntityResponse[];
  error: string | null;
  firm: FirmProfile;
  onClose: () => void;
  onCreateClient: () => void;
  onSelectClient: (engagementId: string) => void;
  setClientForm: Dispatch<SetStateAction<typeof defaultClientForm>>;
  setFirm: Dispatch<SetStateAction<FirmProfile>>;
  setTeamForm: Dispatch<SetStateAction<typeof defaultTeamForm>>;
  teamForm: typeof defaultTeamForm;
  users: UserResponse[];
}

export function ClientRail(props: ClientRailProps) {
  const {
    activeClient, busy, clientForm, clients, entities, error, firm, onClose,
    onCreateClient, onSelectClient, setClientForm, setFirm,
    setTeamForm, teamForm, users,
  } = props;
  const activeUsers = users.filter((user) => user.is_active !== false);
  const activeEntities = entities.filter((entity) => entity.is_active !== false);
  const processors = activeUsers.filter((user) => user.role === "firm_admin" || user.role === "processor");
  const processorOptions = firm.userId && !processors.some((user) => user.user_id === firm.userId)
    ? [{ email: firm.adminEmail, is_active: true, name: firm.adminName || firm.adminEmail, role: "firm_admin", tenant_id: firm.tenantId, user_id: firm.userId }, ...processors]
    : processors;
  const reviewers = activeUsers.filter((user) => user.role === "reviewer");
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    return () => {
      if (dialog.open && typeof dialog.close === "function") dialog.close();
    };
  }, []);

  return (
    <dialog aria-labelledby="engagement-setup-title" aria-modal="true" className="client-panel" onCancel={(event: { preventDefault: () => void }) => { event.preventDefault(); onClose(); }} ref={dialogRef}>
      <section className="rail-section setup-section">
        <div className="drawer-title">
          <h2 id="engagement-setup-title">Engagement Setup</h2>
          <button aria-label="Close engagement setup" autoFocus onClick={onClose} type="button"><X aria-hidden="true" size={18} /></button>
        </div>
        {clients.length ? (
          <label className="field">
            <span>Existing engagement</span>
            <select disabled={busy} value={activeClient?.engagementId ?? ""} onChange={(event: { target: { value: string } }) => onSelectClient(event.target.value)}>
              {clients.map((client) => (
                <option key={client.engagementId} value={client.engagementId}>
                  {client.clientName} ({financialYearLabel(client.periodStart, client.periodEnd)} · {statementBasisLabel(client.statementBasis)})
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {error ? <Alert tone="error">{error}</Alert> : null}
        <div className="stack">
          {!firm.tenantId ? (
            <>
              <Field label="Firm" value={firm.firmName} onChange={(value) => setFirm((current) => ({ ...current, firmName: value }))} />
              <Field label="Firm admin" value={firm.adminName} onChange={(value) => setFirm((current) => ({ ...current, adminName: value }))} />
              <Field label="Admin email" value={firm.adminEmail} onChange={(value) => setFirm((current) => ({ ...current, adminEmail: value }))} />
              <Field label="Admin password" type="password" value={firm.adminPassword} onChange={(value) => setFirm((current) => ({ ...current, adminPassword: value }))} />
            </>
          ) : null}
          {firm.tenantId ? (
            <label className="field">
              <span>Client entity</span>
              <select aria-label="Client entity" value={clientForm.entityId} onChange={(event: { target: { value: string } }) => selectEntity(event.target.value, activeEntities, setClientForm)}>
                <option value="">Create a new client</option>
                {activeEntities.map((entity) => <option key={entity.entity_id} value={entity.entity_id}>{entity.name}</option>)}
              </select>
              <small>Select an existing entity to open another reporting-period engagement.</small>
            </label>
          ) : null}
          {!clientForm.entityId ? (
            <>
              <Field label="Client" value={clientForm.clientName} onChange={(value) => setClientForm((current) => ({ ...current, clientName: value }))} />
              <label className="field">
                <span>Constitution</span>
                <select value={clientForm.constitution} onChange={(event: { target: { value: string } }) => setClientForm((current) => ({ ...current, constitution: event.target.value }))}>
                  {constitutionOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
              <Field label="Nature of business" value={clientForm.natureOfBusiness} onChange={(value) => setClientForm((current) => ({ ...current, natureOfBusiness: value }))} />
              <Field label="PAN" value={clientForm.pan} onChange={(value) => setClientForm((current) => ({ ...current, pan: value.toUpperCase() }))} />
              <label className="field"><span>Registered address</span><textarea value={clientForm.address} onChange={(event: { target: { value: string } }) => setClientForm((current) => ({ ...current, address: event.target.value }))} /></label>
            </>
          ) : null}
          <label className="field">
            <span>Statement basis</span>
            <select value={clientForm.statementBasis} onChange={(event: { target: { value: typeof clientForm.statementBasis } }) => setClientForm((current) => ({ ...current, statementBasis: event.target.value }))}>
              {statementBasisOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <small>{basisHelp(clientForm.statementBasis)}</small>
          </label>
          <label className="field select-with-icon">
            <span>Financial year / period</span>
            <CalendarDays aria-hidden="true" size={15} />
            <select aria-label="Financial year / period" value={`${clientForm.periodStart}|${clientForm.periodEnd}`} onChange={(event: { target: { value: string } }) => setPeriod(event.target.value, setClientForm)}>
              <option value="2026-04-01|2027-03-31">01 Apr 2026 - 31 Mar 2027 (FY 2026-27)</option>
              <option value="2025-04-01|2026-03-31">01 Apr 2025 - 31 Mar 2026 (FY 2025-26)</option>
              <option value="2024-04-01|2025-03-31">01 Apr 2024 - 31 Mar 2025 (FY 2024-25)</option>
            </select>
            <ChevronDown aria-hidden="true" size={15} />
          </label>
          {firm.tenantId ? (
            <div aria-label="Default assignment" className="assignment-defaults">
              <div className="field">
                <span>Processor</span>
                <select aria-label="Assign processor" value={teamForm.processorId || firm.userId} onChange={(event: { target: { value: string } }) => setTeamForm((current) => ({ ...current, processorId: event.target.value }))}>
                  {processorOptions.map((user) => <option key={user.user_id} value={user.user_id}>{user.name} ({user.email})</option>)}
                </select>
              </div>
            </div>
          ) : null}
          <label className="check-row">
            <input checked={teamForm.reviewerRequired} onChange={(event: { target: { checked: boolean } }) => setTeamForm((current) => ({ ...current, reviewerRequired: event.target.checked }))} type="checkbox" />
            Reviewer required
          </label>
          {teamForm.reviewerRequired ? firm.tenantId && reviewers.length ? (
            <label className="field">
              <span>Reviewer</span>
              <select value={teamForm.reviewerId} onChange={(event: { target: { value: string } }) => setTeamForm((current) => ({ ...current, reviewerId: event.target.value }))}>
                <option value="">Select reviewer</option>
                {reviewers.map((user) => <option key={user.user_id} value={user.user_id}>{user.name}</option>)}
              </select>
              {!reviewers.length ? <small>Add a reviewer in Settings before assigning one.</small> : null}
            </label>
          ) : (
            <>
              <Field label="Reviewer" value={teamForm.reviewerName} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerName: value }))} />
              <Field label="Reviewer email" value={teamForm.reviewerEmail} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerEmail: value }))} />
              <Field label="Reviewer password" type="password" value={teamForm.reviewerPassword} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerPassword: value }))} />
            </>
          ) : null}
        </div>
        <div className="drawer-footer">
          <button onClick={onClose} type="button">Cancel</button>
          <button className="primary" disabled={busy || !canCreateClient(firm, clientForm, teamForm)} onClick={onCreateClient} type="button">Save engagement</button>
        </div>
      </section>
    </dialog>
  );
}

function selectEntity(entityId: string, entities: EntityResponse[], setClientForm: ClientRailProps["setClientForm"]) {
  const entity = entities.find((item) => item.entity_id === entityId);
  setClientForm((current) => ({
    ...current,
    address: entity?.address ?? "",
    clientName: entity?.name ?? "",
    constitution: entity?.constitution ?? "PROPRIETORSHIP",
    entityId,
    natureOfBusiness: entity?.nature_of_business ?? "",
    pan: entity?.pan ?? "",
  }));
}

function setPeriod(value: string, setClientForm: ClientRailProps["setClientForm"]) {
  const [periodStart, periodEnd] = value.split("|");
  setClientForm((current) => ({ ...current, periodEnd, periodLabel: financialYearLabel(periodStart, periodEnd), periodStart }));
}

function basisHelp(basis: string) {
  if (basis === "PROJECTED") return "Uses user-supplied projected balances and documented assumptions.";
  if (basis === "PROVISIONAL") return "Subject to finalisation and identified year-end adjustments.";
  return "Prepared from actual reporting-period balances.";
}
