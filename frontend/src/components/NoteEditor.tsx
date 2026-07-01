import { CheckCircle2, RotateCcw, Save, Send } from "lucide-react";
import type { EngagementState } from "../api/types";
import { Field } from "./Primitives";
import { humanize, previewValue } from "../workflow/format";
import { autofillEntries, hasAutofillData, manualFields, missingManualFields, type VisibleNote } from "../workflow/notes";

interface NoteEditorProps {
  busy: boolean;
  manualInputs: Record<string, string>;
  notes: VisibleNote[];
  onChooseNote: (key: string) => void;
  onApproveNote: (noteNumber: number) => void;
  onReturnNote: (noteNumber: number, reason: string) => void;
  onSave: () => void;
  onSubmitNote: (noteNumber: number) => void;
  reviewComment: string;
  saveLabel: string;
  selectedNote: VisibleNote | undefined;
  setReviewComment: (value: string) => void;
  setManualInputs: (setter: (current: Record<string, string>) => Record<string, string>) => void;
  state: EngagementState | null;
}

export function NoteEditor({
  busy,
  manualInputs,
  notes,
  onChooseNote,
  onApproveNote,
  onReturnNote,
  onSave,
  onSubmitNote,
  reviewComment,
  saveLabel,
  selectedNote,
  setReviewComment,
  setManualInputs,
  state,
}: NoteEditorProps) {
  const notePayload = selectedNote ? (state?.notes[selectedNote[0]] ?? {}) : {};
  const review = selectedNote ? state?.note_review[selectedNote[0]] : undefined;
  const fieldNames = Array.from(new Set([...missingManualFields(notePayload), ...Object.keys(manualInputs), ...Object.keys(manualFields(notePayload))]));
  const autofilled = hasAutofillData(notePayload);
  const selectedNoteNumber = selectedNote?.[1].note_number;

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
        <div aria-label="Review response" className="manual-box">
          <strong>Review status</strong>
          <p>{review?.status ? humanize(review.status) : "Not submitted"}</p>
          {review?.comment ? <p className="muted">{review.comment}</p> : null}
          <Field label="Review comment" value={reviewComment} onChange={setReviewComment} />
          <div className="action-row">
            <button disabled={busy || !selectedNoteNumber} onClick={() => selectedNoteNumber && onSubmitNote(selectedNoteNumber)} type="button">
              <Send aria-hidden="true" size={16} />
              Submit note for review
            </button>
            <button disabled={busy || !selectedNoteNumber} onClick={() => selectedNoteNumber && onApproveNote(selectedNoteNumber)} type="button">
              <CheckCircle2 aria-hidden="true" size={16} />
              Approve note
            </button>
            <button
              disabled={busy || !selectedNoteNumber || !reviewComment.trim()}
              onClick={() => selectedNoteNumber && onReturnNote(selectedNoteNumber, reviewComment)}
              type="button"
            >
              <RotateCcw aria-hidden="true" size={16} />
              Return note
            </button>
          </div>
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
