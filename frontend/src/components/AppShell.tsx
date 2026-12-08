import {
  Activity,
  Boxes,
  ChevronRight,
  CircleHelp,
  CloudCog,
  FileStack,
  LayoutDashboard,
  LogOut,
  Plus,
  Rocket,
  Route,
  ShieldCheck,
} from "lucide-react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../app/auth";
import { Brand } from "./Brand";
import { GuideChat } from "./GuideChat";
import type { ReactNode } from "react";

const primaryNavigation = [
  { to: "/projects", label: "Projects", icon: Boxes, end: true },
  { to: "/aws", label: "Connect AWS", icon: CloudCog, end: false },
  { to: "/evidence", label: "Evidence", icon: Activity, end: false },
];

export function AppShell({ children }: { children: ReactNode }) {
  const { user, logout, researchUi } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const navigation = primaryNavigation.filter(
    (item) => researchUi || item.to !== "/evidence",
  );
  const projectMatch = location.pathname.match(/^\/projects\/([^/]+)/);
  const projectId = projectMatch?.[1];

  async function handleLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="app-frame">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <aside className="sidebar" aria-label="Main navigation">
        <Brand to="/projects" />
        <Link className="sidebar-new" to="/projects#new-project">
          <Plus size={15} aria-hidden="true" />
          New project
        </Link>

        <p className="nav-label">Workspace</p>
        <nav className="primary-nav">
          {navigation.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) => `nav-link${isActive ? " nav-link-active" : ""}`}
              aria-label={label}
            >
              <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
          {projectId ? (
            <div className="project-subnav" aria-label="Current project views">
              <span className="project-subnav-label">This project</span>
              <NavLink
                to={`/projects/${projectId}`}
                end
                className={({ isActive }) => `nav-link nav-link-sub${isActive ? " nav-link-active" : ""}`}
              >
                <LayoutDashboard size={15} aria-hidden="true" />
                <span>Overview</span>
              </NavLink>
              <NavLink
                to={`/projects/${projectId}/deploy`}
                className={({ isActive }) => `nav-link nav-link-sub${isActive ? " nav-link-active" : ""}`}
              >
                <Rocket size={15} aria-hidden="true" />
                <span>Deploy to AWS</span>
              </NavLink>
              <NavLink
                to={`/projects/${projectId}/routes`}
                className={({ isActive }) => `nav-link nav-link-sub${isActive ? " nav-link-active" : ""}`}
              >
                <Route size={15} aria-hidden="true" />
                <span>Route intelligence</span>
              </NavLink>
              <NavLink
                to={`/projects/${projectId}/artifacts`}
                className={({ isActive }) => `nav-link nav-link-sub${isActive ? " nav-link-active" : ""}`}
              >
                <FileStack size={15} aria-hidden="true" />
                <span>Artifacts</span>
              </NavLink>
            </div>
          ) : null}
          {user?.role === "admin" ? (
            <NavLink
              to="/admin"
              className={({ isActive }) => `nav-link nav-link-operator${isActive ? " nav-link-active" : ""}`}
            >
              <ShieldCheck size={17} strokeWidth={1.8} aria-hidden="true" />
              <span>Admin console</span>
            </NavLink>
          ) : null}
        </nav>

        <div className="sidebar-bottom">
          <div className="sidebar-status"><i aria-hidden="true" /> Control plane ready</div>
          <div className="user-card">
            <span className="user-avatar" aria-hidden="true">
              {(user?.username.slice(0, 2) ?? "CF").toUpperCase()}
            </span>
            <span className="user-meta">
              <strong title={user?.username}>{user?.username}</strong>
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
            <ChevronRight size={12} aria-hidden="true" />
            <strong>{routeTitle(location.pathname)}</strong>
          </div>
          <div className="topbar-actions">
            <span className="environment-tag"><i aria-hidden="true" /> API connected</span>
            <button
              className="help-link"
              type="button"
              onClick={() => window.dispatchEvent(new Event("cloudforge:open-guide"))}
            >
              <CircleHelp size={15} aria-hidden="true" />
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
  if (path === "/aws") return "Connect AWS";
  if (path === "/evidence") return "Evidence";
  if (path.endsWith("/deploy")) return "Deploy to AWS";
  if (path.endsWith("/routes")) return "Route intelligence";
  if (path.endsWith("/artifacts")) return "Artifacts";
  if (/^\/projects\/[^/]+$/.test(path)) return "Project overview";
  return "Workspace";
}
