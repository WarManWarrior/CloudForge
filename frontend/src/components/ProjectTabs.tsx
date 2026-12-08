import { Boxes, FileCode2, Rocket, Route } from "lucide-react";
import { NavLink } from "react-router-dom";

export function ProjectTabs({ projectId }: { projectId: string }) {
  const base = `/projects/${encodeURIComponent(projectId)}`;
  const tabs = [
    { to: base, label: "Overview", icon: Boxes, end: true },
    { to: `${base}/deploy`, label: "Deploy to AWS", icon: Rocket, end: false },
    { to: `${base}/routes`, label: "Route intelligence", icon: Route, end: false },
    { to: `${base}/artifacts`, label: "Artifacts", icon: FileCode2, end: false },
  ];
  return (
    <nav className="project-tabs" aria-label="Project views">
      {tabs.map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          className={({ isActive }) => `project-tab${isActive ? " project-tab-active" : ""}`}
        >
          <Icon size={15} aria-hidden="true" />
          <span>{label}</span>
        </NavLink>
      ))}
    </nav>
  );
}
