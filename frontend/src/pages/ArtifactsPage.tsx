import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  Clipboard,
  Download,
  LockKeyhole,
  ShieldAlert,
  X,
} from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { PipelineRun } from "../api/types";
import { NextStepBar, usePullRequest } from "../components/NextSteps";
import { ProjectTabs } from "../components/ProjectTabs";
import { PullRequestCard } from "../components/PullRequestCard";
import { toast } from "../components/toast";
import { Button, Card, EmptyState, ErrorState, LoadingState, PageHeader, StatusBadge } from "../components/ui";
import { BackingServiceBadges, TierBadge } from "../components/TierBadge";

const artifactGroups = [
  { label: "Container", names: ["Dockerfile", ".dockerignore"] },
  { label: "Terraform", prefix: "infra/" },
  { label: "Helm chart", prefix: "deploy/helm/" },
  { label: "Kubernetes", names: ["deployment.yaml", "service.yaml", "configmap.yaml", "secret.yaml", "networkpolicy.yaml"] },
  { label: "CI/CD", prefix: ".github/", names: ["ci.yml"] },
  { label: "Validation", prefix: "validation/" },
  { label: "Other", names: [] },
] as const;

/** Files people look for that some runs leave out, with the reason. */
const optionalFiles = [
  { name: "networkpolicy.yaml", reason: "a network policy is added only when its configuration is available and valid" },
  { name: "secret.yaml", reason: "CloudForge never fills in secret values, so use a secret manager" },
] as const;

const runIsActive = (run: PipelineRun) => !["completed", "failed"].includes(run.status);

function groupFor(name: string, path: string): string {
  for (const group of artifactGroups) {
    if ("prefix" in group && path.startsWith(group.prefix)) return group.label;
    if ("names" in group && (!path || path === name) && group.names.some((item) => item === name)) return group.label;
  }
  return "Other";
}

export function ArtifactsPage() {
  const { projectId = "" } = useParams();
  const [search, setSearch] = useSearchParams();
  const queryClient = useQueryClient();
  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api.project(projectId),
    enabled: Boolean(projectId),
  });
  const runsQuery = useQuery({
    queryKey: ["project-runs", projectId],
    queryFn: () => api.projectRuns(projectId),
    enabled: Boolean(projectId),
    refetchInterval: (query) => (query.state.data?.some(runIsActive) ? 2500 : false),
  });
  const selectedRun = search.get("run") ?? runsQuery.data?.[0]?.id;
  const selectedRunData = runsQuery.data?.find((run) => run.id === selectedRun);
  const artifactQuery = useQuery({
    // The status is in the key so a run that finishes loads its files.
    queryKey: ["artifacts", selectedRun, selectedRunData?.status],
    queryFn: () => api.artifacts(selectedRun!),
    enabled: Boolean(selectedRun),
  });
  const pullRequest = usePullRequest(selectedRun, selectedRunData?.status === "completed").data;
  const [copied, setCopied] = useState(false);
  const [prOpen, setPrOpen] = useState(false);
  const [pat, setPat] = useState("");
  const [prTitle, setPrTitle] = useState("Add CloudForge deployment files");
  const [prBody, setPrBody] = useState("");
  const [prError, setPrError] = useState<string | null>(null);
  const [prBusy, setPrBusy] = useState(false);

  const files = artifactQuery.data ?? [];
  const artifact =
    files.find((item) => (item.path || item.name) === search.get("file")) ??
    files.find((item) => item.name === "Dockerfile") ??
    files[0];
  const iacValidation = useMemo(
    () => artifactQuery.data?.find((item) => item.name === "iac-validation.json"),
    [artifactQuery.data],
  );
  const groups = artifactGroups
    .map(({ label }) => ({
      label,
      items: files.filter((item) => groupFor(item.name, item.path ?? "") === label),
    }))
    .filter((group) => group.items.length > 0);
  const missingFiles = optionalFiles.filter(({ name }) => !files.some((item) => item.name === name));
  if (projectQuery.isLoading || runsQuery.isLoading) return <LoadingState />;
  if (projectQuery.isError) return <ErrorState error={projectQuery.error} />;
  if (runsQuery.isError) return <ErrorState error={runsQuery.error} />;
  const project = projectQuery.data!;

  async function copyArtifact() {
    if (!artifact) return;
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error("clipboard unavailable");
      }
      await navigator.clipboard.writeText(artifact.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1200);
    } catch {
      toast.error("Clipboard access was blocked by the browser");
    }
  }

  function downloadArtifact() {
    if (!artifact) return;
    const blob = new Blob([artifact.content], { type: artifact.media_type });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = artifact.name;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  async function submitPr(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const transientPat = pat;
    setPat("");
    setPrBusy(true);
    setPrError(null);
    try {
      const result = await api.createPr(selectedRun!, transientPat, prTitle, prBody);
      queryClient.setQueryData(["pull-request", selectedRun], result.pull_request);
      toast.success("Pull request created", { description: "Review and merge it on GitHub to add the files to your repository." });
      setPrOpen(false);
      await queryClient.invalidateQueries({ queryKey: ["run", selectedRun] });
    } catch (error) {
      setPrError(error instanceof ApiError ? error.message : "Pull request creation failed.");
    } finally {
      setPrBusy(false);
    }
  }

  return (
    <div className="page-stack">
      <ProjectTabs projectId={projectId} name={project.name} />
      <PageHeader
        title="Artifacts"
        context={project.name}
        description="The files CloudForge wrote for this project. Review them here, then open a pull request."
        actions={
          pullRequest?.state === "open" ? null : <Button onClick={() => { setPrError(null); setPrOpen(true); }} disabled={!files.length}>Open GitHub PR</Button>
        }
      />
      <NextStepBar project={project} here={`/projects/${encodeURIComponent(projectId)}/artifacts`} />
      {selectedRun && files.length ? <PullRequestCard key={selectedRun} runId={selectedRun} /> : null}
      {selectedRunData?.phase1_fallback && (
        <div className="notice notice-warning" role="status">
          Phase 1 fallback: sandbox boot failed and no calibration was measured.
          Review the redacted startup diagnostic before using these artifacts.
          {selectedRunData.startup_diagnostic && (
            <pre className="code-content"><code>{selectedRunData.startup_diagnostic}</code></pre>
          )}
        </div>
      )}
      {!selectedRun ? (
        <Card><EmptyState title="No files yet" description="Run the pipeline and CloudForge writes the Docker, CI, Terraform and Kubernetes files here." /></Card>
      ) : selectedRunData && runIsActive(selectedRunData) ? (
        <Card><EmptyState title="The pipeline is still running" description="The files appear here when it finishes. This page updates by itself." /></Card>
      ) : artifactQuery.isLoading ? (
        <LoadingState label="Loading generated artifacts" />
      ) : artifactQuery.isError ? (
        <ErrorState error={artifactQuery.error} />
      ) : (
        <Card className="artifact-studio">
          <div className="artifact-toolbar">
            <div className="badge-row">
              <TierBadge tier={project.support_tier} />
              {project.relaxed_security_context && (
                <StatusBadge tone="danger">Relaxed security context</StatusBadge>
              )}
              <BackingServiceBadges
                services={
                  project.support_diagnostics?.backing_services ??
                  project.compatibility?.backing_services
                }
              />
            </div>
            <label className="run-select">
              <span>Pipeline run</span>
              <select
                value={selectedRun}
                onChange={(event) => setSearch({ run: event.target.value })}
              >
                {(runsQuery.data ?? []).map((run) => (
                  <option value={run.id} key={run.id}>{new Date(run.created_at).toLocaleString()} · {run.status}</option>
                ))}
              </select>
            </label>
          </div>
          <div className="artifact-validation-row">
            <ValidatorBadge label="Hadolint" status={artifactQuery.data?.[0]?.validator_status?.hadolint ?? "skipped"} />
            <ValidatorBadge label="Kubeconform" status={artifactQuery.data?.[0]?.validator_status?.kubeconform ?? "skipped"} />
            {iacValidation && (
              <>
                <ValidatorBadge label="Terraform" status={(iacValidation.validator_status?.terraform_validate ?? "skipped") as "passed" | "failed" | "skipped" | "unavailable" | "warned"} />
                <ValidatorBadge label="TFLint" status={(iacValidation.validator_status?.tflint ?? "skipped") as "passed" | "failed" | "skipped" | "unavailable" | "warned"} />
                <ValidatorBadge label="Checkov" status={(iacValidation.validator_status?.checkov ?? "skipped") as "passed" | "failed" | "skipped" | "unavailable" | "warned"} />
                <ValidatorBadge label="Helm" status={(iacValidation.validator_status?.helm_lint ?? "skipped") as "passed" | "failed" | "skipped" | "unavailable" | "warned"} />
              </>
            )}
          </div>
          {artifactQuery.data?.find((item) => item.name === "hadolint-warnings.txt") && (
            <div className="notice notice-warning" role="status">
              <strong>Hadolint style warnings (advisory)</strong>
              <p>
                {artifactQuery.data.find((item) => item.name === "hadolint-warnings.txt")?.content}
              </p>
            </div>
          )}
          <div className="artifact-layout">
            <nav className="artifact-files" aria-label="Generated files">
              {groups.map(({ label, items }) => (
                <details key={label} open={items.length <= 12 || items.some((item) => item === artifact) || undefined}>
                  <summary>{label} <span>{items.length}</span></summary>
                  {items.map((item) => {
                    const file = item.path || item.name;
                    return (
                      <button
                        key={file}
                        type="button"
                        aria-current={item === artifact ? "true" : undefined}
                        className={`artifact-file${item === artifact ? " artifact-file-active" : ""}`}
                        onClick={() => setSearch({ run: selectedRun, file }, { replace: true })}
                      >
                        {file}
                      </button>
                    );
                  })}
                </details>
              ))}
              {missingFiles.map(({ name, reason }) => (
                <p className="artifact-missing" key={name}><code>{name}</code> isn&apos;t in this run: {reason}.</p>
              ))}
            </nav>
            <section className="artifact-preview" aria-label="File preview">
              <div className="code-toolbar">
                <h2>{artifact?.path || artifact?.name || "No file selected"}</h2>
                <div className="code-actions">
                  <Button variant="ghost" className="button-small" onClick={() => void copyArtifact()} disabled={!artifact}>
                    {copied ? <Check size={14} /> : <Clipboard size={14} />}
                    {copied ? "Copied" : "Copy"}
                  </Button>
                  <Button variant="ghost" className="button-small" onClick={downloadArtifact} disabled={!artifact}>
                    <Download size={14} /> Download
                  </Button>
                </div>
              </div>
              {artifact ? (
                <>
                  {artifact.name === "networkpolicy.yaml" && artifactQuery.data?.find((item) => item.name === "networkpolicy-warning.txt") && (
                    <div className="notice notice-warning">
                      <ShieldAlert size={16} aria-hidden="true" />
                      <span>
                        {artifactQuery.data.find((item) => item.name === "networkpolicy-warning.txt")?.content}
                      </span>
                    </div>
                  )}
                  <pre className="code-content"><code>{artifact.content}</code></pre>
                </>
              ) : (
                <div className="artifact-unavailable"><p>This run didn&apos;t produce any files.</p></div>
              )}
              {artifact && (
                <p className="artifact-hash">SHA-256 · <code>{artifact.sha256}</code></p>
              )}
            </section>
          </div>
        </Card>
      )}
      {prOpen && selectedRun && (
        <div className="modal-backdrop" role="presentation" onMouseDown={(event) => {
          if (event.target === event.currentTarget) {
            setPat("");
            setPrOpen(false);
          }
        }}>
          <section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="pr-modal-title">
            <header className="modal-header">
              <h2 id="pr-modal-title">Open GitHub PR</h2>
              <button className="icon-button" type="button" aria-label="Close dialog" onClick={() => { setPat(""); setPrOpen(false); }}><X size={17} /></button>
            </header>
            <p className="modal-copy">
              CloudForge needs a GitHub token to open the pull request.{" "}
              <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener noreferrer">Create one on GitHub</a>{" "}
              for this repository, with read and write access to Contents, Pull requests and Workflows.
            </p>
            <form className="form-stack" onSubmit={submitPr}>
              <label>
                <span>GitHub personal access token</span>
                <input type="password" autoComplete="new-password" value={pat} onChange={(event) => setPat(event.target.value)} required />
              </label>
              <label><span>Pull request title</span><input maxLength={200} value={prTitle} onChange={(event) => setPrTitle(event.target.value)} required /></label>
              <label><span>Description <em>optional</em></span><textarea rows={4} maxLength={10000} value={prBody} onChange={(event) => setPrBody(event.target.value)} /></label>
              <div className="notice notice-neutral"><LockKeyhole size={15} /> The token is used once for this request. CloudForge doesn't save it.</div>
              {prError && <div className="notice notice-danger" role="alert">{prError}</div>}
              <Button type="submit" disabled={prBusy || !pat}> {prBusy ? "Creating PR…" : "Create pull request"} </Button>
            </form>
          </section>
        </div>
      )}
    </div>
  );
}

function ValidatorBadge({
  label,
  status,
}: {
  label: string;
  status: "passed" | "failed" | "skipped" | "unavailable" | "warned";
}) {
  const tone =
    status === "passed"
      ? "success"
      : status === "failed"
        ? "danger"
        : status === "warned"
          ? "warning"
          : "neutral";
  return <StatusBadge tone={tone}>{label}: {status}</StatusBadge>;
}
