import { useMemo, type ReactNode } from "react";
import type { Blocker, RemediationTarget } from "../api/types";
import { humanize } from "../workflow/format";

let nextFileHelpId = 0;

export function Page({ children, title }: { children: ReactNode; title: string }) {
  return (
    <section className="page">
      <h2>{title}</h2>
      {children}
    </section>
  );
}

export function Field({ help, id, label, onChange, placeholder, type = "text", value }: { help?: string; id?: string; label: string; onChange: (value: string) => void; placeholder?: string; type?: string; value: string }) {
  return (
    <label className="field">
      <span>{label}</span>
      <input id={id} placeholder={placeholder} type={type} value={value} onChange={(event: { target: { value: string } }) => onChange(event.target.value)} />
      {help ? <small>{help}</small> : null}
    </label>
  );
}

export function FileField({ accept = ".xml", disabled = false, help, label, fileName, onChange }: { accept?: string; disabled?: boolean; help?: string; label: string; fileName?: string; onChange: (files: FileList | null) => void }) {
  const helpId = useMemo(() => `file-field-help-${++nextFileHelpId}`, []);
  return (
    <div className="file-field-container">
      <label className="file-button">
        <span>{label}</span>
        <input
          accept={accept}
          aria-describedby={help ? helpId : undefined}
          disabled={disabled}
          type="file"
          onClick={(event: { target: { value: string } }) => {
            event.target.value = "";
          }}
          onChange={(event: { target: { files: FileList | null } }) => onChange(event.target.files)}
        />
      </label>
      {fileName ? (
        <span className="selected-file-badge" style={{ fontSize: "0.85rem", opacity: 0.85, background: "var(--color-surface-hover, rgba(255,255,255,0.05))", padding: "0.25rem 0.6rem", borderRadius: "4px", border: "1px solid var(--color-border, rgba(255,255,255,0.1))" }}>
          📄 {fileName}
        </span>
      ) : null}
      {help ? <small id={helpId}>{help}</small> : null}
    </div>
  );
}

export function Alert({ children, tone = "neutral" }: { children: ReactNode; tone?: "error" | "neutral" | "success" | "warning" }) {
  return <p className={`alert ${tone}`} role={tone === "error" ? "alert" : undefined}>{children}</p>;
}

export function Facts({ rows }: { rows: Array<[string, string]> }) {
  return (
    <dl className="facts">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function IssueList({ empty, issues }: { empty: string; issues: Array<{ code: string; message: string; severity: string }> }) {
  if (!issues.length) return <p className="muted">{empty}</p>;
  return (
    <ul className="issue-list">
      {issues.map((issue) => (
        <li key={`${issue.code}-${issue.message}`}>
          <strong>{issue.code}</strong>
          <span>{issue.severity}</span>
          <p>{issue.message}</p>
        </li>
      ))}
    </ul>
  );
}

export function RemediationList({ blockers, onOpen }: { blockers: Blocker[]; onOpen: (target?: RemediationTarget) => void }) {
  return (
    <ul className="validation-action-list">
      {blockers.map((blocker) => (
        <li key={blocker.code}>
          <div><strong>{humanize(blocker.code)}</strong><p>{blocker.message}</p></div>
          <button onClick={() => onOpen(blocker.remediation)} type="button">{blocker.remediation?.label ?? "Review validation checks"}</button>
        </li>
      ))}
    </ul>
  );
}

export function MiniTable({ columns, rows }: { columns: string[]; rows: string[][] }) {
  if (!rows.length) return <p className="muted">No import log rows loaded.</p>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>{columns.map((column) => <th key={column}>{column}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>{row.map((cell, cellIndex) => <td key={columns[cellIndex]}>{cell}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
