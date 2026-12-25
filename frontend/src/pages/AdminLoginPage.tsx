import { ArrowRight, LoaderCircle, ShieldCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "../components/toast";
import { ApiError } from "../api/client";
import { useAuth } from "../app/auth";
import { AuthShell } from "../components/AuthShell";

export function AdminLoginPage() {
  const { adminLogin } = useAuth();
  const navigate = useNavigate();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!identifier.trim() || !password || busy) return;
    setBusy(true);
    setError(null);
    try {
      const user = await adminLogin(identifier.trim(), password);
      if (user.role !== "admin") {
        setError("This account does not have operator access.");
        return;
      }
      toast.success("Operator session opened", { description: "Cross-tenant access is audited." });
      navigate("/admin", { replace: true });
    } catch (cause) {
      if (cause instanceof ApiError) {
        setError(
          cause.status === 403
            ? "This account does not have operator access."
            : cause.status === 401
              ? "Invalid operator credentials."
              : cause.message,
        );
      } else {
        setError("Unable to reach the operator console.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell
      title="Operator sign-in"
      subtitle="This console is separate from the customer workspace. Credentials are checked by the admin login endpoint only."
      footer={
        <div className="admin-login-note">
          <ShieldCheck size={15} aria-hidden="true" />
          <span>Operator access is provisioned by the platform owner. It cannot be self-registered.</span>
        </div>
      }
    >
      <form className="auth-form" onSubmit={submit}>
        <label>
          <span>Operator username or email</span>
          <input
            name="username"
            spellCheck={false}
            autoComplete="username"
            value={identifier}
            onChange={(event) => setIdentifier(event.target.value)}
            required
          />
        </label>
        <label>
          <span>Password</span>
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </label>
        {error ? <div className="notice notice-danger" role="alert">{error}</div> : null}
        <button
          className="button button-admin auth-submit"
          type="submit"
          disabled={busy || !identifier.trim() || !password}
        >
          {busy ? <LoaderCircle className="icon-spin" size={16} aria-hidden="true" /> : null}
          {busy ? "Opening console…" : "Open operator console"}
          {!busy ? <ArrowRight size={16} aria-hidden="true" /> : null}
        </button>
      </form>
      <p className="auth-fineprint">
        Customer account? <Link to="/login">Use the workspace sign-in</Link>.
      </p>
    </AuthShell>
  );
}
