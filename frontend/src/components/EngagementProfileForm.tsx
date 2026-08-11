import { useState, useEffect } from "react";
import type { EngagementState, EngagementStateUpdatePayload } from "../api/types";
import { Field } from "./Primitives";
import { Save } from "lucide-react";

interface EngagementProfileFormProps {
  state: EngagementState | null;
  onUpdateState: (payload: EngagementStateUpdatePayload) => Promise<boolean | void>;
  busy: boolean;
  canPrepare: boolean;
}

export function EngagementProfileForm({ state, onUpdateState, busy, canPrepare }: EngagementProfileFormProps) {
  const msme = state?.entity.msme_determination || {};
  const ops = state?.entity.preparation_profile?.operations || {};
  const ownership = state?.entity.preparation_profile?.ownership || {};
  const [saveMessage, setSaveMessage] = useState("");
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    is_msme: Boolean(msme.is_msme),
    as18_as28_exempt: Boolean(msme.as18_as28_exempt),
    as22_deferred_tax_exemption_availed: Boolean(msme.as22_deferred_tax_availed),
    sells_goods: Boolean(ops.sells_goods),
    provides_services: Boolean(ops.provides_services),
    has_inventory: Boolean(ops.has_inventory),
    manufactures_goods: Boolean(ops.manufactures_goods),
    cash_flow_included: Boolean(state?.entity.cash_flow_included),
    cash_flow_decline_reason: state?.entity.cash_flow_decline_reason || "",
    rounding_basis: state?.entity.rounding_basis || "FULL_RUPEES",
    has_current_accounts: Boolean(ownership.has_current_accounts),
  });

  useEffect(() => {
    setForm({
      is_msme: Boolean(msme.is_msme),
      as18_as28_exempt: Boolean(msme.as18_as28_exempt),
      as22_deferred_tax_exemption_availed: Boolean(msme.as22_deferred_tax_availed),
      sells_goods: Boolean(ops.sells_goods),
      provides_services: Boolean(ops.provides_services),
      has_inventory: Boolean(ops.has_inventory),
      manufactures_goods: Boolean(ops.manufactures_goods),
      cash_flow_included: Boolean(state?.entity.cash_flow_included),
      cash_flow_decline_reason: state?.entity.cash_flow_decline_reason || "",
      rounding_basis: state?.entity.rounding_basis || "FULL_RUPEES",
      has_current_accounts: Boolean(ownership.has_current_accounts),
    });
  }, [state]);

  useEffect(() => setSaveMessage(""), [state?.meta.engagement_id]);

  const handleSave = async () => {
    setSaving(true);
    setSaveMessage("");
    const saved = await onUpdateState({
      is_msme: form.is_msme,
      as18_as28_exempt: form.as18_as28_exempt,
      as22_deferred_tax_exemption_availed: form.as22_deferred_tax_exemption_availed,
      cash_flow_included: form.cash_flow_included,
      cash_flow_decline_reason: form.cash_flow_decline_reason,
      rounding_basis: form.rounding_basis,
      preparation_profile: {
        ownership: {
          has_current_accounts: form.has_current_accounts,
        },
        operations: {
          sells_goods: form.sells_goods,
          provides_services: form.provides_services,
          has_inventory: form.has_inventory,
          manufactures_goods: form.manufactures_goods,
        },
      },
    });
    setSaving(false);
    if (saved !== false) setSaveMessage("Entity facts saved and note applicability recalculated.");
  };

  const setField = (key: keyof typeof form, val: boolean | string) => {
    setForm((f) => ({ ...f, [key]: val }));
    setSaveMessage("");
  };

  return (
    <section className="panel" id="engagement-profile" tabIndex={-1}>
      <div className="ud-status-header" style={{ marginBottom: 16 }}>
        <div>
          <h3>Entity facts that control the notes</h3>
          <p className="muted">Answer these once. Lexical uses them to show applicable notes and required disclosures.</p>
        </div>
      </div>
      <fieldset className="role-fieldset" disabled={!canPrepare}>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24, marginBottom: 16 }}>
        <div>
          <h4 style={{ marginBottom: 8, fontSize: "0.9rem" }}>Entity Classification</h4>
          <label className="check-row">
            <input type="checkbox" checked={form.is_msme} onChange={(e: { target: { checked: boolean } }) => setField("is_msme", e.target.checked)} />
            Is MSME (Micro, Small, or Medium Enterprise)
          </label>
          <label className="check-row">
            <input type="checkbox" checked={form.as18_as28_exempt} onChange={(e: { target: { checked: boolean } }) => setField("as18_as28_exempt", e.target.checked)} />
            Avail AS 18 & AS 28 exemptions
          </label>
          <label className="check-row">
            <input type="checkbox" checked={form.as22_deferred_tax_exemption_availed} onChange={(e: { target: { checked: boolean } }) => setField("as22_deferred_tax_exemption_availed", e.target.checked)} />
            Avail AS 22 deferred tax exemption
          </label>
        </div>

        <div>
          <h4 style={{ marginBottom: 8, fontSize: "0.9rem" }}>Operations</h4>
          <label className="check-row">
            <input type="checkbox" checked={form.sells_goods} onChange={(e: { target: { checked: boolean } }) => setField("sells_goods", e.target.checked)} />
            Sells goods
          </label>
          <label className="check-row">
            <input type="checkbox" checked={form.provides_services} onChange={(e: { target: { checked: boolean } }) => setField("provides_services", e.target.checked)} />
            Provides services
          </label>
          <label className="check-row">
            <input type="checkbox" checked={form.has_inventory} onChange={(e: { target: { checked: boolean } }) => setField("has_inventory", e.target.checked)} />
            Has inventory
          </label>
          <label className="check-row">
            <input type="checkbox" checked={form.manufactures_goods} onChange={(e: { target: { checked: boolean } }) => setField("manufactures_goods", e.target.checked)} />
            Manufactures goods
          </label>
        </div>
      </div>

      <div style={{ marginBottom: 16, maxWidth: 600 }}>
        <h4 style={{ marginBottom: 8, fontSize: "0.9rem" }}>Presentation</h4>
        <div className="field-grid">
          <label className="field"><span>Rounding basis</span><select value={form.rounding_basis} onChange={(event: { target: { value: string } }) => setField("rounding_basis", event.target.value)}><option value="FULL_RUPEES">Full rupees</option><option value="HUNDREDS">Hundreds</option><option value="THOUSANDS">Thousands</option><option value="LAKHS">Lakhs</option><option value="MILLIONS">Millions</option><option value="CRORES">Crores</option></select></label>
        </div>
        <p className="derived-fact"><strong>Ownership terminology:</strong> {ownershipModelLabel(String(ownership.model ?? "OWNERS"))} <span>Derived from the selected constitution: {state?.entity.constitution ?? "not loaded"}.</span></p>
        {ownership.model === "PARTNERS" ? <label className="check-row"><input checked={form.has_current_accounts} onChange={(event: { target: { checked: boolean } }) => setField("has_current_accounts", event.target.checked)} type="checkbox" />The partners maintain separate current accounts</label> : null}
      </div>

      <div style={{ marginBottom: 16, maxWidth: 600 }}>
        <h4 style={{ marginBottom: 8, fontSize: "0.9rem" }}>Cash Flow Statement</h4>
        {form.is_msme ? (
          <p className="muted" style={{ margin: 0, fontSize: "0.85rem" }}>MSME entities are exempt from preparing a cash flow statement.</p>
        ) : (
          <>
            <label className="check-row">
              <input checked={form.cash_flow_included} onChange={(event: { target: { checked: boolean } }) => setField("cash_flow_included", event.target.checked)} type="checkbox" />
              Include a cash flow statement
            </label>
            {!form.cash_flow_included ? (
              <Field
                label="Reason for not preparing cash flow"
                value={form.cash_flow_decline_reason}
                onChange={(val) => setField("cash_flow_decline_reason", val)}
              />
            ) : null}
          </>
        )}
      </div>

      <div>
        <button type="button" className="primary" onClick={() => void handleSave()} disabled={busy || saving || !canPrepare}>
          <Save size={16} /> {saving ? "Saving entity facts" : "Save entity facts"}
        </button>
        {saveMessage ? <span className="inline-save-confirmation" role="status"><Save aria-hidden="true" size={14} />{saveMessage}</span> : null}
      </div>
      </fieldset>
    </section>
  );
}

function ownershipModelLabel(model: string) {
  return ({ PROPRIETOR: "Proprietor", PARTNERS: "Partners", KARTA: "Karta", TRUSTEES: "Trustees", MEMBERS: "Members", OWNERS: "Owners" } as Record<string, string>)[model] ?? "Owners";
}
