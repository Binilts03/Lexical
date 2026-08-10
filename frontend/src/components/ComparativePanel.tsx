import { useEffect, useState } from "react";
import type { EngagementState, EngagementStateUpdatePayload, PriorEngagementCandidate, TrialBalanceLedger } from "../api/types";
import { Alert } from "./Primitives";
import { money } from "../workflow/format";
import { displayDate, statementBasisLabel } from "../workflow/model";

type Entry = { credit: string; debit: string };
type InputValueEvent = { target: { value: string } };
const EMPTY_CANDIDATES: PriorEngagementCandidate[] = [];
const EMPTY_LEDGERS: TrialBalanceLedger[] = [];

interface ComparativePanelProps {
  busy: boolean;
  canPrepare: boolean;
  canReview: boolean;
  onApplyPrior: (priorEngagementId: string) => Promise<void>;
  onPreviewPrior: (priorEngagementId: string) => Promise<void>;
  onUpdateState: (payload: EngagementStateUpdatePayload) => Promise<void>;
  priorCandidates: PriorEngagementCandidate[];
  rollForwardPreview: Record<string, unknown> | null;
  state: EngagementState | null;
}

export function ComparativePanel({
  busy,
  canPrepare,
  canReview,
  onApplyPrior,
  onPreviewPrior,
  onUpdateState,
  priorCandidates,
  rollForwardPreview,
  state,
}: ComparativePanelProps) {
  const source = state?.entity.comparative_period?.source ?? "NONE";
  const ledgers = state?.source_data.trial_balance ?? EMPTY_LEDGERS;
  const candidates = priorCandidates ?? EMPTY_CANDIDATES;
  const manualComparativesLocked = source === "MANUAL_ENTRY" && ledgers.some((ledger) => ledger.closing_balance_py !== null);
  const canEditComparatives = canReview || (canPrepare && !manualComparativesLocked);
  const [entries, setEntries] = useState<Record<string, Entry>>({});
  const [selectedPriorId, setSelectedPriorId] = useState("");

  useEffect(() => {
    setEntries(Object.fromEntries(ledgers.map((ledger) => [ledgerKey(ledger), entryFromLedger(ledger)])));
  }, [state?.meta.engagement_id, source, ledgers]);

  useEffect(() => {
    const recommended = candidates.find((candidate) => candidate.is_recommended) ?? candidates[0];
    setSelectedPriorId((current) => current || recommended?.engagement_id || "");
  }, [candidates]);

  async function chooseSource(nextSource: string) {
    if (nextSource === "ZERO_FIRST_YEAR") {
      await onUpdateState({ comparative_source: "ZERO_FIRST_YEAR", is_first_year: true });
      return;
    }
    if (nextSource === "MANUAL_ENTRY") {
      await onUpdateState({ comparative_source: "MANUAL_ENTRY", is_first_year: false });
    }
  }

  async function saveManualComparatives() {
    const byLedgerId: Record<string, number | null> = {};
    const byLedgerName: Record<string, number | null> = {};
    for (const ledger of ledgers) {
      const entry = entries[ledgerKey(ledger)] ?? { credit: "", debit: "" };
      const value = comparativeValue(entry);
      if (ledger.ledger_id) byLedgerId[ledger.ledger_id] = value;
      else byLedgerName[ledger.ledger_name] = value;
    }
    await onUpdateState({
      comparative_balances: { by_ledger_id: byLedgerId, by_ledger_name: byLedgerName },
      comparative_source: "MANUAL_ENTRY",
      is_first_year: false,
    });
  }

  return (
    <section className="panel comparative-panel">
      <div className="section-heading-row">
        <div>
          <h3>Comparative figures</h3>
          <p className="muted">Choose where the prior-year corresponding figures come from. They appear beside current-year amounts in the statements and notes.</p>
        </div>
        <span className={`status-pill ${source === "NONE" ? "warning" : "ok"}`}>{sourceLabel(source)}</span>
      </div>

      {manualComparativesLocked && !canReview ? <Alert tone="warning">Manual comparative figures are locked after their initial save. An assigned reviewer or firm administrator can amend them.</Alert> : null}
      <fieldset className="role-fieldset" disabled={!canEditComparatives}>
      <fieldset className="choice-grid" disabled={busy}>
        <legend>Comparative source</legend>
        <label className={source === "ZERO_FIRST_YEAR" ? "choice-card selected" : "choice-card"}>
          <input checked={source === "ZERO_FIRST_YEAR"} name="comparative-source" onChange={() => void chooseSource("ZERO_FIRST_YEAR")} type="radio" />
          <span><strong>First financial statements</strong><small>Use nil comparatives only when the entity has no preceding reporting period.</small></span>
        </label>
        <label className={source === "MANUAL_ENTRY" ? "choice-card selected" : "choice-card"}>
          <input checked={source === "MANUAL_ENTRY"} name="comparative-source" onChange={() => void chooseSource("MANUAL_ENTRY")} type="radio" />
          <span><strong>Enter prior-year balances</strong><small>Provide debit or credit balances ledger by ledger when no prior engagement is available.</small></span>
        </label>
        <label className={source === "PRIOR_ENGAGEMENT" ? "choice-card selected" : "choice-card"}>
          <input checked={source === "PRIOR_ENGAGEMENT"} disabled={!candidates.length} name="comparative-source" readOnly type="radio" />
          <span><strong>Use a prior engagement</strong><small>{candidates.length ? "Roll forward the preceding period and preserve source lineage." : "No earlier engagement exists for this client."}</small></span>
        </label>
      </fieldset>

      {candidates.length ? (
        <div className="prior-engagement-control">
          <label className="field">
            <span>Prior engagement</span>
            <select disabled={busy} onChange={(event: InputValueEvent) => setSelectedPriorId(event.target.value)} value={selectedPriorId}>
              {candidates.map((candidate) => (
                <option key={candidate.engagement_id} value={candidate.engagement_id}>
                  {displayDate(candidate.period_start)} to {displayDate(candidate.period_end)} - {statementBasisLabel(candidate.statement_basis)}{candidate.is_recommended ? " (recommended)" : ""}
                </option>
              ))}
            </select>
          </label>
          <div className="action-row">
            <button disabled={busy || !selectedPriorId} onClick={() => void onPreviewPrior(selectedPriorId)} type="button">Preview roll-forward</button>
            <button className="primary" disabled={busy || !selectedPriorId || !rollForwardPreview} onClick={() => void onApplyPrior(selectedPriorId)} type="button">Apply prior engagement</button>
          </div>
          {rollForwardPreview ? <RollForwardSummary preview={rollForwardPreview} /> : null}
        </div>
      ) : null}

      {source === "MANUAL_ENTRY" ? (
        ledgers.length ? (
          <div className="manual-comparatives">
            <Alert>Enter each prior-year closing balance once, as either debit or credit. Blank rows are treated as nil and remain subject to the comparative completeness check.</Alert>
            <div className="table-wrap">
              <table aria-label="Manual comparative balances" className="compact-table comparative-table">
                <thead><tr><th>Ledger</th><th>Current-year closing</th><th>Prior-year debit</th><th>Prior-year credit</th></tr></thead>
                <tbody>
                  {ledgers.map((ledger) => {
                    const key = ledgerKey(ledger);
                    const entry = entries[key] ?? { credit: "", debit: "" };
                    return (
                      <tr key={key}>
                        <td><strong>{ledger.ledger_name}</strong><small>{ledger.tally_parent_group || "No source group"}</small></td>
                        <td>{currentBalanceLabel(ledger.closing_balance_cy)}</td>
                        <td><input aria-label={`${ledger.ledger_name} prior-year debit`} inputMode="decimal" min="0" onChange={(event: InputValueEvent) => updateEntry(key, "debit", event.target.value)} step="0.01" type="number" value={entry.debit} /></td>
                        <td><input aria-label={`${ledger.ledger_name} prior-year credit`} inputMode="decimal" min="0" onChange={(event: InputValueEvent) => updateEntry(key, "credit", event.target.value)} step="0.01" type="number" value={entry.credit} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <button className="primary" disabled={busy} onClick={() => void saveManualComparatives()} type="button">Save comparative figures</button>
          </div>
        ) : <Alert tone="warning">Import the current-year trial balance before entering ledger-level comparative figures.</Alert>
      ) : null}
      </fieldset>
    </section>
  );

  function updateEntry(key: string, side: keyof Entry, value: string) {
    setEntries((current) => ({
      ...current,
      [key]: {
        credit: side === "credit" ? value : value ? "" : current[key]?.credit ?? "",
        debit: side === "debit" ? value : value ? "" : current[key]?.debit ?? "",
      },
    }));
  }
}

function RollForwardSummary({ preview }: { preview: Record<string, unknown> }) {
  const notes = Array.isArray(preview.notes_to_copy) ? preview.notes_to_copy.length : 0;
  const resets = Array.isArray(preview.note_schedule_sections_requiring_current_year_update)
    ? preview.note_schedule_sections_requiring_current_year_update.length
    : 0;
  return <Alert tone="warning">Preview: {notes} note sections will be copied; {resets} current-year schedule sections will still require update. Current source evidence is not copied from the prior year.</Alert>;
}

function ledgerKey(ledger: TrialBalanceLedger) {
  return ledger.ledger_id || ledger.ledger_name;
}

function entryFromLedger(ledger: TrialBalanceLedger): Entry {
  const value = Number(ledger.closing_balance_py);
  if (!Number.isFinite(value) || value === 0) return { credit: "", debit: "" };
  return value > 0 ? { credit: String(value), debit: "" } : { credit: "", debit: String(Math.abs(value)) };
}

function comparativeValue(entry: Entry) {
  if (entry.debit !== "") return -Number(entry.debit);
  if (entry.credit !== "") return Number(entry.credit);
  return null;
}

function currentBalanceLabel(value: number) {
  const amount = Number(value);
  return `${money(Math.abs(amount))} ${amount < 0 ? "Dr" : "Cr"}`;
}

function sourceLabel(source: string) {
  if (source === "ZERO_FIRST_YEAR") return "First year";
  if (source === "MANUAL_ENTRY") return "Manual entry";
  if (source === "PRIOR_ENGAGEMENT") return "Prior engagement";
  return "Source required";
}
