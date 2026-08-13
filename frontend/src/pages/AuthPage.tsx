import React, { type Dispatch, type SetStateAction } from "react";
import { Scale, Loader2 } from "lucide-react";
import { Alert, Field } from "../components/Primitives";
import { type FirmProfile } from "../workflow/model";

export type AuthForm = { email: string; password: string };
type SubmitEvent = { preventDefault: () => void };

interface AuthPageProps {
  authForm: AuthForm;
  busy: boolean;
  error: string | null;
  firm: FirmProfile;
  mode: "login" | "signup";
  onOpenLogin: () => void;
  onOpenSignup: () => void;
  onSignIn: () => void;
  onSignUp: () => void;
  setAuthForm: Dispatch<SetStateAction<AuthForm>>;
  setFirm: Dispatch<SetStateAction<FirmProfile>>;
}

export function AuthPage({
  authForm,
  busy,
  error,
  firm,
  mode,
  onOpenLogin,
  onOpenSignup,
  onSignIn,
  onSignUp,
  setAuthForm,
  setFirm,
}: AuthPageProps) {
  const handleSignInSubmit = (event: SubmitEvent) => {
    event.preventDefault();
    if (!busy && authForm.email && authForm.password) onSignIn();
  };
  const handleSignupSubmit = (event: SubmitEvent) => {
    event.preventDefault();
    if (!busy && signupReady(firm)) onSignUp();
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
                  Don't have a workspace? <button onClick={onOpenSignup} type="button">Sign up</button>
                </div>
             </form>
          ) : (
             <form onSubmit={handleSignupSubmit}>
                <div className="auth-premium-header">
                  <h1>Create workspace</h1>
                  <p className="muted">Create your practitioner account. Clients and engagements are added after sign in.</p>
                </div>
                <div className="auth-premium-step">
                  {error ? <Alert tone="error">{error}</Alert> : null}
                  <div className="auth-premium-fields">
                    <Field label="Firm Name" value={firm.firmName} onChange={(value) => setFirm((current) => ({ ...current, firmName: value }))} />
                    <Field label="Firm Admin" value={firm.adminName} onChange={(value) => setFirm((current) => ({ ...current, adminName: value }))} />
                    <AccountField autoComplete="email" label="Admin Email" type="email" value={firm.adminEmail} onChange={(value) => setFirm((current) => ({ ...current, adminEmail: value }))} />
                    <AccountField autoComplete="new-password" label="Admin Password" minLength={12} type="password" value={firm.adminPassword} onChange={(value) => setFirm((current) => ({ ...current, adminPassword: value }))} />
                    <small>Use at least 12 characters.</small>
                  </div>
                  <button className="primary" disabled={busy || !signupReady(firm)} type="submit">
                    {busy ? <Loader2 className="spin-anim" size={16} /> : null}
                    {busy ? "Creating account..." : "Create account"}
                  </button>
                </div>

                <div className="auth-premium-switch">
                  Already have an account? <button onClick={onOpenLogin} type="button">Log in</button>
                </div>
             </form>
          )}
        </div>
      </div>
    </main>
  );
}

function AccountField({ autoComplete, label, minLength, onChange, type, value }: { autoComplete: string; label: string; minLength?: number; onChange: (value: string) => void; type: "email" | "password"; value: string }) {
  return <label className="field"><span>{label}</span><input autoComplete={autoComplete} minLength={minLength} onChange={(event: { target: { value: string } }) => onChange(event.target.value)} type={type} value={value} /></label>;
}

function signupReady(firm: FirmProfile) {
  return Boolean(firm.firmName.trim() && firm.adminName.trim() && firm.adminEmail.trim() && firm.adminPassword.length >= 12);
}
