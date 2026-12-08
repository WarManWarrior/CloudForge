import { ArrowUpRight, LogOut, ShieldCheck } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import type { ReactNode } from "react";
import { useAuth } from "../app/auth";
import { Brand } from "./Brand";

export function AdminLayout({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  async function signOut() {
    await logout();
    navigate("/admin/login", { replace: true });
  }

  return (
    <div className="admin-frame">
      <a className="skip-link" href="#admin-main">Skip to operator content</a>
      <header className="admin-topbar">
        <Brand to="/admin" tone="admin" />
        <span className="admin-seal">
          <ShieldCheck size={14} aria-hidden="true" />
          Operator console
        </span>
        <div className="admin-session">
          <span className="admin-user">
            <strong>{user?.username ?? "operator"}</strong>
            <small>Cross-tenant access</small>
          </span>
          <Link className="admin-link" to="/">
            Public site <ArrowUpRight size={13} aria-hidden="true" />
          </Link>
          <button className="admin-signout" type="button" onClick={() => void signOut()}>
            <LogOut size={15} aria-hidden="true" />
            Sign out
          </button>
        </div>
      </header>
      <main id="admin-main" className="admin-main" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}
