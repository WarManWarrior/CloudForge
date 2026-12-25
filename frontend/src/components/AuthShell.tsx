import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { usePageTitle } from "../app/pageTitle";
import { Brand } from "./Brand";

export function AuthShell({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  usePageTitle(title);
  return (
    <div className="auth-shell">
      <header className="auth-top">
        <Brand />
        <Link to="/">Back to the home page</Link>
      </header>
      <main className="auth-panel">
        <div className="auth-panel-inner">
          <header className="auth-heading">
            <h1>{title}</h1>
            <p>{subtitle}</p>
          </header>
          {children}
          {footer}
        </div>
      </main>
    </div>
  );
}
