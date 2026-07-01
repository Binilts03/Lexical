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
  onApproveNote,
  onReturnNote,
  onSave,
  onSubmitNote,
  reviewComment,
  selectedNote,
  setReviewComment,
  setManualInputs,
  state,
}: {
  busy: boolean;
  canUseBackend: boolean;
  error: string | null;
  manualInputs: Record<string, string>;
  notes: VisibleNote[];
  onChooseNote: (key: string) => void;
  onApproveNote: (noteNumber: number) => void;
  onReturnNote: (noteNumber: number, reason: string) => void;
  onSave: () => void;
  onSubmitNote: (noteNumber: number) => void;
  reviewComment: string;
  selectedNote: VisibleNote | undefined;
  setReviewComment: (value: string) => void;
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
      <section className="panel">
        <h3>Prior-year comparatives</h3>
        <dl className="detail-list">
          <div><dt>Source</dt><dd>{state?.entity.comparative_period?.source ?? "Not selected"}</dd></div>
          <div><dt>Prior engagement</dt><dd>{state?.meta.prior_engagement_id ? "Linked" : "Not linked"}</dd></div>
        </dl>
      </section>
      <section className="panel">
        <h3>Capital movement</h3>
        <IssueList
          empty="No capital movement review cues."
          issues={(state?.validations.review_findings ?? []).filter((finding) => finding.source === "note_3").map((finding) => ({
            code: finding.code,
            message: finding.message,
            severity: finding.severity,
          }))}
        />
      </section>
      <NoteEditor
        busy={busy}
        manualInputs={manualInputs}
        notes={notes}
        onChooseNote={onChooseNote}
        onApproveNote={onApproveNote}
        onReturnNote={onReturnNote}
        onSave={onSave}
        onSubmitNote={onSubmitNote}
        reviewComment={reviewComment}
        saveLabel="Save user data"
        selectedNote={selectedNote}
        setReviewComment={setReviewComment}
        setManualInputs={setManualInputs}
        state={state}
      />
      {!canUseBackend ? <Alert>Select or create a client engagement before saving user data.</Alert> : null}
    </Page>
  );
}
