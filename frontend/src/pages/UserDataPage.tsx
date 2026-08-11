import type { ReactNode } from "react";
import type { EngagementState, EngagementStateUpdatePayload } from "../api/types";
import { Alert, IssueList, Page } from "../components/Primitives";
import { NoteEditor } from "../components/NoteEditor";
import { EngagementProfileForm } from "../components/EngagementProfileForm";
import { manualFieldIssues, type StructuredSchedule, type VisibleNote } from "../workflow/notes";
import { AlertCircle, CheckCircle2 } from "lucide-react";

export function UserDataPage({
  busy,
  canPrepare,
  canReview,
  canUseBackend,
  error,
  manualInputs,
  notes,
  onChooseNote,
  onOpenIssue,
  onApproveNote,
  onReturnNote,
  onSave,
  onSaveAndNext,
  onSubmitNote,
  onSubmitReadyNotes,
  onUpdateState,
  reviewComment,
  selectedNote,
  setReviewComment,
  setManualInputs,
  setStructuredSchedule,
  state,
  structuredSchedule,
}: {
  busy: boolean;
  canPrepare: boolean;
  canReview: boolean;
  canUseBackend: boolean;
  error: string | null;
  manualInputs: Record<string, string>;
  notes: VisibleNote[];
  onChooseNote: (key: string) => void;
  onOpenIssue: (noteKey: string, field?: string) => void;
  onApproveNote: (noteNumber: number) => void;
  onReturnNote: (noteNumber: number, reason: string) => void;
  onSave: () => Promise<boolean | undefined>;
  onSaveAndNext: () => Promise<boolean | undefined>;
  onSubmitNote: (noteNumber: number) => Promise<boolean | void>;
  onSubmitReadyNotes: () => Promise<boolean | void>;
  onUpdateState: (payload: EngagementStateUpdatePayload) => Promise<boolean | void>;
  reviewComment: string;
  selectedNote: VisibleNote | undefined;
  setReviewComment: (value: string) => void;
  setManualInputs: (setter: (current: Record<string, string>) => Record<string, string>) => void;
  setStructuredSchedule: (schedule: StructuredSchedule | undefined) => void;
  state: EngagementState | null;
  structuredSchedule: StructuredSchedule | undefined;
}) {
  const missingIssues = manualFieldIssues(state);
  const capitalFindings = (state?.validations.review_findings ?? []).filter((finding) => finding.source === "note_3");

  return (
    <Page title="Preparation">
      {error ? <Alert tone="error">{error}</Alert> : null}
      {!canUseBackend ? <Alert>Select or create a client engagement before saving preparation data.</Alert> : null}
      {canUseBackend && !canPrepare && !canReview ? <Alert>This engagement is not assigned to your account. Preparation data is read-only.</Alert> : null}

      <div className="ud-status-grid two-up" id="preparation-summary" tabIndex={-1}>
        <StatusCard
          title="Outstanding information"
          ok={missingIssues.length === 0}
          okLabel="Required information complete"
          issueLabel={`${missingIssues.length} field${missingIssues.length !== 1 ? "s" : ""} need input`}
          body={missingIssues.length ? <ul className="action-issue-list">{missingIssues.map((issue) => <li key={issue.code}><span>{issue.message}</span><button onClick={() => onOpenIssue(issue.noteKey, issue.field)} type="button">{`Open Note ${state?.note_review[issue.noteKey]?.note_number ?? ""}: ${issue.field ? issue.field.split("_").join(" ") : "details"}`}</button></li>)}</ul> : null}
        />
        <StatusCard
          title="Capital movement"
          ok={capitalFindings.length === 0}
          okLabel="No capital movement review cues"
          issueLabel={`${capitalFindings.length} review cue${capitalFindings.length !== 1 ? "s" : ""}`}
          body={capitalFindings.length
            ? <IssueList empty="" issues={capitalFindings.map((finding) => ({ code: finding.code, message: finding.message, severity: finding.severity }))} />
            : null}
        />
      </div>

      <EngagementProfileForm state={state} onUpdateState={onUpdateState} busy={busy} canPrepare={canPrepare} />

      <section className="panel preparation-notes">
        <div className="section-heading-row">
          <div>
            <h3>Notes and workings</h3>
            <p className="muted">Review imported values, provide only missing information, and complete the applicable structured schedules.</p>
          </div>
          {canPrepare ? <button disabled={busy} onClick={() => void onSubmitReadyNotes()} type="button">Submit all ready notes</button> : null}
        </div>
        <NoteEditor
          busy={busy}
          canPrepare={canPrepare}
          canReview={canReview}
          error={error}
          manualInputs={manualInputs}
          notes={notes}
          onChooseNote={onChooseNote}
          onApproveNote={onApproveNote}
          onReturnNote={onReturnNote}
          onSave={onSave}
          onSaveAndNext={onSaveAndNext}
          onSubmitNote={onSubmitNote}
          outstandingCount={missingIssues.length}
          reviewComment={reviewComment}
          resolutionMessage={missingIssues.find((issue) => issue.noteKey === selectedNote?.[0])?.message ?? null}
          saveLabel="Save note and working"
          selectedNote={selectedNote}
          setReviewComment={setReviewComment}
          setManualInputs={setManualInputs}
          setStructuredSchedule={setStructuredSchedule}
          state={state}
          structuredSchedule={structuredSchedule}
        />
      </section>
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
