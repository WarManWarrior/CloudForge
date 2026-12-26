import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ExternalLink, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ProjectTabs } from "../components/ProjectTabs";
import { DeploymentDetails } from "../components/deploy/DeploymentDetails";
import { DeploySteps, PreflightPanel, StatusPill, costSentence, isActive } from "../components/deploy/shared";
import { toast } from "../components/toast";
import { ErrorState, LoadingState, PageHeader } from "../components/ui";

/** Both the role check and a Terraform refusal point at the role's template. */
const outdatedRole = /CloudFormation stack/;

type Dialog = "live" | "destroy" | "delete" | null;

const failure = (title: string, fallback: string) => (cause: unknown) => {
  toast.error(title, { description: cause instanceof ApiError ? cause.message : fallback });
};

/** One deployment. A finished dry run is the review step before going live. */
export function DeploymentPage() {
  const { projectId = "", deploymentId = "" } = useParams();
  const base = `/projects/${encodeURIComponent(projectId)}/deploy`;
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [dialog, setDialog] = useState<Dialog>(null);

  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api.project(projectId),
  });
  const deploymentQuery = useQuery({
    queryKey: ["deployment", deploymentId],
    queryFn: () => api.deployment(deploymentId),
    refetchInterval: (query) => (query.state.data && isActive(query.state.data) ? 2500 : false),
  });
  const accountsQuery = useQuery({ queryKey: ["aws-accounts"], queryFn: api.awsAccounts });
  const capabilitiesQuery = useQuery({ queryKey: ["capabilities"], queryFn: api.capabilities, staleTime: 60_000 });
  const deployment = deploymentQuery.data;
  const maxTasks = deployment?.autoscaling_enabled ? deployment.max_tasks : undefined;
  const preflight = useQuery({
    queryKey: ["deployment-preflight", projectId, deploymentId],
    queryFn: () =>
      api.deploymentPreflight(projectId, {
        deployment_id: deploymentId,
        aws_account_id: deployment!.aws_account_id,
        cpu: deployment!.cpu,
        memory: deployment!.memory,
        desired_count: deployment!.desired_count,
        max_tasks: maxTasks,
        container_port: deployment!.container_port,
        health_check_path: deployment!.health_check_path,
      }),
    enabled: Boolean(deployment),
    staleTime: 60_000,
    retry: false,
  });

  const refresh = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ["deployments", projectId] }),
      queryClient.invalidateQueries({ queryKey: ["deployment", deploymentId] }),
    ]);

  const goLive = useMutation({
    mutationFn: () =>
      api.createDeployment(projectId, {
        aws_account_id: deployment!.aws_account_id,
        mode: "live",
        cpu: deployment!.cpu,
        memory: deployment!.memory,
        desired_count: deployment!.desired_count,
        container_port: deployment!.container_port,
        health_check_path: deployment!.health_check_path,
        env_vars: deployment!.env_vars,
        autoscaling_enabled: deployment!.autoscaling_enabled,
        min_tasks: deployment!.min_tasks,
        max_tasks: deployment!.max_tasks,
      }),
    onSettled: () => setDialog(null),
    onSuccess: async (created) => {
      await queryClient.invalidateQueries({ queryKey: ["deployments", projectId] });
      toast.success("Live deployment started");
      navigate(`${base}/${encodeURIComponent(created.id)}`);
    },
    onError: () => void queryClient.invalidateQueries({ queryKey: ["aws-accounts"] }),
  });
  const destroy = useMutation({
    mutationFn: () => api.destroyDeployment(deploymentId),
    onSettled: () => setDialog(null),
    onSuccess: async () => {
      await refresh();
      toast.success("Teardown started");
    },
    onError: failure("Teardown failed", "Try again."),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteDeployment(deploymentId),
    onSettled: () => setDialog(null),
    onSuccess: async () => {
      navigate(base, { replace: true });
      await queryClient.invalidateQueries({ queryKey: ["deployments", projectId] });
      toast.success("Deployment record deleted");
    },
    onError: failure("Delete failed", "Tear down live resources first."),
  });

  if (projectQuery.isLoading || deploymentQuery.isLoading) return <LoadingState label="Loading deployment…" />;
  if (projectQuery.isError) return <ErrorState error={projectQuery.error} />;
  if (deploymentQuery.isError || !deployment) return <ErrorState error={deploymentQuery.error} />;
  if (deployment.project_id !== projectId) {
    return <ErrorState error={new Error("This deployment belongs to another project.")} />;
  }

  const project = projectQuery.data!;
  const live = deployment.mode === "live";
  const account = accountsQuery.data?.find((item) => item.id === deployment.aws_account_id);
  const publicUrl = deployment.outputs.public_url;
  const reviewed = !live && deployment.status === "planned";
  const liveEnabled = capabilitiesQuery.data?.live_deployments_enabled;
  const canDestroy = live && ["live", "failed"].includes(deployment.status);
  const canDelete = !["live", "applying", "destroying"].includes(deployment.status);
  const toolChecksRan = Object.values(deployment.plan_summary.validation?.checks ?? {}).some(
    (check) => check?.status === "passed",
  );
  const [errorSummary, ...rest] = (deployment.error_message ?? "").split("\n\n");
  const errorDetail = rest.join("\n\n");
  const roleProblem = outdatedRole.test(deployment.error_message ?? "");
  const goLiveError = goLive.error instanceof ApiError ? goLive.error.message : "The deployment could not be started. Try again.";
  const nextStep = isActive(deployment)
    ? "Nothing to do yet. This page updates by itself."
    : reviewed
      ? "Check the resources and the cost below. If they look right, choose Deploy this plan live."
      : live && deployment.status === "live"
        ? "Open the public URL to check your app. AWS charges continue until you tear it down."
        : live && deployment.status === "destroyed"
          ? "Everything was removed from AWS. Start a new dry run when you want to deploy again."
          : null;
  const title = live
    ? deployment.status === "destroyed" ? "Torn down" : deployment.status === "live" ? "Live on AWS" : "Live deployment"
    : "Review the plan";

  return (
    <div className="page-stack">
      <ProjectTabs projectId={projectId} name={project.name} />
      <DeploySteps current={live ? 3 : 2} />
      <PageHeader
        title={title}
        context={project.name}
        description={
          live
            ? `Deployment ${deployment.id.slice(0, 8)} in ${account?.label ?? "your AWS account"}, ${deployment.region}.`
            : `Dry run ${deployment.id.slice(0, 8)} for ${account?.label ?? "your AWS account"}, ${deployment.region}. Nothing has been created in AWS.`
        }
        actions={
          <>
            {publicUrl && live && deployment.status === "live" ? (
              <a className="button button-secondary" href={publicUrl} target="_blank" rel="noopener noreferrer">
                Open public URL <ExternalLink size={14} aria-hidden="true" />
              </a>
            ) : null}
            {!live && !isActive(deployment) ? (
              <Link className="button button-secondary" to={`${base}/new?from=${encodeURIComponent(deployment.id)}`}>Change settings</Link>
            ) : null}
            {reviewed ? (
              <button className="button button-primary" type="button" onClick={() => setDialog("live")} disabled={liveEnabled !== true || goLive.isPending}>
                Deploy this plan live
              </button>
            ) : null}
            {canDestroy ? (
              <button className="button button-danger" type="button" onClick={() => setDialog("destroy")}>
                <Trash2 size={14} aria-hidden="true" /> Tear down
              </button>
            ) : null}
          </>
        }
      />

      <div className="deployment-status" role="status">
        <StatusPill status={deployment.status} />
        <span>{deployment.status === "failed" ? "This deployment didn't finish." : deployment.last_event || "Waiting to start."}</span>
      </div>

      {nextStep ? <p className="deployment-next"><strong>Next:</strong> {nextStep}</p> : null}
      {goLive.isError ? (
        <div className="notice notice-danger" role="alert">
          <AlertTriangle size={16} aria-hidden="true" />
          <div className="failure">
            <strong>{goLiveError}</strong>
            {outdatedRole.test(goLiveError) ? <p><Link to="/aws">See how to update the role</Link></p> : null}
          </div>
        </div>
      ) : null}
      {deployment.error_message ? (
        <div className="notice notice-danger" role="alert">
          <AlertTriangle size={16} aria-hidden="true" />
          <div className="failure">
            <strong>{errorSummary}</strong>
            {roleProblem ? <p><Link to="/aws">See how to update the role</Link></p> : null}
            {canDestroy ? <p>AWS may already hold some of this deployment&apos;s resources. Tear it down before you try again, so nothing is left running.</p> : null}
            {errorDetail ? <details><summary>Full error from Terraform</summary><pre>{errorDetail}</pre></details> : null}
          </div>
        </div>
      ) : null}
      {reviewed && liveEnabled === false ? (
        <div className="notice notice-neutral">
          Live deployments are turned off on this server. An operator can turn them on with <code>CLOUDFORGE_DEPLOY_MODE=live</code>.
        </div>
      ) : null}
      {reviewed && capabilitiesQuery.isError ? (
        <div className="notice notice-warning" role="status">
          CloudForge couldn&apos;t check whether live deployments are turned on. Reload the page to try again.
        </div>
      ) : null}

      <div className="deploy-layout review-layout">
        <section className="deployment-inspector" aria-label="Deployment details">
          <DeploymentDetails key={deployment.id} deployment={deployment} />
        </section>
        <aside className="deploy-side" aria-label="Cost and resources"><PreflightPanel query={preflight} /></aside>
      </div>

      {canDelete ? (
        <div className="record-actions">
          <button className="button button-ghost button-small" type="button" onClick={() => setDialog("delete")}>
            <Trash2 size={14} aria-hidden="true" /> Delete record
          </button>
        </div>
      ) : null}

      <ConfirmDialog
        open={dialog === "live"}
        title="Create these resources in AWS?"
        description={`CloudForge will create billable resources in ${account?.label ?? "your AWS account"} (${account?.aws_account_id ?? "account ID unknown"}), region ${deployment.region}, with the settings from this dry run. ${costSentence(preflight.data)} Charges continue until you tear the deployment down.${toolChecksRan ? "" : " Terraform and the security scanners didn't check this plan."}`}
        confirmLabel="Create resources"
        busy={goLive.isPending}
        destructive={false}
        onClose={() => setDialog(null)}
        onConfirm={() => goLive.mutate()}
      />
      <ConfirmDialog
        open={dialog === "destroy"}
        title="Tear down this live deployment?"
        description="CloudForge will assume your role and run terraform destroy. The public URL will stop serving, and the ECS service, ALB, ECR repository, logs, and security groups will be removed."
        confirmLabel="Tear down resources"
        busy={destroy.isPending}
        onClose={() => setDialog(null)}
        onConfirm={() => destroy.mutate()}
      />
      <ConfirmDialog
        open={dialog === "delete"}
        title="Delete this deployment record?"
        description={
          live && deployment.status === "failed"
            ? "This removes the record and its log, not anything in AWS. A failed deployment can leave resources behind that cost money, so tear it down first unless you've checked your account."
            : "This removes the CloudForge record and its log. Nothing changes in AWS."
        }
        confirmLabel="Delete record"
        busy={remove.isPending}
        onClose={() => setDialog(null)}
        onConfirm={() => remove.mutate()}
      />
    </div>
  );
}
