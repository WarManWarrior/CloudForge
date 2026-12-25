import { Link, NavLink } from "react-router-dom";

/** The same bar opens every project page, so the tabs never move. */
export function ProjectTabs({ projectId, name }: { projectId: string; name: string }) {
  const base = `/projects/${encodeURIComponent(projectId)}`;
  const tabs = [
    { to: base, label: "Overview", end: true },
    { to: `${base}/deploy`, label: "Deploy", end: false },
    { to: `${base}/routes`, label: "Routes", end: false },
    { to: `${base}/artifacts`, label: "Artifacts", end: false },
    { to: `${base}/settings`, label: "Settings", end: false },
  ];
  return (
    <div className="project-bar">
      <div className="project-crumb">
        <Link to="/projects">Projects</Link>
        <span aria-hidden="true">/</span>
        <strong title={name}>{name}</strong>
      </div>
      <nav className="project-tabs" aria-label="Project views">
        {tabs.map(({ to, label, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) => `project-tab${isActive ? " project-tab-active" : ""}`}
          >
            {label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
