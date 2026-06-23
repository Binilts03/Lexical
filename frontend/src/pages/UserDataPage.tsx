import type { EngagementState } from "../api/types";
import { Alert, IssueList, Page } from "../components/Primitives";
import { NoteEditor } from "../components/NoteEditor";
import { manualFieldIssues, type VisibleNote } from "../workflow/notes";

export function UserDataPage({
  busy,
  canUseBackend,
  error,
  manualInputs,
  notes,
  onChooseNote,
  onSave,
  selectedNote,
  setManualInputs,
  state,
}: {
  busy: boolean;
  canUseBackend: boolean;
  error: string | null;
  manualInputs: Record<string, string>;
  notes: VisibleNote[];
  onChooseNote: (key: string) => void;
  onSave: () => void;
  selectedNote: VisibleNote | undefined;
  setManualInputs: (setter: (current: Record<string, string>) => Record<string, string>) => void;
  state: EngagementState | null;
}) {
  return (
    <Page title="User Data">
      {error ? <Alert tone="error">{error}</Alert> : null}
      <section className="panel">
        <h3>Missing information needed for notes</h3>
        <IssueList empty="No missing user-provided information found in the loaded client engagement." issues={manualFieldIssues(state)} />
      </section>
      <NoteEditor
        busy={busy}
        manualInputs={manualInputs}
        notes={notes}
        onChooseNote={onChooseNote}
        onSave={onSave}
        saveLabel="Save user data"
        selectedNote={selectedNote}
        setManualInputs={setManualInputs}
        state={state}
      />
      {!canUseBackend ? <Alert>Select or create a client engagement before saving user data.</Alert> : null}
    </Page>
  );
}
