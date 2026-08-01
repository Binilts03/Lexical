import type { EngagementState } from "../api/types";
import { cleanRecord, humanize } from "./format";

export function visibleNotes(state: EngagementState | null) {
  return state ? Object.entries(state.note_review).filter(([key]) => state.applicability[key] !== false) : [];
}

export type VisibleNote = ReturnType<typeof visibleNotes>[number];

export function getNotePayload(state: EngagementState | null, key: string) {
  if (!state) return undefined;
  return state.notes[key];
}

export function missingManualFields(note: Record<string, unknown> | undefined) {
  const missing = note?.missing_manual_fields;
  return Array.isArray(missing) ? missing.map(String) : [];
}

export function manualFields(note: Record<string, unknown> | undefined) {
  const fields = note?.manual_fields;
  return fields && typeof fields === "object" && !Array.isArray(fields) ? fields as Record<string, unknown> : {};
}

export function hasAutofillData(note: Record<string, unknown> | undefined) {
  return autofillEntries(note).length > 0;
}

export function autofillEntries(note: Record<string, unknown> | undefined) {
  return Object.entries(note ?? {}).filter(([key, value]) => {
    if (["manual_fields", "missing_manual_fields", "validation_errors"].includes(key)) return false;
    if (value == null || value === "") return false;
    if (Array.isArray(value)) return value.length > 0;
    if (typeof value === "object") return Object.keys(value).length > 0;
    return true;
  });
}

export function autofilledNoteCount(state: EngagementState | null) {
  if (!state) return 0;
  return Object.keys(state.note_review).filter((key) => state.applicability[key] !== false && hasAutofillData(getNotePayload(state, key))).length;
}

export function notAutofilledNotes(state: EngagementState | null) {
  if (!state) return [];
  return visibleNotes(state).filter(([key]) => !hasAutofillData(getNotePayload(state, key)));
}

export function manualFieldIssues(state: EngagementState | null) {
  if (!state) return [];
  const missingFields = visibleNotes(state).flatMap(([key, note]) =>
    missingManualFields(getNotePayload(state, key)).map((field) => ({
      code: `NOTE_${note.note_number}_${field.toUpperCase()}`,
      message: `Note ${note.note_number} needs ${humanize(field)}.`,
      severity: "INFO",
    })),
  );
  const emptyNotes = notAutofilledNotes(state).map(([, note]) => ({
    code: `NOTE_${note.note_number}_NOT_AUTOFILLED`,
    message: `Note ${note.note_number} has no imported data mapped to it. Add the disclosure manually if it is applicable.`,
    severity: "INFO",
  }));
  return [...missingFields, ...emptyNotes];
}

export function noteUpdatePayload(noteKey: string, noteNumber: number, manualInput: Record<string, string>) {
  const cleanInputs = cleanRecord(manualInput);
  if (noteNumber === 1) return { note_1: cleanInputs };
  if (noteNumber === 2) return { note_2: cleanInputs };
  return { schedules: { [noteKey]: { manual_fields: cleanInputs } } };
}
