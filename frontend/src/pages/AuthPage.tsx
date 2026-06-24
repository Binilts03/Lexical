import type { Dispatch, SetStateAction } from "react";
import { Alert, Field } from "../components/Primitives";
import { canCreateClient, constitutionOptions, defaultClientForm, defaultTeamForm, type FirmProfile } from "../workflow/model";

export type AuthForm = { email: string; password: string };

interface AuthPageProps {
  authForm: AuthForm;
  busy: boolean;
  clientForm: typeof defaultClientForm;
  error: string | null;
  firm: FirmProfile;
  mode: "login" | "signup";
  onCreateClient: () => void;
  onOpenLogin: () => void;
  onOpenSignup: () => void;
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
  onOpenSignup,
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
          <strong><span>NCE</span> FS Engine</strong>
          <small>Developed by CA Binil Thomas Scaria</small>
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
              <h1>Sign up</h1>
              <p className="muted">Create your CA firm account and first client engagement.</p>
              <button onClick={onOpenSignup} type="button">Sign up</button>
            </section>
          </div>
        ) : (
          <div className="auth-grid setup">
          <section className="panel auth-card">
            <h1>Sign up</h1>
            <p className="muted">Set up the firm, client, FY 2025-26 engagement, and optional reviewer in one backend-backed action.</p>
            {error ? <Alert tone="error">{error}</Alert> : null}
            <div className="field-grid">
              <Field label="Firm" value={firm.firmName} onChange={(value) => setFirm((current) => ({ ...current, firmName: value }))} />
              <Field label="Firm admin" value={firm.adminName} onChange={(value) => setFirm((current) => ({ ...current, adminName: value }))} />
              <Field label="Admin email" value={firm.adminEmail} onChange={(value) => setFirm((current) => ({ ...current, adminEmail: value }))} />
              <Field label="Admin password" type="password" value={firm.adminPassword} onChange={(value) => setFirm((current) => ({ ...current, adminPassword: value }))} />
              <Field label="Client" value={clientForm.clientName} onChange={(value) => setClientForm((current) => ({ ...current, clientName: value }))} />
              <label className="field">
                <span>Constitution</span>
                <select value={clientForm.constitution} onChange={(event: { target: { value: string } }) => setClientForm((current) => ({ ...current, constitution: event.target.value }))}>
                  {constitutionOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
              <label className="check-row">
                <input
                  checked={teamForm.reviewerRequired}
                  onChange={(event: { target: { checked: boolean } }) => setTeamForm((current) => ({ ...current, reviewerRequired: event.target.checked }))}
                  type="checkbox"
                />
                Reviewer required
              </label>
              {teamForm.reviewerRequired ? (
                <>
                  <Field label="Reviewer" value={teamForm.reviewerName} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerName: value }))} />
                  <Field label="Reviewer email" value={teamForm.reviewerEmail} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerEmail: value }))} />
                  <Field label="Reviewer password" type="password" value={teamForm.reviewerPassword} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerPassword: value }))} />
                </>
              ) : null}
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
