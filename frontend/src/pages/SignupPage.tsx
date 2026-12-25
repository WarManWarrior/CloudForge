import { ArrowRight, Eye, EyeOff, LoaderCircle } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "../components/toast";
import { ApiError } from "../api/client";
import { useAuth } from "../app/auth";
import { AuthShell } from "../components/AuthShell";

const usernamePattern = /^[a-z0-9._-]{3,64}$/;
const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function SignupPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const passwordLength = password.length;
  const passwordState =
    passwordLength === 0
      ? "empty"
      : passwordLength < 12
        ? "short"
        : passwordLength <= 128
          ? "good"
          : "long";
  const usernameValid = usernamePattern.test(username.trim().toLowerCase());
  const emailValid = emailPattern.test(email.trim());
  const passwordValid = passwordLength >= 12 && passwordLength <= 128;
  const canSubmit = usernameValid && emailValid && passwordValid && !busy;
  const strengthLabel = useMemo(() => {
    if (passwordState === "empty") return "12–128 characters";
    if (passwordState === "short") return `${12 - passwordLength} more characters`;
    if (passwordState === "long") return "Too long — 128 max";
    return "Length requirement met";
  }, [passwordLength, passwordState]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    setError(null);
    try {
      await register({
        username: username.trim().toLowerCase(),
        email: email.trim().toLowerCase(),
        full_name: fullName.trim() || undefined,
        password,
      });
      toast.success("Workspace created", { description: "Your CloudForge account is ready." });
      navigate("/projects", { replace: true });
    } catch (cause) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "We could not create your account. Check your details and try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell
      title="Create your workspace"
      subtitle="One user account opens the workspace, the AWS connection studio, and every project you own."
      footer={
        <p className="auth-switch">
          Already have an account? <Link to="/login">Sign in</Link>
        </p>
      }
    >
      <form className="auth-form" onSubmit={submit} noValidate>
        <label>
          <span>Username</span>
          <input
            name="username"
            spellCheck={false}
            autoComplete="username"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            aria-invalid={username.length > 0 && !usernameValid}
            aria-describedby="signup-username-help"
            required
          />
          <small id="signup-username-help" className={username.length > 0 && !usernameValid ? "field-error" : ""}>
            3–64 characters: letters, numbers, dots, underscores, or hyphens.
          </small>
        </label>
        <label>
          <span>Email</span>
          <input
            name="email"
            spellCheck={false}
            type="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            aria-invalid={email.length > 0 && !emailValid}
            required
          />
        </label>
        <label>
          <span>Full name <em>optional</em></span>
          <input
            name="name"
            autoComplete="name"
            maxLength={120}
            value={fullName}
            onChange={(event) => setFullName(event.target.value)}
          />
        </label>
        <label>
          <span>Password</span>
          <div className="password-field">
            <input
            name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="new-password"
              minLength={12}
              maxLength={128}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              aria-invalid={passwordState === "short" || passwordState === "long"}
              aria-describedby="signup-password-help"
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
          <div className="password-meter" data-state={passwordState} aria-hidden="true">
            <span /><span /><span />
          </div>
          <small id="signup-password-help" className={passwordState === "short" || passwordState === "long" ? "field-error" : ""}>
            {strengthLabel}. Use a unique passphrase you do not use elsewhere.
          </small>
        </label>
        {error ? <div className="notice notice-danger" role="alert">{error}</div> : null}
        <button className="button button-primary auth-submit" type="submit" disabled={!canSubmit}>
          {busy ? <LoaderCircle className="icon-spin" size={16} aria-hidden="true" /> : null}
          {busy ? "Creating workspace…" : "Create workspace"}
          {!busy ? <ArrowRight size={16} aria-hidden="true" /> : null}
        </button>
        <p className="auth-fineprint">
          Public registration always creates a member account. Operator access is provisioned separately.
        </p>
      </form>
    </AuthShell>
  );
}
