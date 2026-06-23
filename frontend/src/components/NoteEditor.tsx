import { Save } from "lucide-react";
import type { EngagementState } from "../api/types";
import { Field } from "./Primitives";
import { humanize, previewValue } from "../workflow/format";
import { autofillEntries, hasAutofillData, manualFields, missingManualFields, type VisibleNote } from "../workflow/notes";

interface NoteEditorProps {
  busy: boolean;
  manualInputs: Record<string, string>;
  notes: VisibleNote[];
  onChooseNote: (key: string) => void;
  onSave: () => void;
  saveLabel: string;
  selectedNote: VisibleNote | undefined;
  setManualInputs: (setter: (current: Record<string, string>) => Record<string, string>) => void;
  state: EngagementState | null;
}

export function NoteEditor({
  busy,
  manualInputs,
  notes,
  onChooseNote,
  onSave,
  saveLabel,
  selectedNote,
  setManualInputs,
  state,
}: NoteEditorProps) {
  const notePayload = selectedNote ? (state?.notes[selectedNote[0]] ?? {}) : {};
  const fieldNames = Array.from(new Set([...missingManualFields(notePayload), ...Object.keys(manualInputs), ...Object.keys(manualFields(notePayload))]));
  const autofilled = hasAutofillData(notePayload);

  return (
    <div className="note-editor">
      <div className="note-list" aria-label="Applicable notes">
        {notes.length ? (
          notes.map(([key, note]) => {
            const payload = state?.notes[key] ?? {};
            return (
              <button aria-current={key === selectedNote?.[0] ? "page" : undefined} key={key} onClick={() => onChooseNote(key)} type="button">
                <span>Note {note.note_number}</span>
                <strong>{note.title}</strong>
                <small>{hasAutofillData(payload) ? note.status : "Not autofilled from source"}</small>
              </button>
            );
          })
        ) : (
          <p className="muted">Load a client engagement to see applicable notes.</p>
        )}
      </div>
      <div className="note-detail">
        <h4>{selectedNote ? `Note ${selectedNote[1].note_number}: ${selectedNote[1].title}` : "No note selected"}</h4>
        <div className={autofilled ? "autofill-box" : "autofill-box warning"}>
          <strong>{autofilled ? "Autofilled data" : "Not autofilled from source"}</strong>
          {autofilled ? <KeyValueList value={notePayload} /> : <p>No imported data mapped to this note. Add the disclosure manually.</p>}
        </div>
        <div aria-label="User-provided information" className="manual-box">
          <strong>User-provided information</strong>
          {fieldNames.length ? (
            fieldNames.map((field) => (
              <Field
                key={field}
                label={humanize(field)}
                value={manualInputs[field] ?? ""}
                onChange={(value) => setManualInputs((current) => ({ ...current, [field]: value }))}
              />
            ))
          ) : (
            <p className="muted">No extra fields are required for the selected note.</p>
          )}
        </div>
        <button disabled={busy || !selectedNote} onClick={onSave} type="button">
          <Save aria-hidden="true" size={16} />
          {saveLabel}
        </button>
      </div>
    </div>
  );
}

function KeyValueList({ value }: { value: Record<string, unknown> }) {
  const rows = autofillEntries(value);
  if (!rows.length) return <p className="muted">No autofilled values loaded for this note.</p>;
  return (
    <dl className="key-values">
      {rows.slice(0, 12).map(([key, rowValue]) => (
        <div key={key}>
          <dt>{humanize(key)}</dt>
          <dd>{previewValue(rowValue)}</dd>
        </div>
      ))}
    </dl>
  );
}
