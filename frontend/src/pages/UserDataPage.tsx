import type { ReactNode } from "react";
import type { EngagementState } from "../api/types";
import { Alert, IssueList, Page } from "../components/Primitives";
import { NoteEditor } from "../components/NoteEditor";
import { EngagementProfileForm } from "../components/EngagementProfileForm";
import { manualFieldIssues, type StructuredSchedule, type VisibleNote } from "../workflow/notes";
import { CheckCircle2, AlertCircle } from "lucide-react";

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
  setStructuredSchedule,
  state,
  structuredSchedule,
  onUpdateState,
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
  setStructuredSchedule: (schedule: StructuredSchedule | undefined) => void;
  state: EngagementState | null;
  structuredSchedule: StructuredSchedule | undefined;
  onUpdateState: (payload: Record<string, unknown>) => Promise<void>;
}) {
  const missingIssues = manualFieldIssues(state);
  const capitalFindings = (state?.validations.review_findings ?? []).filter((f) => f.source === "note_3");

  const priorSource = state?.entity.comparative_period?.source ?? null;
  const priorLinked = Boolean(state?.meta.prior_engagement_id);

  return (
    <Page title="User Data">
      {error ? <Alert tone="error">{error}</Alert> : null}
      {!canUseBackend ? <Alert>Select or create a client engagement before saving user data.</Alert> : null}

      {/* Status cards row */}
      <div className="ud-status-grid">
        <StatusCard
          title="Missing Information"
          ok={missingIssues.length === 0}
          okLabel="All required information provided"
          issueLabel={`${missingIssues.length} field${missingIssues.length !== 1 ? "s" : ""} need input`}
          body={missingIssues.length === 0
            ? null
            : <IssueList empty="" issues={missingIssues} />}
        />
        <StatusCard
          title="Prior-year Comparatives"
          ok={priorLinked}
          okLabel="Prior engagement linked"
          issueLabel="Prior engagement not linked"
          body={
            <div className="ud-prior-grid">
              <span className="ud-prior-label">Source</span>
              <span className="ud-prior-val">{priorSource ?? <em className="muted">Not selected</em>}</span>
              <span className="ud-prior-label">Prior engagement</span>
              <span className="ud-prior-val">{priorLinked ? "Linked" : <em className="muted">Not linked</em>}</span>
              {!priorLinked && (
                <div style={{ gridColumn: "1 / -1", marginTop: 8 }}>
                  <select
                    className="field"
                    disabled={busy}
                    value={priorSource ?? ""}
                    onChange={(e: React.ChangeEvent<HTMLSelectElement>) => {
                      const val = e.target.value;
                      if (!val) return;
                      if (val === "ZERO_FIRST_YEAR") {
                        onUpdateState({ is_first_year: true, comparative_source: val });
                      } else {
                        onUpdateState({ is_first_year: false, comparative_source: val });
                      }
                    }}
                  >
                    <option value="">— Select comparative source —</option>
                    <option value="ZERO_FIRST_YEAR">First year entity (zero comparatives)</option>
                    <option value="MANUAL_ENTRY">Manual comparative entry</option>
                  </select>
                </div>
              )}
            </div>
          }
        />
        <StatusCard
          title="Capital Movement"
          ok={capitalFindings.length === 0}
          okLabel="No capital movement review cues"
          issueLabel={`${capitalFindings.length} review cue${capitalFindings.length !== 1 ? "s" : ""}`}
          body={capitalFindings.length > 0
            ? <IssueList empty="" issues={capitalFindings.map((f) => ({ code: f.code, message: f.message, severity: f.severity }))} />
            : null}
        />
      </div>

      <EngagementProfileForm state={state} onUpdateState={onUpdateState} busy={busy} />

      {/* Note editor */}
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
        setStructuredSchedule={setStructuredSchedule}
        state={state}
        structuredSchedule={structuredSchedule}
      />
    </Page>
  );
}

function StatusCard({
  title,
  ok,
  okLabel,
  issueLabel,
  body,
}: {
  title: string;
  ok: boolean;
  okLabel: string;
  issueLabel: string;
  body: ReactNode;

}) {
  return (
    <section className={`panel ud-status-card ${ok ? "ud-status-ok" : "ud-status-warn"}`}>
      <div className="ud-status-header">
        <h3>{title}</h3>
        <span className={`ud-badge ${ok ? "badge-ok" : "badge-warn"}`}>
          {ok
            ? <><CheckCircle2 aria-hidden="true" size={12} /> {okLabel}</>
            : <><AlertCircle aria-hidden="true" size={12} /> {issueLabel}</>}
        </span>
      </div>
      {body}
    </section>
  );
}
