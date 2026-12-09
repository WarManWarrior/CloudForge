import { ArrowRight, Eye, EyeOff, LoaderCircle } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { toast } from "../components/toast";
import { ApiError } from "../api/client";
import { useAuth } from "../app/auth";
import { AuthShell } from "../components/AuthShell";

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!identifier.trim() || !password || busy) return;
    setBusy(true);
    setError(null);
    try {
      const user = await login(identifier.trim(), password);
      toast.success("Signed in", { description: `Welcome back, ${user.username}.` });
      const state = location.state as { from?: string } | null;
      navigate(state?.from ?? "/projects", { replace: true });
    } catch (cause) {
      if (cause instanceof ApiError) {
        if (cause.status === 403) {
          setError("This account is suspended. Contact the workspace operator.");
        } else if (cause.status === 401) {
          setError("That username/email and password combination is not valid.");
        } else {
          setError(cause.message);
        }
      } else {
        setError("Unable to sign in. Check your connection and try again.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell
      kind="login"
      title="Sign in to your workspace"
      subtitle="Use your username or email. Your session is an HttpOnly cookie, never a browser token."
      footer={
        <p className="auth-switch">
          New to CloudForge? <Link to="/signup">Create an account</Link>
        </p>
      }
    >
      <form className="auth-form" onSubmit={submit}>
        <label>
          <span>Username or email</span>
          <input
            autoComplete="username"
            value={identifier}
            onChange={(event) => setIdentifier(event.target.value)}
            required
          />
        </label>
        <label>
          <span>Password</span>
          <div className="password-field">
            <input
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
            <button
              type="button"
              className="password-toggle"
              aria-label={showPassword ? "Hide password" : "Show password"}
              onClick={() => setShowPassword((value) => !value)}
            >
              {showPassword ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
            </button>
          </div>
        </label>
        {error ? <div className="notice notice-danger" role="alert">{error}</div> : null}
        <button
          className="button button-primary auth-submit"
          type="submit"
          disabled={busy || !identifier.trim() || !password}
        >
          {busy ? <LoaderCircle className="icon-spin" size={16} aria-hidden="true" /> : null}
          {busy ? "Signing in…" : "Sign in"}
          {!busy ? <ArrowRight size={16} aria-hidden="true" /> : null}
        </button>
      </form>
      <p className="auth-fineprint">
        Sessions rotate on refresh. Signing out revokes the refresh token.{" "}
        <Link to="/signup">Create a member account</Link>.
      </p>
    </AuthShell>
  );
}
