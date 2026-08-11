import { useEffect, useMemo, useState } from "react";
import type {
  SourceAnalysisCommitPayload,
  SourceAnalysisFact,
  SourceAnalysisResponse,
} from "../api/types";
import { Alert } from "./Primitives";

const EMPTY_UNMAPPED: SourceAnalysisResponse["analysis"]["unmapped_lines"] = [];
const EMPTY_TARGETS: SourceAnalysisResponse["analysis"]["available_targets"] = [];

interface FactDecision {
  acceptedAmount: string;
  excluded: boolean;
  reason: string;
  targetCode: string;
}

interface LedgerDecision {
  reviewed: boolean;
}

export function SourceAnalysisReview({
  analysisResponse,
  busy,
  onCommit,
  onDiscard,
}: {
  analysisResponse: SourceAnalysisResponse;
  busy: boolean;
  onCommit: (payload: SourceAnalysisCommitPayload) => Promise<void>;
  onDiscard: () => void;
}) {
  const { analysis, analysis_token: analysisToken } = analysisResponse;
  const unmappedLines = analysis.unmapped_lines ?? EMPTY_UNMAPPED;
  const availableTargets = analysis.available_targets ?? EMPTY_TARGETS;
  const [attested, setAttested] = useState(false);
  const [periodExpansionConfirmed, setPeriodExpansionConfirmed] = useState(false);
  const [factDecisions, setFactDecisions] = useState<Record<string, FactDecision>>({});
  const [ledgerDecisions, setLedgerDecisions] = useState<Record<string, LedgerDecision>>({});
  const [expired, setExpired] = useState(() => Date.parse(analysis.expires_at) <= Date.now());
  const comparative = analysis.purpose === "PRIOR_FINANCIAL_STATEMENTS";
  const headingId = `source-analysis-${analysis.purpose.toLowerCase()}`;
  const selectedPeriod = periodLabel(analysis.selected_period);
  const expectedPeriod = periodLabel(analysis.expected_period);
  const declarationPeriod = declarationPeriodLabel(analysis.selected_period ?? analysis.expected_period);
  const periodMismatch = comparative && !sameExactPeriod(analysis.expected_period, analysis.selected_period);
  const trialBalanceMismatch = !comparative && Boolean(analysis.tb_summary) && (
    !analysis.tb_summary?.is_tallied
    || !decimalIsZero(analysis.tb_summary.difference)
    || !sameDecimal(analysis.tb_summary.debit_total, analysis.tb_summary.credit_total)
  );
  const hardBlocked = expired || periodMismatch || trialBalanceMismatch || analysis.issues.some((issue) => issue.severity === "HARD_BLOCK");
  const periodExpansionPending = comparative
    && Boolean(analysis.period_expansion_confirmation_required)
    && !periodExpansionConfirmed;

  useEffect(() => {
    setAttested(false);
    setPeriodExpansionConfirmed(false);
    setExpired(Date.parse(analysis.expires_at) <= Date.now());
    setFactDecisions(Object.fromEntries([
      ...analysis.facts.map((fact) => [fact.fact_id, decisionFromFact(fact)] as const),
      ...unmappedLines.map((line) => [line.fact_id, decisionFromUnmapped(line.proposed_amount)] as const),
    ]));
    setLedgerDecisions(Object.fromEntries(
      analysis.ledgers.map((ledger) => [ledger.row_id, { reviewed: false }]),
    ));
    document.getElementById(headingId)?.focus();
    const remaining = Date.parse(analysis.expires_at) - Date.now();
    if (remaining <= 0) return;
    const timer = window.setTimeout(() => setExpired(true), remaining);
    return () => window.clearTimeout(timer);
  }, [analysis.expires_at, analysis.facts, analysisToken, headingId, unmappedLines]);

  const factDecisionsNeedReasons = useMemo(
    () => analysis.facts.some((fact) => needsReason(fact, factDecisions[fact.fact_id]))
      || unmappedLines.some((line) => unmappedNeedsAttention(factDecisions[line.fact_id])),
    [analysis.facts, factDecisions, unmappedLines],
  );
  const ledgerReviewIncomplete = analysis.ledgers.some((ledger) => !ledgerDecisions[ledger.row_id]?.reviewed);
  const decisionsNeedReasons = factDecisionsNeedReasons || ledgerReviewIncomplete;
  const declaration = comparative
    ? `I confirm these corresponding figures are for ${declarationPeriod} and agree to the prior-period financial statements after the recorded edits.`
    : `I reviewed every displayed ledger for ${declarationPeriod} and confirm the proposed figures agree to the final trial balance.`;
  const canCommit = !busy && !hardBlocked && !periodExpansionPending && attested && !decisionsNeedReasons;

  async function commit() {
    if (!canCommit) return;
    await onCommit({
      analysis_token: analysisToken,
      declaration,
      ledger_decisions: analysis.ledgers.map((ledger) => {
        return {
          accepted: true,
          row_id: ledger.row_id,
          reason: null,
        };
      }),
      fact_decisions: [...analysis.facts.map((fact) => {
        const decision = factDecisions[fact.fact_id] ?? decisionFromFact(fact);
        return {
          accepted_amount: decision.excluded ? null : decision.acceptedAmount,
          excluded: decision.excluded,
          fact_id: fact.fact_id,
          target_code: fact.target_code,
          reason: decision.reason.trim() || null,
        };
      }), ...unmappedLines.map((line) => {
        const decision = factDecisions[line.fact_id] ?? decisionFromUnmapped(line.proposed_amount);
        return {
          accepted_amount: decision.excluded ? null : decision.acceptedAmount,
          excluded: decision.excluded,
          fact_id: line.fact_id,
          target_code: decision.targetCode || null,
          reason: decision.reason.trim() || null,
        };
      })],
      period_expansion_confirmed: periodExpansionConfirmed,
    });
  }

  return (
    <section aria-labelledby={headingId} className="source-analysis-review">
      <div className="section-heading-row">
        <div>
          <h3 id={headingId} tabIndex={-1}>Review proposed import</h3>
          <p className="muted">Nothing becomes part of the engagement until you confirm this analysis.</p>
        </div>
        <span aria-live="polite" className={`status-pill ${hardBlocked ? "warning" : "ok"}`} role="status">{hardBlocked ? "Cannot confirm" : "Ready for review"}</span>
      </div>

      <p aria-live="polite" className="raw-deletion-receipt" role="status">
        Original file deleted after analysis. Lexical has not retained the uploaded file.
      </p>

      <dl className="analysis-facts">
        <div><dt>Expected period</dt><dd>{expectedPeriod || "Not available"}</dd></div>
        <div><dt>Selected period</dt><dd>{selectedPeriod || "Not selected"}</dd></div>
        <div><dt>Entity detected</dt><dd>{analysis.entity?.name || "Not detected"}</dd></div>
        <div><dt>Currency and unit</dt><dd>{currencyAndUnitLabel(analysis.currency, analysis.unit)}</dd></div>
      </dl>

      {periodMismatch ? <Alert tone="error">The selected period does not exactly match the expected immediately preceding period. No amounts are shown.</Alert> : null}
      {trialBalanceMismatch ? <Alert tone="error">The trial balance does not tally. Correct the source and upload it again before confirming any figures.</Alert> : null}
      {expired ? <Alert tone="error">This analysis expired. Discard it and upload the source again.</Alert> : null}

      {analysis.ignored_period_labels.length ? (
        <Alert tone="warning">Using {selectedPeriod}. Ignored {analysis.ignored_period_labels.join(", ")}.</Alert>
      ) : null}

      {!hardBlocked && analysis.period_expansion_confirmation_required ? (
        <div className="source-analysis-attestation">
          <Alert tone="warning">The source states only a financial-year label. Confirm the exact dates before any proposed figures are shown.</Alert>
          <label className="check-row">
            <input checked={periodExpansionConfirmed} onChange={(event: { target: { checked: boolean } }) => setPeriodExpansionConfirmed(event.target.checked)} type="checkbox" />
            <span>I confirm that the source label represents {declarationPeriod}.</span>
          </label>
        </div>
      ) : null}

      {analysis.issues.length ? (
        <ul aria-label="Source analysis findings" className="analysis-issue-list">
          {analysis.issues.map((issue) => (
            <li className={`analysis-issue ${issue.severity.toLowerCase()}`} key={`${issue.code}-${issue.message}`} role={issue.severity === "HARD_BLOCK" ? "alert" : undefined}>
              <strong>{issueTitle(issue.code)}</strong><span>{severityLabel(issue.severity)}</span><p>{issue.message}</p>
              <details className="technical-detail"><summary>Technical detail</summary><code>{issue.code}</code></details>
            </li>
          ))}
        </ul>
      ) : <Alert tone="success">No analysis findings require attention.</Alert>}

      {!hardBlocked && !periodExpansionPending && analysis.tb_summary ? <TrialBalanceSummary summary={analysis.tb_summary} /> : null}
      {!hardBlocked && !periodExpansionPending && !comparative && analysis.ledgers.length ? (
        <TrialBalanceLedgerReview decisions={ledgerDecisions} ledgers={analysis.ledgers} onChange={setLedgerDecisions} />
      ) : null}
      {!hardBlocked && !periodExpansionPending && comparative && analysis.facts.length ? (
        <ComparativeFactTable decisions={factDecisions} facts={analysis.facts} onChange={setFactDecisions} />
      ) : null}
      {!hardBlocked && !periodExpansionPending && comparative && unmappedLines.length ? (
        <UnmappedLineTable
          decisions={factDecisions}
          lines={unmappedLines}
          onChange={setFactDecisions}
          targets={availableTargets}
        />
      ) : null}
      {!hardBlocked && !periodExpansionPending && comparative && !analysis.facts.length ? <Alert tone="warning">No corresponding figures were proposed from the selected period.</Alert> : null}

      {!hardBlocked && !periodExpansionPending ? (
        <div className="source-analysis-attestation">
          {factDecisionsNeedReasons ? <Alert tone="warning">Enter a reason for every edited or excluded comparative figure before confirming.</Alert> : null}
          {ledgerReviewIncomplete ? <Alert tone="warning">Review every ledger row before confirming. If a ledger is wrong, correct the source and upload it again.</Alert> : null}
          <label className="check-row">
            <input checked={attested} onChange={(event: { target: { checked: boolean } }) => setAttested(event.target.checked)} type="checkbox" />
            <span>{declaration}</span>
          </label>
        </div>
      ) : hardBlocked ? <Alert tone="error">Correct the blocking findings and upload the source again. No figures can be confirmed from this analysis.</Alert> : null}

      <div className="action-row">
        <button onClick={onDiscard} type="button">Discard analysis</button>
        <button className="primary" disabled={!canCommit} onClick={() => void commit()} type="button">
          {busy ? "Confirming…" : comparative ? "Confirm previous-year figures" : "Confirm and import source"}
        </button>
      </div>
    </section>
  );
}

function TrialBalanceSummary({ summary }: { summary: NonNullable<SourceAnalysisResponse["analysis"]["tb_summary"]> }) {
  return (
    <section aria-label="Trial balance analysis" className="analysis-summary-grid">
      <div><span>Ledgers</span><strong>{summary.ledger_count}</strong></div>
      <div><span>Total debit</span><strong>{formatDecimalString(summary.debit_total)}</strong></div>
      <div><span>Total credit</span><strong>{formatDecimalString(summary.credit_total)}</strong></div>
      <div className={summary.is_tallied ? "ok" : "danger"}><span>Difference</span><strong>{formatDecimalString(summary.difference)}</strong></div>
    </section>
  );
}

function TrialBalanceLedgerReview({ decisions, ledgers, onChange }: {
  decisions: Record<string, LedgerDecision>;
  ledgers: SourceAnalysisResponse["analysis"]["ledgers"];
  onChange: (value: Record<string, LedgerDecision>) => void;
}) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<"ALL" | "REVIEWED" | "PENDING">("ALL");
  const normalizedQuery = query.trim().toLocaleLowerCase();
  const rows = ledgers.filter((ledger) => {
    const decision = decisions[ledger.row_id] ?? { reviewed: false };
    const matchesFilter = filter === "ALL"
      || (filter === "REVIEWED" && decision.reviewed)
      || (filter === "PENDING" && !decision.reviewed);
    const matchesQuery = !normalizedQuery
      || ledger.ledger_name.toLocaleLowerCase().includes(normalizedQuery)
      || (ledger.parent_group ?? "").toLocaleLowerCase().includes(normalizedQuery);
    return matchesFilter && matchesQuery;
  });
  const reviewedCount = ledgers.filter((ledger) => decisions[ledger.row_id]?.reviewed).length;

  function update(rowId: string, change: Partial<LedgerDecision>) {
    const current = decisions[rowId] ?? { reviewed: false };
    onChange({ ...decisions, [rowId]: { ...current, ...change } });
  }

  return (
    <section aria-labelledby="trial-balance-ledger-heading" className="ledger-review">
      <div className="ledger-review-heading">
        <div>
          <h4 id="trial-balance-ledger-heading">Review every ledger</h4>
          <p className="muted">Search the complete proposed trial balance and mark each row after checking its ledger and amount.</p>
        </div>
        <span aria-live="polite" className={reviewedCount === ledgers.length ? "status-pill ok" : "status-pill warning"} role="status">{reviewedCount} of {ledgers.length} reviewed</span>
      </div>
      <div className="ledger-review-toolbar">
        <label className="field ledger-search"><span>Search ledgers</span><input onChange={(event: { target: { value: string } }) => setQuery(event.target.value)} placeholder="Ledger or parent group" type="search" value={query} /></label>
        <label className="field ledger-filter"><span>Show</span><select onChange={(event: { target: { value: string } }) => setFilter(event.target.value as typeof filter)} value={filter}><option value="ALL">All ledgers</option><option value="PENDING">Pending review</option><option value="REVIEWED">Reviewed</option></select></label>
      </div>
      <p aria-live="polite" className="ledger-result-count" role="status">Showing {rows.length} of {ledgers.length} ledgers.</p>
      <div aria-label="Proposed trial balance ledgers" className="table-wrap source-analysis-table-wrap" role="region" tabIndex={0}>
        <table className="review-table source-analysis-table ledger-review-table">
          <caption>Debit and credit are presented separately so each proposed amount can be checked before import.</caption>
          <thead><tr><th scope="col">Ledger</th><th scope="col">Parent group</th><th scope="col">Opening balance</th><th scope="col">Debit</th><th scope="col">Credit</th><th scope="col">Reviewed</th></tr></thead>
          <tbody>
            {rows.map((ledger) => {
              const decision = decisions[ledger.row_id] ?? { reviewed: false };
              const closing = decimalParts(ledger.closing_balance);
              return (
                <tr className={decision.reviewed ? "reviewed-row" : undefined} key={ledger.row_id}>
                  <th data-label="Ledger" scope="row">{ledger.ledger_name}</th>
                  <td data-label="Parent group">{ledger.parent_group || "Not provided"}</td>
                  <td data-label="Opening balance">{balanceWithSide(ledger.opening_balance)}</td>
                  <td data-label="Debit">{closing?.sign === "-" ? formatDecimalString(closing.magnitude) : "—"}</td>
                  <td data-label="Credit">{closing?.sign !== "-" ? formatDecimalString(closing?.magnitude ?? ledger.closing_balance) : "—"}</td>
                  <td data-label="Reviewed"><label className="compact-check"><input aria-label={`Reviewed ${ledger.ledger_name}`} checked={decision.reviewed} onChange={(event: { target: { checked: boolean } }) => update(ledger.row_id, { reviewed: event.target.checked })} type="checkbox" /><span>{decision.reviewed ? "Reviewed" : "Pending"}</span></label></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {!rows.length ? <Alert tone="warning">No ledgers match this search and filter.</Alert> : null}
    </section>
  );
}

function ComparativeFactTable({
  decisions,
  facts,
  onChange,
}: {
  decisions: Record<string, FactDecision>;
  facts: SourceAnalysisFact[];
  onChange: (value: Record<string, FactDecision>) => void;
}) {
  function update(factId: string, change: Partial<FactDecision>) {
    onChange({ ...decisions, [factId]: { ...decisions[factId], ...change } });
  }

  return (
    <div aria-label="Proposed corresponding figures" className="table-wrap source-analysis-table-wrap" role="region" tabIndex={0}>
      <table className="review-table source-analysis-table">
        <caption>Only figures from the selected immediately preceding reporting period are shown.</caption>
        <thead><tr><th>Statement line</th><th>Proposed amount</th><th>Accepted amount</th><th>Source in this session</th><th>Exclude</th><th>Reason for change</th></tr></thead>
        <tbody>
          {facts.map((fact) => {
            const decision = decisions[fact.fact_id] ?? decisionFromFact(fact);
            const reasonRequired = needsReason(fact, decision);
            const reasonId = `fact-reason-${fact.fact_id}`;
            return (
              <tr key={fact.fact_id}>
                <td><strong>{fact.target_label}</strong><small>{fact.statement} · {fact.target_code}</small></td>
                <td>{formatDecimalString(fact.proposed_amount)}</td>
                <td><input aria-label={`${fact.target_label} accepted amount`} disabled={decision.excluded} inputMode="decimal" onChange={(event: { target: { value: string } }) => update(fact.fact_id, { acceptedAmount: event.target.value })} type="text" value={decision.acceptedAmount} /></td>
                <td>{fact.source_label || "Not labelled"}<small>{fact.source_location || "Location unavailable"}</small></td>
                <td><input aria-label={`Exclude ${fact.target_label}`} checked={decision.excluded} onChange={(event: { target: { checked: boolean } }) => update(fact.fact_id, { excluded: event.target.checked })} type="checkbox" /></td>
                <td>
                  <input
                    aria-describedby={reasonRequired ? reasonId : undefined}
                    aria-invalid={reasonRequired}
                    aria-label={`${fact.target_label} reason for change`}
                    onChange={(event: { target: { value: string } }) => update(fact.fact_id, { reason: event.target.value })}
                    placeholder={reasonRequired ? "Required" : "No change"}
                    value={decision.reason}
                  />
                  {reasonRequired ? <small id={reasonId}>Required for an edited or excluded figure.</small> : null}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function UnmappedLineTable({
  decisions,
  lines,
  onChange,
  targets,
}: {
  decisions: Record<string, FactDecision>;
  lines: SourceAnalysisResponse["analysis"]["unmapped_lines"];
  onChange: (value: Record<string, FactDecision>) => void;
  targets: SourceAnalysisResponse["analysis"]["available_targets"];
}) {
  function update(factId: string, change: Partial<FactDecision>) {
    onChange({ ...decisions, [factId]: { ...decisions[factId], ...change } });
  }

  return (
    <div aria-label="Unmapped comparative lines" className="table-wrap source-analysis-table-wrap" role="region" tabIndex={0}>
      <table className="review-table source-analysis-table">
        <caption>Map each material source line to one statement target or exclude it with a reason.</caption>
        <thead><tr><th>Source line</th><th>Amount</th><th>Statement target</th><th>Exclude</th><th>Reason</th></tr></thead>
        <tbody>
          {lines.map((line) => {
            const decision = decisions[line.fact_id] ?? decisionFromUnmapped(line.proposed_amount);
            const invalid = unmappedNeedsAttention(decision);
            return (
              <tr key={line.fact_id}>
                <td><strong>{line.source_label || "Unlabelled source line"}</strong><small>{line.source_location}</small></td>
                <td><input aria-label={`${line.source_label} accepted amount`} disabled={decision.excluded} inputMode="decimal" onChange={(event: { target: { value: string } }) => update(line.fact_id, { acceptedAmount: event.target.value })} type="text" value={decision.acceptedAmount} /></td>
                <td>
                  <select aria-label={`${line.source_label} statement target`} disabled={decision.excluded} onChange={(event: { target: { value: string } }) => update(line.fact_id, { targetCode: event.target.value })} value={decision.targetCode}>
                    <option value="">Select target</option>
                    {targets.map((target) => <option key={target.target_code} value={target.target_code}>{target.statement}: {target.target_label}</option>)}
                  </select>
                </td>
                <td><input aria-label={`Exclude ${line.source_label}`} checked={decision.excluded} onChange={(event: { target: { checked: boolean } }) => update(line.fact_id, { excluded: event.target.checked })} type="checkbox" /></td>
                <td><input aria-invalid={invalid} aria-label={`${line.source_label} mapping reason`} onChange={(event: { target: { value: string } }) => update(line.fact_id, { reason: event.target.value })} placeholder="Required" value={decision.reason} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function decisionFromFact(fact: SourceAnalysisFact): FactDecision {
  return { acceptedAmount: fact.proposed_amount, excluded: false, reason: "", targetCode: fact.target_code };
}

function needsReason(fact: SourceAnalysisFact, decision?: FactDecision) {
  if (!decision) return false;
  const changed = decision.excluded || !isDecimal(decision.acceptedAmount)
    || normalizeDecimal(decision.acceptedAmount) !== normalizeDecimal(fact.proposed_amount);
  return changed && !decision.reason.trim();
}

function decisionFromUnmapped(amount: string): FactDecision {
  return { acceptedAmount: amount, excluded: false, reason: "", targetCode: "" };
}

function unmappedNeedsAttention(decision?: FactDecision) {
  if (!decision) return true;
  return !decision.reason.trim()
    || (!decision.excluded && (!decision.targetCode || !isDecimal(decision.acceptedAmount)));
}

function sameExactPeriod(
  expected?: SourceAnalysisResponse["analysis"]["expected_period"] | null,
  selected?: SourceAnalysisResponse["analysis"]["selected_period"] | null,
) {
  return Boolean(expected?.start && expected.end && selected?.start && selected.end
    && expected.start === selected.start && expected.end === selected.end);
}

function isDecimal(value: string) {
  return /^-?(?:\d+)(?:\.\d+)?$/.test(value.trim());
}

function normalizeDecimal(value: string) {
  const match = value.trim().match(/^(-?)(\d+)(?:\.(\d+))?$/);
  if (!match) return value.trim();
  const integer = match[2].replace(/^0+(?=\d)/, "");
  const fraction = (match[3] ?? "").replace(/0+$/, "");
  const magnitude = fraction ? `${integer}.${fraction}` : integer;
  return magnitude === "0" ? "0" : `${match[1]}${magnitude}`;
}

function periodLabel(period?: SourceAnalysisResponse["analysis"]["selected_period"] | null) {
  if (!period) return "";
  if (period.start && period.end) return `${displayDate(period.start)} to ${displayDate(period.end)}`;
  return period.label;
}

function declarationPeriodLabel(period?: SourceAnalysisResponse["analysis"]["selected_period"] | null) {
  if (!period?.start || !period.end) return period?.label || "the displayed reporting period";
  return `${displayDate(period.start, "long")} to ${displayDate(period.end, "long")}`;
}

function displayDate(value: string, month: "short" | "long" = "short") {
  const parsed = new Date(`${value}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat("en-IN", { day: "numeric", month, year: "numeric" }).format(parsed);
}

function balanceWithSide(value?: string | null) {
  if (value == null || value === "") return "Not provided";
  const parts = decimalParts(value);
  if (!parts) return value;
  if (/^0(?:\.0*)?$/.test(parts.magnitude)) return formatDecimalString(parts.magnitude);
  return `${formatDecimalString(parts.magnitude)} ${parts.sign === "-" ? "Dr" : "Cr"}`;
}

function decimalParts(value: string) {
  const match = value.trim().match(/^([+-]?)(\d+)(?:\.(\d+))?$/);
  if (!match) return null;
  return { magnitude: `${match[2]}.${match[3] ?? ""}`, sign: match[1] };
}

function formatDecimalString(value: string) {
  const parts = decimalParts(value);
  if (!parts) return value;
  const integer = parts.magnitude.split(".")[0].replace(/^0+(?=\d)/, "") || "0";
  const fraction = parts.magnitude.split(".")[1] ?? "";
  const lastThree = integer.slice(-3);
  const leading = integer.slice(0, -3);
  const groupedLeading = leading.replace(/\B(?=(\d{2})+(?!\d))/g, ",");
  const grouped = groupedLeading ? `${groupedLeading},${lastThree}` : lastThree;
  const displayedFraction = fraction.length < 2 ? fraction.padEnd(2, "0") : fraction;
  const sign = parts.sign === "-" && !/^0(?:\.0*)?$/.test(parts.magnitude) ? "-" : "";
  return `${sign}${grouped}.${displayedFraction}`;
}

function sameDecimal(left: string, right: string) {
  const normalizedLeft = canonicalDecimal(left);
  return normalizedLeft !== null && normalizedLeft === canonicalDecimal(right);
}

function decimalIsZero(value: string) {
  return canonicalDecimal(value) === "0";
}

function canonicalDecimal(value: string) {
  const match = value.trim().match(/^([+-]?)(\d+)(?:\.(\d+))?$/);
  if (!match) return null;
  const integer = match[2].replace(/^0+(?=\d)/, "") || "0";
  const fraction = (match[3] ?? "").replace(/0+$/, "");
  if (integer === "0" && !fraction) return "0";
  return `${match[1] === "-" ? "-" : ""}${integer}${fraction ? `.${fraction}` : ""}`;
}

function currencyAndUnitLabel(currency?: string | null, unit?: string | null) {
  const unitLabels: Record<string, string> = {
    FULL_RUPEES: "full rupees",
    LAKHS: "lakhs",
    MILLIONS: "millions",
    RUPEES: "rupees",
    THOUSANDS: "thousands",
  };
  const parts = [currency, unit ? (unitLabels[unit] ?? unit.toLocaleLowerCase().replace(/_/g, " ")) : null].filter(Boolean);
  return parts.join(" · ") || "Not detected";
}

function severityLabel(severity: string) {
  if (severity === "HARD_BLOCK") return "Must be corrected";
  if (severity === "REVIEW_REQUIRED") return "Needs review";
  return "Information";
}

function issueTitle(code: string) {
  const labels: Record<string, string> = {
    COMPARATIVE_PERIOD_MISMATCH: "Previous-year period does not match",
    TALLY_TRIAL_BALANCE_OPENING_BALANCES_REQUIRED: "Opening balances are missing",
  };
  return labels[code] ?? code.toLocaleLowerCase().replace(/_/g, " ").replace(/^.|\s./g, (value) => value.toLocaleUpperCase());
}
