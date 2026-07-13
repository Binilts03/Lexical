import { CalendarDays, ChevronDown, X } from "lucide-react";
import type { Dispatch, SetStateAction } from "react";
import { Alert, Field } from "./Primitives";
import type { ClientEngagement, FirmProfile } from "../workflow/model";
import { canCreateClient, constitutionOptions, defaultClientForm, defaultTeamForm, financialYearLabel, periodLabel, statementBasisLabel, statementBasisOptions } from "../workflow/model";

interface ClientRailProps {
  activeClient: ClientEngagement | null;
  busy: boolean;
  clientForm: typeof defaultClientForm;
  clients: ClientEngagement[];
  firm: FirmProfile;
  error: string | null;
  onCreateClient: () => void;
  onClose: () => void;
  onLoadClient: () => void;
  onSelectClient: (engagementId: string) => void;
  setClientForm: Dispatch<SetStateAction<typeof defaultClientForm>>;
  setFirm: Dispatch<SetStateAction<FirmProfile>>;
  setTeamForm: Dispatch<SetStateAction<typeof defaultTeamForm>>;
  teamForm: typeof defaultTeamForm;
}

export function ClientRail({
  activeClient,
  busy,
  clientForm,
  clients,
  error,
  firm,
  onCreateClient,
  onClose,
  onLoadClient,
  onSelectClient,
  setClientForm,
  setFirm,
  setTeamForm,
  teamForm,
}: ClientRailProps) {
  const signedInUserLabel = firm.adminName || firm.adminEmail || "Signed-in user";

  return (
    <aside className="client-panel">
      <section className="rail-section setup-section">
        <div className="drawer-title">
          <h2>Engagement Setup</h2>
          <button aria-label="Close engagement setup" onClick={onClose} type="button"><X size={18} /></button>
        </div>
        {clients.length ? (
          <label className="field">
            <span>Existing Engagement</span>
            <select value={activeClient?.engagementId ?? ""} onChange={(event: { target: { value: string } }) => onSelectClient(event.target.value)}>
              {clients.map((client) => (
                <option key={client.engagementId} value={client.engagementId}>
                  {client.clientName} ({financialYearLabel(client.periodStart, client.periodEnd)} · {statementBasisLabel(client.statementBasis)})
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {clients.length ? (
          <button className="load-link" disabled={busy || !activeClient} onClick={onLoadClient} type="button">
            Load selected engagement
          </button>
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
          <Field label="Client" value={clientForm.clientName} onChange={(value) => setClientForm((current) => ({ ...current, clientName: value }))} />
          <label className="field">
            <span>Constitution</span>
            <select value={clientForm.constitution} onChange={(event: { target: { value: string } }) => setClientForm((current) => ({ ...current, constitution: event.target.value }))}>
              {constitutionOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label className="field">
            <span>Statement basis</span>
            <select value={clientForm.statementBasis} onChange={(event: { target: { value: typeof clientForm.statementBasis } }) => setClientForm((current) => ({ ...current, statementBasis: event.target.value }))}>
              {statementBasisOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <small>{clientForm.statementBasis === "PROJECTED" ? "Uses user-supplied projected balances and assumptions." : clientForm.statementBasis === "PROVISIONAL" ? "Subject to finalisation and year-end adjustments." : "Prepared from actual reporting-period balances."}</small>
          </label>
          <label className="field select-with-icon">
            <span>Financial Year / Period</span>
            <CalendarDays aria-hidden="true" size={15} />
            <select
              aria-label="Financial Year / Period"
              value={`${clientForm.periodStart}|${clientForm.periodEnd}`}
              onChange={(event: { target: { value: string } }) => {
                const [periodStart, periodEnd] = event.target.value.split("|");
                setClientForm((current) => ({
                  ...current,
                  periodEnd,
                  periodLabel: financialYearLabel(periodStart, periodEnd),
                  periodStart,
                }));
              }}
            >
              <option value="2026-04-01|2027-03-31">01 Apr 2026 - 31 Mar 2027 (FY 2026-27)</option>
              <option value="2025-04-01|2026-03-31">01 Apr 2025 - 31 Mar 2026 (FY 2025-26)</option>
              <option value="2024-04-01|2025-03-31">01 Apr 2024 - 31 Mar 2025 (FY 2024-25)</option>
            </select>
            <ChevronDown aria-hidden="true" size={15} />
          </label>
          <div className="assignment-defaults" aria-label="Default assignment">
            <div><strong>Processor</strong><span>{signedInUserLabel}</span></div>
          </div>
          <label className="check-row">
            <input
              checked={teamForm.reviewerRequired}
              onChange={(event: { target: { checked: boolean } }) => setTeamForm((current) => ({ ...current, reviewerRequired: event.target.checked }))}
              type="checkbox"
            />
            Reviewer required
          </label>
          {teamForm.reviewerRequired ? (
            <>
              <Field label="Reviewer" value={teamForm.reviewerName} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerName: value }))} />
              <Field label="Reviewer email" value={teamForm.reviewerEmail} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerEmail: value }))} />
              <Field label="Reviewer password" type="password" value={teamForm.reviewerPassword} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerPassword: value }))} />
            </>
          ) : null}
          <Field label="Engagement Code (Optional)" value={clientForm.engagementCode} onChange={(value) => setClientForm((current) => ({ ...current, engagementCode: value }))} />
          <Field label="Working Directory" value={clientForm.workingDirectory} onChange={(value) => setClientForm((current) => ({ ...current, workingDirectory: value }))} />
          <label className="field">
            <span>Notes (Optional)</span>
            <textarea placeholder="Enter any notes for this engagement..." value={clientForm.notes} onChange={(event: { target: { value: string } }) => setClientForm((current) => ({ ...current, notes: event.target.value }))} />
          </label>
        </div>
        <div className="drawer-footer">
          <button onClick={onClose} type="button">Cancel</button>
          <button className="primary" disabled={busy || !canCreateClient(firm, clientForm, teamForm)} onClick={onCreateClient} type="button">
            Save engagement
          </button>
        </div>
      </section>
    </aside>
  );
}
