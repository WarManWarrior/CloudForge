import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CloudCog, MinusCircle, Plus, ShieldCheck } from "lucide-react";
import { useDeferredValue, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { AwsAccount, Deployment, Project } from "../api/types";
import { ProjectTabs } from "../components/ProjectTabs";
import { emptyRow, envObject, type EnvRow } from "../components/deploy/env";
import { DeploySteps, PreflightPanel } from "../components/deploy/shared";
import { cpuLabel, cpuOptions, fargateMemory, memoryFor, memoryLabel } from "../components/deploy/sizes";
import { toast } from "../components/toast";
import { ErrorState, LoadingState, PageHeader } from "../components/ui";

const clamp = (value: string, max: number) => Math.max(1, Math.min(max, Number(value) || 1));

/** First step: choose the settings. Submitting always starts a dry run. */
export function NewDeploymentPage() {
  const { projectId = "" } = useParams();
  const [searchParams] = useSearchParams();
  const fromId = searchParams.get("from");
  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api.project(projectId),
  });
  const accountsQuery = useQuery({ queryKey: ["aws-accounts"], queryFn: api.awsAccounts });
  const sourceQuery = useQuery({
    queryKey: ["deployment", fromId],
    queryFn: () => api.deployment(fromId!),
    enabled: Boolean(fromId),
  });

  if (projectQuery.isLoading || accountsQuery.isLoading || sourceQuery.isLoading) {
    return <LoadingState label="Loading deployment settings…" />;
  }
  if (projectQuery.isError) return <ErrorState error={projectQuery.error} />;
  if (accountsQuery.isError) return <ErrorState error={accountsQuery.error} />;
  if (sourceQuery.isError) return <ErrorState error={sourceQuery.error} />;
  const project = projectQuery.data!;
  const accounts = (accountsQuery.data ?? []).filter((account) => account.status === "verified");
  const needsService = Boolean(project.support_diagnostics?.needs_selection);

  return (
    <div className="page-stack deploy-page">
      <ProjectTabs projectId={projectId} name={project.name} />
      <DeploySteps current={1} />
      <PageHeader
        title="New deployment"
        context={project.name}
        description="Choose the settings, then check them with a dry run. Nothing is created in AWS until you review the plan and confirm."
      />
      {accounts.length === 0 && accountsQuery.data?.length ? (
        <section className="card deploy-empty">
          <span className="empty-mark" aria-hidden="true"><CloudCog size={18} /></span>
          <h3>{accountsQuery.data.some((account) => account.needs_update) ? "Update your AWS role first" : "Verify your AWS account first"}</h3>
          <p>{accountsQuery.data.find((account) => account.last_error)?.last_error ?? "CloudForge hasn't been able to use the role in your AWS account yet."}</p>
          <Link className="button button-primary" to="/aws">See how to fix it</Link>
        </section>
      ) : accounts.length === 0 ? (
        <section className="card deploy-empty">
          <span className="empty-mark" aria-hidden="true"><CloudCog size={18} /></span>
          <h3>Connect AWS first</h3>
          <p>CloudForge needs a role in your AWS account. You create it with one CloudFormation stack.</p>
          <Link className="button button-primary" to="/aws">Connect AWS</Link>
        </section>
      ) : needsService ? (
        <section className="card deploy-empty">
          <h3>Choose a service first</h3>
          <p>This repository holds more than one app, and a deployment runs one of them.</p>
          <Link className="button button-primary" to={`/projects/${encodeURIComponent(projectId)}/settings`}>Choose a service</Link>
        </section>
      ) : (
        <DeploymentForm key={fromId ?? "new"} project={project} accounts={accounts} source={sourceQuery.data} />
      )}
    </div>
  );
}

function DeploymentForm({
  project,
  accounts,
  source,
}: {
  project: Project;
  accounts: AwsAccount[];
  source?: Deployment;
}) {
  const projectId = project.id;
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [accountId, setAccountId] = useState(
    () => accounts.find((account) => account.id === source?.aws_account_id)?.id ?? accounts[0].id,
  );
  const [size, setSize] = useState<{ cpu: number; memory: number } | null>(
    source ? { cpu: source.cpu, memory: source.memory } : null,
  );
  const [desiredCount, setDesiredCount] = useState(source?.desired_count ?? 1);
  const [containerPort, setContainerPort] = useState(source?.container_port ?? detectedPort(project));
  const [autoscalingEnabled, setAutoscalingEnabled] = useState(source?.autoscaling_enabled ?? true);
  const [minTasks, setMinTasks] = useState(source?.min_tasks ?? 1);
  const [maxTasks, setMaxTasks] = useState(source?.max_tasks ?? 4);
  const [healthPath, setHealthPath] = useState(
    source?.health_check_path ?? (project.health_path_override || project.support_diagnostics?.health_path || "/health"),
  );
  const [envRows, setEnvRows] = useState<EnvRow[]>(() => {
    const rows = Object.entries(source?.env_vars ?? {}).map(([key, value]) => ({ ...emptyRow(), key, value }));
    return rows.length ? rows : [emptyRow()];
  });
  const [formError, setFormError] = useState<string | null>(null);
  const deferredHealth = useDeferredValue(healthPath);
  const costMaxTasks = autoscalingEnabled ? maxTasks : undefined;

  const preflight = useQuery({
    queryKey: ["deployment-preflight", projectId, accountId, size, desiredCount, costMaxTasks, containerPort, deferredHealth],
    queryFn: () =>
      api.deploymentPreflight(projectId, {
        aws_account_id: accountId,
        cpu: size?.cpu,
        memory: size?.memory,
        desired_count: desiredCount,
        max_tasks: costMaxTasks,
        container_port: containerPort,
        health_check_path: deferredHealth || "/health",
      }),
    staleTime: 10_000,
    retry: false,
    placeholderData: keepPreviousData,
  });
  // Until someone picks a size, show the server's own default.
  const cpu = size?.cpu ?? preflight.data?.cpu ?? 256;
  const memory = size?.memory ?? preflight.data?.memory ?? 512;

  const createDeployment = useMutation({
    mutationFn: (env_vars: Record<string, string>) =>
      api.createDeployment(projectId, {
        aws_account_id: accountId,
        mode: "dry_run",
        cpu: size?.cpu,
        memory: size?.memory,
        desired_count: desiredCount,
        container_port: containerPort,
        autoscaling_enabled: autoscalingEnabled,
        min_tasks: minTasks,
        max_tasks: maxTasks,
        health_check_path: healthPath,
        env_vars,
      }),
    onSuccess: async (deployment) => {
      await queryClient.invalidateQueries({ queryKey: ["deployments", projectId] });
      navigate(`/projects/${encodeURIComponent(projectId)}/deploy/${encodeURIComponent(deployment.id)}`);
    },
    onError: (cause) => {
      const message = cause instanceof ApiError ? cause.message : "The dry run could not be started.";
      setFormError(message);
      void queryClient.invalidateQueries({ queryKey: ["aws-accounts"] });
      toast.error("Dry run not started", { description: message });
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    if (!healthPath.startsWith("/")) {
      setFormError('The health check path must start with "/".');
      return;
    }
    if (minTasks > maxTasks) {
      setFormError("The fewest tasks can't be more than the most tasks.");
      return;
    }
    const env = envObject(envRows);
    // The editor already shows this error next to the row.
    if (env.error) return;
    createDeployment.mutate(env.value ?? {});
  }

  function updateRow(id: string, field: "key" | "value", value: string) {
    setEnvRows((rows) => rows.map((row) => (row.id === id ? { ...row, [field]: value } : row)));
  }

  const env = envObject(envRows);
  return (
    <div className="deploy-layout">
      <section className="card deploy-form-card" aria-labelledby="deploy-form-title">
        <header className="studio-head"><h2 id="deploy-form-title">Settings</h2></header>
        <form className="deploy-form" onSubmit={submit}>
              <div className="form-grid">
                <label className="field-wide">
                  <span>AWS account</span>
                  <select name="aws_account" value={accountId} onChange={(event) => setAccountId(event.target.value)} required>
                    {accounts.map((account) => (
                      <option key={account.id} value={account.id}>
                        {account.label} · {account.region} · {account.aws_account_id ?? "account"}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <span>CPU per task</span>
                  <select
                    name="cpu"
                    value={cpu}
                    onChange={(event) => {
                      const next = Number(event.target.value);
                      setSize({ cpu: next, memory: memoryFor(next, memory) });
                    }}
                  >
                    {cpuOptions.map((option) => <option key={option} value={option}>{cpuLabel(option)}</option>)}
                  </select>
                </label>
                <label>
                  <span>Memory per task</span>
                  <select name="memory" value={memory} onChange={(event) => setSize({ cpu, memory: Number(event.target.value) })}>
                    {(fargateMemory[cpu] ?? [memory]).map((option) => <option key={option} value={option}>{memoryLabel(option)}</option>)}
                  </select>
                  <small>AWS limits the choices for each CPU size.</small>
                </label>
                <label>
                  <span>Tasks to start with</span>
                  <input
                    name="desired_count"
                    type="number"
                    min={1}
                    max={10}
                    value={desiredCount}
                    onChange={(event) => setDesiredCount(clamp(event.target.value, 10))}
                  />
                  <small>Copies of your app behind one load balancer.</small>
                </label>
              </div>

              <details className="advanced">
                <summary>Advanced options <span>Port, health check, autoscaling</span></summary>
                <div className="advanced-body">
                <div className="form-grid">
                <label>
                  <span>Container port</span>
                  <input
                    type="number"
                    min={1}
                    max={65535}
                    value={containerPort}
                    onChange={(event) => setContainerPort(clamp(event.target.value, 65535))}
                  />
                  <small>Filled in from your project.</small>
                </label>
                <label>
                  <span>Fewest tasks</span>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={minTasks}
                    onChange={(event) => setMinTasks(clamp(event.target.value, 10))}
                  />
                  <small>Autoscaling never goes below this.</small>
                </label>
                <label>
                  <span>Most tasks</span>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={maxTasks}
                    onChange={(event) => setMaxTasks(clamp(event.target.value, 10))}
                  />
                  <small>Autoscaling never goes above this.</small>
                </label>
                <label className="field-wide checkbox-field">
                  <span className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={autoscalingEnabled}
                      onChange={(event) => setAutoscalingEnabled(event.target.checked)}
                    />
                    <span>Add and remove tasks as traffic changes</span>
                  </span>
                </label>
                <label className="field-wide">
                  <span>Health check path</span>
                  <input
                    value={healthPath}
                    onChange={(event) => setHealthPath(event.target.value)}
                    placeholder="/health"
                    maxLength={200}
                  />
                  <small>AWS calls this path to check that your app is running.</small>
                </label>
              </div>
                </div>
              </details>

              <div className="env-editor">
                <div className="env-head">
                  <div><strong>Environment variables</strong><small>Up to 32 keys. PORT is managed by CloudForge.</small></div>
                  <button
                    type="button"
                    className="button button-ghost button-small"
                    onClick={() => setEnvRows((rows) => [...rows, emptyRow()])}
                    disabled={envRows.length >= 32}
                  >
                    <Plus size={14} /> Add key
                  </button>
                </div>
                <div className="env-rows">
                  {envRows.map((row) => (
                    <div className="env-row" key={row.id}>
                      <input
                        aria-label="Environment variable name"
                        value={row.key}
                        onChange={(event) => updateRow(row.id, "key", event.target.value.toUpperCase())}
                        placeholder="LOG_LEVEL"
                        autoComplete="off"
                        spellCheck={false}
                        maxLength={64}
                      />
                      <span aria-hidden="true">=</span>
                      <input
                        aria-label={`Value for ${row.key || "environment variable"}`}
                        autoComplete="off"
                        value={row.value}
                        onChange={(event) => updateRow(row.id, "value", event.target.value)}
                        placeholder="info"
                        maxLength={2048}
                      />
                      <button
                        type="button"
                        className="icon-button"
                        aria-label="Remove environment variable"
                        onClick={() => setEnvRows((rows) => (rows.length === 1 ? [emptyRow()] : rows.filter((item) => item.id !== row.id)))}
                      >
                        <MinusCircle size={16} />
                      </button>
                    </div>
                  ))}
                </div>
                {env.error ? <p className="inline-error" role="alert">{env.error}</p> : null}
                <p className="env-note">Don&apos;t put passwords or keys here. The values are saved with the deployment.</p>
              </div>

              {formError ? <div className="notice notice-danger" role="alert">{formError}</div> : null}

              <div className="deploy-submit-row">
                <div className="deploy-submit-note">
                  <ShieldCheck size={16} aria-hidden="true" />
                  <span>A dry run creates nothing in AWS.</span>
                </div>
                <button className="button button-primary deploy-submit" type="submit" disabled={createDeployment.isPending}>
                  {createDeployment.isPending ? "Starting…" : "Start dry run"}
                </button>
              </div>
        </form>
      </section>
      <aside className="deploy-side" aria-label="Cost and resources"><PreflightPanel query={preflight} /></aside>
    </div>
  );
}

function detectedPort(project: Project): number {
  const port = Number(project.port_override ?? project.support_diagnostics?.port);
  return Number.isInteger(port) && port >= 1 && port <= 65535 ? port : 8000;
}
