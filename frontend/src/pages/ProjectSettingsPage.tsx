import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { Project, ProjectUpdateInput } from "../api/types";
import { frameworkLabel } from "../app/labels";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EgressEditor, parseEgressRows, toEgressRows } from "../components/EgressEditor";
import { ProjectTabs } from "../components/ProjectTabs";
import { toast } from "../components/toast";
import { Button, Card, ErrorState, LoadingState, PageHeader } from "../components/ui";

const messageOf = (cause: unknown) => (cause instanceof ApiError ? cause.message : "Try again.");

export function ProjectSettingsPage() {
  const { projectId = "" } = useParams();
  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api.project(projectId),
  });
  if (projectQuery.isLoading) return <LoadingState label="Loading settings…" />;
  if (projectQuery.isError) return <ErrorState error={projectQuery.error} />;
  const project = projectQuery.data!;
  const report = project.support_diagnostics;
  return (
    <div className="page-stack">
      <ProjectTabs projectId={projectId} name={project.name} />
      <PageHeader
        title="Settings"
        context={project.name}
        description="Changes apply from the next pipeline run. Existing deployments keep the settings they started with."
      />
      <div className="settings-stack">
        {(report?.candidates.length ?? 0) > 1 ? (
          <ServiceCard key={report?.service_path ?? "none"} project={project} />
        ) : null}
        <SettingsForm key={project.updated_at} project={project} />
        <DeleteCard project={project} />
      </div>
    </div>
  );
}

function useUpdate(projectId: string, done: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ProjectUpdateInput) => api.updateProject(projectId, body),
    onSuccess: async (project) => {
      queryClient.setQueryData(["project", projectId], project);
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
      toast.success(done);
    },
  });
}

function ServiceCard({ project }: { project: Project }) {
  const report = project.support_diagnostics!;
  const [path, setPath] = useState(report.service_path ?? "");
  const update = useUpdate(project.id, "Service chosen");
  return (
    <Card aria-labelledby="service-title">
      <form
        className="form-stack"
        onSubmit={(event) => {
          event.preventDefault();
          update.mutate({ service_path: path });
        }}
      >
        <header className="studio-head"><h2 id="service-title">Service</h2></header>
        <p className="card-copy">This repository holds more than one app. CloudForge analyzes and deploys the one you choose here.</p>
        <fieldset className="radio-list">
          <legend className="sr-only">App to deploy</legend>
          {report.candidates.map((candidate) => (
            <label className="radio-row" key={candidate.path}>
              <input
                type="radio"
                name="service"
                value={candidate.path}
                checked={path === candidate.path}
                onChange={() => setPath(candidate.path)}
                required
              />
              <span>
                <strong>{candidate.path === "." ? "Repository root" : candidate.path}</strong>
                <small>{frameworkLabel(candidate.framework, "Unknown framework")}</small>
              </span>
            </label>
          ))}
        </fieldset>
        {update.isError ? <p className="inline-error" role="alert">{messageOf(update.error)}</p> : null}
        <div className="form-footer">
          <p>Run the pipeline again after changing this.</p>
          <Button type="submit" disabled={!path || path === report.service_path || update.isPending}>
            {update.isPending ? "Saving…" : "Use this service"}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function SettingsForm({ project }: { project: Project }) {
  const report = project.support_diagnostics;
  const [port, setPort] = useState(project.port_override ? String(project.port_override) : "");
  const [healthPath, setHealthPath] = useState(project.health_path_override ?? "");
  const [stateless, setStateless] = useState(Boolean(project.stateless_confirmed));
  const [egress, setEgress] = useState(() => toEgressRows(project.network_policy_egress_allowlist));
  const [relaxed, setRelaxed] = useState(Boolean(project.relaxed_security_context));
  const [acknowledged, setAcknowledged] = useState(false);
  const [iacEnabled, setIacEnabled] = useState(project.iac_enabled ?? true);
  const [region, setRegion] = useState(project.aws_region ?? "us-east-1");
  const [environment, setEnvironment] = useState(project.environment ?? "prod");
  const [hostname, setHostname] = useState(project.hostname ?? "");
  const [oidcRole, setOidcRole] = useState(project.oidc_role_arn ?? "");
  const [error, setError] = useState<string | null>(null);
  const update = useUpdate(project.id, "Settings saved");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const { rules, error: egressError } = parseEgressRows(egress);
    if (egressError) return setError(egressError);
    if (healthPath.trim() && !healthPath.trim().startsWith("/")) {
      return setError('The health check path must start with "/".');
    }
    if (!/^[a-z]{2}(-[a-z]+)+-\d$/.test(region.trim())) {
      return setError(`"${region}" isn't an AWS region. Use a form like us-east-1.`);
    }
    setError(null);
    update.mutate(
      {
        port_override: port ? Number(port) : null,
        health_path_override: healthPath.trim() || null,
        stateless_confirmed: stateless,
        network_policy_egress_allowlist: rules,
        relaxed_security_context: relaxed,
        // Already accepted when it was turned on, so saving doesn't ask again.
        acknowledge_relaxed_security: relaxed && (acknowledged || Boolean(project.relaxed_security_context)),
        iac_enabled: iacEnabled,
        aws_region: region.trim(),
        environment,
        hostname: hostname.trim() || null,
        oidc_role_arn: oidcRole.trim() || null,
      },
      { onError: (cause) => setError(messageOf(cause)) },
    );
  }

  return (
    <Card aria-labelledby="general-title">
      <form className="form-stack" onSubmit={submit}>
        <header className="studio-head"><h2 id="general-title">How your app runs</h2></header>
        <div className="form-grid">
          <label>
            <span>Port</span>
            <input name="port" type="number" min={1} max={65535} value={port} onChange={(event) => setPort(event.target.value)} placeholder={report?.port ? `${report.port} (detected)` : "Detected from your code"} />
            <small>Leave empty to use the detected port.</small>
          </label>
          <label>
            <span>Health check path</span>
            <input name="health_path" autoComplete="off" spellCheck={false} maxLength={200} value={healthPath} onChange={(event) => setHealthPath(event.target.value)} placeholder={report?.health_path ? `${report.health_path} (detected)` : "Detected from your code"} />
            <small>Leave empty to use the detected path.</small>
          </label>
          <label className="checkbox-field">
            <input type="checkbox" checked={stateless} onChange={(event) => setStateless(event.target.checked)} />
            <span>My app keeps no data in memory or on disk, so it can run as more than one copy</span>
          </label>
        </div>

        <details className="advanced">
          <summary>Network and security <span>Outbound connections, root access</span></summary>
          <div className="advanced-body">
            <EgressEditor rows={egress} onChange={setEgress} />
            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={relaxed}
                onChange={(event) => {
                  setRelaxed(event.target.checked);
                  setAcknowledged(false);
                }}
              />
              <span>My app must run as root or write to its own image</span>
            </label>
            {relaxed && !project.relaxed_security_context ? (
              <label className="checkbox-field">
                <input type="checkbox" checked={acknowledged} onChange={(event) => setAcknowledged(event.target.checked)} required />
                <span>I understand this turns off two security protections, and the project will show a warning</span>
              </label>
            ) : null}
          </div>
        </details>

        <details className="advanced">
          <summary>Generated AWS files <span>Environment, region, hostname</span></summary>
          <div className="advanced-body">
            <p className="card-copy">
              These go into the Terraform and Helm files the pipeline writes for you. A deployment from
              the Deploy tab uses the region of the AWS account you pick there.
            </p>
            <label className="checkbox-field">
              <input type="checkbox" checked={iacEnabled} onChange={(event) => setIacEnabled(event.target.checked)} />
              <span>Write Terraform and Helm files</span>
            </label>
            <div className="form-grid">
              <label>
                <span>Environment</span>
                <select name="environment" value={environment} onChange={(event) => setEnvironment(event.target.value)}>
                  <option value="dev">Development</option>
                  <option value="staging">Staging</option>
                  <option value="prod">Production</option>
                </select>
              </label>
              <label>
                <span>AWS region</span>
                <input name="aws_region" autoComplete="off" spellCheck={false} value={region} onChange={(event) => setRegion(event.target.value)} required />
              </label>
              <label>
                <span>Hostname <em>optional</em></span>
                <input name="hostname" autoComplete="off" spellCheck={false} maxLength={253} value={hostname} onChange={(event) => setHostname(event.target.value)} placeholder="api.example.com" />
              </label>
              <label>
                <span>GitHub Actions role ARN <em>optional</em></span>
                <input name="oidc_role_arn" autoComplete="off" spellCheck={false} maxLength={2048} value={oidcRole} onChange={(event) => setOidcRole(event.target.value)} placeholder="arn:aws:iam::…" />
              </label>
            </div>
          </div>
        </details>

        {error ? <p className="inline-error" role="alert">{error}</p> : null}
        <div className="form-footer">
          <span />
          <Button type="submit" disabled={update.isPending}>{update.isPending ? "Saving…" : "Save settings"}</Button>
        </div>
      </form>
    </Card>
  );
}

function DeleteCard({ project }: { project: Project }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [mismatch, setMismatch] = useState(false);
  const remove = useMutation({
    mutationFn: () => api.deleteProject(project.id),
    onSuccess: async () => {
      navigate("/projects", { replace: true });
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
      toast.success("Project deleted", { description: project.name });
    },
  });
  function close() {
    setOpen(false);
    setTyped("");
    setMismatch(false);
    remove.reset();
  }
  return (
    <Card aria-labelledby="delete-title" className="danger-card">
      <header className="studio-head"><h2 id="delete-title">Delete project</h2></header>
      <p className="card-copy">
        Removes the project from CloudForge with its runs, files, and deployment records. Your GitHub
        repository isn&apos;t touched. Tear down live deployments first.
      </p>
      <div>
        <button className="button button-danger" type="button" onClick={() => setOpen(true)}>Delete project</button>
      </div>
      <ConfirmDialog
        open={open}
        title={`Delete ${project.name}?`}
        description="This can't be undone. Type the project name to confirm."
        confirmLabel="Delete project"
        busy={remove.isPending}
        onClose={close}
        onConfirm={() => {
          if (typed.trim() === project.name) remove.mutate();
          else setMismatch(true);
        }}
      >
        <label>
          <span>Project name</span>
          <input autoComplete="off" spellCheck={false} value={typed} placeholder={project.name} onChange={(event) => { setTyped(event.target.value); setMismatch(false); }} />
        </label>
        {mismatch ? <p className="inline-error" role="alert">That doesn&apos;t match the project name.</p> : null}
        {remove.isError ? <p className="inline-error" role="alert">{messageOf(remove.error)}</p> : null}
      </ConfirmDialog>
    </Card>
  );
}
