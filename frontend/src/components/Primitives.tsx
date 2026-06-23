import type { ReactNode } from "react";

export function Page({ children, title }: { children: ReactNode; title: string }) {
  return (
    <section className="page">
      <h2>{title}</h2>
      {children}
    </section>
  );
}

export function Field({ label, onChange, type = "text", value }: { label: string; onChange: (value: string) => void; type?: string; value: string }) {
  return (
    <label className="field">
      <span>{label}</span>
      <input type={type} value={value} onChange={(event: { target: { value: string } }) => onChange(event.target.value)} />
    </label>
  );
}

export function FileField({ label, onChange }: { label: string; onChange: (files: FileList | null) => void }) {
  return (
    <label className="file-button">
      <span>{label}</span>
      <input accept=".xml" type="file" onChange={(event: { target: { files: FileList | null } }) => onChange(event.target.files)} />
    </label>
  );
}

export function Alert({ children, tone = "neutral" }: { children: ReactNode; tone?: "error" | "neutral" | "success" | "warning" }) {
  return <p className={`alert ${tone}`}>{children}</p>;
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
