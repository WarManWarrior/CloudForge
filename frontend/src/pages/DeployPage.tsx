import { useQuery } from "@tanstack/react-query";
import { Rocket } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { Deployment } from "../api/types";
import { NextStepBar } from "../components/NextSteps";
import { ProjectTabs } from "../components/ProjectTabs";
import { cpuLabel, memoryLabel } from "../components/deploy/sizes";
import { StatusPill, isActive } from "../components/deploy/shared";
import { DataTable, EmptyState, ErrorState, LoadingState, PageHeader } from "../components/ui";

/** Every deployment of a project, and the way into a new one. */
export function DeployPage() {
  const { projectId = "" } = useParams();
  const base = `/projects/${encodeURIComponent(projectId)}/deploy`;
  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api.project(projectId),
    enabled: Boolean(projectId),
  });
  const deploymentsQuery = useQuery({
    queryKey: ["deployments", projectId],
    queryFn: () => api.projectDeployments(projectId),
    enabled: Boolean(projectId),
    refetchInterval: (query) =>
      (query.state.data as Deployment[] | undefined)?.some(isActive) ? 2500 : false,
  });

  if (projectQuery.isLoading) return <LoadingState label="Loading deployments…" />;
  if (projectQuery.isError) return <ErrorState error={projectQuery.error} />;
  const project = projectQuery.data!;
  const deployments = deploymentsQuery.data ?? [];

  return (
    <div className="page-stack">
      <ProjectTabs projectId={projectId} name={project.name} />
      <PageHeader
        title="Deployments"
        context={project.name}
        description="Each deployment starts as a dry run. You review the plan and the cost, then create it in AWS."
        actions={deployments.length ? <Link className="button button-primary" to={`${base}/new`}>New deployment</Link> : undefined}
      />
      <NextStepBar project={project} />
      {deploymentsQuery.isLoading ? (
        <div className="skeleton-stack"><div className="skeleton-row" /><div className="skeleton-row" /></div>
      ) : deploymentsQuery.isError ? (
        <ErrorState error={deploymentsQuery.error} />
      ) : deployments.length === 0 ? (
        <EmptyState
          title="No deployments yet"
          description="Start with a dry run. It checks the plan and creates nothing in AWS."
          action={<Link className="button button-primary" to={`${base}/new`}><Rocket size={15} aria-hidden="true" /> New deployment</Link>}
        />
      ) : (
        <DataTable label="Deployments">
          <table className="data-table">
            <thead>
              <tr><th>Deployment</th><th>Status</th><th>Type</th><th>Size</th><th>Region</th><th>Started</th></tr>
            </thead>
            <tbody>
              {deployments.map((deployment) => (
                <tr key={deployment.id}>
                  <td><Link className="table-link" to={`${base}/${encodeURIComponent(deployment.id)}`}>{deployment.id.slice(0, 8)}</Link></td>
                  <td><StatusPill status={deployment.status} /></td>
                  <td>{deployment.mode === "live" ? "Live" : "Dry run"}</td>
                  <td>{cpuLabel(deployment.cpu)}, {memoryLabel(deployment.memory)}</td>
                  <td><code>{deployment.region}</code></td>
                  <td>{new Date(deployment.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </DataTable>
      )}
    </div>
  );
}
