import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Boxes,
  CheckCircle2,
  CircleDollarSign,
  CloudCog,
  Cpu,
  ExternalLink,
  FileCode2,
  MemoryStick,
  MinusCircle,
  Plus,
  Rocket,
  ScanLine,
  ShieldCheck,
  Terminal,
  Trash2,
  XCircle,
} from "lucide-react";
import {
  useDeferredValue,
  useEffect,
  useMemo,
  useState,
  type FormEvent,
} from "react";
import { Link, useParams } from "react-router-dom";
import { toast } from "../components/toast";
import { ApiError, api } from "../api/client";
import type {
  Deployment,
  DeploymentAutoscaling,
  DeploymentMode,
  DeploymentScalingEvent,
  DeploymentStatus,
  PreflightSummary,
  ValidationCheck,
} from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { CopyButton } from "../components/CopyButton";
import { ProjectTabs } from "../components/ProjectTabs";
import { StatusBadge } from "../components/ui";

const fileOrder = ["main.tf", "variables.tf", "outputs.tf", "terraform.tfvars.json"];
const activeStatuses: DeploymentStatus[] = ["queued", "compiling", "validating", "applying", "destroying"];

type EnvRow = { id: string; key: string; value: string };

function emptyRow(): EnvRow {
  return { id: crypto.randomUUID(), key: "", value: "" };
}

export function DeployPage() {
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const [accountId, setAccountId] = useState("");
  const [mode, setMode] = useState<DeploymentMode>("dry_run");
  const [desiredCount, setDesiredCount] = useState(1);
  const [containerPort, setContainerPort] = useState(8000);
  const [autoscalingEnabled, setAutoscalingEnabled] = useState(true);
  const [minTasks, setMinTasks] = useState(1);
  const [maxTasks, setMaxTasks] = useState(4);
  const [healthPath, setHealthPath] = useState("/health");
  const [envRows, setEnvRows] = useState<EnvRow[]>([emptyRow()]);
  const [formError, setFormError] = useState<string | null>(null);
  const [confirmLive, setConfirmLive] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedFile, setSelectedFile] = useState("main.tf");
  const [confirm, setConfirm] = useState<{ kind: "destroy" | "delete"; deployment: Deployment } | null>(null);

  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api.project(projectId),
    enabled: Boolean(projectId),
  });
  const accountsQuery = useQuery({ queryKey: ["aws-accounts"], queryFn: api.awsAccounts });
  const deploymentsQuery = useQuery({
    queryKey: ["deployments", projectId],
    queryFn: () => api.projectDeployments(projectId),
    enabled: Boolean(projectId),
    refetchInterval: (query) => {
      const rows = query.state.data as Deployment[] | undefined;
      return rows?.some((item) => activeStatuses.includes(item.status)) ? 2500 : false;
    },
  });

  const verifiedAccounts = useMemo(
    () => (accountsQuery.data ?? []).filter((account) => account.status === "verified"),
    [accountsQuery.data],
  );
  useEffect(() => {
    if (!accountId && verifiedAccounts[0]) setAccountId(verifiedAccounts[0].id);
  }, [accountId, verifiedAccounts]);

  const deployments = deploymentsQuery.data ?? [];
  useEffect(() => {
    if (!selectedId && deployments[0]) setSelectedId(deployments[0].id);
  }, [deployments, selectedId]);

  const selected = deployments.find((item) => item.id === selectedId) ?? null;
  useEffect(() => {
    setSelectedFile("main.tf");
  }, [selectedId]);

  const deferredHealth = useDeferredValue(healthPath);
  const detectedPort = useMemo(() => {
    const candidate = Number(
      projectQuery.data?.port_override ?? projectQuery.data?.support_diagnostics?.port,
    );
    return Number.isInteger(candidate) && candidate >= 1 && candidate <= 65535
      ? candidate
      : 8000;
  }, [projectQuery.data]);

  useEffect(() => {
    setContainerPort(detectedPort);
  }, [detectedPort]);

  const detectedHealthPath =
    projectQuery.data?.health_path_override ||
    projectQuery.data?.support_diagnostics?.health_path ||
    "/health";
  useEffect(() => {
    setHealthPath(detectedHealthPath);
  }, [detectedHealthPath]);

  const costMaxTasks = autoscalingEnabled ? maxTasks : undefined;

  const preflight = useQuery({
    queryKey: ["deployment-preflight", projectId, accountId, desiredCount, costMaxTasks, containerPort, deferredHealth],
    queryFn: () =>
      api.deploymentPreflight(projectId, {
        aws_account_id: accountId || undefined,
        desired_count: desiredCount,
        max_tasks: costMaxTasks,
        container_port: containerPort,
        health_check_path: deferredHealth || "/health",
      }),
    enabled: Boolean(projectId) && !accountsQuery.isLoading && (Boolean(accountId) || verifiedAccounts.length === 0),
    staleTime: 10_000,
    retry: false,
  });

  const filesQuery = useQuery({
    queryKey: ["deployment-files", selectedId],
    queryFn: () => api.deploymentFiles(selectedId!),
    enabled: Boolean(selectedId),
    staleTime: 60_000,
  });

  const createDeployment = useMutation({
    mutationFn: () =>
      api.createDeployment(projectId, {
        aws_account_id: accountId,
        mode,
        desired_count: desiredCount,
        container_port: containerPort,
        autoscaling_enabled: autoscalingEnabled,
        min_tasks: minTasks,
        max_tasks: maxTasks,
        health_check_path: healthPath,
        env_vars: envObject(envRows).value ?? {},
      }),
    onSettled: () => setConfirmLive(false),
    onSuccess: async (deployment) => {
      await queryClient.invalidateQueries({ queryKey: ["deployments", projectId] });
      setSelectedId(deployment.id);
      setFormError(null);
      toast.success(
        deployment.mode === "live" ? "Live deployment queued" : "Dry-run preview queued",
        { description: "Follow the deployment log for validation and apply progress." },
      );
    },
    onError: (cause) => {
      const message = cause instanceof ApiError ? cause.message : "Deployment could not be queued.";
      setFormError(message);
      toast.error("Deployment not started", { description: message });
    },
  });

  const destroyDeployment = useMutation({
    mutationFn: api.destroyDeployment,
    onSuccess: async () => {
      setConfirm(null);
      await queryClient.invalidateQueries({ queryKey: ["deployments", projectId] });
      toast.success("Teardown queued", { description: "Terraform destroy is running in the background." });
    },
    onError: (cause) =>
      toast.error("Teardown failed", {
        description: cause instanceof ApiError ? cause.message : "Try again.",
      }),
  });

  const deleteDeployment = useMutation({
    mutationFn: api.deleteDeployment,
    onSuccess: async () => {
      setConfirm(null);
      setSelectedId(null);
      await queryClient.invalidateQueries({ queryKey: ["deployments", projectId] });
      toast.success("Deployment record deleted");
    },
    onError: (cause) =>
      toast.error("Delete failed", {
        description: cause instanceof ApiError ? cause.message : "Tear down live resources first.",
      }),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    if (!accountId) {
      setFormError("Select a verified AWS account, or connect one first.");
      return;
    }
    if (!healthPath.startsWith("/")) {
      setFormError("Health check path must start with '/'.");
      return;
    }
    if (minTasks > maxTasks) {
      setFormError("Min tasks must be less than or equal to max tasks.");
      return;
    }
    const env = envObject(envRows);
    if (env.error) {
      setFormError(env.error);
      return;
    }
    if (mode === "live") {
      setConfirmLive(true);
      return;
    }
    createDeployment.mutate();
  }

  function updateRow(id: string, field: "key" | "value", value: string) {
    setEnvRows((rows) => rows.map((row) => (row.id === id ? { ...row, [field]: value } : row)));
  }

  if (projectQuery.isLoading) return <DeploySkeleton />;
  if (projectQuery.isError) {
    return <div className="notice notice-danger" role="alert">This project could not be loaded.</div>;
  }
  const project = projectQuery.data!;
  const env = envObject(envRows);
  const targetAccount = verifiedAccounts.find((account) => account.id === accountId);

  return (
    <div className="page-stack deploy-page">
      <header className="project-head">
        <div className="project-head-copy">
          <div className="project-breadcrumb">
            <Link to="/projects">Projects</Link><span aria-hidden="true">/</span>
            <Link to={`/projects/${projectId}`}>{project.name}</Link><span aria-hidden="true">/</span>
            <span>Deploy</span>
          </div>
          <h1>Deploy to AWS</h1>
          <p className="project-repo-line">Compile, validate, preview cost, and launch the project in your own account.</p>
        </div>
        <div className="project-head-actions">
          <StatusBadge tone={verifiedAccounts.length ? "success" : "warning"}>
            {verifiedAccounts.length ? `${verifiedAccounts.length} verified account${verifiedAccounts.length === 1 ? "" : "s"}` : "AWS account required"}
          </StatusBadge>
          <Link className="button button-secondary" to="/aws"><CloudCog size={15} /> AWS connections</Link>
        </div>
      </header>

      <ProjectTabs projectId={projectId} />

      <div className="deploy-layout">
        <section className="card deploy-form-card" aria-labelledby="deploy-form-title">
          <header className="studio-head">
            <div>
              <p className="eyebrow">Deployment studio</p>
              <h2 id="deploy-form-title">Prepare the launch</h2>
            </div>
            <span className="deploy-mode-badge" data-mode={mode}>{mode === "live" ? "Live on AWS" : "Dry Run Preview"}</span>
          </header>

          {verifiedAccounts.length === 0 ? (
            <div className="deploy-empty">
              <span className="empty-mark" aria-hidden="true"><CloudCog size={18} /></span>
              <h3>Connect AWS before deploying</h3>
              <p>A verified cross-account role is required. It takes one CloudFormation stack and an ExternalId.</p>
              <Link className="button button-primary" to="/aws">Open AWS connection studio</Link>
            </div>
          ) : (
            <form className="deploy-form" onSubmit={submit}>
              <div className="form-grid">
                <label className="field-wide">
                  <span>Verified AWS account</span>
                  <select value={accountId} onChange={(event) => setAccountId(event.target.value)} required>
                    {verifiedAccounts.map((account) => (
                      <option key={account.id} value={account.id}>
                        {account.label} · {account.region} · {account.aws_account_id ?? "account"}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <span>Execution mode</span>
                  <select value={mode} onChange={(event) => setMode(event.target.value as DeploymentMode)}>
                    <option value="dry_run">Dry run — compile & validate only</option>
                    <option value="live">Live — apply to AWS</option>
                  </select>
                  <small>{mode === "live" ? "Requires server CLOUDFORGE_DEPLOY_MODE=live." : "No AWS resources are created."}</small>
                </label>
                <label>
                  <span>Desired task count</span>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={desiredCount}
                    onChange={(event) => setDesiredCount(Math.max(1, Math.min(10, Number(event.target.value) || 1)))}
                  />
                  <small>1–10 Fargate tasks behind one ALB.</small>
                </label>
                <label>
                  <span>Container port</span>
                  <input
                    type="number"
                    min={1}
                    max={65535}
                    value={containerPort}
                    onChange={(event) => setContainerPort(Math.max(1, Math.min(65535, Number(event.target.value) || 1)))}
                  />
                  <small>Pre-filled from the project analysis; the ALB health check targets this port.</small>
                </label>
                <label>
                  <span>Min tasks</span>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={minTasks}
                    onChange={(event) => setMinTasks(Math.max(1, Math.min(10, Number(event.target.value) || 1)))}
                  />
                  <small>Lower bound for the predictive autoscaler.</small>
                </label>
                <label>
                  <span>Max tasks</span>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={maxTasks}
                    onChange={(event) => setMaxTasks(Math.max(1, Math.min(10, Number(event.target.value) || 1)))}
                  />
                  <small>Upper bound; the Holt controller never exceeds it.</small>
                </label>
                <label className="field-wide checkbox-field">
                  <span>Predictive autoscaling</span>
                  <span className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={autoscalingEnabled}
                      onChange={(event) => setAutoscalingEnabled(event.target.checked)}
                    />
                    <span>Enable Holt + EWMA autoscaling between the task bounds</span>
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
                  <small>Used by the ALB target group health check.</small>
                </label>
              </div>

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
                        spellCheck={false}
                        maxLength={64}
                      />
                      <span aria-hidden="true">=</span>
                      <input
                        aria-label={`Value for ${row.key || "environment variable"}`}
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
                <p className="env-note">Values are sent to the deployment record for this owner. Do not paste long-lived secrets; use the workload&apos;s secret manager.</p>
              </div>

              {formError ? <div className="notice notice-danger" role="alert">{formError}</div> : null}

              <div className="deploy-submit-row">
                <div className="deploy-submit-note">
                  <ShieldCheck size={16} aria-hidden="true" />
                  <span>The plan is checked against the validation gate before apply.</span>
                </div>
                <button className="button button-primary deploy-submit" type="submit" disabled={createDeployment.isPending}>
                  {createDeployment.isPending ? "Queuing…" : mode === "live" ? "Deploy live" : "Run preflight"}
                  <Rocket size={15} aria-hidden="true" />
                </button>
              </div>
            </form>
          )}
        </section>

        <aside className="card deploy-list-card" aria-labelledby="deploy-list-title">
          <header className="studio-head">
            <div><p className="eyebrow">History</p><h2 id="deploy-list-title">Deployments</h2></div>
            <span className="count-label">{deployments.length}</span>
          </header>
          {deploymentsQuery.isLoading ? (
            <div className="skeleton-stack"><div className="skeleton-row" /><div className="skeleton-row" /></div>
          ) : deployments.length === 0 ? (
            <div className="mini-empty"><Rocket size={18} /><p>No deployment records yet.</p></div>
          ) : (
            <div className="deployment-list">
              {deployments.map((deployment) => (
                <button
                  key={deployment.id}
                  type="button"
                  className={deployment.id === selectedId ? "deployment-item deployment-item-active" : "deployment-item"}
                  onClick={() => setSelectedId(deployment.id)}
                >
                  <span className="deployment-item-top">
                    <StatusPill status={deployment.status} />
                    <span className="deployment-mode">{deployment.mode === "live" ? "Live" : "Dry run"}</span>
                  </span>
                  <strong>{deployment.id.slice(0, 8)}</strong>
                  <small>{deployment.region} · {new Date(deployment.created_at).toLocaleString()}</small>
                </button>
              ))}
            </div>
          )}
        </aside>
      </div>

      <PreflightPanel query={preflight} />

      {selected ? (
        <DeploymentInspector
          deployment={selected}
          files={filesQuery.data?.files}
          filesLoading={filesQuery.isLoading}
          filesError={filesQuery.isError}
          selectedFile={selectedFile}
          onFile={setSelectedFile}
          onDestroy={() => setConfirm({ kind: "destroy", deployment: selected })}
          onDelete={() => setConfirm({ kind: "delete", deployment: selected })}
        />
      ) : deployments.length > 0 ? (
        <div className="card mini-empty"><p>Select a deployment to inspect the plan.</p></div>
      ) : null}

      <ConfirmDialog
        open={confirmLive}
        title="Create these resources in AWS?"
        description={`CloudForge will create billable resources in ${targetAccount?.label ?? "your AWS account"} (${targetAccount?.aws_account_id ?? "account ID unknown"}), region ${targetAccount?.region ?? "unknown"}. ${costSentence(preflight.data)} Charges continue until you tear the deployment down.`}
        confirmLabel="Create resources"
        busy={createDeployment.isPending}
        destructive={false}
        onClose={() => setConfirmLive(false)}
        onConfirm={() => createDeployment.mutate()}
      />

      <ConfirmDialog
        open={confirm?.kind === "destroy"}
        title="Tear down this live deployment?"
        description="CloudForge will assume your role and run terraform destroy. The public URL will stop serving, and the ECS service, ALB, ECR repository, logs, and security groups will be removed."
        confirmLabel="Tear down resources"
        busy={destroyDeployment.isPending}
        onClose={() => setConfirm(null)}
        onConfirm={() => {
          if (confirm?.deployment) destroyDeployment.mutate(confirm.deployment.id);
        }}
      />

      <ConfirmDialog
        open={confirm?.kind === "delete"}
        title="Delete this deployment record?"
        description="This removes the CloudForge record and its stored logs. It does not tear down AWS resources, so live resources must be destroyed first."
        confirmLabel="Delete record"
        busy={deleteDeployment.isPending}
        destructive={false}
        onClose={() => setConfirm(null)}
        onConfirm={() => {
          if (confirm?.deployment) deleteDeployment.mutate(confirm.deployment.id);
        }}
      />
    </div>
  );
}

function AutoscalerPanel({ deployment }: { deployment: Deployment }) {
  const queryClient = useQueryClient();
  const [draftMin, setDraftMin] = useState<number | null>(null);
  const [draftMax, setDraftMax] = useState<number | null>(null);
  const autoscaling = useQuery({
    queryKey: ["deployment-autoscaling", deployment.id],
    queryFn: () => api.deploymentAutoscaling(deployment.id),
    enabled: deployment.status !== "destroyed",
    refetchInterval: 30_000,
  });
  const update = useMutation({
    mutationFn: (body: { enabled?: boolean; min_tasks?: number; max_tasks?: number }) =>
      api.updateDeploymentAutoscaling(deployment.id, body),
    onSuccess: async () => {
      setDraftMin(null);
      setDraftMax(null);
      await queryClient.invalidateQueries({ queryKey: ["deployment-autoscaling", deployment.id] });
      await queryClient.invalidateQueries({ queryKey: ["deployments", deployment.project_id] });
      toast.success("Autoscaler updated");
    },
    onError: (cause) =>
      toast.error("Autoscaler update failed", {
        description: cause instanceof ApiError ? cause.message : "Try again.",
      }),
  });

  const data: DeploymentAutoscaling | undefined = autoscaling.data;
  const live = deployment.mode === "live";
  const enabled = data?.enabled ?? deployment.autoscaling_enabled;
  const minTasks = data?.min_tasks ?? deployment.min_tasks;
  const maxTasks = data?.max_tasks ?? deployment.max_tasks;
  const nextMin = draftMin ?? minTasks;
  const nextMax = draftMax ?? maxTasks;
  const latest: DeploymentScalingEvent | null = data?.latest ?? null;
  const events = data?.events ?? [];
  const currentTasks = latestTaskCount(events, deployment.desired_count);
  const status = !live ? "Dry Run" : enabled ? "Active" : "Paused";

  return (
    <section className="card autoscaler-card" aria-labelledby="autoscaler-title">
      <header className="studio-head">
        <div>
          <p className="eyebrow">Predictive autoscaler</p>
          <h2 id="autoscaler-title">Holt + EWMA control loop</h2>
        </div>
        <span className={`autoscaler-pill autoscaler-pill-${status.toLowerCase().replace(" ", "-")}`}>
          {status}
        </span>
      </header>

      {autoscaling.isError ? (
        <div className="notice notice-warning" role="status">Autoscaler status is unavailable.</div>
      ) : null}

      <div className="autoscaler-summary">
        <div><small>Current tasks</small><strong>{currentTasks}</strong></div>
        <div><small>Bounds</small><strong>{minTasks}–{maxTasks}</strong></div>
        <div><small>Interval</small><strong>{data?.interval_sec ?? 60}s</strong></div>
        <div><small>Last action</small><strong>{latest ? latest.action.replace("_", " ") : "—"}</strong></div>
      </div>

      {live ? (
        <div className="autoscaler-controls">
          <button
            className="button button-secondary button-small"
            type="button"
            onClick={() => update.mutate({ enabled: !enabled })}
            disabled={update.isPending}
          >
            {enabled ? "Pause autoscaling" : "Resume autoscaling"}
          </button>
          <label>
            <span>Autoscaler min tasks</span>
            <input
              type="number"
              min={1}
              max={10}
              value={nextMin}
              onChange={(event) => setDraftMin(Math.max(1, Math.min(10, Number(event.target.value) || 1)))}
            />
          </label>
          <label>
            <span>Autoscaler max tasks</span>
            <input
              type="number"
              min={1}
              max={10}
              value={nextMax}
              onChange={(event) => setDraftMax(Math.max(1, Math.min(10, Number(event.target.value) || 1)))}
            />
          </label>
          <button
            className="button button-primary button-small"
            type="button"
            onClick={() => update.mutate({ min_tasks: nextMin, max_tasks: nextMax })}
            disabled={update.isPending || nextMin > nextMax}
          >
            Save bounds
          </button>
        </div>
      ) : null}

      <dl className="autoscaler-telemetry">
        <div><dt>CPU</dt><dd>{latest?.observed_cpu_pct != null ? `${latest.observed_cpu_pct.toFixed(1)}%` : "—"}</dd></div>
        <div><dt>Memory</dt><dd>{latest?.observed_mem_pct != null ? `${latest.observed_mem_pct.toFixed(1)}%` : "—"}</dd></div>
        <div><dt>Requests / s</dt><dd>{latest?.observed_rps != null ? latest.observed_rps.toFixed(2) : "—"}</dd></div>
        <div><dt>Holt forecast</dt><dd>{latest?.forecast_load != null ? `${latest.forecast_load.toFixed(1)}%` : "—"}</dd></div>
      </dl>

      <div className="autoscaler-events">
        <div className="autoscaler-events-head">
          <h3>Scaling events</h3>
          <span>{events.length ? `${events.length} recorded` : "no decisions yet"}</span>
        </div>
        {events.length === 0 ? (
          <p className="autoscaler-empty">The controller records a decision on every interval once the deployment is live.</p>
        ) : (
          <ul className="scaling-events">
            {events.map((event) => (
              <li key={event.id} className="scaling-event">
                <span className="event-time">{new Date(event.timestamp).toLocaleTimeString()}</span>
                <span className={`action-badge action-${event.action}`}>{event.action.replace("_", " ")}</span>
                <span className="event-replicas">{event.previous_tasks} → {event.desired_tasks}</span>
                <small>{event.reason}</small>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

/** Error events carry the configured count, not an observation, so skip them. */
function latestTaskCount(events: DeploymentScalingEvent[], fallback: number): number {
  const observed = events.find((event) => event.action !== "error");
  if (!observed) return fallback;
  return observed.action === "hold" ? observed.previous_tasks : observed.desired_tasks;
}

function costSentence(summary: PreflightSummary | undefined): string {
  if (!summary) return "The cost estimate is unavailable right now.";
  const base = `Estimated cost is ${money(summary.estimated_monthly_usd)} a month`;
  return summary.estimated_monthly_max_usd
    ? `${base}, up to ${money(summary.estimated_monthly_max_usd)} if autoscaling holds ${summary.max_tasks} tasks.`
    : `${base}.`;
}

function envObject(rows: EnvRow[]): { value?: Record<string, string>; error?: string } {
  const value: Record<string, string> = {};
  for (const row of rows) {
    const key = row.key.trim();
    if (!key && !row.value) continue;
    if (!/^[A-Za-z_][A-Za-z0-9_]{0,63}$/.test(key)) {
      return { error: `"${key || "empty"}" is not a valid environment variable name.` };
    }
    if (key === "PORT") return { error: "PORT is managed by CloudForge and cannot be overridden." };
    if (key in value) return { error: `Duplicate environment variable: ${key}` };
    value[key] = row.value;
  }
  return { value };
}

function PreflightPanel({ query }: { query: ReturnType<typeof useQuery> }) {
  if (query.isLoading) {
    return <div className="skeleton-panel" aria-label="Loading preflight preview" />;
  }
  if (query.isError) {
    return <div className="notice notice-warning" role="status">Preflight preview is unavailable. The deployment gate will still run server-side.</div>;
  }
  if (!query.data) return null;
  const data = query.data as PreflightSummary;
  return (
    <section className="card preflight-card" aria-labelledby="preflight-title">
      <header className="studio-head">
        <div><p className="eyebrow">Read-only preview</p><h2 id="preflight-title">Pre-flight summary</h2></div>
        <span className={data.within_starter_credits ? "credit-fit credit-fit-good" : "credit-fit credit-fit-bad"}>
          {data.within_starter_credits ? "Fits $100 starter credit" : "Above $100 starter credit"}
        </span>
      </header>
      <div className="preflight-grid">
        <div className="preflight-cost">
          <span className="preflight-icon"><CircleDollarSign size={19} /></span>
          <small>Estimated monthly</small>
          <strong>{money(data.estimated_monthly_usd)}</strong>
          {data.estimated_monthly_max_usd ? (
            <span>Up to {money(data.estimated_monthly_max_usd)} at {data.max_tasks} tasks</span>
          ) : null}
          <span>{money(data.remaining_starter_credit_usd)} left of {money(data.starter_credit_usd)}</span>
          <div className="credit-track"><span style={{ width: `${Math.min(100, (data.estimated_monthly_usd / Math.max(1, data.starter_credit_usd)) * 100)}%` }} /></div>
        </div>
        <div className="preflight-sizing">
          <span><Cpu size={16} /><small>Fargate CPU</small><strong>{data.cpu}</strong></span>
          <span><MemoryStick size={16} /><small>Memory</small><strong>{data.memory} MiB</strong></span>
          <span><Boxes size={16} /><small>Tasks</small><strong>{data.desired_count}</strong></span>
        </div>
      </div>
      <div className="resource-list">
        <div className="resource-list-head"><strong>{data.resources.length} managed resources</strong><span>{data.aws_region}</span></div>
        <div className="resource-chips">
          {data.resources.map((resource) => <code key={resource.address}>{resource.address}</code>)}
        </div>
      </div>
      <p className="preflight-note">{data.notes.join(" ")}</p>
    </section>
  );
}

function DeploymentInspector({
  deployment,
  files,
  filesLoading,
  filesError,
  selectedFile,
  onFile,
  onDestroy,
  onDelete,
}: {
  deployment: Deployment;
  files?: Record<string, string>;
  filesLoading: boolean;
  filesError: boolean;
  selectedFile: string;
  onFile: (file: string) => void;
  onDestroy: () => void;
  onDelete: () => void;
}) {
  const validation = deployment.plan_summary.validation;
  const publicUrl = deployment.outputs.public_url;
  const canDestroy = deployment.mode === "live" && ["live", "failed"].includes(deployment.status);
  const canDelete = !["live", "applying", "destroying"].includes(deployment.status);
  const availableFiles = Object.keys(files ?? {}).sort(
    (a, b) => fileOrder.indexOf(a) - fileOrder.indexOf(b) || a.localeCompare(b),
  );

  return (
    <section className="deployment-inspector" aria-labelledby="deployment-inspector-title">
      <div className="card deployment-banner" data-status={deployment.status}>
        <div className="deployment-banner-main">
          <StatusPill status={deployment.status} />
          <div>
            <h2 id="deployment-inspector-title">{deployment.mode === "live" ? "Live on AWS" : "Dry Run Preview"}</h2>
            <p>{deployment.last_event || "Waiting for the deployment runner."}</p>
          </div>
        </div>
        <div className="deployment-banner-actions">
          {publicUrl ? (
            <a className="button button-secondary button-small" href={publicUrl} target="_blank" rel="noopener noreferrer">
              Open public URL <ExternalLink size={14} />
            </a>
          ) : null}
          {canDestroy ? (
            <button className="button button-danger button-small" type="button" onClick={onDestroy}>
              <Trash2 size={14} /> 1-click teardown
            </button>
          ) : null}
          {canDelete ? (
            <button className="button button-ghost button-small" type="button" onClick={onDelete}>
              <Trash2 size={14} /> Delete record
            </button>
          ) : null}
        </div>
      </div>

      {deployment.error_message ? (
        <div className="notice notice-danger" role="alert">
          <AlertTriangle size={16} aria-hidden="true" />
          <span>{deployment.error_message}</span>
        </div>
      ) : null}

      <div className="deployment-detail-grid">
        <div className="card deploy-gates-card">
          <header className="studio-head">
            <div><p className="eyebrow">Validation gate</p><h2>Deterministic IaC checks</h2></div>
            <StatusBadge tone={validation?.status === "failed" ? "danger" : validation?.status === "passed" ? "success" : "neutral"}>
              {validation?.status ?? "pending"}
            </StatusBadge>
          </header>
          <div className="gate-card-grid">
            <GateCard label="Terraform parse" check={validation?.checks.terraform_init} />
            <GateCard label="terraform validate" check={validation?.checks.terraform_validate} />
            <GateCard label="tflint" check={validation?.checks.tflint} />
            <GateCard label="checkov" check={validation?.checks.checkov} />
          </div>
          <div className="structural-gate">
            <div className="structural-head"><ScanLine size={16} /><strong>Built-in structural check</strong><span>always runs</span></div>
            <div className="structural-grid">
              {Object.entries(validation?.structural ?? {}).map(([name, passed]) => (
                <span key={name} className={passed ? "structural-item structural-pass" : "structural-item structural-fail"}>
                  {passed ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
                  {humanize(name)}
                </span>
              ))}
              {!validation?.structural ? <span className="structural-item">Waiting for the validator.</span> : null}
            </div>
          </div>
          {validation?.errors?.length ? (
            <div className="notice notice-danger" role="status">{validation.errors.join(" ")}</div>
          ) : null}
        </div>

        <div className="card deploy-output-card">
          <header className="studio-head"><div><p className="eyebrow">AWS outputs</p><h2>Deployment target</h2></div></header>
          <dl className="output-list">
            <div><dt>Region</dt><dd>{deployment.region}</dd></div>
            <div><dt>Cluster</dt><dd>{deployment.outputs.ecs_cluster_name ?? "pending"}</dd></div>
            <div><dt>Service</dt><dd>{deployment.outputs.ecs_service_name ?? "pending"}</dd></div>
            <div><dt>ECR repository</dt><dd className="output-break">{deployment.outputs.ecr_repository_url ?? "pending"}</dd></div>
            <div><dt>Public URL</dt><dd>{publicUrl ? <a href={publicUrl} target="_blank" rel="noopener noreferrer">{publicUrl} <ExternalLink size={12} /></a> : "pending"}</dd></div>
            <div><dt>Env keys</dt><dd>{deployment.plan_summary.env_var_keys?.length ? deployment.plan_summary.env_var_keys.join(", ") : "PORT only"}</dd></div>
          </dl>
        </div>
      </div>

      <AutoscalerPanel deployment={deployment} />

      <div className="card file-viewer-card">
        <header className="studio-head">
          <div><p className="eyebrow">Deterministic bundle</p><h2>Generated Terraform</h2></div>
          <CopyButton value={files?.[selectedFile] ?? ""} label="Copy file" />
        </header>
        {filesLoading ? <div className="skeleton-panel" /> : filesError ? (
          <div className="notice notice-warning">The generated file bundle could not be loaded.</div>
        ) : (
          <>
            <div className="file-tabs" role="tablist" aria-label="Generated Terraform files">
              {fileOrder.map((file) => {
                const exists = availableFiles.includes(file);
                return (
                  <button
                    key={file}
                    type="button"
                    role="tab"
                    aria-selected={selectedFile === file}
                    className={selectedFile === file ? "file-tab file-tab-active" : "file-tab"}
                    onClick={() => onFile(file)}
                    disabled={!exists}
                  >
                    <FileCode2 size={14} /> {file}
                  </button>
                );
              })}
            </div>
            <pre className="code-viewer"><code>{files?.[selectedFile] ?? "File not emitted."}</code></pre>
          </>
        )}
      </div>

      <div className="card terminal-card">
        <header className="studio-head">
          <div><p className="eyebrow">Runner</p><h2>Terminal log</h2></div>
          <span className="terminal-live"><i aria-hidden="true" /> {deployment.status}</span>
        </header>
        <div className="terminal-window" aria-live="polite">
          <div className="terminal-title"><Terminal size={14} /> cloudforge-deploy · {deployment.id.slice(0, 8)}</div>
          <pre><code>{(deployment.logs.length ? deployment.logs : [deployment.last_event || "Waiting for deployment event…"])
            .map((line) => `$ ${line}`)
            .join("\n")}</code></pre>
        </div>
      </div>
    </section>
  );
}

function GateCard({ label, check }: { label: string; check?: ValidationCheck }) {
  const status = check?.status ?? "skipped";
  const Icon = status === "passed" ? CheckCircle2 : status === "failed" ? XCircle : MinusCircle;
  return (
    <article className="gate-mini">
      <span className={`gate-mini-icon gate-mini-${status}`}><Icon size={16} aria-hidden="true" /></span>
      <div><strong>{label}</strong><small>{status === "unavailable" ? "tool unavailable" : status === "skipped" ? "not run" : status}</small></div>
    </article>
  );
}

function StatusPill({ status }: { status: DeploymentStatus }) {
  const tone =
    status === "live" ? "success"
      : status === "failed" ? "danger"
        : ["queued", "compiling", "validating", "applying", "destroying"].includes(status) ? "warning"
          : status === "planned" ? "live" : "neutral";
  return <StatusBadge tone={tone}>{status.replaceAll("_", " ")}</StatusBadge>;
}

function humanize(value: string): string {
  return value.replaceAll("_", " ").replace(/\b\w/g, (character) => character.toUpperCase());
}

function money(value: number): string {
  return new Intl.NumberFormat(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 2 }).format(value);
}

function DeploySkeleton() {
  return (
    <div className="page-stack" aria-label="Loading deployment studio">
      <div className="skeleton-title" />
      <div className="deploy-layout">
        <div className="skeleton-panel" />
        <div className="skeleton-panel" />
      </div>
      <div className="skeleton-panel" />
    </div>
  );
}
