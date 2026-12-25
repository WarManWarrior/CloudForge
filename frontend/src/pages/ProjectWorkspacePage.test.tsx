import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Deployment, PipelineRun, Project } from "../api/types";
import { ProjectWorkspacePage } from "./ProjectWorkspacePage";
import { installFetch, jsonResponse, renderWithApp } from "../test/helpers";

const project: Project = {
  id: "p-1",
  name: "Ledger API",
  repo_url: "https://github.com/acme/ledger-api",
  source_kind: "github",
  framework: "fastapi",
  status: "ready",
  support_tier: "tier1_native",
  compatibility: {
    supported: true,
    framework: "fastapi",
    candidates: [],
    needs_selection: false,
    reason: null,
  },
  network_policy_egress_allowlist: [],
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-02T10:00:00Z",
};

const run: PipelineRun = {
  id: "run-12345678",
  project_id: project.id,
  status: "completed",
  stage: "stage2_phase2",
  execution_mode: "calibrated_simulation",
  metric_source: "simulated_samples",
  created_at: "2026-12-02T10:00:00Z",
  updated_at: "2026-12-02T10:01:00Z",
};

function deployment(status: Deployment["status"]): Deployment {
  return {
    id: `deploy-${status}`,
    project_id: project.id,
    aws_account_id: "aws-1",
    mode: status === "live" ? "live" : "dry_run",
    status,
    region: "ap-southeast-2",
    cpu: 256,
    memory: 512,
    desired_count: 1,
    container_port: 8000,
    health_check_path: "/health",
    env_vars: {},
    autoscaling_enabled: true,
    min_tasks: 1,
    max_tasks: 4,
    plan_summary: {},
    outputs: {},
    logs: [],
    error_message: null,
    last_event: "",
    created_at: "2026-12-02T10:00:00Z",
    updated_at: "2026-12-02T10:00:00Z",
  };
}

function routes(fetchHandler: (input: RequestInfo | URL, init?: RequestInit) => Response | Promise<Response> = async (input) => {
  const path = String(input);
  if (path === "/api/projects/p-1") return jsonResponse(project);
  if (path === "/api/projects/p-1/runs") return jsonResponse([run]);
  if (path === "/api/projects/p-1/deployments") return jsonResponse([]);
  if (path === "/api/aws/accounts") return jsonResponse([]);
  return jsonResponse({ detail: "Not found" }, 404);
}) {
  const fetchMock = installFetch(fetchHandler);
  const MockEventSource = class {
    addEventListener() {}
    close() {}
    onerror: (() => void) | null = null;
  };
  vi.stubGlobal("EventSource", MockEventSource);
  renderWithApp(<ProjectWorkspacePage />, {
    route: `/projects/${project.id}`,
    routePattern: "/projects/:projectId",
  });
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

describe("Project workspace overview", () => {
  it("shows project signals and navigates to all project views", async () => {
    routes();
    expect(await screen.findByRole("heading", { name: "Ledger API" })).toBeInTheDocument();
    expect(screen.getByText("Not deployed")).toBeInTheDocument();
    expect(screen.getByLabelText("Project summary")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Deploy to AWS/i }).some((link) =>
      link.getAttribute("href") === `/projects/${project.id}/deploy`,
    )).toBe(true);
    expect(screen.getAllByRole("link", { name: /Route intelligence/i }).some((link) =>
      link.getAttribute("href") === `/projects/${project.id}/routes`,
    )).toBe(true);
    expect(screen.getAllByRole("link", { name: /Artifacts/i }).some((link) =>
      link.getAttribute("href") === `/projects/${project.id}/artifacts`,
    )).toBe(true);
    expect(screen.getByRole("link", { name: "Overview" })).toHaveAttribute("aria-current", "page");
  });

  it("starts a pipeline and renders its run status", async () => {
    const fetchMock = routes(async (input, init) => {
      const path = String(input);
      if (path === `/api/projects/${project.id}`) return jsonResponse(project);
      if (path === `/api/projects/${project.id}/runs` && init?.method === "POST") {
        return jsonResponse({ ...run, status: "queued", stage: "queued" }, 202);
      }
      if (path === `/api/projects/${project.id}/runs`) return jsonResponse([run]);
      if (path === `/api/projects/${project.id}/deployments`) return jsonResponse([]);
      if (path === "/api/aws/accounts") return jsonResponse([]);
      if (path === `/api/runs/${run.id}`) return jsonResponse(run);
      if (path.endsWith("/events")) return new Response("", { status: 200 });
      return jsonResponse({}, 200);
    });
    await screen.findByRole("heading", { name: "Ledger API" });
    await userEvent.click(screen.getAllByRole("button", { name: /Start pipeline/i })[0]);
    expect(await screen.findByText("Run complete")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      `/api/projects/${project.id}/runs`,
      expect.objectContaining({ method: "POST" }),
    );
    expect(screen.getByLabelText("Pipeline stage progress")).toBeInTheDocument();
  });

  it("shows the live deployment signal", async () => {
    routes(async (input) => {
      const path = String(input);
      if (path === `/api/projects/${project.id}`) return jsonResponse(project);
      if (path === `/api/projects/${project.id}/runs`) return jsonResponse([]);
      if (path === `/api/projects/${project.id}/deployments`) return jsonResponse([deployment("live")]);
      if (path === "/api/aws/accounts") return jsonResponse([]);
      return jsonResponse({});
    });
    expect(await screen.findByText("Live")).toBeInTheDocument();
    expect(screen.getByText(/At least one deployment is live/i)).toBeInTheDocument();
  });

  it("renders a project request failure without breaking the shell", async () => {
    routes(async (input) => {
      if (String(input) === `/api/projects/${project.id}`) {
        return jsonResponse({ detail: "Project not found" }, 404);
      }
      return jsonResponse([]);
    });
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("This project could not be loaded."));
  });

  it("shows the latest run after a reload and does not tick a failed pipeline", async () => {
    const failed: PipelineRun = { ...run, status: "failed", stage: "failed", error_id: "err-9" };
    routes(async (input) => {
      const path = String(input);
      if (path === `/api/projects/${project.id}`) return jsonResponse(project);
      if (path === `/api/projects/${project.id}/runs`) return jsonResponse([failed]);
      if (path === `/api/runs/${run.id}`) return jsonResponse(failed);
      return jsonResponse([]);
    });
    expect(await screen.findByText("Run needs attention")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("err-9");
    expect(document.querySelectorAll(".next-step-done")).toHaveLength(0);
    expect(screen.getByText("Tier 1 · native")).toBeInTheDocument();
  });

  it("closes the event stream once the server reports the run is done", async () => {
    routes();
    const listeners = new Map<string, () => void>();
    const close = vi.fn();
    vi.stubGlobal("EventSource", class {
      onerror: (() => void) | null = null;
      addEventListener(name: string, listener: () => void) { listeners.set(name, listener); }
      close() { close(); }
    });
    await waitFor(() => expect(listeners.has("done")).toBe(true));
    expect(close).not.toHaveBeenCalled();
    listeners.get("done")!();
    expect(close).toHaveBeenCalledTimes(1);
  });
});
