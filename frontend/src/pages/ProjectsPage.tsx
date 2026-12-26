import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { frameworkLabel } from "../app/labels";
import type { Project } from "../api/types";
import { Button, Card, EmptyState, ErrorState, LoadingState, PageHeader, StatusBadge } from "../components/ui";
import { BackingServiceBadges, tierLabels } from "../components/TierBadge";
import { getStressProjects, StressDataSwitch, type StressMode } from "../dev/StressData";

const pageSize = 12;

export function ProjectsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const search = searchParams.get("q") ?? "";
  const projectsQuery = useQuery({ queryKey: ["projects"], queryFn: api.projects });

  if (projectsQuery.isLoading) return <LoadingState label="Loading projects…" />;
  if (projectsQuery.isError) return <ErrorState error={projectsQuery.error} />;
  const projects = projectsQuery.data ?? [];
  const requestedMode = searchParams.get("data") as StressMode | null;
  const stressMode: StressMode =
    import.meta.env.DEV &&
    requestedMode &&
    ["worst", "empty", "one", "many"].includes(requestedMode)
      ? requestedMode
      : "demo";
  const displayedProjects =
    import.meta.env.DEV && stressMode !== "demo"
      ? getStressProjects(stressMode)
      : projects;
  const needle = search.trim().toLowerCase();
  const matches = displayedProjects.filter((project) =>
    [project.name, project.repo_url, project.framework ?? ""].some((value) => value.toLowerCase().includes(needle)),
  );
  const pageCount = Math.max(1, Math.ceil(matches.length / pageSize));
  const pageProjects = matches.slice((page - 1) * pageSize, page * pageSize);

  function chooseStressMode(mode: StressMode) {
    const next = new URLSearchParams(searchParams);
    if (mode === "demo") next.delete("data");
    else next.set("data", mode);
    setSearchParams(next, { replace: true });
    setPage(1);
  }

  function changeSearch(value: string) {
    const next = new URLSearchParams(searchParams);
    if (value) next.set("q", value);
    else next.delete("q");
    setSearchParams(next, { replace: true });
    setPage(1);
  }

  return (
    <div className="page-stack">
      <PageHeader
        title="Projects"
        description="Each project is one backend repository that you can check and deploy to your own AWS account."
        actions={
          <Link className="button button-primary" to="/projects/new">
            <Plus size={16} aria-hidden="true" /> Add project
          </Link>
        }
      />

      {displayedProjects.length === 0 ? (
        <Card>
          <EmptyState
            title="Add your first project"
            description="Use a GitHub repository, or try the built-in sample app to see how everything works first."
            action={<Link to="/projects/new" className="button button-secondary">Add project</Link>}
          />
        </Card>
      ) : (
        <>
          <div className="project-toolbar">
            <input
              type="search"
              aria-label="Search projects"
              placeholder="Search by name, repository, or framework…"
              autoComplete="off"
              value={search}
              onChange={(event) => changeSearch(event.target.value)}
            />
            <span className="count-label" role="status">
              {matches.length} {matches.length === 1 ? "project" : "projects"}
            </span>
          </div>
          {matches.length === 0 ? (
            <Card>
              <EmptyState
                title="No matching projects"
                description={`Nothing matches "${search}".`}
                action={<Button variant="secondary" onClick={() => changeSearch("")}>Clear search</Button>}
              />
            </Card>
          ) : (
            <div className="project-grid">
              {pageProjects.map((project) => <ProjectCard key={project.id} project={project} />)}
            </div>
          )}
        </>
      )}
      {matches.length > pageSize && (
        <nav className="pagination-bar" aria-label="Project pages">
          <span>{((page - 1) * pageSize) + 1}–{Math.min(page * pageSize, matches.length)} of {matches.length}</span>
          <div>
            <Button variant="secondary" className="button-small" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>Previous</Button>
            <Button variant="secondary" className="button-small" disabled={page >= pageCount} onClick={() => setPage((value) => value + 1)}>Next</Button>
          </div>
        </nav>
      )}
      {import.meta.env.DEV && (
        <StressDataSwitch value={stressMode} onChange={chooseStressMode} />
      )}
    </div>
  );
}

function ProjectCard({
  project,
}: {
  project: Project;
}) {
  const framework = frameworkLabel(project.framework, "Needs selection");
  return (
    <Card className="project-card">
      <div className="project-card-main">
        <div className="project-card-head">
          <h2><Link to={`/projects/${project.id}`}>{project.name}</Link></h2>
          {project.status !== "ready" && (
            <StatusBadge tone={project.status === "unsupported" ? "warning" : "neutral"}>
              {project.status.replaceAll("_", " ")}
            </StatusBadge>
          )}
        </div>
        <p className="project-repo" title={project.repo_url}>{project.repo_url}</p>
        {project.status !== "ready" && (project.support_diagnostics?.diagnostic_message || project.compatibility?.reason) && (
          <p className="compatibility-reason">
            {project.support_diagnostics?.diagnostic_message ?? project.compatibility?.reason}
          </p>
        )}
        <BackingServiceBadges
          services={
            project.support_diagnostics?.backing_services ??
            project.compatibility?.backing_services
          }
        />
        {project.relaxed_security_context && (
          <p className="mode-disclosure">
            Relaxed security context was acknowledged for this project. Artifacts carry a visible warning.
          </p>
        )}
      </div>
      <div className="project-card-meta">
        <strong>{framework}</strong>
        <span>{tierLabels[project.support_tier ?? "tier1_native"]}</span>
        <span>Updated {new Date(project.updated_at).toLocaleDateString()}</span>
      </div>
      <div className="project-card-actions">
        <Link className="button button-secondary button-small" to={`/projects/${project.id}`}>Open</Link>
        <Link className="button button-ghost button-small" to={`/projects/${project.id}/deploy`}>Deploy</Link>
      </div>
    </Card>
  );
}
