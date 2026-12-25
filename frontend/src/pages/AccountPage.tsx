import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { ApiError, api } from "../api/client";
import { useAuth } from "../app/auth";
import { toast } from "../components/toast";
import { Button, Card, PageHeader } from "../components/ui";

export function AccountPage() {
  const { user } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<string | null>(null);
  const change = useMutation({
    mutationFn: () => api.changePassword(current, next),
    onSuccess: () => {
      setCurrent("");
      setNext("");
      setRepeat("");
      toast.success("Password changed", { description: "Your other sessions have been signed out." });
    },
    onError: (cause) =>
      setError(cause instanceof ApiError ? cause.message : "The password couldn't be changed. Try again."),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (next !== repeat) {
      setError("The two new passwords don't match.");
      return;
    }
    setError(null);
    change.mutate();
  }

  return (
    <div className="page-stack narrow-page">
      <PageHeader title="Account" />
      <Card>
        <dl className="output-list">
          <div><dt>Username</dt><dd>{user?.username}</dd></div>
          <div><dt>Name</dt><dd>{user?.full_name || "Not set"}</dd></div>
          <div><dt>Email</dt><dd>{user?.email || "Not set"}</dd></div>
        </dl>
      </Card>
      <Card aria-labelledby="password-title">
        <form className="form-stack" onSubmit={submit}>
          <header className="studio-head"><h2 id="password-title">Change password</h2></header>
          <input type="text" name="username" autoComplete="username" value={user?.username ?? ""} readOnly hidden />
          <label>
            <span>Current password</span>
            <input name="current_password" type="password" autoComplete="current-password" maxLength={128} value={current} onChange={(event) => setCurrent(event.target.value)} required />
          </label>
          <label>
            <span>New password</span>
            <input name="new_password" type="password" autoComplete="new-password" minLength={12} maxLength={128} value={next} onChange={(event) => setNext(event.target.value)} required />
            <small>12 to 128 characters.</small>
          </label>
          <label>
            <span>New password again</span>
            <input name="repeat_password" type="password" autoComplete="new-password" minLength={12} maxLength={128} value={repeat} onChange={(event) => setRepeat(event.target.value)} required />
          </label>
          {error ? <p className="inline-error" role="alert">{error}</p> : null}
          <div className="form-footer">
            <p>This signs you out everywhere else.</p>
            <Button type="submit" disabled={change.isPending}>{change.isPending ? "Changing…" : "Change password"}</Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
