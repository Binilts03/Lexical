import { useState } from "react";
import { Field } from "./Primitives";
import { humanize } from "../workflow/format";
import type {
  AmountRow,
  BorrowingRow,
  ContingentLiabilitiesDetails,
  CwipBlock,
  DeferredTaxRow,
  DeferredTaxSchedule,
  DeferredTaxSection,
  EventRow,
  EventsAfterReportingPeriod,
  InventoryBreakup,
  MsmedDetails,
  Note3Account,
  Note3Partner,
  PpeBlock,
  PpeSchedule,
  ReceivableAgeing,
  RelatedParty,
  RelatedPartyDetails,
  RelatedPartyTransaction,
  SegmentInformation,
  SegmentRow,
  StructuredSchedule,
} from "../workflow/notes";

interface ScheduleEditorProps {
  noteKey: string;
  schedule: StructuredSchedule | undefined;
  onChange: (schedule: StructuredSchedule) => void;
}

export function ScheduleEditor({ noteKey, schedule, onChange }: ScheduleEditorProps) {
  if (!schedule) return null;
  const base = schedule as Record<string, unknown>;
  switch (noteKey) {
    case "note_3":
      return <Note3Editor schedule={base} onChange={onChange} />;
    case "note_5":
      return <Note5Editor schedule={base} onChange={onChange} />;
    case "note_6":
      return <Note6Editor schedule={base} onChange={onChange} />;
    case "note_9":
      return <Note9Editor schedule={base} onChange={onChange} />;
    case "note_11":
      return <Note11Editor schedule={base} onChange={onChange} />;
    case "note_15":
      return <Note15Editor schedule={base} onChange={onChange} />;
    case "note_16":
      return <Note16Editor schedule={base} onChange={onChange} />;
    case "note_27":
      return <Note27Editor schedule={base} onChange={onChange} />;
    case "note_28":
      return <Note28Editor schedule={base} onChange={onChange} />;
    case "note_29":
      return <Note29Editor schedule={base} onChange={onChange} />;
    case "note_30":
      return <Note30Editor schedule={base} onChange={onChange} />;
    default:
      return null;
  }
}

function Note3Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { note_3a, note_3b } = schedule as { note_3a?: Note3Account; note_3b?: Note3Account };
  const [active, setActive] = useState<"3a" | "3b">("3a");
  const account = active === "3a" ? note_3a : note_3b;

  function updateAccount(next: Note3Account) {
    onChange({ ...schedule, [active === "3a" ? "note_3a" : "note_3b"]: next });
  }

  function updatePartner(index: number, patch: Partial<Note3Partner>) {
    const partners = [...(account?.partners ?? [])];
    partners[index] = { ...partners[index], ...patch };
    updateAccount({ ...account, partners } as Note3Account);
  }

  function addPartner() {
    updateAccount({ ...account, partners: [...(account?.partners ?? []), { name: "" }] } as Note3Account);
  }

  function removePartner(index: number) {
    const partners = [...(account?.partners ?? [])];
    partners.splice(index, 1);
    updateAccount({ ...account, partners } as Note3Account);
  }

  const partnerFields: Array<{ key: keyof Note3Partner; label: string; prior?: boolean }> = [
    { key: "name", label: "Partner / proprietor name" },
    { key: "profit_share_pct", label: "Profit share %" },
    { key: "opening_balance", label: "Opening balance (CY)" },
    { key: "capital_introduced", label: "Capital introduced (CY)" },
    { key: "remuneration", label: "Remuneration (CY)" },
    { key: "interest", label: "Interest (CY)" },
    { key: "withdrawals", label: "Drawings / withdrawals (CY)" },
    { key: "share_of_profit_loss", label: "Share of profit / loss (CY)" },
    { key: "closing_balance", label: "Closing balance (CY)" },
    { key: "py_opening_balance", label: "Opening balance (PY)", prior: true },
    { key: "py_capital_introduced", label: "Capital introduced (PY)", prior: true },
    { key: "py_remuneration", label: "Remuneration (PY)", prior: true },
    { key: "py_interest", label: "Interest (PY)", prior: true },
    { key: "py_withdrawals", label: "Drawings / withdrawals (PY)", prior: true },
    { key: "py_share_of_profit_loss", label: "Share of profit / loss (PY)", prior: true },
    { key: "py_closing_balance", label: "Closing balance (PY)", prior: true },
  ];

  return (
    <div className="schedule-editor">
      <div className="action-row" style={{ marginBottom: 12 }}>
        <button className={active === "3a" ? "primary" : undefined} onClick={() => setActive("3a")} type="button">Partners / proprietors (3a)</button>
        <button className={active === "3b" ? "primary" : undefined} onClick={() => setActive("3b")} type="button">Partnership firms (3b)</button>
      </div>
      <p className="muted">{active === "3a" ? "Capital movement for each partner / proprietor." : "Details of partners that are firms."}</p>
      {(account?.partners ?? []).map((partner, index) => (
        <div key={index} className="panel" style={{ marginBottom: 12 }}>
          <div className="action-row" style={{ justifyContent: "space-between" }}>
            <strong>Partner {index + 1}</strong>
            <button className="icon-button" onClick={() => removePartner(index)} type="button" title="Remove partner">×</button>
          </div>
          <div className="field-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))", gap: 12 }}>
            {partnerFields.map(({ key, label }) => (
              <Field
                key={key}
                label={label}
                type={key === "name" ? "text" : "number"}
                value={text(partner[key])}
                onChange={(value) => updatePartner(index, { [key]: value })}
              />
            ))}
          </div>
        </div>
      ))}
      <button onClick={addPartner} type="button">+ Add partner</button>
    </div>
  );
}

function Note5Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { borrowings = [] } = schedule as { borrowings?: BorrowingRow[] };

  function update(index: number, patch: Partial<BorrowingRow>) {
    const next = [...borrowings];
    next[index] = { ...next[index], ...patch };
    onChange({ ...schedule, borrowings: next });
  }

  function add() {
    onChange({ ...schedule, borrowings: [...borrowings, { lender_name: "", classification: "long_term", security_status: "secured", amount_cy: "" }] });
  }

  function remove(index: number) {
    const next = [...borrowings];
    next.splice(index, 1);
    onChange({ ...schedule, borrowings: next });
  }

  return (
    <div className="schedule-editor">
      <p className="muted">Provide each borrowing / loan separately.</p>
      {borrowings.map((row, index) => (
        <div key={index} className="panel" style={{ marginBottom: 12 }}>
          <div className="action-row" style={{ justifyContent: "space-between" }}>
            <strong>Borrowing {index + 1}</strong>
            <button className="icon-button" onClick={() => remove(index)} type="button" title="Remove borrowing">×</button>
          </div>
          <div className="field-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))", gap: 12 }}>
            <Field label="Lender name" value={row.lender_name} onChange={(value) => update(index, { lender_name: value })} />
            <SelectField label="Classification" value={row.classification} options={[["long_term", "Long-term"], ["short_term", "Short-term"]]} onChange={(value) => update(index, { classification: value as BorrowingRow["classification"] })} />
            <SelectField label="Security status" value={row.security_status} options={[["secured", "Secured"], ["unsecured", "Unsecured"]]} onChange={(value) => update(index, { security_status: value as BorrowingRow["security_status"] })} />
            <Field label="Borrowing kind" value={row.borrowing_kind ?? ""} onChange={(value) => update(index, { borrowing_kind: value })} />
            <Field label="Lender type" value={row.lender_type ?? ""} onChange={(value) => update(index, { lender_type: value })} />
            <Field label="Amount current year" type="number" value={text(row.amount_cy)} onChange={(value) => update(index, { amount_cy: value })} />
            <Field label="Amount previous year" type="number" value={text(row.amount_py)} onChange={(value) => update(index, { amount_py: value })} />
            <Field label="Security terms" value={row.security_terms ?? ""} onChange={(value) => update(index, { security_terms: value })} />
            <Field label="Repayment terms" value={row.repayment_terms ?? ""} onChange={(value) => update(index, { repayment_terms: value })} />
            <Field label="Guaranteed by owners" type="number" value={text(row.guaranteed_by_owners_amount)} onChange={(value) => update(index, { guaranteed_by_owners_amount: value })} />
            <Field label="Current maturity (CY)" type="number" value={text(row.current_maturity_amount_cy)} onChange={(value) => update(index, { current_maturity_amount_cy: value })} />
          </div>
        </div>
      ))}
      <button onClick={add} type="button">+ Add borrowing</button>
    </div>
  );
}

function Note6Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { deferred_tax_schedule = { assets: {}, liabilities: {} } } = schedule as { deferred_tax_schedule?: DeferredTaxSchedule };

  function updateSection(side: "assets" | "liabilities", section: DeferredTaxSection) {
    onChange({ ...schedule, deferred_tax_schedule: { ...deferred_tax_schedule, [side]: section } });
  }

  const assetCategories = ["expenses_allowable_on_payment", "provision_for_doubtful_debts", "depreciation_timing_difference", "others"];
  const liabilityCategories = ["depreciation_timing_difference", "others"];

  return (
    <div className="schedule-editor">
      <div className="panel" style={{ marginBottom: 12 }}>
        <strong>Deferred tax assets</strong>
        <DeferredTaxSectionEditor section={deferred_tax_schedule.assets ?? {}} categories={assetCategories} onChange={(section) => updateSection("assets", section)} />
      </div>
      <div className="panel" style={{ marginBottom: 12 }}>
        <strong>Deferred tax liabilities</strong>
        <DeferredTaxSectionEditor section={deferred_tax_schedule.liabilities ?? {}} categories={liabilityCategories} onChange={(section) => updateSection("liabilities", section)} />
      </div>
    </div>
  );
}

function DeferredTaxSectionEditor({ section, categories, onChange }: { section: DeferredTaxSection; categories: string[]; onChange: (section: DeferredTaxSection) => void }) {
  function update(category: string, row: DeferredTaxRow) {
    onChange({ ...section, [category]: row });
  }

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Category</th>
            <th>Opening (CY)</th>
            <th>Charge / benefit (CY)</th>
            <th>Closing (CY)</th>
          </tr>
        </thead>
        <tbody>
          {categories.map((category) => {
            const row = section[category] ?? {};
            return (
              <tr key={category}>
                <td>{humanize(category)}</td>
                <td><input type="number" value={text(row.opening_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(category, { ...row, opening_cy: e.target.value })} /></td>
                <td><input type="number" value={text(row.charge_benefit_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(category, { ...row, charge_benefit_cy: e.target.value })} /></td>
                <td><input type="number" value={text(row.closing_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(category, { ...row, closing_cy: e.target.value })} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Note9Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { msmed_details = { no_amounts_due: true } } = schedule as { msmed_details?: MsmedDetails };

  function update(patch: Partial<MsmedDetails>) {
    onChange({ ...schedule, msmed_details: { ...msmed_details, ...patch } });
  }

  return (
    <div className="schedule-editor">
      <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
        <input type="checkbox" checked={Boolean(msmed_details.no_amounts_due)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update({ no_amounts_due: e.target.checked })} />
        <span>No amounts due to MSMEs beyond the appointed day</span>
      </label>
      {!msmed_details.no_amounts_due && (
        <div className="field-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 12, marginTop: 12 }}>
          <Field label="Principal outstanding" type="number" value={text(msmed_details.principal_outstanding)} onChange={(value) => update({ principal_outstanding: value })} />
          <Field label="Interest outstanding" type="number" value={text(msmed_details.interest_outstanding)} onChange={(value) => update({ interest_outstanding: value })} />
          <Field label="Interest paid" type="number" value={text(msmed_details.interest_paid)} onChange={(value) => update({ interest_paid: value })} />
          <Field label="Payments beyond appointed day" type="number" value={text(msmed_details.payments_beyond_appointed_day)} onChange={(value) => update({ payments_beyond_appointed_day: value })} />
          <Field label="Interest accrued unpaid" type="number" value={text(msmed_details.interest_accrued_unpaid)} onChange={(value) => update({ interest_accrued_unpaid: value })} />
          <Field label="Further interest due" type="number" value={text(msmed_details.further_interest_due)} onChange={(value) => update({ further_interest_due: value })} />
        </div>
      )}
    </div>
  );
}

function Note11Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { tangible_assets = {}, intangible_assets = {}, cwip = {}, intangible_assets_under_development = {} } = schedule as {
    tangible_assets?: PpeSchedule;
    intangible_assets?: PpeSchedule;
    cwip?: CwipBlock;
    intangible_assets_under_development?: CwipBlock;
  };
  const [tab, setTab] = useState<"tangible" | "intangible" | "cwip" | "iad">("tangible");

  function updateBlock(name: string, block: PpeBlock, side: "tangible_assets" | "intangible_assets") {
    const section = (schedule[side] as Record<string, PpeBlock> | undefined) ?? {};
    const next = { ...schedule, [side]: { ...section, [name]: block } };
    onChange(next);
  }

  function removeBlock(name: string, side: "tangible_assets" | "intangible_assets") {
    const section = { ...(schedule[side] as PpeSchedule ?? {}) };
    delete section[name];
    onChange({ ...schedule, [side]: section });
  }

  function updateCwip(key: "cwip" | "intangible_assets_under_development", block: CwipBlock) {
    onChange({ ...schedule, [key]: block });
  }

  return (
    <div className="schedule-editor">
      <div className="action-row" style={{ marginBottom: 12 }}>
        <button className={tab === "tangible" ? "primary" : undefined} onClick={() => setTab("tangible")} type="button">Tangible assets</button>
        <button className={tab === "intangible" ? "primary" : undefined} onClick={() => setTab("intangible")} type="button">Intangible assets</button>
        <button className={tab === "cwip" ? "primary" : undefined} onClick={() => setTab("cwip")} type="button">CWIP</button>
        <button className={tab === "iad" ? "primary" : undefined} onClick={() => setTab("iad")} type="button">Intangibles under dev.</button>
      </div>
      {tab === "tangible" && (
        <PpeSectionEditor section={tangible_assets} onChange={(section) => onChange({ ...schedule, tangible_assets: section })} />
      )}
      {tab === "intangible" && (
        <PpeSectionEditor section={intangible_assets} onChange={(section) => onChange({ ...schedule, intangible_assets: section })} />
      )}
      {tab === "cwip" && (
        <CwipEditor block={cwip} onChange={(block) => updateCwip("cwip", block)} />
      )}
      {tab === "iad" && (
        <CwipEditor block={intangible_assets_under_development} onChange={(block) => updateCwip("intangible_assets_under_development", block)} />
      )}
    </div>
  );
}

function PpeSectionEditor({ section, onChange }: { section: PpeSchedule; onChange: (section: PpeSchedule) => void }) {
  function update(name: string, block: PpeBlock) {
    onChange({ ...section, [name]: block });
  }

  function add(name = "") {
    if (!name.trim() || name in section) return;
    onChange({ ...section, [name]: emptyPpeBlock() });
  }

  function remove(name: string) {
    const next = { ...section };
    delete next[name];
    onChange(next);
  }

  return (
    <div>
      {Object.entries(section).map(([name, block]) => (
        <div key={name} className="panel" style={{ marginBottom: 12 }}>
          <div className="action-row" style={{ justifyContent: "space-between" }}>
            <strong>{humanize(name)}</strong>
            <button className="icon-button" onClick={() => remove(name)} type="button" title="Remove block">×</button>
          </div>
          <div className="field-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))", gap: 12 }}>
            <Field label="Gross block opening CY" type="number" value={text(block.gross_block_opening_cy)} onChange={(value) => update(name, { ...block, gross_block_opening_cy: value })} />
            <Field label="Additions CY" type="number" value={text(block.gross_block_additions_cy)} onChange={(value) => update(name, { ...block, gross_block_additions_cy: value })} />
            <Field label="Deductions CY" type="number" value={text(block.gross_block_deductions_cy)} onChange={(value) => update(name, { ...block, gross_block_deductions_cy: value })} />
            <Field label="Depn opening CY" type="number" value={text(block.depn_opening_cy)} onChange={(value) => update(name, { ...block, depn_opening_cy: value })} />
            <Field label="Depn charge CY" type="number" value={text(block.depn_charge_cy)} onChange={(value) => update(name, { ...block, depn_charge_cy: value })} />
            <Field label="Depn deductions CY" type="number" value={text(block.depn_deductions_cy)} onChange={(value) => update(name, { ...block, depn_deductions_cy: value })} />
          </div>
        </div>
      ))}
      <AddNamedItem placeholder="New asset category (e.g. plant_and_equipment)" onAdd={add} />
    </div>
  );
}

function CwipEditor({ block, onChange }: { block: CwipBlock; onChange: (block: CwipBlock) => void }) {
  return (
    <div className="field-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))", gap: 12 }}>
      <Field label="Opening CY" type="number" value={text(block.opening_cy)} onChange={(value) => onChange({ ...block, opening_cy: value })} />
      <Field label="Additions CY" type="number" value={text(block.additions_cy)} onChange={(value) => onChange({ ...block, additions_cy: value })} />
      <Field label="Capitalized CY" type="number" value={text(block.capitalized_cy)} onChange={(value) => onChange({ ...block, capitalized_cy: value })} />
      <Field label="Closing CY" type="number" value={text(block.closing_cy)} onChange={(value) => onChange({ ...block, closing_cy: value })} />
    </div>
  );
}

function Note15Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { inventory_breakup = {} } = schedule as { inventory_breakup?: InventoryBreakup };
  const categories: Array<keyof InventoryBreakup> = ["raw_materials", "work_in_progress", "finished_goods", "stock_in_trade", "stores_and_spares", "loose_tools", "others"];

  function update(category: keyof InventoryBreakup, currentYear: string, previousYear: string) {
    onChange({
      ...schedule,
      inventory_breakup: {
        ...inventory_breakup,
        [category]: { current_year: currentYear, previous_year: previousYear || null },
      },
    });
  }

  return (
    <div className="schedule-editor">
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Category</th>
              <th>Current year</th>
              <th>Previous year</th>
            </tr>
          </thead>
          <tbody>
            {categories.map((category) => {
              const row = inventory_breakup[category] as { current_year?: number | string; previous_year?: number | string | null } | undefined;
              return (
                <tr key={category}>
                  <td>{humanize(category)}</td>
                  <td><input type="number" value={text(row?.current_year)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(category, e.target.value, text(row?.previous_year))} /></td>
                  <td><input type="number" value={text(row?.previous_year)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(category, text(row?.current_year), e.target.value)} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Note16Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { ageing = { not_due_over_six_months: {}, over_six_months: {} }, allowance_for_doubtful_receivables = "" } = schedule as {
    ageing?: ReceivableAgeing;
    allowance_for_doubtful_receivables?: number | string;
  };

  function updateSection(section: keyof ReceivableAgeing, column: keyof NonNullable<ReceivableAgeing[keyof ReceivableAgeing]>, value: string) {
    const bucket = { ...(ageing[section] ?? {}) } as Record<string, string>;
    bucket[column] = value;
    onChange({ ...schedule, ageing: { ...ageing, [section]: bucket } });
  }

  const sections: Array<{ key: keyof ReceivableAgeing; label: string }> = [
    { key: "not_due_over_six_months", label: "Not due / over six months" },
    { key: "over_six_months", label: "Over six months" },
  ];
  const columns: Array<{ key: keyof NonNullable<ReceivableAgeing["not_due_over_six_months"]>; label: string }> = [
    { key: "secured_considered_good", label: "Secured considered good" },
    { key: "unsecured_considered_good", label: "Unsecured considered good" },
    { key: "doubtful", label: "Doubtful" },
  ];

  return (
    <div className="schedule-editor">
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Ageing bucket</th>
              {columns.map((column) => <th key={column.key}>{column.label}</th>)}
            </tr>
          </thead>
          <tbody>
            {sections.map((section) => (
              <tr key={section.key}>
                <td>{section.label}</td>
                {columns.map((column) => (
                  <td key={column.key}>
                    <input
                      type="number"
                      value={text(ageing[section.key]?.[column.key])}
                      onChange={(e: React.ChangeEvent<HTMLInputElement>) => updateSection(section.key, column.key, e.target.value)}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div style={{ marginTop: 12, maxWidth: 280 }}>
        <Field label="Allowance for doubtful receivables" type="number" value={text(allowance_for_doubtful_receivables)} onChange={(value) => onChange({ ...schedule, allowance_for_doubtful_receivables: value })} />
      </div>
    </div>
  );
}

function Note27Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { contingent_liabilities_details = { applicable: false, no_items: true } } = schedule as { contingent_liabilities_details?: ContingentLiabilitiesDetails };

  function update(patch: Partial<ContingentLiabilitiesDetails>) {
    onChange({ ...schedule, contingent_liabilities_details: { ...contingent_liabilities_details, ...patch } });
  }

  return (
    <div className="schedule-editor">
      <DisclosureToggles applicable={contingent_liabilities_details.applicable ?? false} noItems={contingent_liabilities_details.no_items ?? true} onApplicable={(value) => update({ applicable: value })} onNoItems={(value) => update({ no_items: value })} />
      {contingent_liabilities_details.applicable && !contingent_liabilities_details.no_items && (
        <>
          <AmountRowTable label="Claims not acknowledged" rows={contingent_liabilities_details.claims_not_acknowledged ?? []} onChange={(rows) => update({ claims_not_acknowledged: rows })} />
          <AmountRowTable label="Guarantees given" rows={contingent_liabilities_details.guarantees_given ?? []} onChange={(rows) => update({ guarantees_given: rows })} />
          <AmountRowTable label="Other contingent liabilities" rows={contingent_liabilities_details.other_contingent_liabilities ?? []} onChange={(rows) => update({ other_contingent_liabilities: rows })} />
          <AmountRowTable label="Capital commitments" rows={contingent_liabilities_details.capital_commitments ?? []} onChange={(rows) => update({ capital_commitments: rows })} />
          <AmountRowTable label="Other commitments" rows={contingent_liabilities_details.other_commitments ?? []} onChange={(rows) => update({ other_commitments: rows })} />
        </>
      )}
    </div>
  );
}

function Note28Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { related_party_details = { applicable: false, no_transactions: true } } = schedule as { related_party_details?: RelatedPartyDetails };

  function update(patch: Partial<RelatedPartyDetails>) {
    onChange({ ...schedule, related_party_details: { ...related_party_details, ...patch } });
  }

  return (
    <div className="schedule-editor">
      <DisclosureToggles applicable={related_party_details.applicable ?? false} noItems={related_party_details.no_transactions ?? true} onApplicable={(value) => update({ applicable: value })} onNoItems={(value) => update({ no_transactions: value })} />
      {related_party_details.applicable && !related_party_details.no_transactions && (
        <>
          <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
            <input type="checkbox" checked={Boolean(related_party_details.as18_exempt)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update({ as18_exempt: e.target.checked })} />
            <span>AS-18 exemption applies</span>
          </label>
          {related_party_details.as18_exempt && (
            <Field label="AS-18 exemption basis" value={related_party_details.as18_exemption_basis ?? ""} onChange={(value) => update({ as18_exemption_basis: value })} />
          )}
          <RelatedPartyTable rows={related_party_details.parties ?? []} onChange={(rows) => update({ parties: rows })} />
          <RelatedPartyTransactionTable rows={related_party_details.transactions ?? []} onChange={(rows) => update({ transactions: rows })} />
          <AmountRowTable label="Outstanding balances" rows={related_party_details.outstanding_balances ?? []} onChange={(rows) => update({ outstanding_balances: rows })} />
          <AmountRowTable label="Doubtful debt provisions" rows={related_party_details.doubtful_debt_provisions ?? []} onChange={(rows) => update({ doubtful_debt_provisions: rows })} />
          <AmountRowTable label="Write-offs" rows={related_party_details.write_offs ?? []} onChange={(rows) => update({ write_offs: rows })} />
        </>
      )}
    </div>
  );
}

function Note29Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { events_after_reporting_period = { applicable: false, no_events: true } } = schedule as { events_after_reporting_period?: EventsAfterReportingPeriod };

  function update(patch: Partial<EventsAfterReportingPeriod>) {
    onChange({ ...schedule, events_after_reporting_period: { ...events_after_reporting_period, ...patch } });
  }

  return (
    <div className="schedule-editor">
      <DisclosureToggles applicable={events_after_reporting_period.applicable ?? false} noItems={events_after_reporting_period.no_events ?? true} onApplicable={(value) => update({ applicable: value })} onNoItems={(value) => update({ no_events: value })} />
      {events_after_reporting_period.applicable && !events_after_reporting_period.no_events && (
        <>
          <EventRowTable label="Adjusting events" rows={events_after_reporting_period.adjusting_events ?? []} onChange={(rows) => update({ adjusting_events: rows })} />
          <EventRowTable label="Non-adjusting events" rows={events_after_reporting_period.non_adjusting_events ?? []} onChange={(rows) => update({ non_adjusting_events: rows })} />
        </>
      )}
    </div>
  );
}

function Note30Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { segment_information = { applicable: false, as17_exempt: false } } = schedule as { segment_information?: SegmentInformation };

  function update(patch: Partial<SegmentInformation>) {
    onChange({ ...schedule, segment_information: { ...segment_information, ...patch } });
  }

  return (
    <div className="schedule-editor">
      <DisclosureToggles applicable={segment_information.applicable ?? false} noItems={segment_information.as17_exempt ?? false} onApplicable={(value) => update({ applicable: value })} onNoItems={(value) => update({ as17_exempt: value })} labelNoItems="AS-17 exempt" />
      {segment_information.applicable && !segment_information.as17_exempt && (
        <>
          <Field label="Primary reporting basis" value={segment_information.primary_basis ?? ""} onChange={(value) => update({ primary_basis: value })} />
          <Field label="AS-17 exemption basis" value={segment_information.as17_exemption_basis ?? ""} onChange={(value) => update({ as17_exemption_basis: value })} />
          <SegmentRowTable rows={segment_information.segments ?? []} onChange={(rows) => update({ segments: rows })} />
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Shared building blocks
// ---------------------------------------------------------------------------

function DisclosureToggles({ applicable, noItems, onApplicable, onNoItems, labelNoItems = "No items / not applicable" }: {
  applicable: boolean;
  noItems: boolean;
  onApplicable: (value: boolean) => void;
  onNoItems: (value: boolean) => void;
  labelNoItems?: string;
}) {
  return (
    <div className="field-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 12, marginBottom: 12 }}>
      <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
        <input type="checkbox" checked={applicable} onChange={(e: React.ChangeEvent<HTMLInputElement>) => onApplicable(e.target.checked)} />
        <span>Disclosure is applicable</span>
      </label>
      <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
        <input type="checkbox" checked={noItems} onChange={(e: React.ChangeEvent<HTMLInputElement>) => onNoItems(e.target.checked)} />
        <span>{labelNoItems}</span>
      </label>
    </div>
  );
}

function AmountRowTable({ label, rows, onChange }: { label: string; rows: AmountRow[]; onChange: (rows: AmountRow[]) => void }) {
  function update(index: number, patch: Partial<AmountRow>) {
    const next = [...rows];
    next[index] = { ...next[index], ...patch };
    onChange(next);
  }

  function add() {
    onChange([...rows, { description: "", amount_cy: "", amount_py: null }]);
  }

  function remove(index: number) {
    const next = [...rows];
    next.splice(index, 1);
    onChange(next);
  }

  return (
    <div className="panel" style={{ marginBottom: 12 }}>
      <strong>{label}</strong>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Description</th>
              <th>Current year</th>
              <th>Previous year</th>
              <th style={{ width: 40 }}></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td><input value={row.description} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { description: e.target.value })} /></td>
                <td><input type="number" value={text(row.amount_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { amount_cy: e.target.value })} /></td>
                <td><input type="number" value={text(row.amount_py)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { amount_py: e.target.value })} /></td>
                <td><button className="icon-button" onClick={() => remove(index)} type="button">×</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button onClick={add} type="button" style={{ marginTop: 8 }}>+ Add row</button>
    </div>
  );
}

function RelatedPartyTable({ rows, onChange }: { rows: RelatedParty[]; onChange: (rows: RelatedParty[]) => void }) {
  function update(index: number, patch: Partial<RelatedParty>) {
    const next = [...rows];
    next[index] = { ...next[index], ...patch };
    onChange(next);
  }

  function add() {
    onChange([...rows, { name: "", relationship: "" }]);
  }

  function remove(index: number) {
    const next = [...rows];
    next.splice(index, 1);
    onChange(next);
  }

  return (
    <div className="panel" style={{ marginBottom: 12 }}>
      <strong>Related parties</strong>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Relationship</th>
              <th style={{ width: 40 }}></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td><input value={row.name} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { name: e.target.value })} /></td>
                <td><input value={row.relationship} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { relationship: e.target.value })} /></td>
                <td><button className="icon-button" onClick={() => remove(index)} type="button">×</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button onClick={add} type="button" style={{ marginTop: 8 }}>+ Add party</button>
    </div>
  );
}

function RelatedPartyTransactionTable({ rows, onChange }: { rows: RelatedPartyTransaction[]; onChange: (rows: RelatedPartyTransaction[]) => void }) {
  function update(index: number, patch: Partial<RelatedPartyTransaction>) {
    const next = [...rows];
    next[index] = { ...next[index], ...patch };
    onChange(next);
  }

  function add() {
    onChange([...rows, { party_name: "", nature: "", amount_cy: "", amount_py: null }]);
  }

  function remove(index: number) {
    const next = [...rows];
    next.splice(index, 1);
    onChange(next);
  }

  return (
    <div className="panel" style={{ marginBottom: 12 }}>
      <strong>Transactions with related parties</strong>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Party</th>
              <th>Nature</th>
              <th>Current year</th>
              <th>Previous year</th>
              <th style={{ width: 40 }}></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td><input value={row.party_name} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { party_name: e.target.value })} /></td>
                <td><input value={row.nature} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { nature: e.target.value })} /></td>
                <td><input type="number" value={text(row.amount_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { amount_cy: e.target.value })} /></td>
                <td><input type="number" value={text(row.amount_py)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { amount_py: e.target.value })} /></td>
                <td><button className="icon-button" onClick={() => remove(index)} type="button">×</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button onClick={add} type="button" style={{ marginTop: 8 }}>+ Add transaction</button>
    </div>
  );
}

function EventRowTable({ label, rows, onChange }: { label: string; rows: EventRow[]; onChange: (rows: EventRow[]) => void }) {
  function update(index: number, patch: Partial<EventRow>) {
    const next = [...rows];
    next[index] = { ...next[index], ...patch };
    onChange(next);
  }

  function add() {
    onChange([...rows, { description: "", financial_effect: "", amount_cy: null }]);
  }

  function remove(index: number) {
    const next = [...rows];
    next.splice(index, 1);
    onChange(next);
  }

  return (
    <div className="panel" style={{ marginBottom: 12 }}>
      <strong>{label}</strong>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Description</th>
              <th>Financial effect</th>
              <th>Amount (CY)</th>
              <th style={{ width: 40 }}></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td><input value={row.description} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { description: e.target.value })} /></td>
                <td><input value={row.financial_effect} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { financial_effect: e.target.value })} /></td>
                <td><input type="number" value={text(row.amount_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { amount_cy: e.target.value })} /></td>
                <td><button className="icon-button" onClick={() => remove(index)} type="button">×</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button onClick={add} type="button" style={{ marginTop: 8 }}>+ Add event</button>
    </div>
  );
}

function SegmentRowTable({ rows, onChange }: { rows: SegmentRow[]; onChange: (rows: SegmentRow[]) => void }) {
  function update(index: number, patch: Partial<SegmentRow>) {
    const next = [...rows];
    next[index] = { ...next[index], ...patch };
    onChange(next);
  }

  function add() {
    onChange([...rows, { name: "", revenue_cy: "", result_cy: "", assets_cy: "", liabilities_cy: "" }]);
  }

  function remove(index: number) {
    const next = [...rows];
    next.splice(index, 1);
    onChange(next);
  }

  return (
    <div className="panel" style={{ marginBottom: 12 }}>
      <strong>Segments</strong>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Revenue CY</th>
              <th>Result CY</th>
              <th>Assets CY</th>
              <th>Liabilities CY</th>
              <th style={{ width: 40 }}></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td><input value={row.name} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { name: e.target.value })} /></td>
                <td><input type="number" value={text(row.revenue_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { revenue_cy: e.target.value })} /></td>
                <td><input type="number" value={text(row.result_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { result_cy: e.target.value })} /></td>
                <td><input type="number" value={text(row.assets_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { assets_cy: e.target.value })} /></td>
                <td><input type="number" value={text(row.liabilities_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { liabilities_cy: e.target.value })} /></td>
                <td><button className="icon-button" onClick={() => remove(index)} type="button">×</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button onClick={add} type="button" style={{ marginTop: 8 }}>+ Add segment</button>
    </div>
  );
}

function SelectField({ label, value, options, onChange }: { label: string; value: string; options: [string, string][]; onChange: (value: string) => void }) {
  return (
    <label className="field">
      <span>{label}</span>
      <select value={value} onChange={(e: React.ChangeEvent<HTMLSelectElement>) => onChange(e.target.value)}>
        {options.map(([optionValue, optionLabel]) => (
          <option key={optionValue} value={optionValue}>{optionLabel}</option>
        ))}
      </select>
    </label>
  );
}

function AddNamedItem({ placeholder, onAdd }: { placeholder: string; onAdd: (name: string) => void }) {
  const [value, setValue] = useState("");
  return (
    <div className="action-row" style={{ marginTop: 12 }}>
      <input placeholder={placeholder} value={value} onChange={(e: React.ChangeEvent<HTMLInputElement>) => setValue(e.target.value)} style={{ minWidth: 260 }} />
      <button onClick={() => { onAdd(value); setValue(""); }} type="button">+ Add</button>
    </div>
  );
}

function emptyPpeBlock(): PpeBlock {
  return {
    gross_block_opening_cy: "",
    gross_block_additions_cy: "",
    gross_block_deductions_cy: "",
    depn_opening_cy: "",
    depn_charge_cy: "",
    depn_deductions_cy: "",
  };
}

function text(value: unknown) {
  if (value == null) return "";
  return String(value);
}
