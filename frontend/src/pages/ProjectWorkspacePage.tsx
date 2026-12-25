import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Boxes,
  CloudCog,
  GitBranch,
  Play,
  Rocket,
  Route,
  ServerCog,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { toast } from "../components/toast";
import { ApiError, api } from "../api/client";
import { ProjectTabs } from "../components/ProjectTabs";
import { RunProgress } from "../components/RunProgress";
import { tierLabels } from "../components/TierBadge";
import { StatusBadge } from "../components/ui";

export function ProjectWorkspacePage() {
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const [activeRun, setActiveRun] = useState<string | null>(null);
  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api.project(projectId),
    enabled: Boolean(projectId),
  });
  const runsQuery = useQuery({
    queryKey: ["project-runs", projectId],
    queryFn: () => api.projectRuns(projectId),
    enabled: Boolean(projectId),
  });
  const deploymentsQuery = useQuery({
    queryKey: ["deployments", projectId],
    queryFn: () => api.projectDeployments(projectId),
    enabled: Boolean(projectId),
  });
  const accountsQuery = useQuery({ queryKey: ["aws-accounts"], queryFn: api.awsAccounts });
  const startRun = useMutation({
    mutationFn: () => api.startRun(projectId),
    onSuccess: async (run) => {
      setActiveRun(run.id);
      await queryClient.invalidateQueries({ queryKey: ["project-runs", projectId] });
      toast.success("Pipeline started", { description: "Route analysis and calibration are running." });
    },
    onError: (cause) =>
      toast.error("Pipeline could not start", {
        description: cause instanceof ApiError ? cause.message : "Try again.",
      }),
  });

  if (projectQuery.isLoading) return <ProjectSkeleton />;
  if (projectQuery.isError) {
    return <div className="notice notice-danger" role="alert">This project could not be loaded.</div>;
  }
  const project = projectQuery.data!;
  const latestRun = runsQuery.data?.[0];
  const pipelineDone = latestRun?.status === "completed";
  const shownRun = activeRun ?? latestRun?.id;
  const deployments = deploymentsQuery.data ?? [];
  const liveDeployments = deployments.filter((item) => item.status === "live");
  const verifiedAccounts = (accountsQuery.data ?? []).filter((item) => item.status === "verified");
  const ready = project.status === "ready";

  return (
    <div className="page-stack">
      <header className="project-head">
        <div className="project-head-copy">
          <div className="project-breadcrumb">
            <Link to="/projects">Projects</Link>
            <span aria-hidden="true">/</span>
            <span>{project.framework ?? "Backend"}</span>
          </div>
          <h1 title={project.name}>{project.name}</h1>
          <p className="project-repo-line" title={project.repo_url}>{project.repo_url}</p>
        </div>
        <div className="project-head-actions">
          <StatusBadge tone={ready ? "success" : project.status === "unsupported" ? "warning" : "danger"}>
            {project.status.replaceAll("_", " ")}
          </StatusBadge>
          <button
            className="button button-secondary"
            type="button"
            onClick={() => startRun.mutate()}
            disabled={!ready || startRun.isPending}
          >
            <Play size={15} aria-hidden="true" /> {startRun.isPending ? "Starting…" : "Start pipeline"}
          </button>
          <Link className="button button-primary" to={`/projects/${projectId}/deploy`}>
            <Rocket size={15} aria-hidden="true" /> Deploy to AWS
          </Link>
        </div>
      </header>

      <ProjectTabs projectId={projectId} />

      {shownRun ? <RunProgress key={shownRun} runId={shownRun} /> : null}

      <section className="project-kpi-grid" aria-label="Project summary">
        <ProjectKpi icon={<ServerCog size={17} />} label="Framework" value={project.framework ?? "Needs review"} hint={tierLabels[project.support_tier ?? "tier1_native"]} />
        <ProjectKpi icon={<Route size={17} />} label="Latest pipeline" value={runsQuery.isError ? "Unavailable" : latestRun?.status ?? "Not run"} hint={runsQuery.isError ? "Runs could not be loaded. Try again shortly." : latestRun ? latestRun.stage.replaceAll("_", " ") : "Start a pipeline to populate routes"} />
        <ProjectKpi icon={<Rocket size={17} />} label="Deployments" value={String(deployments.length)} hint={`${liveDeployments.length} live on AWS`} />
        <ProjectKpi icon={<CloudCog size={17} />} label="AWS accounts" value={String(verifiedAccounts.length)} hint={verifiedAccounts.length ? "Verified for deployment" : "Connect an account first"} />
      </section>

      <div className="project-overview-grid">
        <section className="card project-next-card">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Next action</p>
              <h2>Move this project to your AWS account</h2>
            </div>
          </div>
          <ol className="next-flow">
            <li className={verifiedAccounts.length ? "next-step next-step-done" : "next-step"}>
              <span className="next-index">{verifiedAccounts.length ? "✓" : "1"}</span>
              <div>
                <strong>Connect a verified AWS role</strong>
                <p>Cross-account AssumeRole with an ExternalId; no root keys.</p>
                <Link to="/aws">Open AWS connection studio <ArrowRight size={13} /></Link>
              </div>
            </li>
            <li className={pipelineDone ? "next-step next-step-done" : "next-step"}>
              <span className="next-index">{pipelineDone ? "✓" : "2"}</span>
              <div>
                <strong>Run the repository pipeline</strong>
                <p>Route intelligence and calibration stay attached to every artifact.</p>
                <button type="button" onClick={() => startRun.mutate()} disabled={!ready || startRun.isPending}>
                  Start pipeline <ArrowRight size={13} />
                </button>
              </div>
            </li>
            <li className={deployments.length ? "next-step next-step-done" : "next-step"}>
              <span className="next-index">{deployments.length ? "✓" : "3"}</span>
              <div>
                <strong>Preview the Terraform, then deploy</strong>
                <p>See resources, cost, and every validation gate before anything changes.</p>
                <Link to={`/projects/${projectId}/deploy`}>Open deploy studio <ArrowRight size={13} /></Link>
              </div>
            </li>
          </ol>
        </section>

        <aside className="card project-signal-card">
          <p className="eyebrow">Project signal</p>
          <div className="signal-big">
            <strong>{liveDeployments.length ? "Live" : deployments.length ? "Planned" : "Not deployed"}</strong>
            <span className={liveDeployments.length ? "signal-dot signal-dot-live" : "signal-dot"} aria-hidden="true" />
          </div>
          <p className="signal-copy">
            {liveDeployments.length
              ? "At least one deployment is live. Open the studio to inspect the public URL, logs, and teardown controls."
              : deployments.length
                ? "A dry-run plan exists. Review the resources and validation report before going live."
                : "No deployment yet. CloudForge will compile ECS Fargate, ALB, ECR, logs, and isolated security groups."}
          </p>
          <div className="signal-links">
            <Link to={`/projects/${projectId}/deploy`}><Rocket size={14} /> Deployment studio</Link>
            <Link to={`/projects/${projectId}/routes`}><Route size={14} /> Route intelligence</Link>
            <Link to={`/projects/${projectId}/artifacts`}><Boxes size={14} /> Artifact studio</Link>
          </div>
          <p className="signal-repo" title={project.repo_url}><GitBranch size={13} /> {project.repo_url}</p>
        </aside>
      </div>

      {project.relaxed_security_context ? (
        <div className="notice notice-warning" role="status">
          Relaxed security context is enabled for this project. Generated artifacts carry a visible warning.
        </div>
      ) : null}
    </div>
  );
}

function ProjectKpi({
  icon,
  label,
  value,
  hint,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  hint: string;
}) {
  return (
    <article className="card project-kpi">
      <span className="project-kpi-icon">{icon}</span>
      <span className="project-kpi-label">{label}</span>
      <strong title={value}>{value}</strong>
      <small title={hint}>{hint}</small>
    </article>
  );
}

function ProjectSkeleton() {
  return (
    <div className="page-stack" aria-label="Loading project">
      <div className="skeleton-title" />
      <div className="project-kpi-grid">
        <div className="skeleton-card" /><div className="skeleton-card" />
        <div className="skeleton-card" /><div className="skeleton-card" />
      </div>
      <div className="skeleton-panel" />
    </div>
  );
}
