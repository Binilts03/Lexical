import { useState, useEffect } from "react";
import type { EngagementState } from "../api/types";
import { Field } from "./Primitives";
import { Save } from "lucide-react";

interface EngagementProfileFormProps {
  state: EngagementState | null;
  onUpdateState: (payload: Record<string, unknown>) => Promise<void>;
  busy: boolean;
}

export function EngagementProfileForm({ state, onUpdateState, busy }: EngagementProfileFormProps) {
  const msme = state?.entity.msme_determination || {};
  const ops = state?.entity.preparation_profile?.operations || {};

  const [form, setForm] = useState({
    is_msme: Boolean(msme.is_msme),
    as18_as28_exempt: Boolean(msme.as18_as28_exempt),
    as22_deferred_tax_exemption_availed: Boolean(msme.as22_deferred_tax_availed),
    sells_goods: Boolean(ops.sells_goods),
    provides_services: Boolean(ops.provides_services),
    has_inventory: Boolean(ops.has_inventory),
    trades_goods: Boolean(ops.trades_goods),
    manufactures_goods: Boolean(ops.manufactures_goods),
    cash_flow_included: Boolean(state?.entity.cash_flow_included),
    cash_flow_decline_reason: state?.entity.cash_flow_decline_reason || "",
  });

  useEffect(() => {
    setForm({
      is_msme: Boolean(msme.is_msme),
      as18_as28_exempt: Boolean(msme.as18_as28_exempt),
      as22_deferred_tax_exemption_availed: Boolean(msme.as22_deferred_tax_availed),
      sells_goods: Boolean(ops.sells_goods),
      provides_services: Boolean(ops.provides_services),
      has_inventory: Boolean(ops.has_inventory),
      trades_goods: Boolean(ops.trades_goods),
      manufactures_goods: Boolean(ops.manufactures_goods),
      cash_flow_included: Boolean(state?.entity.cash_flow_included),
      cash_flow_decline_reason: state?.entity.cash_flow_decline_reason || "",
    });
  }, [state]);

  const handleSave = () => {
    onUpdateState({
      is_msme: form.is_msme,
      as18_as28_exempt: form.as18_as28_exempt,
      as22_deferred_tax_exemption_availed: form.as22_deferred_tax_exemption_availed,
      cash_flow_decline_reason: form.cash_flow_decline_reason,
      preparation_profile: {
        operations: {
          sells_goods: form.sells_goods,
          provides_services: form.provides_services,
          has_inventory: form.has_inventory,
          trades_goods: form.trades_goods,
          manufactures_goods: form.manufactures_goods,
        },
      },
    });
  };

  const setField = (key: keyof typeof form, val: boolean | string) => {
    setForm((f) => ({ ...f, [key]: val }));
  };

  return (
    <section className="panel">
      <div className="ud-status-header" style={{ marginBottom: 16 }}>
        <h3>Engagement Profile & Settings</h3>
      </div>
      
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
            <input type="checkbox" checked={form.trades_goods} onChange={(e: { target: { checked: boolean } }) => setField("trades_goods", e.target.checked)} />
            Trades goods
          </label>
          <label className="check-row">
            <input type="checkbox" checked={form.manufactures_goods} onChange={(e: { target: { checked: boolean } }) => setField("manufactures_goods", e.target.checked)} />
            Manufactures goods
          </label>
        </div>
      </div>

      <div style={{ marginBottom: 16, maxWidth: 600 }}>
        <h4 style={{ marginBottom: 8, fontSize: "0.9rem" }}>Cash Flow Statement</h4>
        {form.is_msme ? (
          <p className="muted" style={{ margin: 0, fontSize: "0.85rem" }}>MSME entities are exempt from preparing a cash flow statement.</p>
        ) : (
          <Field 
            label="Reason for not preparing Cash Flow (if skipped)" 
            value={form.cash_flow_decline_reason} 
            onChange={(val) => setField("cash_flow_decline_reason", val)} 
          />
        )}
      </div>

      <div>
        <button type="button" className="primary" onClick={handleSave} disabled={busy}>
          <Save size={16} /> Save Profile Settings
        </button>
      </div>
    </section>
  );
}
