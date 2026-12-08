import { ArrowLeft, Check, ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Brand } from "./Brand";

export function AuthShell({
  kind,
  title,
  subtitle,
  children,
  footer,
}: {
  kind: "login" | "signup" | "admin";
  title: string;
  subtitle: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const admin = kind === "admin";
  return (
    <main className={`auth-shell${admin ? " auth-shell-admin" : ""}`}>
      <section className="auth-visual" aria-label={admin ? "Operator console" : "CloudForge platform"}>
        <div className="auth-visual-top">
          <Brand tone="on-dark" />
          <Link className="auth-back" to="/">
            <ArrowLeft size={14} aria-hidden="true" /> Public site
          </Link>
        </div>
        <div className="auth-visual-copy">
          <p className="public-kicker">{admin ? "Restricted operator access" : "BYO-AWS deployment control"}</p>
          <h1>
            {admin
              ? "One console for the platform, not the customer workspace."
              : kind === "signup"
                ? "The shortest path from a repo to a cloud you own."
                : "Welcome back to the forge."}
          </h1>
          <p>
            {admin
              ? "The Operator Console is a separate sign-in and a separate layout. Customer sessions never inherit operator navigation."
              : "Connect your AWS account, read the repository, pass the validation gate, and deploy with a plan you can inspect before it runs."}
          </p>
        </div>
        <div className={`auth-signal-card${admin ? " auth-signal-admin" : ""}`}>
          <span className="auth-signal-icon">
            {admin ? <ShieldCheck size={18} aria-hidden="true" /> : <Check size={18} aria-hidden="true" />}
          </span>
          <div>
            <strong>{admin ? "Cross-tenant operations" : "Evidence stays attached"}</strong>
            <small>
              {admin
                ? "Users · projects · deployments · platform totals"
                : "Gate checks · Terraform plan · deployment logs"}
            </small>
          </div>
        </div>
        <div className="auth-visual-foot">
          <span><ShieldCheck size={14} aria-hidden="true" /> Argon2id passwords · HttpOnly session cookies</span>
          <span>Owner-scoped by default</span>
        </div>
      </section>

      <section className="auth-panel">
        <div className="auth-panel-inner">
          <Link className="auth-mobile-back" to="/">
            <ArrowLeft size={14} aria-hidden="true" /> Back to CloudForge
          </Link>
          <header className="auth-heading">
            <p className="eyebrow">{admin ? "Operator Console" : kind === "signup" ? "Create account" : "Sign in"}</p>
            <h2>{title}</h2>
            <p>{subtitle}</p>
          </header>
          {children}
          {footer}
        </div>
      </section>
    </main>
  );
}
