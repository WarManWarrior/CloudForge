import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { Project } from "../api/types";
import { toast } from "../components/toast";
import { Button, Card, PageHeader } from "../components/ui";

type EgressRule = Project["network_policy_egress_allowlist"][number];
type EgressRow = { id: string; cidr: string; ports: string; protocol: EgressRule["protocol"] };

const emptyEgressRow = (): EgressRow => ({ id: crypto.randomUUID(), cidr: "", ports: "443", protocol: "TCP" });

export function parseEgressRows(rows: EgressRow[]): { rules: EgressRule[]; error?: string } {
  const rules: EgressRule[] = [];
  for (const row of rows) {
    const cidr = row.cidr.trim();
    if (!cidr) continue;
    if (!/^[0-9a-f.:]+\/\d{1,3}$/i.test(cidr)) {
      return { rules: [], error: `"${cidr}" isn't an IP range. Use a form like 203.0.113.0/24.` };
    }
    const ports = row.ports.split(",").map((port) => Number(port.trim()));
    if (ports.some((port) => !Number.isInteger(port) || port < 1 || port > 65535)) {
      return { rules: [], error: `Ports for ${cidr} must be numbers from 1 to 65535, separated by commas.` };
    }
    rules.push({ cidr, ports, protocol: row.protocol });
  }
  return { rules };
}

export function NewProjectPage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [sourceKind, setSourceKind] = useState<"github" | "builtin">("github");
  const [repoUrl, setRepoUrl] = useState("");
  const [projectName, setProjectName] = useState("");
  const [githubPat, setGithubPat] = useState("");
  const [builtinApp, setBuiltinApp] = useState<"fastapi" | "express">("fastapi");
  const [egressRows, setEgressRows] = useState<EgressRow[]>([]);
  const [statelessConfirmed, setStatelessConfirmed] = useState(false);
  const [relaxedSecurity, setRelaxedSecurity] = useState(false);
  const [acknowledgeRelaxed, setAcknowledgeRelaxed] = useState(false);
  const [portOverride, setPortOverride] = useState("");
  const [healthPathOverride, setHealthPathOverride] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const createMutation = useMutation({
    mutationFn: (egressRules: EgressRule[]) =>
      api.createProject({
        ...(sourceKind === "github"
          ? {
              source_kind: "github",
              repo_url: repoUrl.trim(),
              name: projectName.trim() || undefined,
              github_pat: githubPat || undefined,
            }
          : {
              source_kind: "builtin",
              builtin_app: builtinApp,
              name: projectName.trim() || `CloudForge ${builtinApp} benchmark`,
            }),
        network_policy_egress_allowlist: egressRules,
        stateless_confirmed: statelessConfirmed,
        relaxed_security_context: relaxedSecurity,
        acknowledge_relaxed_security: acknowledgeRelaxed,
        port_override: portOverride ? Number(portOverride) : undefined,
        health_path_override: healthPathOverride.trim() || undefined,
      }),
    onSuccess: async (project) => {
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
      toast.success("Project added", { description: project.name });
      navigate(`/projects/${project.id}`);
    },
    onError: (error) => {
      setGithubPat("");
      setFormError(
        error instanceof ApiError ? error.message : "The project couldn't be added. Check the URL and try again.",
      );
    },
  });

  function submitProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const { rules, error } = parseEgressRows(egressRows);
    if (error) {
      setFormError(error);
      return;
    }
    if (healthPathOverride.trim() && !healthPathOverride.trim().startsWith("/")) {
      setFormError("The health check path must start with \"/\".");
      return;
    }
    setFormError(null);
    createMutation.mutate(rules);
  }

  function updateEgress(id: string, patch: Partial<EgressRow>) {
    setEgressRows((rows) => rows.map((row) => (row.id === id ? { ...row, ...patch } : row)));
  }

  return (
    <div className="page-stack narrow-page">
      <PageHeader
        title="Add a project"
        description="CloudForge supports FastAPI, Flask, and Express backends. It reads your code and doesn't change it."
      />
      <Card>
        <form className="form-stack" onSubmit={submitProject}>
          <div className="source-switch" role="group" aria-label="Project source">
            <button
              type="button"
              className={sourceKind === "github" ? "source-option source-option-active" : "source-option"}
              aria-pressed={sourceKind === "github"}
              onClick={() => setSourceKind("github")}
            >
              <strong>GitHub repository</strong>
              <small>Use your own backend</small>
            </button>
            <button
              type="button"
              className={sourceKind === "builtin" ? "source-option source-option-active" : "source-option"}
              aria-pressed={sourceKind === "builtin"}
              onClick={() => setSourceKind("builtin")}
            >
              <strong>Sample app</strong>
              <small>Try CloudForge first</small>
            </button>
          </div>

          {sourceKind === "github" ? (
            <>
              <label>
                <span>Repository URL</span>
                <input
                  name="repo_url"
                  type="url"
                  inputMode="url"
                  autoComplete="url"
                  spellCheck={false}
                  placeholder="https://github.com/acme/api"
                  value={repoUrl}
                  onChange={(event) => setRepoUrl(event.target.value)}
                  pattern="https://github\.com/[^\/]+/[^\/?#]+/?(\.git)?"
                  title="https://github.com/owner/repository"
                  required
                />
              </label>
              <label>
                <span>GitHub access token <em>only for a private repository</em></span>
                <input
                  name="github_pat"
                  type="password"
                  autoComplete="off"
                  value={githubPat}
                  onChange={(event) => setGithubPat(event.target.value)}
                />
                <small>Used once to read the repository. CloudForge doesn&apos;t save it.</small>
              </label>
            </>
          ) : (
            <label>
              <span>Sample app</span>
              <select
                value={builtinApp}
                onChange={(event) => setBuiltinApp(event.target.value as "fastapi" | "express")}
              >
                <option value="fastapi">FastAPI (Python)</option>
                <option value="express">Express (Node.js)</option>
              </select>
            </label>
          )}
          <label>
            <span>Project name <em>optional</em></span>
            <input
              name="project_name"
              autoComplete="off"
              maxLength={100}
              value={projectName}
              onChange={(event) => setProjectName(event.target.value)}
              placeholder="Payments API"
            />
          </label>

          <details className="advanced">
            <summary>Advanced options <span>Port, health check, network, security</span></summary>
            <div className="advanced-body">
              <div className="form-grid">
                <label>
                  <span>Port</span>
                  <input
                    name="port"
                    type="number"
                    min={1}
                    max={65535}
                    value={portOverride}
                    onChange={(event) => setPortOverride(event.target.value)}
                    placeholder="Detected from your code"
                  />
                </label>
                <label>
                  <span>Health check path</span>
                  <input
                    name="health_path"
                    autoComplete="off"
                    spellCheck={false}
                    value={healthPathOverride}
                    onChange={(event) => setHealthPathOverride(event.target.value)}
                    placeholder="Detected from your code"
                  />
                </label>
              </div>

              <fieldset>
                <legend>Allowed outbound connections</legend>
                <p>
                  The generated Kubernetes network policy blocks everything except DNS and the same namespace.
                  Add the IP ranges your backend needs to reach. Domain names aren&apos;t supported.
                </p>
                <div className="egress-rows">
                  {egressRows.map((row) => (
                    <div className="egress-row" key={row.id}>
                      <label>
                        <span>IP range</span>
                        <input
                          value={row.cidr}
                          spellCheck={false}
                          autoComplete="off"
                          placeholder="203.0.113.0/24"
                          onChange={(event) => updateEgress(row.id, { cidr: event.target.value })}
                        />
                      </label>
                      <label>
                        <span>Ports</span>
                        <input
                          value={row.ports}
                          autoComplete="off"
                          placeholder="443, 5432"
                          onChange={(event) => updateEgress(row.id, { ports: event.target.value })}
                        />
                      </label>
                      <label>
                        <span>Protocol</span>
                        <select
                          value={row.protocol}
                          onChange={(event) => updateEgress(row.id, { protocol: event.target.value as EgressRow["protocol"] })}
                        >
                          <option>TCP</option>
                          <option>UDP</option>
                        </select>
                      </label>
                      <button
                        className="icon-button"
                        type="button"
                        aria-label={`Remove rule ${row.cidr || "without an IP range"}`}
                        onClick={() => setEgressRows((rows) => rows.filter((item) => item.id !== row.id))}
                      >
                        <Trash2 size={16} aria-hidden="true" />
                      </button>
                    </div>
                  ))}
                  <div>
                    <Button
                      type="button"
                      variant="secondary"
                      className="button-small"
                      disabled={egressRows.length >= 64}
                      onClick={() => setEgressRows((rows) => [...rows, emptyEgressRow()])}
                    >
                      <Plus size={14} aria-hidden="true" /> Add IP range
                    </Button>
                  </div>
                </div>
              </fieldset>

              <label className="checkbox-field">
                <input
                  type="checkbox"
                  checked={statelessConfirmed}
                  onChange={(event) => setStatelessConfirmed(event.target.checked)}
                />
                <span>My app keeps no data in memory or on disk, so it can run as more than one copy</span>
              </label>
              <label className="checkbox-field">
                <input
                  type="checkbox"
                  checked={relaxedSecurity}
                  onChange={(event) => {
                    setRelaxedSecurity(event.target.checked);
                    if (!event.target.checked) setAcknowledgeRelaxed(false);
                  }}
                />
                <span>My app must run as root or write to its own image</span>
              </label>
              {relaxedSecurity && (
                <label className="checkbox-field">
                  <input
                    type="checkbox"
                    checked={acknowledgeRelaxed}
                    onChange={(event) => setAcknowledgeRelaxed(event.target.checked)}
                    required
                  />
                  <span>I understand this turns off two security protections, and the project will show a warning</span>
                </label>
              )}
            </div>
          </details>

          {formError && <p className="inline-error" role="alert">{formError}</p>}
          <div className="form-footer">
            <Link className="button button-ghost" to="/projects">Cancel</Link>
            <Button type="submit" disabled={createMutation.isPending}>
              {createMutation.isPending ? "Reading repository…" : "Add project"}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
