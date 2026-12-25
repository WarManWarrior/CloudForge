import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  Clipboard,
  Download,
  ExternalLink,
  FileCode2,
  LockKeyhole,
  ShieldAlert,
  X,
} from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import { ProjectTabs } from "../components/ProjectTabs";
import { toast } from "../components/toast";
import { Button, Card, EmptyState, ErrorState, LoadingState, PageHeader, StatusBadge } from "../components/ui";
import { BackingServiceBadges, TierBadge } from "../components/TierBadge";

const artifactTabs = [
  ["Dockerfile", "Dockerfile"],
  [".dockerignore", ".dockerignore"],
  ["deployment.yaml", "Deployment"],
  ["service.yaml", "Service"],
  ["configmap.yaml", "ConfigMap"],
  ["secret.yaml", "Secret"],
  ["networkpolicy.yaml", "NetworkPolicy"],
  ["ci.yml", "CI workflow"],
  ["startup-diagnostic.txt", "Startup diagnostic"],
  ["phase1-fallback.txt", "Phase 1 fallback"],
] as const;

const artifactGroups = [
  { label: "Infrastructure", prefix: "infra/" },
  { label: "Helm chart", prefix: "deploy/helm/" },
  { label: "Kubernetes (flat)", names: ["deployment.yaml", "service.yaml", "configmap.yaml", "secret.yaml", "networkpolicy.yaml"] },
  { label: "CI/CD", names: ["ci.yml", ".github/workflows/cd.yml"] },
  { label: "Validation", prefix: "validation/" },
] as const;

const tabNames = new Set<string>(artifactTabs.map(([name]) => name));

function groupFor(name: string, path: string): string {
  for (const group of artifactGroups) {
    if ("prefix" in group && group.prefix && path.startsWith(group.prefix)) return group.label;
    if ("names" in group && group.names?.includes(name as never)) return group.label;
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
  });
  const selectedRun = search.get("run") ?? runsQuery.data?.[0]?.id;
  const selectedRunData = runsQuery.data?.find((run) => run.id === selectedRun);
  const artifactQuery = useQuery({
    queryKey: ["artifacts", selectedRun],
    queryFn: () => api.artifacts(selectedRun!),
    enabled: Boolean(selectedRun),
  });
  const [tab, setTab] = useState<string>("Dockerfile");
  const [copied, setCopied] = useState(false);
  const [prOpen, setPrOpen] = useState(false);
  const [pat, setPat] = useState("");
  const [prTitle, setPrTitle] = useState("");
  const [prBody, setPrBody] = useState("");
  const [prResult, setPrResult] = useState<string | null>(null);
  const [prError, setPrError] = useState<string | null>(null);
  const [prBusy, setPrBusy] = useState(false);

  const artifact = useMemo(
    () => artifactQuery.data?.find((item) => item.name === tab),
    [artifactQuery.data, tab],
  );
  const iacValidation = useMemo(
    () => artifactQuery.data?.find((item) => item.name === "iac-validation.json"),
    [artifactQuery.data],
  );
  const groupedArtifacts = useMemo(() => {
    const groups = new Map<string, typeof artifactQuery.data>();
    for (const item of artifactQuery.data ?? []) {
      // Pathless files already in the tab list are reachable there; list the rest here.
      if (!item.path && tabNames.has(item.name)) continue;
      const label = groupFor(item.name, item.path ?? "");
      const existing = groups.get(label) ?? [];
      existing.push(item);
      groups.set(label, existing);
    }
    return groups;
  }, [artifactQuery.data]);
  const safePrResult = useMemo(() => {
    if (!prResult) return null;
    try {
      const url = new URL(prResult);
      return url.protocol === "https:" &&
        url.hostname === "github.com" &&
        url.pathname.startsWith("/")
        ? url.href
        : null;
    } catch {
      return null;
    }
  }, [prResult]);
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
    setPrResult(null);
    const transientPat = pat;
    setPat("");
    setPrBusy(true);
    setPrError(null);
    try {
      const result = await api.createPr(selectedRun!, transientPat, prTitle, prBody);
      setPrResult(result.pr_url);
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
      <PageHeader
        eyebrow={project.name}
        title="Artifact studio"
        description="Review generated deployment files, validation status, and calibration provenance before opening a PR."
        actions={
          <span className="badge-row">
            <TierBadge tier={project.support_tier} />
            <Link className="button button-secondary" to={`/projects/${projectId}/routes`}>
              <FileCode2 size={15} /> Route intelligence
            </Link>
          </span>
        }
      />
      <ProjectTabs projectId={projectId} />
      {selectedRunData?.phase1_fallback && (
        <div className="notice notice-warning" role="status">
          Phase 1 fallback: sandbox boot failed and no calibration was measured.
          Review the redacted startup diagnostic before using these artifacts.
          {selectedRunData.startup_diagnostic && (
            <pre className="code-content"><code>{selectedRunData.startup_diagnostic}</code></pre>
          )}
        </div>
      )}
      {safePrResult && (
        <div className="notice notice-success" role="status">
          Pull request created.{" "}
          <a href={safePrResult} target="_blank" rel="noopener noreferrer">Open on GitHub <ExternalLink size={13} /></a>
        </div>
      )}
      {prError && <div className="notice notice-danger" role="alert">{prError}</div>}
      {!selectedRun ? (
        <Card><EmptyState title="No run artifacts yet" description="Start a pipeline run to produce the initial Docker, CI, and Kubernetes bundle." /></Card>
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
                onChange={(event) => {
                  setSearch({ run: event.target.value });
                  setTab("Dockerfile");
                }}
              >
                {(runsQuery.data ?? []).map((run) => (
                  <option value={run.id} key={run.id}>{run.id.slice(0, 8)} · {run.status}</option>
                ))}
              </select>
            </label>
            <div className="artifact-actions">
              <Button variant="secondary" onClick={() => setPrOpen(true)} disabled={!artifactQuery.data?.length}>
                <ExternalLink size={15} aria-hidden="true" /> Open GitHub PR
              </Button>
            </div>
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
            <span className="provenance-inline">Phase 2 provenance attached to deployment manifest</span>
          </div>
          {groupedArtifacts.size > 0 && (
            <nav className="artifact-tree" aria-label="Generated bundle tree">
              {Array.from(groupedArtifacts.entries()).map(([group, items]) => (
                <div key={group} className="artifact-tree-group">
                  <strong>{group}</strong>
                  {(items ?? []).map((item) => (
                    <button
                      key={`${item.path}-${item.name}`}
                      type="button"
                      className={`artifact-tree-file${tab === item.name ? " artifact-tree-file-active" : ""}`}
                      onClick={() => setTab(item.name)}
                    >
                      {item.path || item.name}
                    </button>
                  ))}
                </div>
              ))}
            </nav>
          )}
          {artifactQuery.data?.find((item) => item.name === "hadolint-warnings.txt") && (
            <div className="notice notice-warning" role="status">
              <strong>Hadolint style warnings (advisory)</strong>
              <p>
                {artifactQuery.data.find((item) => item.name === "hadolint-warnings.txt")?.content}
              </p>
            </div>
          )}
          <div className="artifact-layout">
            <nav className="artifact-tabs" aria-label="Generated artifacts" role="tablist">
              {artifactTabs.map(([name, label]) => {
                const exists = artifactQuery.data?.some((item) => item.name === name);
                return (
                  <button
                    key={name}
                    type="button"
                    role="tab"
                    aria-selected={tab === name}
                    aria-controls="artifact-preview"
                    className={`artifact-tab${tab === name ? " artifact-tab-active" : ""}${!exists ? " artifact-tab-unavailable" : ""}`}
                    onClick={() => setTab(name)}
                  >
                    <span>{label}</span>
                    {!exists && <span className="tab-state">not emitted</span>}
                  </button>
                );
              })}
            </nav>
            <section id="artifact-preview" className="artifact-preview" role="tabpanel" aria-label={`${tab} preview`}>
              <div className="code-toolbar">
                <div><span className="file-dot" aria-hidden="true" /><strong>{tab}</strong></div>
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
                  {tab === "networkpolicy.yaml" && artifactQuery.data?.find((item) => item.name === "networkpolicy-warning.txt") && (
                    <div className="notice notice-warning policy-warning">
                      <ShieldAlert size={16} aria-hidden="true" />
                      <span>
                        {artifactQuery.data.find((item) => item.name === "networkpolicy-warning.txt")?.content}
                      </span>
                    </div>
                  )}
                  <pre className="code-content"><code>{artifact.content}</code></pre>
                </>
              ) : (
                <div className="artifact-unavailable">
                  <ShieldAlert size={20} aria-hidden="true" />
                  <strong>{tab} was not emitted for this run.</strong>
                  {tab === "networkpolicy.yaml" && (
                    <p>The workload policy is added only when its declared policy configuration is available and validated. No sandbox policy is substituted.</p>
                  )}
                  {tab === "secret.yaml" && (
                    <p>Secret values are never populated by CloudForge. Use a secret manager or your approved deployment process.</p>
                  )}
                </div>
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
              <div><p className="eyebrow">One-time credential</p><h2 id="pr-modal-title">Open GitHub PR</h2></div>
              <button className="icon-button" type="button" aria-label="Close dialog" onClick={() => { setPat(""); setPrOpen(false); }}><X size={17} /></button>
            </header>
            <p className="modal-copy">Your GitHub PAT is sent once over HTTPS for this request. It is not stored in CloudForge or the browser.</p>
            <form className="form-stack" onSubmit={submitPr}>
              <label>
                <span>GitHub personal access token</span>
                <input type="password" autoComplete="new-password" value={pat} onChange={(event) => setPat(event.target.value)} required />
              </label>
              <label><span>Pull request title</span><input maxLength={200} value={prTitle} onChange={(event) => setPrTitle(event.target.value)} required /></label>
              <label><span>Description <em>optional</em></span><textarea rows={4} maxLength={10000} value={prBody} onChange={(event) => setPrBody(event.target.value)} /></label>
              <div className="notice notice-neutral"><LockKeyhole size={15} /> The token is cleared from this form after submission.</div>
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
          : "warning";
  return <StatusBadge tone={tone}>{label}: {status}</StatusBadge>;
}
