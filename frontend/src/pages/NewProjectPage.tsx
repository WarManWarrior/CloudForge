import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, api } from "../api/client";
import { EgressEditor, parseEgressRows, type EgressRow, type EgressRule } from "../components/EgressEditor";
import { toast } from "../components/toast";
import { Button, Card, PageHeader } from "../components/ui";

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

  return (
    <div className="page-stack narrow-page">
      <PageHeader
        title="Add a project"
        description="CloudForge reads your backend's code and doesn't change it. FastAPI, Flask, and Express get a size for every route."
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

              <EgressEditor rows={egressRows} onChange={setEgressRows} />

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
