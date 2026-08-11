import { useState } from "react";
import { Field } from "./Primitives";
import { humanize } from "../workflow/format";
import { displayDate, normaliseIndianDateInput } from "../workflow/model";
import type {
  AmountRow,
  AssetWorking,
  BorrowingRow,
  ContingentLiabilitiesDetails,
  CwipBlock,
  DeferredTaxRow,
  DeferredTaxSchedule,
  DeferredTaxSection,
  EventRow,
  EventsAfterReportingPeriod,
  InventoryBreakup,
  LeaseWorking,
  MsmedDetails,
  Note3Account,
  Note3Partner,
  PpeBlock,
  PpeSchedule,
  PayableWorking,
  ReceivableAgeing,
  ReceivableWorking,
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
  periodEnd?: string;
  periodStart?: string;
}

export function ScheduleEditor({ noteKey, schedule, onChange, periodEnd, periodStart }: ScheduleEditorProps) {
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
      return <Note11Editor schedule={base} onChange={onChange} periodEnd={periodEnd} periodStart={periodStart} />;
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
      <div aria-label="Capital account view" className="action-row" role="group" style={{ marginBottom: 12 }}>
        <button aria-pressed={active === "3a"} className={active === "3a" ? "primary" : undefined} onClick={() => setActive("3a")} type="button">Partners / proprietors (3a)</button>
        <button aria-pressed={active === "3b"} className={active === "3b" ? "primary" : undefined} onClick={() => setActive("3b")} type="button">Partnership firms (3b)</button>
      </div>
      <p className="muted">{active === "3a" ? "Capital movement for each partner / proprietor." : "Details of partners that are firms."}</p>
      {(account?.partners ?? []).map((partner, index) => (
        <div key={index} className="panel" style={{ marginBottom: 12 }}>
          <div className="action-row" style={{ justifyContent: "space-between" }}>
            <strong>Partner {index + 1}</strong>
            <button aria-label={`Remove partner ${index + 1}`} className="icon-button" onClick={() => removePartner(index)} type="button" title="Remove partner">×</button>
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
  const { borrowings = [], lease_workings = [] } = schedule as { borrowings?: BorrowingRow[]; lease_workings?: LeaseWorking[] };
  const [tab, setTab] = useState<"borrowings" | "leases">("borrowings");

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

  function updateLease(index: number, patch: Partial<LeaseWorking>) {
    const next = [...lease_workings];
    next[index] = { ...next[index], ...patch };
    onChange({ ...schedule, lease_workings: next });
  }

  function addLease() {
    onChange({ ...schedule, lease_workings: [...lease_workings, { lease_name: "" }] });
  }

  function removeLease(index: number) {
    const next = [...lease_workings];
    next.splice(index, 1);
    onChange({ ...schedule, lease_workings: next });
  }

  return (
    <div className="schedule-editor">
      <WorkpaperTabs active={tab} onChange={(value) => setTab(value as typeof tab)} tabs={[["borrowings", "Borrowings"], ["leases", "Finance lease workings"]]} />
      {tab === "borrowings" ? <>
      <p className="workpaper-intro">Provide each lender balance separately. Current maturities flow to Note 10.</p>
      {borrowings.map((row, index) => (
        <div key={index} className="panel" style={{ marginBottom: 12 }}>
          <div className="action-row" style={{ justifyContent: "space-between" }}>
            <strong>Borrowing {index + 1}</strong>
            <button aria-label={`Remove borrowing ${index + 1}`} className="icon-button" onClick={() => remove(index)} type="button" title="Remove borrowing">×</button>
          </div>
          <div className="field-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))", gap: 12 }}>
            <Field label="Lender name" placeholder="Example: State Bank of India" value={row.lender_name} onChange={(value) => update(index, { lender_name: value })} />
            <SelectField label="Classification" value={row.classification} options={[["long_term", "Long-term"], ["short_term", "Short-term"]]} onChange={(value) => update(index, { classification: value as BorrowingRow["classification"] })} />
            <SelectField label="Security status" value={row.security_status} options={[["secured", "Secured"], ["unsecured", "Unsecured"]]} onChange={(value) => update(index, { security_status: value as BorrowingRow["security_status"] })} />
            <Field label="Borrowing kind" value={row.borrowing_kind ?? ""} onChange={(value) => update(index, { borrowing_kind: value })} />
            <Field label="Lender type" value={row.lender_type ?? ""} onChange={(value) => update(index, { lender_type: value })} />
            <Field label="Amount current year" type="number" value={text(row.amount_cy)} onChange={(value) => update(index, { amount_cy: value })} />
            <Field label="Amount previous year" type="number" value={text(row.amount_py)} onChange={(value) => update(index, { amount_py: value })} />
            <Field label="Security terms" placeholder="Example: First charge over plant and machinery; collateral over factory land." value={row.security_terms ?? ""} onChange={(value) => update(index, { security_terms: value })} />
            <Field label="Repayment terms" placeholder="Example: 36 monthly instalments from 01/04/2026; interest at 10.25% p.a." value={row.repayment_terms ?? ""} onChange={(value) => update(index, { repayment_terms: value })} />
            <Field label="Guaranteed by owners" type="number" value={text(row.guaranteed_by_owners_amount)} onChange={(value) => update(index, { guaranteed_by_owners_amount: value })} />
            <Field label="Current maturity (CY)" type="number" value={text(row.current_maturity_amount_cy)} onChange={(value) => update(index, { current_maturity_amount_cy: value })} />
          </div>
        </div>
      ))}
      <button onClick={add} type="button">Add borrowing</button>
      </> : <>
        <p className="workpaper-intro">Reconcile every finance-lease obligation from opening to closing and link the agreement or detailed calculation.</p>
        {lease_workings.map((row, index) => {
          const closing = amount(row.opening_liability_cy) + amount(row.new_obligations_cy) + amount(row.finance_charge_cy) - amount(row.payments_cy);
          return <div className="workpaper-card" key={index}>
            <div className="workpaper-card-head">
              <strong>{row.lease_name || `Lease ${index + 1}`}</strong>
              <span className="calculated-value">Closing {formatWorkpaperAmount(closing)}</span>
              <button aria-label={`Remove finance lease ${index + 1}`} className="icon-button" onClick={() => removeLease(index)} type="button">Remove</button>
            </div>
            <div className="workpaper-field-grid">
              <Field label="Lease / asset" placeholder="Example: CNC machine finance lease" value={row.lease_name} onChange={(value) => updateLease(index, { lease_name: value })} />
              <Field label="Lessor" value={row.lessor_name ?? ""} onChange={(value) => updateLease(index, { lessor_name: value })} />
              <Field label="Effective interest rate %" type="number" value={text(row.interest_rate_percent)} onChange={(value) => updateLease(index, { interest_rate_percent: value })} />
              <Field label="Opening obligation" type="number" value={text(row.opening_liability_cy)} onChange={(value) => updateLease(index, { opening_liability_cy: value })} />
              <Field label="New obligations" type="number" value={text(row.new_obligations_cy)} onChange={(value) => updateLease(index, { new_obligations_cy: value })} />
              <Field label="Finance charge" type="number" value={text(row.finance_charge_cy)} onChange={(value) => updateLease(index, { finance_charge_cy: value })} />
              <Field label="Lease payments" type="number" value={text(row.payments_cy)} onChange={(value) => updateLease(index, { payments_cy: value })} />
              <Field label="Current maturity" type="number" value={text(row.current_maturity_cy)} onChange={(value) => updateLease(index, { current_maturity_cy: value })} />
              <Field label="Repayment terms" placeholder="Example: 20 quarterly instalments ending 31/03/2031." value={row.repayment_terms ?? ""} onChange={(value) => updateLease(index, { repayment_terms: value })} />
              <Field label="Agreement / calculation reference" placeholder="Example: Lease agreement LA-04 and PV working WP-L-01" value={row.working_reference ?? ""} onChange={(value) => updateLease(index, { working_reference: value })} />
            </div>
          </div>;
        })}
        <button onClick={addLease} type="button">Add finance lease working</button>
      </>}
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
        <DeferredTaxSectionEditor label="Deferred tax assets" section={deferred_tax_schedule.assets ?? {}} categories={assetCategories} onChange={(section) => updateSection("assets", section)} />
      </div>
      <div className="panel" style={{ marginBottom: 12 }}>
        <strong>Deferred tax liabilities</strong>
        <DeferredTaxSectionEditor label="Deferred tax liabilities" section={deferred_tax_schedule.liabilities ?? {}} categories={liabilityCategories} onChange={(section) => updateSection("liabilities", section)} />
      </div>
    </div>
  );
}

function DeferredTaxSectionEditor({ section, categories, label, onChange }: { section: DeferredTaxSection; categories: string[]; label: string; onChange: (section: DeferredTaxSection) => void }) {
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
                <th scope="row">{humanize(category)}</th>
                <td><input aria-label={`${label}, ${sentenceLabel(category)}, Opening current year`} type="number" value={text(row.opening_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(category, { ...row, opening_cy: e.target.value })} /></td>
                <td><input aria-label={`${label}, ${sentenceLabel(category)}, Charge or benefit current year`} type="number" value={text(row.charge_benefit_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(category, { ...row, charge_benefit_cy: e.target.value })} /></td>
                <td><input aria-label={`${label}, ${sentenceLabel(category)}, Closing current year`} type="number" value={text(row.closing_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(category, { ...row, closing_cy: e.target.value })} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Note9Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { msmed_details = { no_amounts_due: true }, payable_workings = [] } = schedule as { msmed_details?: MsmedDetails; payable_workings?: PayableWorking[] };
  const [tab, setTab] = useState<"creditors" | "msmed">("creditors");

  function update(patch: Partial<MsmedDetails>) {
    onChange({ ...schedule, msmed_details: { ...msmed_details, ...patch } });
  }

  function updatePayable(index: number, patch: Partial<PayableWorking>) {
    const next = [...payable_workings];
    next[index] = { ...next[index], ...patch };
    onChange({ ...schedule, payable_workings: next });
  }

  function addPayable() {
    onChange({ ...schedule, payable_workings: [...payable_workings, { party_name: "", outstanding_amount: "", is_msme: false }] });
  }

  function removePayable(index: number) {
    const next = [...payable_workings];
    next.splice(index, 1);
    onChange({ ...schedule, payable_workings: next });
  }

  const msmeTotal = payable_workings.filter((row) => row.is_msme).reduce((total, row) => total + amount(row.outstanding_amount), 0);
  const otherTotal = payable_workings.filter((row) => !row.is_msme).reduce((total, row) => total + amount(row.outstanding_amount), 0);

  return (
    <div className="schedule-editor">
      <WorkpaperTabs active={tab} onChange={(value) => setTab(value as typeof tab)} tabs={[["creditors", "Creditor workings"], ["msmed", "MSMED disclosure"]]} />
      {tab === "creditors" ? <>
        <p className="workpaper-intro">Imported bills are prefilled here. Confirm each supplier, MSME status, amount and supporting reference; the two ICAI Note 9 totals are derived from these rows.</p>
        <div className="workpaper-summary"><span>MSME suppliers <strong>{formatWorkpaperAmount(msmeTotal)}</strong></span><span>Other creditors <strong>{formatWorkpaperAmount(otherTotal)}</strong></span><span>Total <strong>{formatWorkpaperAmount(msmeTotal + otherTotal)}</strong></span></div>
        <div className="table-wrap workpaper-table-wrap">
          <table className="workpaper-table">
            <thead><tr><th>Supplier</th><th>Bill</th><th>Due date</th><th>Amount</th><th>MSME</th><th>Evidence reference</th><th /></tr></thead>
            <tbody>{payable_workings.map((row, index) => <tr key={index}>
              <td><input aria-label={`Supplier ${index + 1}`} value={row.party_name} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updatePayable(index, { party_name: event.target.value })} /></td>
              <td><input aria-label={`Payable bill ${index + 1}`} value={row.bill_number ?? ""} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updatePayable(index, { bill_number: event.target.value })} /></td>
              <td><IndianDateInput ariaLabel={`Payable due date ${index + 1}`} value={row.due_date} onChange={(value) => updatePayable(index, { due_date: value })} /></td>
              <td><input aria-label={`Payable amount ${index + 1}`} type="number" value={text(row.outstanding_amount)} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updatePayable(index, { outstanding_amount: event.target.value })} /></td>
              <td><input aria-label={`MSME supplier ${index + 1}`} type="checkbox" checked={Boolean(row.is_msme)} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updatePayable(index, { is_msme: event.target.checked })} /></td>
              <td><input aria-label={`Payable evidence ${index + 1}`} value={row.working_reference ?? ""} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updatePayable(index, { working_reference: event.target.value })} /></td>
              <td><button aria-label={`Remove payable ${index + 1}`} className="icon-button" onClick={() => removePayable(index)} type="button">Remove</button></td>
            </tr>)}</tbody>
          </table>
        </div>
        <button onClick={addPayable} type="button">Add payable</button>
      </> : <>
      <p className="workpaper-intro">This disclosure is required by the MSMED Act and is not reliably available from the accounting export. Confirm the nil declaration or enter every amount.</p>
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
      </>}
    </div>
  );
}

function Note11Editor({ schedule, onChange, periodEnd, periodStart }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void; periodEnd?: string; periodStart?: string }) {
  const { tangible_assets = {}, intangible_assets = {}, asset_workings = [], cwip = {}, intangible_assets_under_development = {} } = schedule as {
    tangible_assets?: PpeSchedule;
    intangible_assets?: PpeSchedule;
    asset_workings?: AssetWorking[];
    cwip?: CwipBlock;
    intangible_assets_under_development?: CwipBlock;
  };
  const [tab, setTab] = useState<"schedule" | "workings" | "cwip">("schedule");

  function updateCwip(key: "cwip" | "intangible_assets_under_development", block: CwipBlock) {
    onChange({ ...schedule, [key]: block });
  }

  return (
    <div className="schedule-editor">
      <WorkpaperTabs active={tab} onChange={(value) => setTab(value as typeof tab)} tabs={[["schedule", "ICAI schedule"], ["workings", "Asset workings"], ["cwip", "CWIP / development"]]} />
      {tab === "schedule" ? <>
        <p className="workpaper-intro">This is the Note 11 reconciliation from the ICAI illustrative workbook. Save after editing workings to refresh the authoritative matrix and checks.</p>
        <PpeMatrix label="Tangible assets" section={tangible_assets} />
        <PpeMatrix label="Intangible assets" section={intangible_assets} />
      </> : null}
      {tab === "workings" ? <AssetWorkingsEditor periodEnd={periodEnd} periodStart={periodStart} rows={asset_workings} onChange={(rows) => onChange({ ...schedule, asset_workings: rows })} /> : null}
      {tab === "cwip" ? <div className="workpaper-split">
        <section><h5>Capital work in progress</h5><CwipEditor block={cwip} onChange={(block) => updateCwip("cwip", block)} /></section>
        <section><h5>Intangible assets under development</h5><CwipEditor block={intangible_assets_under_development} onChange={(block) => updateCwip("intangible_assets_under_development", block)} /></section>
      </div> : null}
    </div>
  );
}

function PpeMatrix({ label, section }: { label: string; section: PpeSchedule }) {
  const classes = Object.entries(section).filter(([name, block]) => name !== "total" && name !== "others" && block && Object.values(block).some((value) => amount(value) !== 0));
  if (!classes.length) return <div className="workpaper-empty"><strong>{label}</strong><span>No grouped amounts yet. Complete the asset workings, then save the note.</span></div>;
  const movements: Array<[string, string]> = [
    ["gross_block_opening_cy", "Gross block - opening"], ["gross_block_additions_cy", "Additions"], ["gross_block_deductions_cy", "Deductions / adjustments"], ["gross_block_closing_cy", "Gross block - closing"], ["depn_opening_cy", "Depreciation - opening"], ["depn_charge_cy", "Charge for the year"], ["depn_deductions_cy", "Depreciation on disposals"], ["depn_closing_cy", "Depreciation - closing"], ["net_block_cy", "Net block - closing"],
  ];
  return <section className="icai-matrix"><h5>{label}</h5><div className="table-wrap"><table><thead><tr><th>Particulars / assets</th>{classes.map(([name]) => <th key={name}>{humanize(name)}</th>)}<th>Total</th></tr></thead><tbody>{movements.map(([key, rowLabel]) => <tr key={key}><th>{rowLabel}</th>{classes.map(([name, block]) => <td key={name}>{formatWorkpaperAmount(amount((block as Record<string, unknown>)[key]))}</td>)}<td>{formatWorkpaperAmount(classes.reduce((total, [, block]) => total + amount((block as Record<string, unknown>)[key]), 0))}</td></tr>)}</tbody></table></div></section>;
}

function AssetWorkingsEditor({ onChange, periodEnd, periodStart, rows }: { onChange: (rows: AssetWorking[]) => void; periodEnd?: string; periodStart?: string; rows: AssetWorking[] }) {
  function update(index: number, patch: Partial<AssetWorking>) { const next = [...rows]; next[index] = { ...next[index], ...patch }; onChange(next); }
  function remove(index: number) { const next = [...rows]; next.splice(index, 1); onChange(next); }
  function add() { onChange([...rows, { asset_name: "", asset_kind: "tangible", asset_class: "plant_and_equipment", depreciation_method: "SLM", source: "MANUAL" }]); }
  const classOptions: [string, string][] = [["freehold_land", "Freehold land"], ["buildings", "Buildings"], ["plant_and_equipment", "Plant and equipment"], ["office_equipment", "Office equipment"], ["furniture_and_fixtures", "Furniture and fixtures"], ["vehicles", "Vehicles"], ["goodwill", "Goodwill"], ["brands_trademarks", "Brands / trademarks"], ["computer_software", "Computer software"], ["copyrights_patents", "Copyrights / patents"], ["licenses_franchise", "Licences / franchise"], ["others", "Other - specify"]];
  return <>
    <p className="workpaper-intro">Use one row for one asset or a homogeneous group with the same rate and dates. Imported register details are prefilled. The backend recomputes depreciation and closing balances on save.</p>
    {!rows.length ? <div className="workpaper-empty"><strong>No asset rows</strong><span>Add an asset or import a fixed-asset register from Sources.</span></div> : null}
    {rows.map((row, index) => {
      const calculated = calculateDepreciation(row, periodStart, periodEnd);
      const hasOverride = row.depn_charge_override_cy !== null && row.depn_charge_override_cy !== undefined && row.depn_charge_override_cy !== "";
      const charge = hasOverride ? amount(row.depn_charge_override_cy) : calculated;
      const closingGross = amount(row.gross_block_opening_cy) + amount(row.gross_block_additions_cy) - amount(row.gross_block_deductions_cy);
      const closingDepn = amount(row.depn_opening_cy) + charge - amount(row.depn_deductions_cy);
      return <article className="workpaper-card asset-working" key={index}>
        <div className="workpaper-card-head"><div><strong>{row.asset_name || `Asset ${index + 1}`}</strong><small>{humanize(row.asset_class)} · {assetSourceLabel(row.source)}</small></div><span className="calculated-value">Net block {formatWorkpaperAmount(closingGross - closingDepn)}</span><button aria-label={`Remove asset ${index + 1}`} className="icon-button" onClick={() => remove(index)} type="button">Remove</button></div>
        <div className="workpaper-field-grid">
          <Field label="Asset / group description" placeholder="Example: Production machinery acquired at the same rate and date" value={row.asset_name} onChange={(value) => update(index, { asset_name: value })} />
          <SelectField label="Asset type" value={row.asset_kind} options={[["tangible", "Tangible"], ["intangible", "Intangible"]]} onChange={(value) => update(index, { asset_kind: value as AssetWorking["asset_kind"] })} />
          <SelectField label="ICAI asset class" value={row.asset_class} options={classOptions} onChange={(value) => update(index, { asset_class: value })} />
          {row.asset_class === "others" ? <Field label="Other class name" value={row.other_class_name ?? ""} onChange={(value) => update(index, { other_class_name: value })} /> : null}
          <SelectField label="Method" value={row.depreciation_method} options={[["SLM", "Straight line"], ["WDV", "Written down value"]]} onChange={(value) => update(index, { depreciation_method: value as AssetWorking["depreciation_method"] })} />
          <Field label="Rate %" type="number" value={text(row.depreciation_rate_percent)} onChange={(value) => update(index, { depreciation_rate_percent: value })} />
          <Field label="Opening gross block" type="number" value={text(row.gross_block_opening_cy)} onChange={(value) => update(index, { gross_block_opening_cy: value })} />
          {row.current_value_reference !== null && row.current_value_reference !== undefined ? <label className="field calculated-field"><span>Imported closing balance reference</span><output>{formatWorkpaperAmount(amount(row.current_value_reference))}</output></label> : null}
          <Field label="Opening accumulated depreciation" type="number" value={text(row.depn_opening_cy)} onChange={(value) => update(index, { depn_opening_cy: value })} />
          <Field label="Additions" type="number" value={text(row.gross_block_additions_cy)} onChange={(value) => update(index, { gross_block_additions_cy: value })} />
          <IndianDateField label="Addition date" value={row.addition_date} onChange={(value) => update(index, { addition_date: value })} />
          <Field label="Deductions / disposals at cost" type="number" value={text(row.gross_block_deductions_cy)} onChange={(value) => update(index, { gross_block_deductions_cy: value })} />
          <IndianDateField label="Disposal date" value={row.disposal_date} onChange={(value) => update(index, { disposal_date: value })} />
          <Field label="Accumulated depreciation on disposals" type="number" value={text(row.depn_deductions_cy)} onChange={(value) => update(index, { depn_deductions_cy: value })} />
          <Field label="Residual value" type="number" value={text(row.residual_value)} onChange={(value) => update(index, { residual_value: value })} />
          <label className="field calculated-field"><span>Calculated depreciation</span><output>{formatWorkpaperAmount(calculated)}</output></label>
          <Field label="Override depreciation" type="number" value={text(row.depn_charge_override_cy)} onChange={(value) => update(index, { depn_charge_override_cy: value })} />
          {hasOverride ? <Field label="Override reason" value={row.override_reason ?? ""} onChange={(value) => update(index, { override_reason: value })} /> : null}
          <Field label="Register / calculation reference" placeholder="Example: Fixed asset register FAR-2025-26, row 14" value={row.working_reference ?? ""} onChange={(value) => update(index, { working_reference: value })} />
          <label className="check-field"><input type="checkbox" checked={Boolean(row.has_leased_assets)} onChange={(event: React.ChangeEvent<HTMLInputElement>) => update(index, { has_leased_assets: event.target.checked })} /><span>Asset held under finance lease</span></label>
        </div>
      </article>;
    })}
    <button onClick={add} type="button">Add asset row</button>
  </>;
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
  const { inventory_breakup = { categories: {} } } = schedule as { inventory_breakup?: InventoryBreakup };
  const [tab, setTab] = useState<"schedule" | "evidence">("schedule");
  const categories = ["raw_materials", "work_in_progress", "finished_goods", "stock_in_trade", "stores_and_spares", "loose_tools", "others"];

  function update(category: string, currentYear: string, previousYear: string) {
    onChange({
      ...schedule,
      inventory_breakup: {
        ...inventory_breakup,
        categories: {
          ...inventory_breakup.categories,
          [category]: { current_year: currentYear, previous_year: previousYear || null },
        },
      },
    });
  }

  const currentTotal = categories.reduce((total, category) => total + amount(inventory_breakup.categories[category]?.current_year), 0);
  const previousTotal = categories.reduce((total, category) => total + amount(inventory_breakup.categories[category]?.previous_year), 0);

  return (
    <div className="schedule-editor">
      <WorkpaperTabs active={tab} onChange={(value) => setTab(value as typeof tab)} tabs={[["schedule", "ICAI schedule"], ["evidence", "Stock item evidence"]]} />
      {tab === "schedule" ? <>
      <p className="workpaper-intro">ICAI Note 15 classification. Include goods in transit in the relevant inventory class, not as a separate line.</p>
      <div className="table-wrap">
        <table aria-label="ICAI Note 15 inventory schedule">
          <thead>
            <tr>
              <th>Inventories</th>
              <th>Current reporting date</th>
              <th>Comparative reporting date</th>
            </tr>
          </thead>
          <tbody>
            {categories.map((category) => {
              const row = inventory_breakup.categories[category];
              return (
                <tr key={category}>
                  <td>{humanize(category)}</td>
                  <td><input aria-label={`${humanize(category)} current year`} type="number" value={text(row?.current_year)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(category, e.target.value, text(row?.previous_year))} /></td>
                  <td><input aria-label={`${humanize(category)} comparative year`} type="number" value={text(row?.previous_year)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(category, text(row?.current_year), e.target.value)} /></td>
                </tr>
              );
            })}
            <tr className="total-row"><th>Total</th><th>{formatWorkpaperAmount(currentTotal)}</th><th>{formatWorkpaperAmount(previousTotal)}</th></tr>
          </tbody>
        </table>
      </div>
      {amount(inventory_breakup.categories.others?.current_year) || amount(inventory_breakup.categories.others?.previous_year) ? <Field label="Nature of other inventories" placeholder="Example: Packing materials and consumable supplies" value={inventory_breakup.other_description ?? ""} onChange={(value) => onChange({ ...schedule, inventory_breakup: { ...inventory_breakup, other_description: value } })} /> : null}
      </> : <>
        <p className="workpaper-intro">Imported stock-summary items supporting the ICAI classes. Correct the source mapping or the ICAI class above when totals do not reconcile.</p>
        {inventory_breakup.items?.length ? <div className="table-wrap workpaper-table-wrap"><table className="workpaper-table" aria-label="Imported inventory evidence"><thead><tr><th>Item</th><th>Stock group</th><th>ICAI class</th><th>Current value</th><th>Comparative value</th></tr></thead><tbody>{inventory_breakup.items.map((item, index) => <tr key={`${item.item_name}-${index}`}><td>{item.item_name}</td><td>{item.stock_group || "-"}</td><td>{humanize(item.category)}</td><td>{formatWorkpaperAmount(amount(item.closing_value))}</td><td>{item.opening_value == null ? "-" : formatWorkpaperAmount(amount(item.opening_value))}</td></tr>)}</tbody></table></div> : <div className="workpaper-empty"><strong>No item-wise stock summary</strong><span>Add the Stock Summary XML in Sources when inventory exists.</span></div>}
      </>}
    </div>
  );
}

function Note16Editor({ schedule, onChange }: { schedule: Record<string, unknown>; onChange: (schedule: StructuredSchedule) => void }) {
  const { ageing = { not_due_over_six_months: {}, over_six_months: {} }, receivable_workings = [], allowance_for_doubtful_receivables = "" } = schedule as {
    ageing?: ReceivableAgeing;
    receivable_workings?: ReceivableWorking[];
    allowance_for_doubtful_receivables?: number | string;
  };
  const [tab, setTab] = useState<"workings" | "schedule">("workings");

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

  function updateReceivable(index: number, patch: Partial<ReceivableWorking>) {
    const next = [...receivable_workings];
    next[index] = { ...next[index], ...patch };
    onChange({ ...schedule, receivable_workings: next });
  }

  function addReceivable() {
    onChange({ ...schedule, receivable_workings: [...receivable_workings, { party_name: "", outstanding_amount: "", ageing_bucket: "not_due_over_six_months" }] });
  }

  function removeReceivable(index: number) {
    const next = [...receivable_workings];
    next.splice(index, 1);
    onChange({ ...schedule, receivable_workings: next });
  }

  const gross = receivable_workings.reduce((total, row) => total + amount(row.outstanding_amount), 0);
  const rowAllowance = receivable_workings.reduce((total, row) => total + amount(row.allowance_amount), 0);

  return (
    <div className="schedule-editor">
      <WorkpaperTabs active={tab} onChange={(value) => setTab(value as typeof tab)} tabs={[["workings", "Receivable workings"], ["schedule", "ICAI ageing"]]} />
      {tab === "workings" ? <>
        <p className="workpaper-intro">Imported bills are prefilled. Confirm ageing, security, collectability and allowance at bill level; Note 16 is derived from these decisions.</p>
        <div className="workpaper-summary"><span>Gross receivables <strong>{formatWorkpaperAmount(gross)}</strong></span><span>Allowance <strong>{formatWorkpaperAmount(rowAllowance)}</strong></span><span>Net <strong>{formatWorkpaperAmount(gross - rowAllowance)}</strong></span></div>
        <div className="table-wrap workpaper-table-wrap"><table className="workpaper-table"><thead><tr><th>Customer / bill</th><th>Due date</th><th>Ageing</th><th>Amount</th><th>Secured</th><th>Doubtful</th><th>Unbilled</th><th>Allowance</th><th>Evidence</th><th /></tr></thead><tbody>
          {receivable_workings.map((row, index) => <tr key={index}>
            <td><input aria-label={`Receivable customer ${index + 1}`} placeholder="Customer" value={row.party_name} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updateReceivable(index, { party_name: event.target.value })} /><input aria-label={`Receivable bill ${index + 1}`} placeholder="Bill reference" value={row.bill_number ?? ""} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updateReceivable(index, { bill_number: event.target.value })} /></td>
            <td><IndianDateInput ariaLabel={`Receivable due date ${index + 1}`} value={row.due_date} onChange={(value) => updateReceivable(index, { due_date: value })} /></td>
            <td><select aria-label={`Receivable ageing ${index + 1}`} value={row.ageing_bucket ?? "not_due_over_six_months"} onChange={(event: React.ChangeEvent<HTMLSelectElement>) => updateReceivable(index, { ageing_bucket: event.target.value })}><option value="not_due_over_six_months">Up to 6 months</option><option value="over_six_months">Over 6 months</option></select></td>
            <td><input aria-label={`Receivable amount ${index + 1}`} type="number" value={text(row.outstanding_amount)} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updateReceivable(index, { outstanding_amount: event.target.value })} /></td>
            <td><input aria-label={`Secured receivable ${index + 1}`} type="checkbox" checked={Boolean(row.is_secured)} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updateReceivable(index, { is_secured: event.target.checked })} /></td>
            <td><input aria-label={`Doubtful receivable ${index + 1}`} type="checkbox" checked={Boolean(row.is_doubtful)} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updateReceivable(index, { is_doubtful: event.target.checked })} /></td>
            <td><input aria-label={`Unbilled receivable ${index + 1}`} type="checkbox" checked={Boolean(row.is_unbilled)} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updateReceivable(index, { is_unbilled: event.target.checked })} /></td>
            <td><input aria-label={`Receivable allowance ${index + 1}`} type="number" value={text(row.allowance_amount)} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updateReceivable(index, { allowance_amount: event.target.value })} /></td>
            <td><input aria-label={`Receivable evidence ${index + 1}`} value={row.working_reference ?? ""} onChange={(event: React.ChangeEvent<HTMLInputElement>) => updateReceivable(index, { working_reference: event.target.value })} /></td>
            <td><button aria-label={`Remove receivable ${index + 1}`} className="icon-button" onClick={() => removeReceivable(index)} type="button">Remove</button></td>
          </tr>)}
        </tbody></table></div>
        <button onClick={addReceivable} type="button">Add receivable</button>
      </> : <>
      <p className="workpaper-intro">ICAI presentation: balances are split by time overdue and by secured, unsecured considered good, or doubtful status.</p>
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
                      aria-label={`${section.label}, ${column.label}`}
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
      </>}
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
              <th style={{ width: 40 }}><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td><input aria-label={`${label} row ${index + 1}, Description`} value={row.description} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { description: e.target.value })} /></td>
                <td><input aria-label={`${label} row ${index + 1}, Current year`} type="number" value={text(row.amount_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { amount_cy: e.target.value })} /></td>
                <td><input aria-label={`${label} row ${index + 1}, Previous year`} type="number" value={text(row.amount_py)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { amount_py: e.target.value })} /></td>
                <td><button aria-label={`Remove ${label} row ${index + 1}`} className="icon-button" onClick={() => remove(index)} type="button">×</button></td>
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
              <th style={{ width: 40 }}><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td><input aria-label={`Related party ${index + 1}, Name`} value={row.name} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { name: e.target.value })} /></td>
                <td><input aria-label={`Related party ${index + 1}, Relationship`} value={row.relationship} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { relationship: e.target.value })} /></td>
                <td><button aria-label={`Remove related party ${index + 1}`} className="icon-button" onClick={() => remove(index)} type="button">×</button></td>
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
              <th style={{ width: 40 }}><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td><input aria-label={`Related-party transaction ${index + 1}, Party`} value={row.party_name} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { party_name: e.target.value })} /></td>
                <td><input aria-label={`Related-party transaction ${index + 1}, Nature`} value={row.nature} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { nature: e.target.value })} /></td>
                <td><input aria-label={`Related-party transaction ${index + 1}, Current year`} type="number" value={text(row.amount_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { amount_cy: e.target.value })} /></td>
                <td><input aria-label={`Related-party transaction ${index + 1}, Previous year`} type="number" value={text(row.amount_py)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { amount_py: e.target.value })} /></td>
                <td><button aria-label={`Remove related-party transaction ${index + 1}`} className="icon-button" onClick={() => remove(index)} type="button">×</button></td>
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
              <th style={{ width: 40 }}><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td><input aria-label={`${label} row ${index + 1}, Description`} value={row.description} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { description: e.target.value })} /></td>
                <td><input aria-label={`${label} row ${index + 1}, Financial effect`} value={row.financial_effect} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { financial_effect: e.target.value })} /></td>
                <td><input aria-label={`${label} row ${index + 1}, Amount current year`} type="number" value={text(row.amount_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { amount_cy: e.target.value })} /></td>
                <td><button aria-label={`Remove ${label} row ${index + 1}`} className="icon-button" onClick={() => remove(index)} type="button">×</button></td>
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
              <th style={{ width: 40 }}><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td><input aria-label={`Segment ${index + 1}, Name`} value={row.name} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { name: e.target.value })} /></td>
                <td><input aria-label={`Segment ${index + 1}, Revenue current year`} type="number" value={text(row.revenue_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { revenue_cy: e.target.value })} /></td>
                <td><input aria-label={`Segment ${index + 1}, Result current year`} type="number" value={text(row.result_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { result_cy: e.target.value })} /></td>
                <td><input aria-label={`Segment ${index + 1}, Assets current year`} type="number" value={text(row.assets_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { assets_cy: e.target.value })} /></td>
                <td><input aria-label={`Segment ${index + 1}, Liabilities current year`} type="number" value={text(row.liabilities_cy)} onChange={(e: React.ChangeEvent<HTMLInputElement>) => update(index, { liabilities_cy: e.target.value })} /></td>
                <td><button aria-label={`Remove segment ${index + 1}`} className="icon-button" onClick={() => remove(index)} type="button">×</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button onClick={add} type="button" style={{ marginTop: 8 }}>+ Add segment</button>
    </div>
  );
}

function IndianDateField({ label, onChange, value }: { label: string; onChange: (value: string) => void; value?: string | null }) {
  return <label className="field"><span>{label}</span><IndianDateInput ariaLabel={label} onChange={onChange} value={value} /></label>;
}

function IndianDateInput({ ariaLabel, onChange, value }: { ariaLabel: string; onChange: (value: string) => void; value?: string | null }) {
  return <input aria-label={ariaLabel} inputMode="numeric" maxLength={10} onChange={(event: React.ChangeEvent<HTMLInputElement>) => onChange(normaliseIndianDateInput(event.target.value))} pattern="[0-9]{2}/[0-9]{2}/[0-9]{4}" placeholder="dd/mm/yyyy" value={displayDate(value ?? "")} />;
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

function WorkpaperTabs({ active, onChange, tabs }: { active: string; onChange: (value: string) => void; tabs: [string, string][] }) {
  return <div aria-label="Working view" className="workpaper-tabs" role="group">{tabs.map(([value, label]) => <button aria-pressed={active === value} key={value} onClick={() => onChange(value)} type="button">{label}</button>)}</div>;
}

function assetSourceLabel(source?: string) {
  if (source === "IMPORTED_ASSET_REGISTER") return "Imported asset register";
  if (source === "CLASSIFIED_TRIAL_BALANCE") return "Classified trial-balance ledger";
  return "Manual";
}

function sentenceLabel(value: string) {
  const label = humanize(value).toLowerCase();
  return `${label.charAt(0).toUpperCase()}${label.slice(1)}`;
}

function amount(value: unknown) {
  const parsed = typeof value === "number" ? value : Number(value ?? 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

function formatWorkpaperAmount(value: number) {
  return new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: 0 }).format(value || 0);
}

function calculateDepreciation(row: AssetWorking, periodStart?: string, periodEnd?: string) {
  const rate = amount(row.depreciation_rate_percent) / 100;
  if (rate <= 0) return 0;
  const opening = amount(row.gross_block_opening_cy);
  const additions = amount(row.gross_block_additions_cy);
  const deductions = Math.min(Math.max(amount(row.gross_block_deductions_cy), 0), Math.max(opening, 0));
  const residual = amount(row.residual_value);
  const additionFraction = dateFraction(row.addition_date, periodEnd, periodStart, periodEnd);
  const disposalFraction = dateFraction(periodStart, row.disposal_date, periodStart, periodEnd);
  let disposedBase = deductions;
  let retainedBase = Math.max(opening - deductions - residual, 0);
  if (row.depreciation_method === "WDV") {
    const openingNet = Math.max(opening - amount(row.depn_opening_cy), 0);
    disposedBase = opening > 0 ? openingNet * deductions / opening : 0;
    retainedBase = Math.max(openingNet - disposedBase - residual, 0);
  }
  return Math.round((retainedBase + disposedBase * disposalFraction + Math.max(additions, 0) * additionFraction) * rate * 100) / 100;
}

function dateFraction(startValue?: string | null, endValue?: string | null, periodStartValue?: string, periodEndValue?: string) {
  if (!periodStartValue || !periodEndValue) return 1;
  const periodStart = utcDate(periodStartValue);
  const periodEnd = utcDate(periodEndValue);
  const start = startValue ? utcDate(startValue) : periodStart;
  const end = endValue ? utcDate(endValue) : periodEnd;
  const effectiveStart = Math.max(start, periodStart);
  const effectiveEnd = Math.min(end, periodEnd);
  if (effectiveEnd < effectiveStart) return 0;
  const day = 86_400_000;
  return ((effectiveEnd - effectiveStart) / day + 1) / ((periodEnd - periodStart) / day + 1);
}

function utcDate(value: string) {
  const [year, month, day] = value.slice(0, 10).split("-").map(Number);
  return Date.UTC(year, month - 1, day);
}

function text(value: unknown) {
  if (value == null) return "";
  return String(value);
}
