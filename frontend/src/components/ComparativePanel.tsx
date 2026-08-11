import { useEffect, useMemo, useState } from "react";
import type {
  EngagementState,
  EngagementStateUpdatePayload,
  ComparativeReviewItem,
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
  onUpdateState: (payload: EngagementStateUpdatePayload) => Promise<boolean | void>;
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
  const uploadFormat = "XLSX" as const;
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadFileInputKey, setUploadFileInputKey] = useState(0);
  const [analysis, setAnalysis] = useState<SourceAnalysisResponse | null>(null);
  const [limitationsAcknowledged, setLimitationsAcknowledged] = useState(false);
  const analysisRequestId = useMemo(() => ({ current: 0 }), []);
  const [versionActionComment, setVersionActionComment] = useState("");
  const comparativeVersion = state?.source_data.comparative_source_version;
  const versionValidations = comparativeVersion?.validations ?? [];
  const reviewItems = comparativeVersion?.review_items ?? [];
  const reviewExceptions = comparativeVersion?.exceptions ?? [];
  const periodGate = comparativePeriodGate(state);
  const hasBlockingVersionValidation = versionValidations.some((issue) => issue.severity === "HARD_BLOCK");
  const comparativeVersionPeriodMatches = samePeriod(comparativeVersion?.expected_period, comparativeVersion?.selected_period);
  const comparativeVersionApprovalBlocked = hasBlockingVersionValidation
    || comparativeVersion?.completeness?.is_complete !== true
    || !comparativeVersionPeriodMatches;
  const manualEntriesValid = Object.values(entries).every((entry) => validUnsignedDecimal(entry.debit) && validUnsignedDecimal(entry.credit));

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
    setVersionActionComment("");
  }, [comparativeVersion?.status, comparativeVersion?.version_id]);

  async function chooseSource(nextSource: string) {
    analysisRequestId.current += 1;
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
    if (!uploadFile || !periodGate.valid) return;
    const file = uploadFile;
    const requestId = ++analysisRequestId.current;
    setAnalysis(null);
    try {
      const response = await onAnalyzeSource(file, "PRIOR_FINANCIAL_STATEMENTS", uploadFormat, undefined, limitationsAcknowledged);
      if (requestId === analysisRequestId.current) {
        setUploadFile(null);
        setUploadFileInputKey((current) => current + 1);
        setAnalysis(response);
      }
    } catch {
      // The parent displays the API error; keep the local file available for retry.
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
    const byLedgerId: Record<string, string | null> = {};
    const byLedgerName: Record<string, string | null> = {};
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
      <p className={`period-context comparative-period-context ${periodGate.valid ? "" : "invalid"}`}>Expected immediately preceding period: {periodRange(state?.entity.comparative_period?.start, state?.entity.comparative_period?.end)}</p>
      {!periodGate.valid ? <Alert tone="error">{periodGate.message} Previous-statement upload is unavailable until the engagement period is corrected.</Alert> : null}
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
          <span><strong>Upload previous financial statements</strong><small>Analyse an Excel workbook and propose only the exact immediately preceding period.</small></span>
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
            <div className="format-choice"><span>Previous statements format</span><strong>Excel workbook (.xlsx) · recommended</strong><small>PDF and scanned-document analysis is temporarily unavailable while its security controls are completed.</small></div>
            <div className="field"><span>Previous-year source file</span><FileField accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" disabled={busy || !canEditComparatives || !periodGate.valid} fileName={uploadFile?.name} help="The original workbook is deleted immediately after analysis." key={uploadFileInputKey} label="Select previous statements Excel workbook" onChange={(fileList) => setUploadFile(Array.from(fileList ?? [])[0] ?? null)} /></div>
          </div>
          <Alert>Only amounts headed by {periodGate.valid ? periodRange(state?.entity.comparative_period?.start, state?.entity.comparative_period?.end) : "the configured exact previous period"} will be proposed. Other period columns are ignored.</Alert>
          <label className="check-row"><input checked={limitationsAcknowledged} disabled={!periodGate.valid} onChange={(event: { target: { checked: boolean } }) => setLimitationsAcknowledged(event.target.checked)} type="checkbox" /><span>I understand that Lexical reads clear values and period headings only; it does not run formulas, macros, or external links.</span></label>
          <button className="primary" disabled={busy || !canEditComparatives || !periodGate.valid || !uploadFile || !limitationsAcknowledged} onClick={() => void analyzeComparativeSource()} type="button">{busy ? "Analysing…" : "Analyse previous statements"}</button>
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
                        <td><input aria-invalid={!validUnsignedDecimal(entry.debit)} aria-label={`${ledger.ledger_name} prior-year debit`} disabled={!canEditComparatives} inputMode="decimal" onChange={(event: InputValueEvent) => updateEntry(key, "debit", event.target.value)} pattern="\d+(\.\d+)?" type="text" value={entry.debit} /></td>
                        <td><input aria-invalid={!validUnsignedDecimal(entry.credit)} aria-label={`${ledger.ledger_name} prior-year credit`} disabled={!canEditComparatives} inputMode="decimal" onChange={(event: InputValueEvent) => updateEntry(key, "credit", event.target.value)} pattern="\d+(\.\d+)?" type="text" value={entry.credit} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {!manualEntriesValid ? <Alert tone="error">Enter amounts using digits and an optional decimal point only.</Alert> : null}
            <button className="primary" disabled={busy || !canEditComparatives || !manualEntriesValid} onClick={() => void saveManualComparatives()} type="button">Save comparative figures</button>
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
          {comparativeVersion.expected_period && comparativeVersion.selected_period ? <dl className="analysis-facts comparative-review-periods"><div><dt>Expected previous period</dt><dd>{periodRange(comparativeVersion.expected_period.start, comparativeVersion.expected_period.end)}</dd></div><div><dt>Period found in source</dt><dd>{periodRange(comparativeVersion.selected_period.start, comparativeVersion.selected_period.end)}</dd></div></dl> : <Alert tone="error">Period review evidence is unavailable. Submit a new source version before approval.</Alert>}
          {!comparativeVersionPeriodMatches ? <Alert tone="error">The source period does not exactly match the expected previous period. Approval is blocked.</Alert> : null}
          {comparativeVersion.completeness?.is_complete === false ? <Alert tone="error">This comparative set is incomplete. Missing statement lines: {comparativeVersion.completeness.missing_targets.map(friendlyTarget).join(", ")}.</Alert> : null}
          {versionValidations.length ? <><p className="review-exception-summary" role="status">Review {versionValidations.length} validation {versionValidations.length === 1 ? "finding" : "findings"} before approval.</p><ul aria-label="Persisted comparative validations" className="analysis-issue-list">{versionValidations.map((issue) => <li className={`analysis-issue ${issue.severity.toLowerCase()}`} key={`${issue.code}-${issue.message}`}><strong>{friendlyIssueTitle(issue.code)}</strong><span>{friendlySeverity(issue.severity)}</span><p>{issue.message}</p><details className="technical-detail"><summary>Technical detail</summary><code>{issue.code}</code></details></li>)}</ul></> : <Alert tone="success">No persisted validation exceptions.</Alert>}
          {reviewExceptions.length ? <ReviewItemsTable caption="Edits, mappings, and exclusions requiring reviewer attention" items={reviewExceptions} label="Comparative exceptions" /> : <Alert tone="success">No figures were edited, remapped, or excluded.</Alert>}
          <ReviewItemsTable caption="Every figure in the persisted comparative set" items={reviewItems} label="All comparative figures" />
          {canPrepare && comparativeVersion.status === "PREPARER_CONFIRMED" ? <div className="version-action-box">{comparativeVersionApprovalBlocked ? <Alert tone="error">Correct the period, completeness, and mandatory validation findings before submitting this set.</Alert> : null}<label className="field"><span>Submission note for reviewer</span><textarea onChange={(event: InputValueEvent) => setVersionActionComment(event.target.value)} value={versionActionComment} /></label><button className="primary" disabled={busy || comparativeVersionApprovalBlocked} onClick={() => void onSubmitComparativeSourceVersion(versionActionComment.trim())} type="button">Submit comparative set for review</button></div> : null}
          {canPrepare && comparativeVersion.status === "CHANGES_REQUESTED" ? <Alert tone="warning">Upload and confirm a corrected source to create a new version before resubmission.</Alert> : null}
          {canReview && comparativeVersion.status === "SUBMITTED" ? <div className="version-action-box">{comparativeVersionApprovalBlocked ? <Alert tone="error">Approval is blocked until the period, completeness, and mandatory validation checks all pass.</Alert> : null}<label className="field"><span>Reviewer comment</span><textarea onChange={(event: InputValueEvent) => setVersionActionComment(event.target.value)} value={versionActionComment} /></label><div className="action-row"><button disabled={busy || !versionActionComment.trim()} onClick={() => void onReviewComparativeSourceVersion(false, versionActionComment.trim())} type="button">Return for changes</button><button className="primary" disabled={busy || comparativeVersionApprovalBlocked} onClick={() => void onReviewComparativeSourceVersion(true, versionActionComment.trim())} type="button">Approve reviewed figures</button></div></div> : null}
          {comparativeVersion.status === "REVIEWER_APPROVED" ? <Alert tone="success">The reviewer approved this comparative set. A later edit will create a new version and invalidate this approval.</Alert> : null}
          <p className="raw-deletion-receipt">Original uploaded file not retained. Re-upload the source if the reviewer needs to inspect its visual layout again.</p>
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

function ReviewItemsTable({ caption, items, label }: { caption: string; items: ComparativeReviewItem[]; label: string }) {
  if (!items.length) return <Alert tone="warning">No persisted figures are available for review.</Alert>;
  return (
    <div aria-label={label} className="table-wrap" role="region" tabIndex={0}>
      <table aria-label={label} className="compact-table comparative-review-table">
        <caption>{caption}</caption>
        <thead><tr><th scope="col">Statement line</th><th scope="col">Action</th><th scope="col">Proposed amount</th><th scope="col">Accepted amount</th><th scope="col">Reason</th></tr></thead>
        <tbody>{items.map((item) => <tr key={`${item.fact_id}-${item.action}`}><td><strong>{item.target_label || "Excluded source line"}</strong>{item.target_code ? <details className="technical-detail"><summary>Technical detail</summary><code>{item.target_code}</code></details> : null}</td><td>{friendlyAction(item.action)}</td><td>{item.proposed_amount == null ? "—" : formatDecimalString(item.proposed_amount)}</td><td>{item.accepted_amount == null ? "—" : formatDecimalString(item.accepted_amount)}</td><td>{item.reason || "No change recorded"}</td></tr>)}</tbody>
      </table>
    </div>
  );
}

function ledgerKey(ledger: TrialBalanceLedger) {
  return ledger.ledger_id || ledger.ledger_name;
}

function entryFromLedger(ledger: TrialBalanceLedger): Entry {
  const value = String(ledger.closing_balance_py ?? "0").trim();
  if (decimalSign(value) === 0) return { credit: "", debit: "" };
  return decimalSign(value) > 0 ? { credit: absoluteDecimal(value), debit: "" } : { credit: "", debit: absoluteDecimal(value) };
}

function comparativeValue(entry: Entry): string | null {
  if (entry.debit !== "") return decimalSign(entry.debit) === 0 ? "0" : `-${absoluteDecimal(entry.debit)}`;
  if (entry.credit !== "") return absoluteDecimal(entry.credit);
  return null;
}

function decimalSign(value: string) {
  const normalized = value.trim();
  if (!/^[+-]?\d+(?:\.\d+)?$/.test(normalized) || /^[+-]?0+(?:\.0+)?$/.test(normalized)) return 0;
  return normalized.startsWith("-") ? -1 : 1;
}

function absoluteDecimal(value: string) {
  return value.trim().replace(/^[+-]/, "");
}

function validUnsignedDecimal(value: string) {
  return value === "" || /^\d+(?:\.\d+)?$/.test(value);
}

function currentBalanceLabel(value: number | string) {
  const raw = String(value).trim();
  const debit = raw.startsWith("-");
  return `${formatDecimalString(raw.replace(/^[+-]/, ""))} ${debit ? "Dr" : "Cr"}`;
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

function comparativePeriodGate(state: EngagementState | null) {
  const start = state?.entity.comparative_period?.start;
  const end = state?.entity.comparative_period?.end;
  const currentStart = state?.period?.start;
  if (!start || !end) return { message: "Configure the exact immediately preceding reporting period first.", valid: false };
  if (!isIsoDate(start) || !isIsoDate(end) || start > end) return { message: "The configured previous reporting period is invalid.", valid: false };
  if (!currentStart || !isIsoDate(currentStart)) return { message: "Configure the current reporting period before adding previous-year statements.", valid: false };
  if (end >= currentStart) return { message: "The previous reporting period must end before the current reporting period starts.", valid: false };
  return { message: "", valid: true };
}

function isIsoDate(value: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(Date.parse(`${value}T00:00:00Z`));
}

function friendlySeverity(severity: string) {
  if (severity === "HARD_BLOCK" || severity === "ERROR") return "Must be corrected";
  if (severity === "REVIEW_REQUIRED" || severity === "WARNING") return "Needs review";
  return "Information";
}

function friendlyIssueTitle(code: string) {
  const labels: Record<string, string> = {
    COMPARATIVE_PERIOD_MISMATCH: "Previous-year period does not match",
    COMPARATIVE_INCOMPLETE: "Previous-year figures are incomplete",
  };
  return labels[code] ?? friendlyTarget(code);
}

function friendlyTarget(value: string) {
  return value.toLocaleLowerCase().replace(/_/g, " ").replace(/^.|\s./g, (character) => character.toLocaleUpperCase());
}

function friendlyAction(action: ComparativeReviewItem["action"]) {
  if (action === "AMOUNT_EDITED") return "Amount edited";
  if (action === "MAPPED") return "Mapped by preparer";
  if (action === "EXCLUDED") return "Excluded";
  return "Accepted as proposed";
}

function samePeriod(expected?: { start: string; end: string }, selected?: { start: string; end: string }) {
  return Boolean(expected && selected && expected.start === selected.start && expected.end === selected.end);
}

function formatDecimalString(value: string) {
  const match = value.trim().match(/^([+-]?)(\d+)(?:\.(\d+))?$/);
  if (!match) return value;
  const integer = match[2].replace(/^0+(?=\d)/, "") || "0";
  const fraction = match[3] ?? "";
  const lastThree = integer.slice(-3);
  const leading = integer.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",");
  const grouped = leading ? `${leading},${lastThree}` : lastThree;
  const displayedFraction = fraction.length < 2 ? fraction.padEnd(2, "0") : fraction;
  const sign = match[1] === "-" && !/^0(?:\.0*)?$/.test(`${integer}.${fraction}`) ? "-" : "";
  return `${sign}${grouped}.${displayedFraction}`;
}

function comparativeVersionLabel(status: string) {
  if (status === "PREPARER_CONFIRMED") return "Preparer confirmed";
  if (status === "SUBMITTED") return "Awaiting reviewer";
  if (status === "REVIEWER_APPROVED") return "Reviewer approved";
  if (status === "CHANGES_REQUESTED") return "Changes requested";
  return "Superseded";
}
