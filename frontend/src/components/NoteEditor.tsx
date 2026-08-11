import { CheckCircle2, MousePointerClick, RotateCcw, Save, Send } from "lucide-react";
import { useEffect, useState } from "react";
import type { EngagementState } from "../api/types";
import { Alert, Field } from "./Primitives";
import { FinancialNotePreview } from "./FinancialNotePreview";
import { ScheduleEditor } from "./ScheduleEditor";
import { humanize } from "../workflow/format";
import { getNotePayload, hasAutofillData, hasStructuredSchedule, manualFields, missingManualFields, structuredScheduleKeys, type StructuredSchedule, type VisibleNote } from "../workflow/notes";

interface NoteEditorProps {
  busy: boolean;
  canPrepare: boolean;
  canReview: boolean;
  error: string | null;
  manualInputs: Record<string, string>;
  notes: VisibleNote[];
  onChooseNote: (key: string) => void;
  onApproveNote: (noteNumber: number) => void;
  onReturnNote: (noteNumber: number, reason: string) => void;
  onSave: () => Promise<boolean | undefined>;
  onSaveAndNext: () => Promise<boolean | undefined>;
  onSubmitNote: (noteNumber: number) => Promise<boolean | void>;
  outstandingCount: number;
  reviewComment: string;
  resolutionMessage: string | null;
  saveLabel: string;
  selectedNote: VisibleNote | undefined;
  setManualInputs: (setter: (current: Record<string, string>) => Record<string, string>) => void;
  setReviewComment: (value: string) => void;
  setStructuredSchedule: (schedule: StructuredSchedule | undefined) => void;
  state: EngagementState | null;
  structuredSchedule: StructuredSchedule | undefined;
}

export function NoteEditor({
  busy,
  canPrepare,
  canReview,
  error,
  manualInputs,
  notes,
  onChooseNote,
  onApproveNote,
  onReturnNote,
  onSave,
  onSaveAndNext,
  onSubmitNote,
  outstandingCount,
  reviewComment,
  resolutionMessage,
  saveLabel,
  selectedNote,
  setManualInputs,
  setReviewComment,
  setStructuredSchedule,
  state,
  structuredSchedule,
}: NoteEditorProps) {
  const notePayload = selectedNote ? (getNotePayload(state, selectedNote[0]) ?? {}) : {};
  const review = selectedNote ? state?.note_review[selectedNote[0]] : undefined;
  const structuredFields = new Set([
    ...structuredScheduleKeys(selectedNote?.[0] ?? ""),
    "ppe_schedule",
    "receivables_ageing",
  ]);
  const fieldNames = Array.from(new Set([...missingManualFields(notePayload), ...Object.keys(manualInputs), ...Object.keys(manualFields(notePayload))]))
    .filter((field) => !Array.from(structuredFields).some((structuredField) => field === structuredField || field.startsWith(`${structuredField}.`)));
  const autofilled = hasAutofillData(notePayload);
  const selectedNoteNumber = selectedNote?.[1].note_number;
  const [saveMessage, setSaveMessage] = useState("");
  const [pendingAction, setPendingAction] = useState<"save" | "submit" | "next" | null>(null);

  useEffect(() => setSaveMessage(""), [selectedNote?.[0]]);
  useEffect(() => {
    if (error) document.getElementById("note-mutation-feedback")?.focus();
  }, [error]);

  const saveNote = async () => {
    setSaveMessage("");
    setPendingAction("save");
    const saved = await onSave();
    setPendingAction(null);
    if (!saved) return false;
    setSaveMessage("Note and working saved.");
    return true;
  };

  const saveAndOpenNext = async () => {
    setSaveMessage("");
    setPendingAction("next");
    const saved = await onSaveAndNext();
    setPendingAction(null);
    if (saved) setSaveMessage("Saved. Opening the next outstanding item.");
  };

  const saveAndSubmitNote = async () => {
    if (!selectedNoteNumber || !(await saveNote())) return;
    setPendingAction("submit");
    const submitted = await onSubmitNote(selectedNoteNumber);
    setPendingAction(null);
    if (submitted !== false) setSaveMessage("Note saved and submitted for review.");
  };

  return (
    <div className="note-editor">
      {/* Left: note list */}
      <div className="note-list" aria-label="Applicable notes">
        {notes.length ? (
          <>
            <p className="note-list-heading">
              Notes <span className="note-list-count">{notes.length}</span>
            </p>
            {notes.map(([key, note]) => {
              const payload = state?.notes[key] ?? {};
              const isSelected = key === selectedNote?.[0];
              return (
                <button
                  aria-current={isSelected ? "page" : undefined}
                  key={key}
                  onClick={() => onChooseNote(key)}
                  type="button"
                >
                  <span>Note {note.note_number}</span>
                  <strong>{note.title}</strong>
                  <small>{hasAutofillData(payload) ? note.status : "Not autofilled from source"}</small>
                </button>
              );
            })}
          </>
        ) : (
          <div className="note-list-empty">
            <p className="muted">Load a client engagement to see applicable notes.</p>
          </div>
        )}
      </div>

      {/* Right: note detail */}
      <div className="note-detail">
        {!selectedNote ? (
          /* Empty state — no stale disabled controls */
          <div className="note-empty-state">
            <MousePointerClick aria-hidden="true" size={28} className="note-empty-icon" />
            <strong>No note selected</strong>
            <p>{notes.length > 0 ? "Select a note from the list to review and edit its details." : "Load a client engagement to see applicable notes."}</p>
          </div>
        ) : (
          <>
            <h4>{`Note ${selectedNote[1].note_number}: ${selectedNote[1].title}`}</h4>
            {resolutionMessage ? <div className="resolution-context" role="status"><strong>Resolve this item</strong><span>{resolutionMessage}</span><small>{outstandingCount} outstanding item{outstandingCount === 1 ? "" : "s"} remain.</small></div> : null}
            <p className="role-notice">{canPrepare ? "You are the assigned processor. Enter information, save the note, and submit it for review." : canReview ? "You are the assigned reviewer. Inspect the prepared information, then approve or return the note." : "This note is read-only because the engagement is not assigned to you."}</p>
            <div className={autofilled ? "autofill-box note-proof-box" : "autofill-box warning"}>
              {autofilled ? <FinancialNotePreview noteKey={selectedNote[0]} payload={notePayload} periodEnd={state?.period?.end} title={selectedNote[1].title} /> : <><strong>Note not yet prepared</strong><p>No imported or user-provided information is available. Complete the applicable fields below.</p></>}
            </div>
            <fieldset aria-label="User-provided information" className="role-fieldset" disabled={!canPrepare}>
            <div className="manual-box">
              <strong>User-provided information</strong>
              {fieldNames.length ? (
                fieldNames.map((field) => (
                  <Field
                    id={`manual-field-${selectedNote[0]}-${field}`}
                    key={field}
                    label={humanize(field)}
                    placeholder={manualFieldPlaceholder(field)}
                    value={manualInputs[field] ?? ""}
                    onChange={(value) => setManualInputs((current) => ({ ...current, [field]: value }))}
                  />
                ))
              ) : (
                <p className="muted">No extra fields are required for the selected note.</p>
              )}
              {selectedNote && hasStructuredSchedule(selectedNote[0]) ? (
                <div className="structured-schedule-box" id={`structured-schedule-${selectedNote[0]}`} style={{ marginTop: 16 }} tabIndex={-1}>
                  <strong>Structured schedule</strong>
                  <ScheduleEditor
                    noteKey={selectedNote[0]}
                    schedule={structuredSchedule}
                    onChange={setStructuredSchedule}
                    periodEnd={state?.period?.end}
                    periodStart={state?.period?.start}
                  />
                </div>
              ) : null}
            </div>
            </fieldset>
            <div aria-label="Review response" className="manual-box">
              <strong>Review status</strong>
              <p>{review?.status ? humanize(review.status) : "Not submitted"}</p>
              {review?.comment ? <p className="muted">{review.comment}</p> : null}
              {canReview ? <Field label="Review comment" help="Required when returning the note to the processor." value={reviewComment} onChange={setReviewComment} /> : null}
              <div className="action-row">
                {canPrepare ? <button disabled={busy || pendingAction !== null || !selectedNoteNumber} onClick={() => void saveAndSubmitNote()} type="button">
                  <Send aria-hidden="true" size={16} />
                  {pendingAction === "submit" ? "Submitting note" : "Save and submit for review"}
                </button> : null}
                {canReview ? <button disabled={busy || !selectedNoteNumber} onClick={() => selectedNoteNumber && onApproveNote(selectedNoteNumber)} type="button">
                  <CheckCircle2 aria-hidden="true" size={16} />
                  Approve note
                </button> : null}
                {canReview ? <button
                  disabled={busy || !selectedNoteNumber || !reviewComment.trim()}
                  onClick={() => selectedNoteNumber && onReturnNote(selectedNoteNumber, reviewComment)}
                  type="button"
                >
                  <RotateCcw aria-hidden="true" size={16} />
                  Return note
                </button> : null}
              </div>
            </div>
            {canPrepare ? <div className="save-row sticky-note-actions">
              <button className="primary" disabled={busy || pendingAction !== null || !selectedNote} onClick={() => void saveNote()} type="button">
              <Save aria-hidden="true" size={16} />
              {pendingAction === "save" ? "Saving note" : saveLabel}
              </button>
              {outstandingCount ? <button disabled={busy || pendingAction !== null || !selectedNote} onClick={() => void saveAndOpenNext()} type="button">{pendingAction === "next" ? "Saving and opening next item" : "Save and open next outstanding item"}</button> : null}
              <div data-testid="note-mutation-feedback" id="note-mutation-feedback" tabIndex={-1}>
                {error ? <Alert tone="error">{error}</Alert> : null}
                {saveMessage ? <span className="inline-save-confirmation" role="status"><CheckCircle2 aria-hidden="true" size={15} />{saveMessage}</span> : null}
              </div>
            </div> : null}
          </>
        )}
      </div>
    </div>
  );
}

function manualFieldPlaceholder(field: string) {
  const examples: Record<string, string> = {
    address: "Example: 24 MG Road, Kochi, Kerala - 682016",
    depreciation_policy: "Example: Depreciation is provided on WDV over the assets' useful lives at the rates stated in Note 11.",
    inventory_policy: "Example: Inventories are valued at the lower of cost and net realisable value; cost is determined using weighted average.",
    principal_activity: "Example: Manufacture and sale of engineering components",
    provisions_policy: "Example: A provision is recognised for a present obligation when an outflow is probable and can be reliably estimated.",
    registration_details_narrative: "Example: Registered partnership under number 1234/2021 dated 15/06/2021.",
    repayment_terms: "Example: Repayable in 36 monthly instalments from 01/04/2026.",
    revenue_recognition: "Example: Revenue from sale of goods is recognised when significant risks and rewards are transferred to the customer.",
    security_terms: "Example: Secured by first charge over plant and machinery and collateral property.",
    use_of_estimates: "Example: Estimates are reviewed at each reporting date and revisions are recognised prospectively.",
  };
  return examples[field] ?? `Enter ${humanize(field).toLowerCase()} required for this disclosure`;
}
