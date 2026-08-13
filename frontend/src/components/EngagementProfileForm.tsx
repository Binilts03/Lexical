import { useEffect, useState } from "react";
import { Save } from "lucide-react";
import type { EngagementState, EngagementStateUpdatePayload } from "../api/types";
import { Field } from "./Primitives";

interface EngagementProfileFormProps {
  state: EngagementState | null;
  onUpdateState: (payload: EngagementStateUpdatePayload) => Promise<boolean | void>;
  busy: boolean;
  canPrepare: boolean;
}

type Answer = "" | "yes" | "no";

export function EngagementProfileForm({ state, onUpdateState, busy, canPrepare }: EngagementProfileFormProps) {
  const [saveMessage, setSaveMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState(() => formFromState(state));
  const determination = state?.entity.msme_determination ?? {};
  const ownership = state?.entity.preparation_profile?.ownership ?? {};
  const msmeDetermined = determination.determined === true;
  const isMsme = msmeDetermined && determination.is_msme === true;
  const usesPartnerAccounts = ownership.model === "PARTNERS";

  useEffect(() => setForm(formFromState(state)), [state]);
  useEffect(() => setSaveMessage(""), [state?.meta.engagement_id]);

  const setField = (key: keyof typeof form, value: Answer | boolean | string) => {
    setForm((current) => ({ ...current, [key]: value }));
    setSaveMessage("");
  };

  const handleSave = async () => {
    setSaving(true);
    setSaveMessage("");
    const operations = optionalAnswers({
      sells_goods: form.sells_goods,
      provides_services: form.provides_services,
      has_inventory: form.has_inventory,
      manufactures_goods: form.manufactures_goods,
    });
    const payload: EngagementStateUpdatePayload = {
      rounding_basis: form.rounding_basis,
      preparation_profile: {
        operations,
        ownership: usesPartnerAccounts && form.has_current_accounts
          ? { has_current_accounts: form.has_current_accounts === "yes" }
          : {},
      },
    };
    if (criteriaComplete(form)) {
      payload.msme_criteria = {
        securities_not_listed: form.securities_not_listed === "yes",
        not_bank_fi_insurance: form.not_bank_fi_insurance === "yes",
        turnover_crore: Number(form.turnover_crore),
        borrowings_crore: Number(form.borrowings_crore),
        not_holding_subsidiary_of_non_msme:
          form.not_holding_subsidiary_of_non_msme === "yes",
      };
    }
    if (msmeDetermined) {
      payload.as22_deferred_tax_exemption_availed = isMsme
        ? form.as22_deferred_tax_exemption_availed
        : false;
      payload.cash_flow_included = form.cash_flow_included;
      payload.cash_flow_decline_reason = form.cash_flow_decline_reason;
    }
    const saved = await onUpdateState(payload);
    setSaving(false);
    if (saved !== false) setSaveMessage("Entity facts saved and note applicability recalculated.");
  };

  return (
    <section className="panel" id="engagement-profile" tabIndex={-1}>
      <div className="ud-status-header" style={{ marginBottom: 16 }}>
        <div>
          <h3>Entity facts that control the notes</h3>
          <p className="muted">Confirm only facts Lexical cannot derive from the client and source data.</p>
        </div>
      </div>
      <fieldset className="role-fieldset" disabled={!canPrepare}>
        <div className="entity-facts-grid">
          <details open={!msmeDetermined}>
            <summary><strong>Accounting standards applicability</strong></summary>
            <p className="muted">Answer the five ICAI criteria. Lexical determines MSME status and AS 18/AS 28 applicability.</p>
            <AnswerSelect label="Securities are not listed or being listed" value={form.securities_not_listed} onChange={(value) => setField("securities_not_listed", value)} />
            <AnswerSelect label="Entity is not a bank, financial institution, or insurer" value={form.not_bank_fi_insurance} onChange={(value) => setField("not_bank_fi_insurance", value)} />
            <label className="field"><span>Prior-period turnover (₹ crore)</span><input min="0" onChange={(event: { target: { value: string } }) => setField("turnover_crore", event.target.value)} type="number" value={form.turnover_crore} /></label>
            <label className="field"><span>Maximum prior-period borrowings (₹ crore)</span><input min="0" onChange={(event: { target: { value: string } }) => setField("borrowings_crore", event.target.value)} type="number" value={form.borrowings_crore} /></label>
            <AnswerSelect label="Entity is not a holding/subsidiary of a non-MSME" value={form.not_holding_subsidiary_of_non_msme} onChange={(value) => setField("not_holding_subsidiary_of_non_msme", value)} />
            <p className="derived-fact"><strong>Calculated classification:</strong> {msmeDetermined ? (isMsme ? "MSME" : "Large entity") : "Complete all five criteria"}</p>
            {isMsme ? <label className="check-row"><input checked={form.as22_deferred_tax_exemption_availed} onChange={(event: { target: { checked: boolean } }) => setField("as22_deferred_tax_exemption_availed", event.target.checked)} type="checkbox" />Avail the AS 22 deferred-tax relaxation</label> : null}
          </details>

          <details open={(state?.entity.preparation_profile?.required_questions?.length ?? 0) > 0}>
            <summary><strong>Operations</strong></summary>
            <p className="muted">Leave an answer unresolved until it is confirmed; unanswered facts are not treated as “No”.</p>
            <AnswerSelect label="Sells goods" value={form.sells_goods} onChange={(value) => setField("sells_goods", value)} />
            <AnswerSelect label="Provides services" value={form.provides_services} onChange={(value) => setField("provides_services", value)} />
            <AnswerSelect label="Has inventory" value={form.has_inventory} onChange={(value) => setField("has_inventory", value)} />
            <AnswerSelect label="Manufactures goods" value={form.manufactures_goods} onChange={(value) => setField("manufactures_goods", value)} />
            {usesPartnerAccounts ? <AnswerSelect label="Partners maintain separate current accounts" value={form.has_current_accounts} onChange={(value) => setField("has_current_accounts", value)} /> : null}
          </details>
        </div>

        <div style={{ marginBottom: 16, maxWidth: 600 }}>
          <h4 style={{ marginBottom: 8, fontSize: "0.9rem" }}>Presentation</h4>
          <label className="field"><span>Rounding basis</span><select value={form.rounding_basis} onChange={(event: { target: { value: string } }) => setField("rounding_basis", event.target.value)}><option value="FULL_RUPEES">Full rupees</option><option value="HUNDREDS">Hundreds</option><option value="THOUSANDS">Thousands</option><option value="LAKHS">Lakhs</option><option value="MILLIONS">Millions</option><option value="CRORES">Crores</option></select></label>
          <p className="derived-fact"><strong>Ownership terminology:</strong> {ownershipModelLabel(String(ownership.model ?? "OWNERS"))} <span>Derived from {state?.entity.constitution ?? "the client constitution"}.</span></p>
        </div>

        <div style={{ marginBottom: 16, maxWidth: 600 }}>
          <h4 style={{ marginBottom: 8, fontSize: "0.9rem" }}>Cash Flow Statement</h4>
          {!msmeDetermined ? <p className="muted">Complete the applicability criteria first.</p> : isMsme ? <p className="muted">MSME entities may elect to include a cash flow statement.</p> : <>
            <label className="check-row"><input checked={form.cash_flow_included} onChange={(event: { target: { checked: boolean } }) => setField("cash_flow_included", event.target.checked)} type="checkbox" />Include a cash flow statement</label>
            {!form.cash_flow_included ? <Field label="Reason for not preparing cash flow" value={form.cash_flow_decline_reason} onChange={(value) => setField("cash_flow_decline_reason", value)} /> : null}
          </>}
        </div>

        <button type="button" className="primary" onClick={() => void handleSave()} disabled={busy || saving || !canPrepare}><Save size={16} /> {saving ? "Saving entity facts" : "Save entity facts"}</button>
        {saveMessage ? <span className="inline-save-confirmation" role="status"><Save aria-hidden="true" size={14} />{saveMessage}</span> : null}
      </fieldset>
    </section>
  );
}

function AnswerSelect({ label, onChange, value }: { label: string; onChange: (value: Answer) => void; value: Answer }) {
  return <label className="field"><span>{label}</span><select aria-label={label} onChange={(event: { target: { value: string } }) => onChange(event.target.value as Answer)} value={value}><option value="">Not answered</option><option value="yes">Yes</option><option value="no">No</option></select></label>;
}

function formFromState(state: EngagementState | null) {
  const determination = state?.entity.msme_determination ?? {};
  const criteria = (determination.criteria_answers ?? {}) as Record<string, unknown>;
  const operations = state?.entity.preparation_profile?.operations ?? {};
  const ownership = state?.entity.preparation_profile?.ownership ?? {};
  return {
    securities_not_listed: answer(criteria.securities_not_listed),
    not_bank_fi_insurance: answer(criteria.not_bank_fi_insurance),
    turnover_crore: numericAnswer(criteria.turnover_crore),
    borrowings_crore: numericAnswer(criteria.borrowings_crore),
    not_holding_subsidiary_of_non_msme: answer(criteria.not_holding_subsidiary_of_non_msme),
    as22_deferred_tax_exemption_availed: determination.as22_deferred_tax_availed === true,
    sells_goods: answer(operations.sells_goods),
    provides_services: answer(operations.provides_services),
    has_inventory: answer(operations.has_inventory),
    manufactures_goods: answer(operations.manufactures_goods),
    has_current_accounts: answer(ownership.has_current_accounts),
    cash_flow_included: state?.entity.cash_flow_included === true,
    cash_flow_decline_reason: state?.entity.cash_flow_decline_reason ?? "",
    rounding_basis: state?.entity.rounding_basis ?? "FULL_RUPEES",
  };
}

function answer(value: unknown): Answer {
  return value === true ? "yes" : value === false ? "no" : "";
}

function numericAnswer(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value) ? String(value) : "";
}

function optionalAnswers(values: Record<string, Answer>): Record<string, boolean> {
  return Object.fromEntries(Object.entries(values).filter(([, value]) => value).map(([key, value]) => [key, value === "yes"]));
}

function criteriaComplete(form: ReturnType<typeof formFromState>): boolean {
  return Boolean(form.securities_not_listed && form.not_bank_fi_insurance && form.turnover_crore !== "" && Number(form.turnover_crore) >= 0 && form.borrowings_crore !== "" && Number(form.borrowings_crore) >= 0 && form.not_holding_subsidiary_of_non_msme);
}

function ownershipModelLabel(model: string) {
  return ({ PROPRIETOR: "Proprietor", PARTNERS: "Partners", KARTA: "Karta", TRUSTEES: "Trustees", MEMBERS: "Members", OWNERS: "Owners" } as Record<string, string>)[model] ?? "Owners";
}
