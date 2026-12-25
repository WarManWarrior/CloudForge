import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Play } from "lucide-react";
import { frameworkLabel } from "../app/labels";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { toast } from "../components/toast";
import { ApiError, api } from "../api/client";
import { ProjectTabs } from "../components/ProjectTabs";
import { RunHistory } from "../components/RunHistory";
import { RunProgress } from "../components/RunProgress";
import { tierLabels } from "../components/TierBadge";
import { PageHeader } from "../components/ui";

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
  const needsService = Boolean(project.support_diagnostics?.needs_selection);
  const startupWarnings = project.support_diagnostics?.startup_warnings ?? [];
  const ready = project.status === "ready" && !needsService;

  return (
    <div className="page-stack">
      <ProjectTabs projectId={projectId} name={project.name} />
      <PageHeader
        title={project.name}
        description={project.repo_url}
        actions={
          <>
            <button
              className={pipelineDone ? "button button-secondary" : "button button-primary"}
              type="button"
              onClick={() => startRun.mutate()}
              disabled={!ready || startRun.isPending}
            >
              <Play size={15} aria-hidden="true" />
              {startRun.isPending ? "Starting…" : latestRun ? "Run pipeline again" : "Start pipeline"}
            </button>
            <Link className={pipelineDone ? "button button-primary" : "button button-secondary"} to={`/projects/${projectId}/deploy`}>
              Deploy to AWS
            </Link>
          </>
        }
      />

      {needsService ? (
        <div className="notice notice-warning" role="status">
          <span>
            This repository holds {project.support_diagnostics?.candidates.length} apps.{" "}
            <Link to={`/projects/${projectId}/settings`}>Choose the one to deploy</Link> before you start the pipeline.
          </span>
        </div>
      ) : !ready ? (
        <div className="notice notice-warning" role="status">
          {project.compatibility?.reason ?? `This project can't run yet. Its status is "${project.status.replaceAll("_", " ")}".`}
        </div>
      ) : null}

      {ready && startupWarnings.length ? (
        <div className="notice notice-warning" role="status">
          <div>
            <strong>This app may not start</strong>
            <ul>
              {startupWarnings.map((warning) => <li key={warning}>{warning}</li>)}
            </ul>
          </div>
        </div>
      ) : null}

      {shownRun ? <RunProgress key={shownRun} runId={shownRun} /> : null}

      <section className="project-kpi-grid" aria-label="Project summary">
        <ProjectKpi label="Framework" value={frameworkLabel(project.framework, "Needs review")} hint={tierLabels[project.support_tier ?? "tier1_native"]} />
        <ProjectKpi label="Latest pipeline" value={runsQuery.isError ? "Unavailable" : latestRun?.status ?? "Not run"} hint={runsQuery.isError ? "Runs could not be loaded. Try again shortly." : latestRun ? new Date(latestRun.created_at).toLocaleString() : "Start a pipeline to populate routes"} />
        <ProjectKpi label="Deployment" value={liveDeployments.length ? "Live" : deployments.length ? "Planned" : "Not deployed"} hint={`${deployments.length} ${deployments.length === 1 ? "record" : "records"}, ${liveDeployments.length} live on AWS`} />
        <ProjectKpi label="AWS accounts" value={String(verifiedAccounts.length)} hint={verifiedAccounts.length ? "Verified for deployment" : "Connect an account first"} />
      </section>

      {verifiedAccounts.length && pipelineDone && deployments.length ? null : (
        <section className="card project-next-card">
          <div className="section-heading">
            <div>
              <h2>What to do next</h2>
            </div>
          </div>
          <ol className="next-flow">
            <li className={verifiedAccounts.length ? "next-step next-step-done" : "next-step"}>
              <span className="next-index">{verifiedAccounts.length ? "✓" : "1"}</span>
              <div>
                <strong>Connect your AWS account</strong>
                <p>One CloudFormation stack in your account. No access keys are shared.</p>
                {!verifiedAccounts.length && <Link to="/aws">Set up AWS <ArrowRight size={13} aria-hidden="true" /></Link>}
              </div>
            </li>
            <li className={pipelineDone ? "next-step next-step-done" : "next-step"}>
              <span className="next-index">{pipelineDone ? "✓" : "2"}</span>
              <div>
                <strong>Run the pipeline</strong>
                <p>Finds your routes, tests the app in a sandbox, and writes the deployment files.</p>
                {!pipelineDone && (
                  <button type="button" onClick={() => startRun.mutate()} disabled={!ready || startRun.isPending}>
                    Start pipeline <ArrowRight size={13} aria-hidden="true" />
                  </button>
                )}
              </div>
            </li>
            <li className={deployments.length ? "next-step next-step-done" : "next-step"}>
              <span className="next-index">{deployments.length ? "✓" : "3"}</span>
              <div>
                <strong>Do a dry run, then deploy</strong>
                <p>See the resources, cost, and check results before anything is created.</p>
                <Link to={`/projects/${projectId}/deploy`}>Open deploy <ArrowRight size={13} aria-hidden="true" /></Link>
              </div>
            </li>
          </ol>
        </section>
      )}

      {runsQuery.data?.length ? (
        <RunHistory projectId={projectId} runs={runsQuery.data} shownRun={shownRun} onShow={setActiveRun} />
      ) : null}

      {project.relaxed_security_context ? (
        <div className="notice notice-warning" role="status">
          Relaxed security context is enabled for this project. Generated artifacts carry a visible warning.
        </div>
      ) : null}
    </div>
  );
}

function ProjectKpi({
  label,
  value,
  hint,
}: {
  label: string;
  value: string;
  hint: string;
}) {
  return (
    <div className="project-kpi">
      <span>{label}</span>
      <strong title={value}>{value}</strong>
      <small title={hint}>{hint}</small>
    </div>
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
