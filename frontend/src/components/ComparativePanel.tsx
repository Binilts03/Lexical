import { useEffect, useMemo, useState } from "react";
import type {
  EngagementState,
  EngagementStateUpdatePayload,
  PriorEngagementCandidate,
  SourceAnalysisCommitPayload,
  SourceAnalysisFormat,
  SourceAnalysisPurpose,
  SourceAnalysisResponse,
  TrialBalanceLedger,
} from "../api/types";
import { Alert, FileField } from "./Primitives";
import { money } from "../workflow/format";
import { displayDate, statementBasisLabel } from "../workflow/model";
import { SourceAnalysisReview } from "./SourceAnalysisReview";

type Entry = { credit: string; debit: string };
type InputValueEvent = { target: { value: string } };
const EMPTY_CANDIDATES: PriorEngagementCandidate[] = [];
const EMPTY_LEDGERS: TrialBalanceLedger[] = [];

interface ComparativePanelProps {
  busy: boolean;
  canPrepare: boolean;
  canReview: boolean;
  onAnalyzeSource: (file: File, purpose: SourceAnalysisPurpose, sourceFormat: SourceAnalysisFormat, positiveValuesRepresent?: "DEBIT" | "CREDIT", preprocessingAcknowledged?: boolean) => Promise<SourceAnalysisResponse>;
  onApplyPrior: (priorEngagementId: string) => Promise<void>;
  onCommitSourceAnalysis: (payload: SourceAnalysisCommitPayload) => Promise<void>;
  onPreviewPrior: (priorEngagementId: string) => Promise<void>;
  onReviewComparativeSourceVersion: (approve: boolean, comment: string) => Promise<void>;
  onSubmitComparativeSourceVersion: (comment: string) => Promise<void>;
  onUpdateState: (payload: EngagementStateUpdatePayload) => Promise<void>;
  priorCandidates: PriorEngagementCandidate[];
  rollForwardPreview: Record<string, unknown> | null;
  state: EngagementState | null;
}

export function ComparativePanel({
  busy,
  canPrepare,
  canReview,
  onAnalyzeSource,
  onApplyPrior,
  onCommitSourceAnalysis,
  onPreviewPrior,
  onReviewComparativeSourceVersion,
  onSubmitComparativeSourceVersion,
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
  const [selectedMethod, setSelectedMethod] = useState(() => comparativeMethod(source));
  const [uploadFormat, setUploadFormat] = useState<"XLSX" | "PDF">("XLSX");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadFileInputKey, setUploadFileInputKey] = useState(0);
  const [analysis, setAnalysis] = useState<SourceAnalysisResponse | null>(null);
  const [limitationsAcknowledged, setLimitationsAcknowledged] = useState(false);
  const analysisRequestId = useMemo(() => ({ current: 0 }), []);
  const [versionActionComment, setVersionActionComment] = useState("");
  const comparativeVersion = state?.source_data.comparative_source_version;
  const versionFacts = comparativeVersion?.facts ?? [];
  const versionEdits = comparativeVersion?.edits ?? [];
  const versionValidations = comparativeVersion?.validations ?? [];

  useEffect(() => {
    setEntries(Object.fromEntries(ledgers.map((ledger) => [ledgerKey(ledger), entryFromLedger(ledger)])));
  }, [state?.meta.engagement_id, source, ledgers]);

  useEffect(() => {
    const recommended = candidates.find((candidate) => candidate.is_recommended) ?? candidates[0];
    setSelectedPriorId((current) => candidates.some((candidate) => candidate.engagement_id === current)
      ? current
      : recommended?.engagement_id || "");
  }, [candidates]);

  useEffect(() => {
    analysisRequestId.current += 1;
    setSelectedMethod(comparativeMethod(source));
    setUploadFile(null);
    setAnalysis(null);
    setLimitationsAcknowledged(false);
    setUploadFileInputKey((current) => current + 1);
  }, [source, state?.meta.engagement_id]);

  useEffect(() => {
    analysisRequestId.current += 1;
    setUploadFile(null);
    setAnalysis(null);
    setLimitationsAcknowledged(false);
    setUploadFileInputKey((current) => current + 1);
  }, [uploadFormat]);

  useEffect(() => {
    setVersionActionComment("");
  }, [comparativeVersion?.status, comparativeVersion?.version_id]);

  async function chooseSource(nextSource: string) {
    setSelectedMethod(nextSource);
    setUploadFile(null);
    setAnalysis(null);
    setUploadFileInputKey((current) => current + 1);
    if (nextSource === "ZERO_FIRST_YEAR") {
      await onUpdateState({ comparative_source: "ZERO_FIRST_YEAR", is_first_year: true });
      return;
    }
    if (nextSource === "MANUAL_ENTRY") {
      await onUpdateState({ comparative_source: "MANUAL_ENTRY", is_first_year: false });
    }
  }

  async function analyzeComparativeSource() {
    if (!uploadFile) return;
    const file = uploadFile;
    const requestId = ++analysisRequestId.current;
    setUploadFile(null);
    setUploadFileInputKey((current) => current + 1);
    setAnalysis(null);
    try {
      const response = await onAnalyzeSource(file, "PRIOR_FINANCIAL_STATEMENTS", uploadFormat, undefined, limitationsAcknowledged);
      if (requestId === analysisRequestId.current) setAnalysis(response);
    } catch {
      // The parent displays the API error; the raw file has already been cleared.
    }
  }

  async function commitComparativeSource(payload: SourceAnalysisCommitPayload) {
    try {
      await onCommitSourceAnalysis(payload);
      setAnalysis(null);
    } catch {
      // Keep the in-memory analysis available so the preparer can retry confirmation.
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
      <p className="period-context comparative-period-context">Expected immediately preceding period: {periodRange(state?.period?.comparative_start, state?.period?.comparative_end)}</p>
      <div aria-disabled={!canEditComparatives} className="role-fieldset">
      <fieldset className="choice-grid" disabled={busy || !canEditComparatives}>
        <legend>Comparative source</legend>
        <label className={selectedMethod === "ZERO_FIRST_YEAR" ? "choice-card selected" : "choice-card"}>
          <input checked={selectedMethod === "ZERO_FIRST_YEAR"} name="comparative-source" onChange={() => void chooseSource("ZERO_FIRST_YEAR")} type="radio" />
          <span><strong>First financial statements</strong><small>Use nil comparatives only when the entity has no preceding reporting period.</small></span>
        </label>
        <label className={selectedMethod === "MANUAL_ENTRY" ? "choice-card selected" : "choice-card"}>
          <input checked={selectedMethod === "MANUAL_ENTRY"} name="comparative-source" onChange={() => void chooseSource("MANUAL_ENTRY")} type="radio" />
          <span><strong>Enter prior-year balances</strong><small>Provide debit or credit balances ledger by ledger when no prior engagement is available.</small></span>
        </label>
        <label className={selectedMethod === "PRIOR_ENGAGEMENT" ? "choice-card selected" : "choice-card"}>
          <input checked={selectedMethod === "PRIOR_ENGAGEMENT"} disabled={!candidates.length} name="comparative-source" onChange={() => void chooseSource("PRIOR_ENGAGEMENT")} type="radio" />
          <span><strong>Use a prior engagement</strong><small>{candidates.length ? "Roll forward the preceding period and preserve source lineage." : "No earlier engagement exists for this client."}</small></span>
        </label>
        <label className={selectedMethod === "UPLOADED_STATEMENTS" ? "choice-card selected" : "choice-card"}>
          <input checked={selectedMethod === "UPLOADED_STATEMENTS"} disabled={!canPrepare} name="comparative-source" onChange={() => void chooseSource("UPLOADED_STATEMENTS")} type="radio" />
          <span><strong>Upload previous financial statements</strong><small>Analyse Excel or PDF and propose only the exact immediately preceding period.</small></span>
        </label>
      </fieldset>

      {selectedMethod === "PRIOR_ENGAGEMENT" && candidates.length ? (
        <div className="prior-engagement-control">
          <label className="field">
            <span>Prior engagement</span>
            <select disabled={busy || !canEditComparatives} onChange={(event: InputValueEvent) => setSelectedPriorId(event.target.value)} value={selectedPriorId}>
              {candidates.map((candidate) => (
                <option key={candidate.engagement_id} value={candidate.engagement_id}>
                  {displayDate(candidate.period_start)} to {displayDate(candidate.period_end)} - {statementBasisLabel(candidate.statement_basis)}{candidate.is_recommended ? " (recommended)" : ""}
                </option>
              ))}
            </select>
          </label>
          <div className="action-row">
            <button disabled={busy || !canEditComparatives || !selectedPriorId} onClick={() => void onPreviewPrior(selectedPriorId)} type="button">Preview roll-forward</button>
            <button className="primary" disabled={busy || !canEditComparatives || !selectedPriorId || rollForwardPreview?.prior_engagement_id !== selectedPriorId} onClick={() => void onApplyPrior(selectedPriorId)} type="button">Apply prior engagement</button>
          </div>
          {rollForwardPreview ? <RollForwardSummary preview={rollForwardPreview} /> : null}
        </div>
      ) : null}

      {selectedMethod === "UPLOADED_STATEMENTS" && canPrepare ? (
        <div className="prior-statement-upload">
          <div className="source-selector-grid">
            <label className="field"><span>Previous statements format</span><select disabled={busy || !canEditComparatives} onChange={(event: InputValueEvent) => setUploadFormat(event.target.value as "XLSX" | "PDF")} value={uploadFormat}><option value="XLSX">Excel workbook (.xlsx)</option><option value="PDF">PDF financial statements</option></select><small>Born-digital PDFs are preferred. All PDF figures require confirmation.</small></label>
            <div className="field"><span>Previous-year source file</span><FileField accept={uploadFormat === "XLSX" ? ".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" : ".pdf,application/pdf"} disabled={busy || !canEditComparatives} fileName={uploadFile?.name} help="The original file is deleted immediately after analysis." key={uploadFileInputKey} label={`Select previous statements ${uploadFormat === "XLSX" ? "Excel workbook" : "PDF"}`} onChange={(fileList) => setUploadFile(Array.from(fileList ?? [])[0] ?? null)} /></div>
          </div>
          <label className="check-row"><input checked={limitationsAcknowledged} onChange={(event: { target: { checked: boolean } }) => setLimitationsAcknowledged(event.target.checked)} type="checkbox" /><span>I understand that formulas, active PDF content, scans without text, and ambiguous period columns cannot be imported automatically.</span></label>
          <button className="primary" disabled={busy || !canEditComparatives || !uploadFile || !limitationsAcknowledged} onClick={() => void analyzeComparativeSource()} type="button">{busy ? "Analysing…" : "Analyse previous statements"}</button>
          {analysis ? <SourceAnalysisReview analysisResponse={analysis} busy={busy} onCommit={commitComparativeSource} onDiscard={() => setAnalysis(null)} /> : null}
        </div>
      ) : null}

      {selectedMethod === "MANUAL_ENTRY" ? (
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
                        <td><input aria-label={`${ledger.ledger_name} prior-year debit`} disabled={!canEditComparatives} inputMode="decimal" min="0" onChange={(event: InputValueEvent) => updateEntry(key, "debit", event.target.value)} step="0.01" type="number" value={entry.debit} /></td>
                        <td><input aria-label={`${ledger.ledger_name} prior-year credit`} disabled={!canEditComparatives} inputMode="decimal" min="0" onChange={(event: InputValueEvent) => updateEntry(key, "credit", event.target.value)} step="0.01" type="number" value={entry.credit} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <button className="primary" disabled={busy || !canEditComparatives} onClick={() => void saveManualComparatives()} type="button">Save comparative figures</button>
          </div>
        ) : <Alert tone="warning">Import the current-year trial balance before entering ledger-level comparative figures.</Alert>
      ) : null}
      {comparativeVersion ? (
        <section aria-label="Comparative source review status" className="comparative-version-review">
          <div className="section-heading-row">
            <div><h4>Uploaded comparative set · version {comparativeVersion.version_number}</h4><p>{comparativeVersion.source_format} · {displayDate(comparativeVersion.period_start)} to {displayDate(comparativeVersion.period_end)}</p></div>
            <span className={`status-pill ${comparativeVersion.status === "REVIEWER_APPROVED" ? "ok" : "warning"}`}>{comparativeVersionLabel(comparativeVersion.status)}</span>
          </div>
          {comparativeVersion.review_comment ? <Alert tone={comparativeVersion.status === "CHANGES_REQUESTED" ? "warning" : "neutral"}>Reviewer comment: {comparativeVersion.review_comment}</Alert> : null}
          {versionValidations.length ? <ul aria-label="Persisted comparative validations" className="analysis-issue-list">{versionValidations.map((issue) => <li className={`analysis-issue ${issue.severity.toLowerCase()}`} key={`${issue.code}-${issue.message}`}><strong>{issue.code}</strong><span>{issue.severity.replace(/_/g, " ")}</span><p>{issue.message}</p></li>)}</ul> : <Alert tone="success">No persisted validation exceptions.</Alert>}
          {versionEdits.length ? <div className="table-wrap"><table aria-label="Comparative edits and exclusions" className="compact-table"><thead><tr><th>Action</th><th>Target</th><th>Accepted amount</th><th>Reason</th></tr></thead><tbody>{versionEdits.map((edit) => <tr key={`${edit.fact_id}-${edit.action}`}><td>{edit.action.replace(/_/g, " ")}</td><td>{edit.target_code || "Excluded source line"}</td><td>{edit.accepted_amount == null ? "-" : money(edit.accepted_amount)}</td><td>{edit.reason}</td></tr>)}</tbody></table></div> : null}
          <div className="table-wrap"><table aria-label="Accepted comparative figures" className="compact-table"><thead><tr><th>Canonical statement target</th><th>Accepted amount</th></tr></thead><tbody>{versionFacts.map((fact) => <tr key={fact.fact_id}><td>{fact.key}</td><td>{money(fact.amount)}</td></tr>)}</tbody></table></div>
          {canPrepare && comparativeVersion.status === "PREPARER_CONFIRMED" ? <div className="version-action-box"><label className="field"><span>Submission note for reviewer</span><textarea onChange={(event: InputValueEvent) => setVersionActionComment(event.target.value)} value={versionActionComment} /></label><button className="primary" disabled={busy} onClick={() => void onSubmitComparativeSourceVersion(versionActionComment.trim())} type="button">Submit comparative set for review</button></div> : null}
          {canPrepare && comparativeVersion.status === "CHANGES_REQUESTED" ? <Alert tone="warning">Upload and confirm a corrected source to create a new version before resubmission.</Alert> : null}
          {canReview && comparativeVersion.status === "SUBMITTED" ? <div className="version-action-box"><label className="field"><span>Reviewer comment</span><textarea onChange={(event: InputValueEvent) => setVersionActionComment(event.target.value)} value={versionActionComment} /></label><div className="action-row"><button disabled={busy || !versionActionComment.trim()} onClick={() => void onReviewComparativeSourceVersion(false, versionActionComment.trim())} type="button">Return for changes</button><button className="primary" disabled={busy} onClick={() => void onReviewComparativeSourceVersion(true, versionActionComment.trim())} type="button">Approve comparative set</button></div></div> : null}
          {comparativeVersion.status === "REVIEWER_APPROVED" ? <Alert tone="success">The reviewer approved this comparative set. A later edit will create a new version and invalidate this approval.</Alert> : null}
          <p className="raw-deletion-receipt">Original uploaded file not retained.</p>
        </section>
      ) : null}
      </div>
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
  if (source === "EXCEL_IMPORT" || source === "STATEMENT_IMPORT") return "Confirmed uploaded statements";
  return "Source required";
}

function comparativeMethod(source: string) {
  if (source === "ZERO_FIRST_YEAR" || source === "MANUAL_ENTRY" || source === "PRIOR_ENGAGEMENT") return source;
  if (source === "EXCEL_IMPORT" || source === "STATEMENT_IMPORT") return "UPLOADED_STATEMENTS";
  return "";
}

function periodRange(start?: string | null, end?: string | null) {
  if (!start || !end) return "Not configured";
  return `${displayDate(start)} to ${displayDate(end)}`;
}

function comparativeVersionLabel(status: string) {
  if (status === "PREPARER_CONFIRMED") return "Preparer confirmed";
  if (status === "SUBMITTED") return "Awaiting reviewer";
  if (status === "REVIEWER_APPROVED") return "Reviewer approved";
  if (status === "CHANGES_REQUESTED") return "Changes requested";
  return "Superseded";
}
