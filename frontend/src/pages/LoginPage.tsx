import { useState, type FormEvent } from "react";
import { Activity, ArrowRight, ShieldCheck } from "lucide-react";
import { useLocation, useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { useAuth } from "../app/auth";
import { Button } from "../components/ui";

export function LoginPage() {
  const { login, register } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "register") await register(username, password);
      else await login(username, password);
      const state = location.state as { from?: string } | null;
      navigate(state?.from ?? "/projects", { replace: true });
    } catch (cause) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Unable to complete sign in. Check your details and retry.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-story" aria-label="CloudForge platform">
        <div className="brand-lockup brand-lockup-light">
          <span className="brand-mark" aria-hidden="true">C</span>
          <span><strong>CloudForge</strong><small>Cloud operations, with evidence</small></span>
        </div>
        <div className="auth-story-copy">
          <p className="eyebrow eyebrow-light">Control plane</p>
          <h1>From repository to a deployment you can explain.</h1>
          <p>
            Inspect routes, review calibration, and follow each pipeline stage
            with evidence that keeps its source and mode visible.
          </p>
        </div>
        <div className="auth-signal">
          <div className="signal-chart" aria-hidden="true">
            <span /><span /><span /><span /><span /><span /><span /><span />
          </div>
          <div>
            <strong>Evidence stays attached</strong>
            <small>Calibration • artifacts • autoscaling</small>
          </div>
          <Activity size={18} aria-hidden="true" />
        </div>
        <div className="auth-proof">
          <ShieldCheck size={16} aria-hidden="true" />
          <span>Cookie sessions · owner-scoped projects · audited changes</span>
        </div>
      </section>
      <section className="auth-form-side">
        <div className="auth-card">
          <div className="auth-mobile-brand brand-lockup">
            <span className="brand-mark" aria-hidden="true">C</span>
            <span><strong>CloudForge</strong><small>Operations</small></span>
          </div>
          <div className="auth-heading">
            <p className="eyebrow">{mode === "login" ? "Welcome back" : "Create account"}</p>
            <h2>{mode === "login" ? "Sign in to your workspace" : "Start with CloudForge"}</h2>
            <p>
              {mode === "login"
                ? "Use your CloudForge account to continue."
                : "Create a user account. Admin access is provisioned separately."}
            </p>
          </div>
          <form className="form-stack" onSubmit={submit}>
            <label>
              <span>Username</span>
              <input
                autoComplete="username"
                minLength={3}
                maxLength={64}
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                required
              />
            </label>
            <label>
              <span>Password</span>
              <input
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                type="password"
                minLength={mode === "login" ? 1 : 12}
                maxLength={128}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
              />
              {mode === "register" && <small className="field-hint">Use at least 12 characters.</small>}
            </label>
            {error && <div className="notice notice-danger" role="alert">{error}</div>}
            <Button type="submit" disabled={busy} className="auth-submit">
              <span>{busy ? "Working…" : mode === "login" ? "Sign in" : "Create account"}</span>
              {!busy && <ArrowRight size={16} aria-hidden="true" />}
            </Button>
          </form>
          <p className="auth-switch">
            {mode === "login" ? "New to CloudForge?" : "Already have an account?"}{" "}
            <button
              type="button"
              onClick={() => {
                setMode(mode === "login" ? "register" : "login");
                setError(null);
              }}
            >
              {mode === "login" ? "Create an account" : "Sign in"}
            </button>
          </p>
          <p className="auth-footnote">Passwords are stored as Argon2id hashes. Sessions use secure, same-site cookies.</p>
        </div>
      </section>
    </main>
  );
}
