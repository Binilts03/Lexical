import React, { useState, type Dispatch, type SetStateAction } from "react";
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
  const [signupStep, setSignupStep] = useState(1);

  const handleSignInSubmit = (event: SubmitEvent) => {
    event.preventDefault();
    if (!busy && authForm.email && authForm.password) onSignIn();
  };
  const handleSignupSubmit = (event: SubmitEvent) => {
    event.preventDefault();
    if (!busy && canCreateClient(firm, clientForm, teamForm)) onCreateClient();
  };

  return (
    <main className="auth-premium">
      <div className="auth-premium-hero">
        <div className="auth-premium-brand">
          <Scale size={28} strokeWidth={1.5} />
          <span>Lexical</span>
        </div>
        <div className="auth-premium-hero-content">
          <h2>ICAI-compliant financial statement preparation.</h2>
          <p>Empowering accounting and finance teams with streamlined workflows for accuracy, compliance, and speed.</p>
        </div>
        <div className="auth-premium-hero-footer">
          <small>Developed by CA Binil Thomas Scaria</small>
        </div>
      </div>

      <div className="auth-premium-content">
        <div className="auth-premium-form-container">
          {mode === "login" ? (
             <form onSubmit={handleSignInSubmit}>
                <div className="auth-premium-header">
                  <h1>Welcome back</h1>
                  <p className="muted">Enter your credentials to access your firm workspace.</p>
                </div>
                {error ? <Alert tone="error">{error}</Alert> : null}
                <div className="auth-premium-fields">
                  <AccountField autoComplete="username" label="Email" type="email" value={authForm.email} onChange={(value) => setAuthForm((current) => ({ ...current, email: value }))} />
                  <AccountField autoComplete="current-password" label="Password" type="password" value={authForm.password} onChange={(value) => setAuthForm((current) => ({ ...current, password: value }))} />
                </div>
                <button className="primary" disabled={busy || !authForm.email || !authForm.password} type="submit">
                  {busy ? <Loader2 className="spin-anim" size={16} /> : null}
                  {busy ? "Signing in..." : "Sign in"}
                </button>
                <div className="auth-premium-switch">
                  Don't have a workspace? <button onClick={() => { setSignupStep(1); onOpenSignup(); }} type="button">Sign up</button>
                </div>
             </form>
          ) : (
             <form onSubmit={handleSignupSubmit}>
                <div className="auth-premium-header">
                  <h1>Create workspace</h1>
                  <p className="muted">Set up your firm and first engagement.</p>
                </div>

                {signupStep === 1 && (
                  <div className="auth-premium-step">
                    <SignupProgress step={1} />
                    <div aria-hidden="true" className="premium-step-indicator">
                      <div className="premium-step-dot active" />
                      <div className="premium-step-dot" />
                      <div className="premium-step-dot" />
                    </div>
                    {error ? <Alert tone="error">{error}</Alert> : null}
                    <div className="auth-premium-fields">
                      <Field label="Firm Name" value={firm.firmName} onChange={(value) => setFirm((current) => ({ ...current, firmName: value }))} />
                      <Field label="Firm Admin" value={firm.adminName} onChange={(value) => setFirm((current) => ({ ...current, adminName: value }))} />
                      <AccountField autoComplete="email" label="Admin Email" type="email" value={firm.adminEmail} onChange={(value) => setFirm((current) => ({ ...current, adminEmail: value }))} />
                      <AccountField autoComplete="new-password" label="Admin Password" type="password" value={firm.adminPassword} onChange={(value) => setFirm((current) => ({ ...current, adminPassword: value }))} />
                    </div>
                    <button type="button" className="primary" disabled={!firm.firmName || !firm.adminName || !firm.adminEmail || !firm.adminPassword} onClick={() => setSignupStep(2)}>
                      Continue
                    </button>
                  </div>
                )}

                {signupStep === 2 && (
                  <div className="auth-premium-step">
                    <SignupProgress step={2} />
                    <div aria-hidden="true" className="premium-step-indicator">
                      <div className="premium-step-dot active" />
                      <div className="premium-step-dot active" />
                      <div className="premium-step-dot" />
                    </div>
                    {error ? <Alert tone="error">{error}</Alert> : null}
                    <div className="auth-premium-fields">
                      <Field label="Client Name" value={clientForm.clientName} onChange={(value) => setClientForm((current) => ({ ...current, clientName: value }))} />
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
                        <span>Financial year</span>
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
                    </div>
                    <div className="auth-premium-actions">
                      <button type="button" className="secondary" onClick={() => setSignupStep(1)}>Back</button>
                      <button type="button" className="primary" disabled={!clientForm.clientName} onClick={() => setSignupStep(3)}>
                        Continue
                      </button>
                    </div>
                  </div>
                )}

                {signupStep === 3 && (
                  <div className="auth-premium-step">
                    <SignupProgress step={3} />
                    <div aria-hidden="true" className="premium-step-indicator">
                      <div className="premium-step-dot active" />
                      <div className="premium-step-dot active" />
                      <div className="premium-step-dot active" />
                    </div>
                    {error ? <Alert tone="error">{error}</Alert> : null}
                    <div className="auth-premium-fields">
                      <label className="check-row" style={{ padding: '12px 0' }}>
                        <input
                          checked={teamForm.reviewerRequired}
                          onChange={(event: { target: { checked: boolean } }) => setTeamForm((current) => ({ ...current, reviewerRequired: event.target.checked }))}
                          type="checkbox"
                        />
                        Require a reviewer for this engagement
                      </label>
                      {teamForm.reviewerRequired && (
                        <>
                          <Field label="Reviewer Name" value={teamForm.reviewerName} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerName: value }))} />
                          <AccountField autoComplete="email" label="Reviewer Email" type="email" value={teamForm.reviewerEmail} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerEmail: value }))} />
                          <AccountField autoComplete="new-password" label="Reviewer Password" type="password" value={teamForm.reviewerPassword} onChange={(value) => setTeamForm((current) => ({ ...current, reviewerPassword: value }))} />
                        </>
                      )}
                    </div>
                    <div className="auth-premium-actions">
                      <button type="button" className="secondary" onClick={() => setSignupStep(2)}>Back</button>
                      <button className="primary" disabled={busy || !canCreateClient(firm, clientForm, teamForm)} type="submit">
                        {busy ? <Loader2 className="spin-anim" size={16} /> : null}
                        {busy ? "Creating..." : "Complete Setup"}
                      </button>
                    </div>
                  </div>
                )}

                <div className="auth-premium-switch">
                  Already have an account? <button onClick={() => { setSignupStep(1); onOpenLogin(); }} type="button">Log in</button>
                </div>
             </form>
          )}
        </div>
      </div>
    </main>
  );
}

function AccountField({ autoComplete, label, onChange, type, value }: { autoComplete: string; label: string; onChange: (value: string) => void; type: "email" | "password"; value: string }) {
  return <label className="field"><span>{label}</span><input autoComplete={autoComplete} onChange={(event: { target: { value: string } }) => onChange(event.target.value)} type={type} value={value} /></label>;
}

function SignupProgress({ step }: { step: 1 | 2 | 3 }) {
  const labels = ["Firm account", "First engagement", "Review assignment"];
  return <p className="signup-progress" role="status">Step {step} of 3 · {labels[step - 1]}</p>;
}
