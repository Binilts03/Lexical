import type { Dispatch, SetStateAction } from "react";
import { Alert, Field } from "../components/Primitives";
import { canCreateClient, defaultClientForm, defaultTeamForm, type FirmProfile } from "../workflow/model";

export type AuthForm = { email: string; password: string };

interface AuthPageProps {
  authForm: AuthForm;
  busy: boolean;
  clientForm: typeof defaultClientForm;
  error: string | null;
  firm: FirmProfile;
  mode: "login" | "setup";
  onCreateClient: () => void;
  onOpenLogin: () => void;
  onOpenSetup: () => void;
  onSignIn: () => void;
  setAuthForm: Dispatch<SetStateAction<AuthForm>>;
  setClientForm: Dispatch<SetStateAction<typeof defaultClientForm>>;
  setFirm: Dispatch<SetStateAction<FirmProfile>>;
  setTeamForm: Dispatch<SetStateAction<typeof defaultTeamForm>>;
  teamForm: typeof defaultTeamForm;
}

export function AuthPage({
  authForm,
  busy,
  clientForm,
  error,
  firm,
  mode,
  onCreateClient,
  onOpenLogin,
  onOpenSetup,
  onSignIn,
  setAuthForm,
  setClientForm,
  setFirm,
  setTeamForm,
  teamForm,
}: AuthPageProps) {
  return (
    <main className="auth-page">
      <section className="auth-shell" aria-label="Account access">
        <div className="auth-brand">
          <strong><span>S</span> K & Co.</strong>
          <small>Chartered Accountants</small>
        </div>
        {mode === "login" ? (
          <div className="auth-grid single">
            <section className="panel auth-card">
            <h1>Sign in</h1>
            <p className="muted">Access existing client engagements and continue the financial statement workflow.</p>
            <Field label="Email" value={authForm.email} onChange={(value) => setAuthForm((current) => ({ ...current, email: value }))} />
            <Field label="Password" type="password" value={authForm.password} onChange={(value) => setAuthForm((current) => ({ ...current, password: value }))} />
            <button className="primary" disabled={busy || !authForm.email || !authForm.password} onClick={onSignIn} type="button">
              Sign in
            </button>
          </section>
            <section className="panel auth-card">
              <h1>New firm setup</h1>
              <p className="muted">Create the first client engagement, processor, and reviewer before preparing financial statements.</p>
              <button onClick={onOpenSetup} type="button">Create first engagement</button>
            </section>
          </div>
        ) : (
          <div className="auth-grid setup">
          <section className="panel auth-card">
            <h1>Create first engagement</h1>
            <p className="muted">Set up the firm, client, processor, reviewer, and FY 2025-26 engagement in one backend-backed action.</p>
            {error ? <Alert tone="error">{error}</Alert> : null}
            <div className="field-grid">
              <Field label="Firm" value={firm.firmName} onChange={(value) => setFirm((current) => ({ ...current, firmName: value }))} />
              <Field label="Firm admin" value={firm.adminName} onChange={(value) => setFirm((current) => ({ ...current, adminName: value }))} />
              <Field label="Admin email" value={firm.adminEmail} onChange={(value) => setFirm((current) => ({ ...current, adminEmail: value }))} />
              <Field label="Admin password" type="password" value={firm.adminPassword} onChange={(value) => setFirm((current) => ({ ...current, adminPassword: value }))} />
              <Field label="Client" value={clientForm.clientName} onChange={(value) => setClientForm((current) => ({ ...current, clientName: value }))} />
              <Field label="Processor" value={teamForm.processorName} onChange={(value) => setTeamForm((current) => ({ ...current, processorName: value }))} />
              <Field label="Processor email" value={teamForm.processorEmail} onChange={(value) => setTeamForm((current) => ({ ...current, processorEmail: value }))} />
              <Field label="Processor password" type="password" value={teamForm.processorPassword} onChange={(value) => setTeamForm((current) => ({ ...current, processorPassword: value }))} />
              <Field label="Reviewer" value={teamForm.reviewerName} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerName: value }))} />
              <Field label="Reviewer email" value={teamForm.reviewerEmail} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerEmail: value }))} />
              <Field label="Reviewer password" type="password" value={teamForm.reviewerPassword} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerPassword: value }))} />
            </div>
            <button className="primary" disabled={busy || !canCreateClient(firm, clientForm, teamForm)} onClick={onCreateClient} type="button">
              Create engagement
            </button>
          </section>
            <section className="panel auth-card">
              <h1>Existing user</h1>
              <p className="muted">Use the login page if your firm and user account already exist.</p>
              <button onClick={onOpenLogin} type="button">Go to login</button>
            </section>
          </div>
        )}
      </section>
    </main>
  );
}
