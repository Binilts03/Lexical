import type { Dispatch, SetStateAction } from "react";
import { ArrowRight, Scale, Loader2 } from "lucide-react";
import { Alert, Field } from "../components/Primitives";
import { canCreateClient, constitutionOptions, defaultClientForm, defaultTeamForm, statementBasisOptions, type FirmProfile } from "../workflow/model";

export type AuthForm = { email: string; password: string };
type SubmitEvent = { preventDefault: () => void };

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
  const handleSignInSubmit = (event: SubmitEvent) => {
    event.preventDefault();
    if (!busy && authForm.email && authForm.password) onSignIn();
  };
  const handleSignupSubmit = (event: SubmitEvent) => {
    event.preventDefault();
    if (!busy && canCreateClient(firm, clientForm, teamForm)) onCreateClient();
  };

  return (
    <main className="auth-page">
      <section className="auth-shell" aria-label="Account access">
        <div className="auth-brand">
          <span className="brand-mark" aria-hidden="true"><Scale size={19} /></span>
          <span>
            <strong><span>Lex</span>ical</strong>
            <small>Developed by CA Binil Thomas Scaria</small>
          </span>
        </div>
        {mode === "login" ? (
          <div className="auth-grid single">
            <form
              className="panel auth-card auth-primary-card"
              onSubmit={handleSignInSubmit}
            >
              <p className="eyebrow">Firm workspace</p>
              <h1>Sign in</h1>
              <p className="muted">Open your client engagements, source imports, draft reviews, and final outputs.</p>
              {error ? <Alert tone="error">{error}</Alert> : null}
              <div className="auth-fields">
                <Field label="Email" value={authForm.email} onChange={(value) => setAuthForm((current) => ({ ...current, email: value }))} />
                <Field label="Password" type="password" value={authForm.password} onChange={(value) => setAuthForm((current) => ({ ...current, password: value }))} />
              </div>
              <button className="primary" disabled={busy || !authForm.email || !authForm.password} type="submit">
                {busy ? <><Loader2 className="spin-anim" size={16} /> Signing in...</> : <>Sign in <ArrowRight size={16} /></>}
              </button>
            </form>
            <div className="auth-switch">
              <span>
                <small>New firm workspace?</small>
                <h2>Sign up</h2>
              </span>
              <button onClick={onOpenSignup} type="button">Sign up <ArrowRight size={16} /></button>
            </div>
          </div>
        ) : (
          <div className="auth-grid setup">
          <form
            className="panel auth-card auth-signup-card"
            onSubmit={handleSignupSubmit}
          >
            <p className="eyebrow">First engagement</p>
            <h1>Sign up</h1>
            <p className="muted">Set up the firm admin, client, reporting period, statement basis, and optional reviewer.</p>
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
              <label className="field">
                <span>Statement basis</span>
                <select value={clientForm.statementBasis} onChange={(event: { target: { value: typeof clientForm.statementBasis } }) => setClientForm((current) => ({ ...current, statementBasis: event.target.value }))}>
                  {statementBasisOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
              <label className="field">
                <span>Financial year / period</span>
                <select
                  value={`${clientForm.periodStart}|${clientForm.periodEnd}`}
                  onChange={(event: { target: { value: string } }) => {
                    const [periodStart, periodEnd] = event.target.value.split("|");
                    setClientForm((current) => ({ ...current, periodEnd, periodStart }));
                  }}
                >
                  <option value="2026-04-01|2027-03-31">FY 2026-27</option>
                  <option value="2025-04-01|2026-03-31">FY 2025-26</option>
                  <option value="2024-04-01|2025-03-31">FY 2024-25</option>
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
            <button className="primary" disabled={busy || !canCreateClient(firm, clientForm, teamForm)} type="submit">
              {busy ? <><Loader2 className="spin-anim" size={16} /> Creating...</> : "Create engagement"}
            </button>
          </form>
            <div className="auth-switch">
              <span>
                <small>Existing firm user?</small>
                <h2>Existing user</h2>
              </span>
              <button onClick={onOpenLogin} type="button">Go to login</button>
            </div>
          </div>
        )}
      </section>
    </main>
  );
}
