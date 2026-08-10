import { humanize, money } from "../workflow/format";
import { displayDate } from "../workflow/model";

interface FinancialNotePreviewProps {
  noteKey: string;
  payload: Record<string, unknown>;
  periodEnd?: string;
  title: string;
}

type AmountLine = { current: unknown; label: string; previous?: unknown };

const INTERNAL_KEYS = new Set([
  "asset_workings", "details", "hidden_reason", "items", "lease_workings",
  "line_item_applicability", "manual_fields", "missing_manual_fields",
  "payable_workings", "receivable_workings", "required_manual_fields", "rows",
  "source_asset_count", "source_assets", "source_bill_count", "source_item_count",
  "source_ledger_count", "title", "validation_errors", "visible",
]);

const PRESENTATION_KEYS: Record<string, string[]> = {
  note_3: ["note_3a", "note_3b"],
  note_5: ["borrowings", "long_term_total_cy", "short_term_total_cy", "current_maturity_total_cy"],
  note_8: ["buckets"],
  note_9: ["trade_payables", "msmed_details"],
  note_10: ["categories", "other_payables"],
  note_11: ["tangible_assets", "intangible_assets", "cwip", "intangible_assets_under_development"],
  note_15: ["inventory_breakup"],
  note_16: ["ageing", "allowance_for_doubtful_receivables", "net_total_cy"],
  note_17: ["cash_and_cash_equivalents", "other_bank_balances"],
  note_18: ["categories"],
  note_19: ["categories", "gross_total_cy", "excise_duty_cy", "net_total_cy"],
  note_20: ["categories"],
  note_21: ["material_consumed", "purchases_of_stock_in_trade"],
  note_23: ["categories"],
  note_25: ["categories"],
  note_26: ["categories", "threshold_disclosures", "auditors_remuneration"],
};

export function FinancialNotePreview({ noteKey, payload, periodEnd, title }: FinancialNotePreviewProps) {
  const reportingDate = displayDate(periodEnd ?? "");
  const comparativeDate = displayDate(previousReportingDate(periodEnd));
  const selected = presentationPayload(noteKey, payload);

  if (noteKey === "note_1" || noteKey === "note_2") {
    const narratives = Object.entries(selected).filter((entry): entry is [string, string] => typeof entry[1] === "string" && Boolean(entry[1].trim()));
    return <article className="financial-note-preview" aria-label={`${title} note preview`}>
      <NoteHeading reportingDate={reportingDate} title={title} />
      {narratives.length ? <div className="note-narratives">{narratives.map(([key, value]) => <section key={key}><h6>{humanize(key)}</h6><p>{value}</p></section>)}</div> : <p className="note-empty">Complete the required information below to prepare this note.</p>}
    </article>;
  }

  const lines = collectAmountLines(selected).filter((line) => !isNilAmount(line.current) || !isNilAmount(line.previous));
  const narratives = collectNarratives(selected);
  return <article className="financial-note-preview" aria-label={`${title} note preview`}>
    <NoteHeading reportingDate={reportingDate} title={title} />
    {lines.length ? <div className="table-wrap"><table className="financial-note-table"><thead><tr><th>Particulars</th><th>{reportingDate || "Current period"}</th><th>{comparativeDate || "Comparative period"}</th></tr></thead><tbody>{lines.map((line, index) => <tr key={`${line.label}-${index}`}><td>{line.label}</td><td>{formatNoteAmount(line.current)}</td><td>{line.previous == null || line.previous === "" ? "-" : formatNoteAmount(line.previous)}</td></tr>)}</tbody></table></div> : <p className="note-empty">Complete the applicable working below to prepare the note amounts.</p>}
    {narratives.length ? <div className="note-narratives compact">{narratives.map(([label, value], index) => <section key={`${label}-${index}`}><h6>{label}</h6><p>{value}</p></section>)}</div> : null}
  </article>;
}

function NoteHeading({ reportingDate, title }: { reportingDate: string; title: string }) {
  return <header className="financial-note-heading"><div><span>Notes to financial statements</span><h5>{title}</h5></div>{reportingDate ? <small>As at {reportingDate}</small> : null}</header>;
}

function presentationPayload(noteKey: string, payload: Record<string, unknown>) {
  const keys = PRESENTATION_KEYS[noteKey];
  if (!keys) return Object.fromEntries(Object.entries(payload).filter(([key]) => !INTERNAL_KEYS.has(key)));
  return Object.fromEntries(keys.filter((key) => key in payload).map((key) => [key, payload[key]]));
}

function collectAmountLines(value: unknown, path: string[] = []): AmountLine[] {
  if (Array.isArray(value)) return value.flatMap((item, index) => collectAmountLines(item, [...path, rowName(item, index)]));
  if (!isRecord(value)) return [];
  const lines: AmountLine[] = [];
  for (const [key, item] of Object.entries(value)) {
    if (INTERNAL_KEYS.has(key) || key.endsWith("_py")) continue;
    const previousKey = key.endsWith("_cy") ? `${key.slice(0, -3)}_py` : key === "current_year" ? "previous_year" : undefined;
    if ((key.endsWith("_cy") || key === "current_year") && isAmount(item)) {
      lines.push({ current: item, label: displayPath([...path, key.replace(/_cy$/, "").replace(/^current_year$/, "")]), previous: previousKey ? value[previousKey] : undefined });
    } else if (isAmount(item) && (path.includes("msmed_details") || /amount|allowance/.test(key))) {
      lines.push({ current: item, label: displayPath([...path, key]) });
    } else if (isRecord(item) || Array.isArray(item)) {
      lines.push(...collectAmountLines(item, [...path, key]));
    }
  }
  return deduplicateLines(lines);
}

function collectNarratives(value: unknown, path: string[] = []): Array<[string, string]> {
  if (Array.isArray(value)) return value.flatMap((item, index) => collectNarratives(item, [...path, rowName(item, index)]));
  if (!isRecord(value)) return [];
  return Object.entries(value).flatMap(([key, item]) => {
    if (INTERNAL_KEYS.has(key) || key.endsWith("_cy") || key.endsWith("_py") || key === "current_year" || key === "previous_year") return [];
    if (typeof item === "string" && item.trim()) return [[displayPath([...path, key]), item.trim()] as [string, string]];
    return isRecord(item) || Array.isArray(item) ? collectNarratives(item, [...path, key]) : [];
  });
}

function displayPath(path: string[]) {
  return path.filter((part) => part && !["categories", "sections", "buckets"].includes(part)).map(humanize).join(" - ") || "Amount";
}

function rowName(value: unknown, index: number) {
  if (!isRecord(value)) return `Item ${index + 1}`;
  for (const key of ["description", "lender_name", "name", "party_name", "nature", "label"]) {
    if (typeof value[key] === "string" && value[key].trim()) return value[key].trim();
  }
  return `Item ${index + 1}`;
}

function previousReportingDate(value?: string) {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return "";
  const [year, month, day] = value.split("-").map(Number);
  return `${year - 1}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function deduplicateLines(lines: AmountLine[]) {
  const seen = new Set<string>();
  return lines.filter((line) => {
    const key = `${line.label}|${String(line.current)}|${String(line.previous)}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function formatNoteAmount(value: unknown) {
  return Number(value ?? 0) === 0 ? "-" : money(value);
}

function isNilAmount(value: unknown) {
  return value == null || value === "" || Number(value) === 0;
}

function isAmount(value: unknown): value is number | string {
  return typeof value === "number" || (typeof value === "string" && value.trim() !== "" && Number.isFinite(Number(value)));
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}
