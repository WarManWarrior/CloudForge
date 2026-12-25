import { Link, useLocation } from "react-router-dom";
import { useAuth } from "../app/auth";
import { usePageTitle } from "../app/pageTitle";
import { Brand } from "../components/Brand";

export function NotFoundPage() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  usePageTitle("Page not found");
  return (
    <div className="auth-shell">
      <header className="auth-top"><Brand to={user ? "/projects" : "/"} /></header>
      <main className="auth-panel">
        <div className="auth-panel-inner">
          <header className="auth-heading">
            <h1>Page not found</h1>
            <p>There is nothing at <code>{pathname}</code>. The link may be old or mistyped.</p>
          </header>
          <Link className="button button-primary" to={user ? "/projects" : "/"}>
            {user ? "Go to projects" : "Go to the home page"}
          </Link>
        </div>
      </main>
    </div>
  );
}
