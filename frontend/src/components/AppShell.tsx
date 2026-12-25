import { CircleHelp, CircleUser, LogOut } from "lucide-react";
import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../app/auth";
import { Brand } from "./Brand";
import { GuideChat, openGuide } from "./GuideChat";

export function AppShell({ children }: { children: ReactNode }) {
  const { user, logout, researchUi } = useAuth();
  const navigate = useNavigate();
  const navigation = [
    { to: "/projects", label: "Projects", show: true },
    { to: "/aws", label: "AWS accounts", show: true },
    { to: "/evidence", label: "Evidence", show: researchUi },
    { to: "/admin", label: "Admin console", show: user?.role === "admin" },
  ].filter((item) => item.show);

  async function handleLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="app-frame">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <header className="app-bar">
        <Brand to="/projects" />
        <nav className="primary-nav" aria-label="Main navigation">
          {navigation.map(({ to, label }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) => `nav-link${isActive ? " nav-link-active" : ""}`}
            >
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="app-bar-actions">
          <button className="button button-ghost button-small" type="button" aria-haspopup="dialog" onClick={openGuide}>
            <CircleHelp size={16} aria-hidden="true" /> Help
          </button>
          <NavLink
            className={({ isActive }) => `app-user${isActive ? " app-user-active" : ""}`}
            to="/account"
            title={`Account: ${user?.username ?? ""}`}
          >
            <CircleUser size={16} aria-hidden="true" />
            <span className="app-user-name">{user?.username}</span>
          </NavLink>
          <button
            className="icon-button"
            type="button"
            aria-label="Sign out"
            title="Sign out"
            onClick={() => void handleLogout()}
          >
            <LogOut size={16} aria-hidden="true" />
          </button>
        </div>
      </header>
      <main id="main-content" className="main-content" tabIndex={-1}>
        {children}
      </main>
      <GuideChat />
    </div>
  );
}
