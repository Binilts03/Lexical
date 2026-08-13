import { X } from "lucide-react";
import { useEffect, useRef, type Dispatch, type SetStateAction } from "react";
import type { EntityResponse, UserResponse } from "../api/types";
import type { FirmProfile } from "../workflow/model";
import {
  canCreateClient,
  defaultClientForm,
  defaultTeamForm,
} from "../workflow/model";
import { Alert, Field } from "./Primitives";

interface ClientRailProps {
  busy: boolean;
  clientForm: typeof defaultClientForm;
  entities: EntityResponse[];
  error: string | null;
  firm: FirmProfile;
  onClose: () => void;
  onCreateClient: () => Promise<boolean>;
  setClientForm: Dispatch<SetStateAction<typeof defaultClientForm>>;
  setTeamForm: Dispatch<SetStateAction<typeof defaultTeamForm>>;
  teamForm: typeof defaultTeamForm;
  users: UserResponse[];
}

export function ClientRail({
  busy,
  clientForm,
  entities,
  error,
  firm,
  onClose,
  onCreateClient,
  setClientForm,
  setTeamForm,
  teamForm,
  users,
}: ClientRailProps) {
  const activeEntities = entities.filter((entity) => entity.is_active !== false);
  const activeUsers = users.filter((user) => user.is_active !== false);
  const processors = activeUsers.filter((user) => user.role === "firm_admin" || user.role === "processor");
  const processorOptions = processors;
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
          <div><h2 id="engagement-setup-title">Create engagement</h2><p className="muted">Choose an existing client and reporting period.</p></div>
          <button aria-label="Close engagement setup" autoFocus onClick={onClose} type="button"><X aria-hidden="true" size={18} /></button>
        </div>
        {error ? <Alert tone="error">{error}</Alert> : null}
        <div className="stack">
          <label className="field">
            <span>Client</span>
            <select aria-label="Client" value={clientForm.entityId} onChange={(event: { target: { value: string } }) => selectEntity(event.target.value, activeEntities, setClientForm)}>
              <option value="">Select client</option>
              {activeEntities.map((entity) => <option key={entity.entity_id} value={entity.entity_id}>{entity.name}</option>)}
            </select>
          </label>
          <div className="field-grid">
            <Field label="Period start" type="date" value={clientForm.periodStart} onChange={(periodStart) => setClientForm((current) => ({ ...current, periodStart }))} />
            <Field label="Period end" type="date" value={clientForm.periodEnd} onChange={(periodEnd) => setClientForm((current) => ({ ...current, periodEnd }))} />
          </div>
          <details>
            <summary>Assignment</summary>
            <label className="field">
              <span>Processor</span>
              <select aria-label="Assign processor" value={teamForm.processorId || firm.userId} onChange={(event: { target: { value: string } }) => setTeamForm((current) => ({ ...current, processorId: event.target.value }))}>
                {processorOptions.map((user) => <option key={user.user_id} value={user.user_id}>{user.name}</option>)}
              </select>
            </label>
            <label className="field">
              <span>Reviewer (optional)</span>
              <select value={teamForm.reviewerId} onChange={(event: { target: { value: string } }) => setTeamForm((current) => ({ ...current, reviewerId: event.target.value, reviewerRequired: Boolean(event.target.value) }))}>
                <option value="">Not assigned</option>
                {reviewers.map((user) => <option key={user.user_id} value={user.user_id}>{user.name}</option>)}
              </select>
              {!reviewers.length ? <small>Add reviewers in Settings before assigning them.</small> : null}
            </label>
          </details>
        </div>
        <div className="drawer-footer">
          <button onClick={onClose} type="button">Cancel</button>
          <button className="primary" disabled={busy || !canCreateClient(firm, clientForm, teamForm)} onClick={() => void onCreateClient().then((created) => { if (created) onClose(); })} type="button">Create engagement</button>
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
