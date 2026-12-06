import {
  Activity,
  Boxes,
  ChevronDown,
  CircleHelp,
  FileStack,
  LogOut,
  ShieldCheck,
} from "lucide-react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../app/auth";
import { GuideChat } from "./GuideChat";
import type { ReactNode } from "react";

const primaryNavigation = [
  { to: "/projects", label: "Projects", icon: Boxes, end: true },
  { to: "/evidence", label: "Evidence explorer", icon: Activity, end: false },
];

export function AppShell({ children }: { children: ReactNode }) {
  const { user, logout, researchUi } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const navigation = primaryNavigation.filter(
    (item) => researchUi || item.to !== "/evidence",
  );

  async function handleLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="app-frame">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <aside className="sidebar" aria-label="Main navigation">
        <div className="brand-lockup">
          <span className="brand-mark" aria-hidden="true">C</span>
          <span>
            <strong>CloudForge</strong>
            <small>Operations</small>
          </span>
        </div>
        <div className="workspace-picker">
          <span className="workspace-avatar" aria-hidden="true">CF</span>
          <span className="workspace-copy">
            <strong>CloudForge workspace</strong>
            <small>Control plane</small>
          </span>
          <ChevronDown size={15} aria-hidden="true" />
        </div>
        <p className="nav-label">Workspace</p>
        <nav className="primary-nav">
          {navigation.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) => `nav-link${isActive ? " nav-link-active" : ""}`}
            >
              <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
          {location.pathname.startsWith("/projects/") && (
            <div className="project-subnav" aria-label="Current project views">
              <NavLink
                to={`/projects/${location.pathname.split("/")[2]}/routes`}
                className={({ isActive }) => `nav-link nav-link-sub${isActive ? " nav-link-active" : ""}`}
              >
                <Activity size={16} aria-hidden="true" />
                <span>Route intelligence</span>
              </NavLink>
              <NavLink
                to={`/projects/${location.pathname.split("/")[2]}/artifacts`}
                className={({ isActive }) => `nav-link nav-link-sub${isActive ? " nav-link-active" : ""}`}
              >
                <FileStack size={16} aria-hidden="true" />
                <span>Artifact studio</span>
              </NavLink>
            </div>
          )}
          {user?.role === "admin" && (
            <NavLink
              to="/admin"
              className={({ isActive }) => `nav-link${isActive ? " nav-link-active" : ""}`}
            >
              <ShieldCheck size={17} strokeWidth={1.8} aria-hidden="true" />
              <span>Admin console</span>
            </NavLink>
          )}
        </nav>
        <div className="sidebar-bottom">
          <span className="sidebar-status"><i aria-hidden="true" /> Control plane ready</span>
          <div className="user-card">
            <span className="user-avatar" aria-hidden="true">
              {(user?.username.slice(0, 1) ?? "U").toUpperCase()}
            </span>
            <span className="user-meta">
              <strong>{user?.username}</strong>
              <small>{user?.role === "admin" ? "Administrator" : "Member"}</small>
            </span>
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
        </div>
      </aside>
      <div className="main-column">
        <header className="topbar">
          <div className="breadcrumbs">
            <span>CloudForge</span>
            <span aria-hidden="true">/</span>
            <strong>{routeTitle(location.pathname)}</strong>
          </div>
          <div className="topbar-actions">
            <span className="environment-tag"><i aria-hidden="true" /> API connected</span>
            <button
              className="help-link help-button"
              type="button"
              onClick={() => window.dispatchEvent(new Event("cloudforge:open-guide"))}
            >
              <CircleHelp size={16} aria-hidden="true" />
              <span>Help</span>
            </button>
          </div>
        </header>
        <main id="main-content" className="main-content" tabIndex={-1}>
          {children}
        </main>
      </div>
      <GuideChat />
    </div>
  );
}

function routeTitle(path: string): string {
  if (path === "/projects") return "Projects";
  if (path === "/evidence") return "Evidence explorer";
  if (path === "/admin") return "Admin console";
  if (path.endsWith("/routes")) return "Route intelligence";
  if (path.endsWith("/artifacts")) return "Artifact studio";
  return "Project overview";
}
