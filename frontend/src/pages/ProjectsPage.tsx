import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, ArrowRight, Box, Clock3, Plus, Server, Sparkles } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { ApiError, api } from "../api/client";
import type { Project } from "../api/types";
import { Button, Card, EmptyState, ErrorState, LoadingState, PageHeader, StatusBadge } from "../components/ui";
import { RunProgress } from "../components/RunProgress";
import { BackingServiceBadges, TierBadge } from "../components/TierBadge";
import { getStressProjects, StressDataSwitch, type StressMode } from "../dev/StressData";

const egressRuleSchema = z.object({
  cidr: z.string().min(1),
  ports: z.array(z.number().int().min(1).max(65535)).min(1).max(32),
  protocol: z.enum(["TCP", "UDP"]).default("TCP"),
});
const egressListSchema = z.array(egressRuleSchema).max(64);

export function ProjectsPage() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const projectsQuery = useQuery({ queryKey: ["projects"], queryFn: api.projects });
  const [sourceKind, setSourceKind] = useState<"github" | "builtin">("github");
  const [repoUrl, setRepoUrl] = useState("");
  const [projectName, setProjectName] = useState("");
  const [githubPat, setGithubPat] = useState("");
  const [builtinApp, setBuiltinApp] = useState<"fastapi" | "express">("fastapi");
  const [egressText, setEgressText] = useState("[]");
  const [statelessConfirmed, setStatelessConfirmed] = useState(false);
  const [relaxedSecurity, setRelaxedSecurity] = useState(false);
  const [acknowledgeRelaxed, setAcknowledgeRelaxed] = useState(false);
  const [portOverride, setPortOverride] = useState("");
  const [healthPathOverride, setHealthPathOverride] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [activeRun, setActiveRun] = useState<string | null>(null);

  const createMutation = useMutation({
    mutationFn: (networkPolicyEgressAllowlist: z.infer<typeof egressListSchema>) =>
      api.createProject(
        sourceKind === "github"
          ? {
              source_kind: "github",
              repo_url: repoUrl.trim(),
              name: projectName.trim() || undefined,
              github_pat: githubPat || undefined,
              network_policy_egress_allowlist: networkPolicyEgressAllowlist,
              stateless_confirmed: statelessConfirmed,
              relaxed_security_context: relaxedSecurity,
              acknowledge_relaxed_security: acknowledgeRelaxed,
              port_override: portOverride ? Number(portOverride) : undefined,
              health_path_override: healthPathOverride.trim() || undefined,
            }
          : {
              source_kind: "builtin",
              builtin_app: builtinApp,
              name: projectName.trim() || `CloudForge ${builtinApp} benchmark`,
              network_policy_egress_allowlist: networkPolicyEgressAllowlist,
              stateless_confirmed: statelessConfirmed,
              relaxed_security_context: relaxedSecurity,
              acknowledge_relaxed_security: acknowledgeRelaxed,
              port_override: portOverride ? Number(portOverride) : undefined,
              health_path_override: healthPathOverride.trim() || undefined,
            },
      ),
    onSuccess: async () => {
      setRepoUrl("");
      setGithubPat("");
      setProjectName("");
      setEgressText("[]");
      setStatelessConfirmed(false);
      setRelaxedSecurity(false);
      setAcknowledgeRelaxed(false);
      setPortOverride("");
      setHealthPathOverride("");
      setFormError(null);
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (error) => {
      setGithubPat("");
      setFormError(
        error instanceof ApiError
          ? error.message
          : "Project onboarding failed. Check the URL and retry.",
      );
    },
  });

  const runMutation = useMutation({
    mutationFn: api.startRun,
    onSuccess: async (run) => {
      setActiveRun(run.id);
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });

  function submitProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      const parsed = JSON.parse(egressText) as unknown;
      const validated = egressListSchema.parse(parsed);
      setFormError(null);
      createMutation.mutate(validated);
    } catch (error) {
      setFormError(
        error instanceof Error
          ? `Egress allowlist must be a JSON array of CIDR/port rules: ${error.message}`
          : "Invalid egress allowlist JSON.",
      );
    }
  }

  if (projectsQuery.isLoading) return <LoadingState label="Loading projects" />;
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
  const pageSize = 12;
  const pageCount = Math.max(1, Math.ceil(displayedProjects.length / pageSize));
  const pageProjects = displayedProjects.slice((page - 1) * pageSize, page * pageSize);

  function chooseStressMode(mode: StressMode) {
    const next = new URLSearchParams(searchParams);
    if (mode === "demo") next.delete("data");
    else next.set("data", mode);
    setSearchParams(next, { replace: true });
    setPage(1);
  }

  return (
    <div className="page-stack">
      <PageHeader
        eyebrow="Workspace"
        title="Projects"
        description="Onboard a supported backend, follow its pipeline, and keep every artifact tied to its evidence."
        actions={
          <a className="button button-secondary" href="#new-project">
            <Plus size={16} aria-hidden="true" /> Add project
          </a>
        }
      />

      <section className="project-summary-grid" aria-label="Workspace summary">
        <SummaryCard icon={<Box size={17} />} label="Projects" value={displayedProjects.length.toLocaleString()} note="Owner-scoped workspaces" />
        <SummaryCard icon={<Activity size={17} />} label="Supported backends" value="3" note="FastAPI · Flask · Express" />
        <SummaryCard icon={<Clock3 size={17} />} label="Latest evidence" value="Gate A–D" note="Source labels preserved" />
      </section>

      {activeRun && <RunProgress runId={activeRun} />}

      <section className="section-block">
        <div className="section-heading">
          <div>
            <p className="eyebrow">Your workspace</p>
            <h2>Recent projects</h2>
          </div>
          <span className="count-label">{displayedProjects.length} {displayedProjects.length === 1 ? "project" : "projects"}</span>
        </div>
        {displayedProjects.length === 0 ? (
          <Card>
            <EmptyState
              title="Your first project starts here"
              description="Connect a GitHub backend or launch a built-in benchmark to explore the pipeline safely."
              action={<a href="#new-project" className="text-link">Start onboarding <ArrowRight size={15} aria-hidden="true" /></a>}
            />
          </Card>
        ) : (
          <div className="project-grid">
            {pageProjects.map((project) => (
              <ProjectCard
                key={project.id}
                project={project}
                onRun={() => runMutation.mutate(project.id)}
                runPending={runMutation.isPending}
              />
            ))}
          </div>
        )}
        {displayedProjects.length > pageSize && (
          <div className="pagination-bar">
            <span>Showing {((page - 1) * pageSize) + 1}–{Math.min(page * pageSize, displayedProjects.length)} of {displayedProjects.length}</span>
            <div>
              <Button variant="secondary" className="button-small" disabled={page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))}>Previous</Button>
              <Button variant="secondary" className="button-small" disabled={page >= pageCount} onClick={() => setPage((value) => Math.min(pageCount, value + 1))}>Next</Button>
            </div>
          </div>
        )}
      </section>

      <section className="section-block" id="new-project">
        <div className="section-heading">
          <div>
            <p className="eyebrow">Guided onboarding</p>
            <h2>Add a backend project</h2>
          </div>
          <span className="step-count">01 <span>—</span> 02</span>
        </div>
        <Card className="onboarding-card">
          <div className="source-switch" role="group" aria-label="Project source">
            <button
              type="button"
              className={sourceKind === "github" ? "source-option source-option-active" : "source-option"}
              aria-pressed={sourceKind === "github"}
              onClick={() => setSourceKind("github")}
            >
              <span className="source-symbol" aria-hidden="true">GH</span>
              GitHub repository
            </button>
            <button
              type="button"
              className={sourceKind === "builtin" ? "source-option source-option-active" : "source-option"}
              aria-pressed={sourceKind === "builtin"}
              onClick={() => setSourceKind("builtin")}
            >
              <Sparkles size={16} aria-hidden="true" />
              Built-in benchmark
            </button>
          </div>
          <form className="onboarding-form" onSubmit={submitProject}>
            <div className="onboarding-fields">
              {sourceKind === "github" ? (
                <>
                  <label className="field-wide">
                    <span>Public GitHub URL</span>
                    <input
                      type="url"
                      inputMode="url"
                      autoComplete="url"
                      placeholder="https://github.com/acme/api"
                      value={repoUrl}
                      onChange={(event) => setRepoUrl(event.target.value)}
                      pattern="https://github\.com/[^/]+/[^/?#]+/?(\.git)?"
                      required
                    />
                    <small>Only https://github.com/&lt;owner&gt;/&lt;repo&gt; is accepted.</small>
                  </label>
                  <label>
                    <span>Private repository PAT <em>optional</em></span>
                    <input
                      type="password"
                      autoComplete="off"
                      value={githubPat}
                      onChange={(event) => setGithubPat(event.target.value)}
                      placeholder="Used once for this request"
                    />
                    <small>Held in memory only; never saved in browser storage.</small>
                  </label>
                </>
              ) : (
                <label className="field-wide">
                  <span>Benchmark application</span>
                  <select
                    value={builtinApp}
                    onChange={(event) => setBuiltinApp(event.target.value as "fastapi" | "express")}
                  >
                    <option value="fastapi">FastAPI · Python</option>
                    <option value="express">Express · Node.js</option>
                  </select>
                  <small>Uses the bundled 4-route benchmark; no GitHub credentials required.</small>
                </label>
              )}
              <label>
                <span>Display name <em>optional</em></span>
                <input
                  maxLength={100}
                  value={projectName}
                  onChange={(event) => setProjectName(event.target.value)}
                  placeholder="Payments API"
                />
              </label>
              <label className="field-wide checkbox-field">
                <input
                  type="checkbox"
                  checked={statelessConfirmed}
                  onChange={(event) => setStatelessConfirmed(event.target.checked)}
                />
                <span>
                  I confirm this Tier 2 workload is stateless (allows more than `n_max=1`)
                </span>
              </label>
              <label className="field-wide checkbox-field">
                <input
                  type="checkbox"
                  checked={relaxedSecurity}
                  onChange={(event) => {
                    setRelaxedSecurity(event.target.checked);
                    if (!event.target.checked) setAcknowledgeRelaxed(false);
                  }}
                />
                <span>Use an explicitly relaxed security context (root/writable image)</span>
              </label>
              {relaxedSecurity && (
                <label className="field-wide checkbox-field">
                  <input
                    type="checkbox"
                    checked={acknowledgeRelaxed}
                    onChange={(event) => setAcknowledgeRelaxed(event.target.checked)}
                    required
                  />
                  <span>
                    I understand this disables non-root/read-only hardening and is shown as a warning badge
                  </span>
                </label>
              )}
              <label>
                <span>Port override <em>optional</em></span>
                <input
                  type="number"
                  min={1}
                  max={65535}
                  value={portOverride}
                  onChange={(event) => setPortOverride(event.target.value)}
                  placeholder="Auto-detected"
                />
              </label>
              <label>
                <span>Health path override <em>optional</em></span>
                <input
                  value={healthPathOverride}
                  onChange={(event) => setHealthPathOverride(event.target.value)}
                  placeholder="/healthz"
                />
              </label>
            </div>
            {sourceKind === "github" && (
              <div className="compatibility-callout">
                <Server size={17} aria-hidden="true" />
                <p>
                  CloudForge analyzes FastAPI, Flask, and Express API tiers. Monorepos with multiple backends
                  will ask you to choose a target; unsupported apps such as a pure React SPA receive a compatibility report.
                </p>
              </div>
            )}
            <details className="egress-details">
              <summary>Network egress allowlist <span>Optional · default-deny outside DNS and same namespace</span></summary>
              <label>
                <span>Reviewed CIDR and port rules</span>
                <textarea
                  rows={3}
                  spellCheck={false}
                  value={egressText}
                  onChange={(event) => setEgressText(event.target.value)}
                  aria-describedby="egress-policy-help"
                />
                <small id="egress-policy-help">
                  Example: [{"{\"cidr\":\"203.0.113.0/24\",\"ports\":[443],\"protocol\":\"TCP\"}"}].
                  Kubernetes NetworkPolicy supports IP/CIDR rules, not FQDN allowlists.
                </small>
              </label>
            </details>
            {formError && <p className="inline-error" role="alert">{formError}</p>}
            <div className="form-footer">
              <p>GitHub URLs are validated server-side before repository access.</p>
              <Button
                type="submit"
                disabled={
                  createMutation.isPending ||
                  (sourceKind === "github" && !repoUrl.trim())
                }
              >
                {createMutation.isPending ? "Adding project…" : "Continue"}
                {!createMutation.isPending && <ArrowRight size={16} aria-hidden="true" />}
              </Button>
            </div>
          </form>
        </Card>
      </section>
      {import.meta.env.DEV && (
        <StressDataSwitch value={stressMode} onChange={chooseStressMode} />
      )}
    </div>
  );
}

function SummaryCard({
  icon,
  label,
  value,
  note,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  note: string;
}) {
  return (
    <Card className="summary-card">
      <span className="summary-icon">{icon}</span>
      <p>{label}</p>
      <strong>{value}</strong>
      <small>{note}</small>
    </Card>
  );
}

function ProjectCard({
  project,
  onRun,
  runPending,
}: {
  project: Project;
  onRun: () => void;
  runPending: boolean;
}) {
  const framework = project.framework ?? "Needs selection";
  const statusTone =
    project.status === "ready" ? "success" : project.status === "unsupported" ? "warning" : "neutral";
  return (
    <Card className="project-card">
      <div className="project-card-head">
        <span className="framework-mark" aria-hidden="true">
          {framework.toLowerCase().includes("express") ? "EX" : framework.toLowerCase().includes("flask") ? "FL" : "PY"}
        </span>
        <span className="badge-row">
          <TierBadge tier={project.support_tier} />
          <StatusBadge tone={statusTone}>{project.status.replaceAll("_", " ")}</StatusBadge>
        </span>
      </div>
      <h3>{project.name}</h3>
      <p className="project-repo" title={project.repo_url}>{project.repo_url}</p>
      {(project.support_diagnostics?.diagnostic_message || project.compatibility?.reason) && (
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
      <div className="project-card-meta">
        <span>{framework}</span>
        <span>{new Date(project.updated_at).toLocaleDateString()}</span>
      </div>
      <div className="project-card-actions">
        <Link className="button button-secondary button-small" to={`/projects/${project.id}/routes`}>
          Explore <ArrowRight size={14} aria-hidden="true" />
        </Link>
        <Button
          variant="ghost"
          className="button-small"
          onClick={onRun}
          disabled={project.status !== "ready" || runPending}
        >
          Start run
        </Button>
      </div>
    </Card>
  );
}
