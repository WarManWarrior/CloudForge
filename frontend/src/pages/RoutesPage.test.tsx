import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RoutesPage } from "./RoutesPage";
import { installFetch, jsonResponse, renderWithApp } from "../test/helpers";

const project = {
  id: "p-1",
  name: "Ledger API",
  repo_url: "https://github.com/acme/ledger",
  framework: "fastapi",
  status: "ready",
  support_tier: "tier1_native",
  compatibility: { supported: true, framework: "fastapi", candidates: [], needs_selection: false, reason: null },
  network_policy_egress_allowlist: [],
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-02T10:00:00Z",
};

const run = {
  id: "run-1",
  project_id: "p-1",
  status: "completed",
  stage: "stage2_phase2",
  execution_mode: "calibrated_simulation",
  metric_source: "simulated_samples",
  created_at: "2026-12-02T10:00:00Z",
  updated_at: "2026-12-02T10:01:00Z",
};

const intelligence = {
  run_id: "run-1",
  execution_mode: "calibrated_simulation",
  metric_source: "simulated_samples",
  routes: [{
    route_id: "fastapi:GET:/v1/charges",
    framework: "fastapi",
    method: "GET",
    path: "/v1/charges",
    handler_name: "list_charges",
    static_cpu_score: 1.1,
    static_mem_score: 4.2,
    w_cpu_static: 0.0012,
    w_mem_static: 256.0,
    w_cpu_cal: null,
    w_mem_cal: null,
  }],
  calibration: {
    available: false,
    source: "not_measured",
    artifact_sha256: null,
    calibration_id: null,
    c_max_cpu_cores: null,
    c_max_mem_bytes: null,
    m_idle_bytes: null,
    m_peak_bytes: null,
    delta_t_boot_seconds: null,
    fallback_cpu: false,
    fallback_memory: false,
  },
};


function renderRoutes(handler: (input: RequestInfo | URL) => Response | Promise<Response>) {
  installFetch(handler);
  return renderWithApp(<RoutesPage />, {
    route: "/projects/p-1/routes",
    routePattern: "/projects/:projectId/routes",
  });
}

afterEach(() => vi.unstubAllGlobals());

describe("Route intelligence", () => {
  it("renders route rows, calibration provenance, and links to artifacts", async () => {
    renderRoutes(async (input) => {
      const path = String(input);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse([run]);
      if (path === "/api/runs/run-1/intelligence") return jsonResponse(intelligence);
      return jsonResponse({}, 404);
    });
    expect(await screen.findByRole("heading", { name: "Routes" })).toBeInTheDocument();
    expect(await screen.findByText("/v1/charges")).toBeInTheDocument();
    expect(screen.getByText("list_charges")).toBeInTheDocument();
    expect(screen.getByText("Not measured.")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Artifacts/i }).some((link) =>
      link.getAttribute("href") === "/projects/p-1/artifacts",
    )).toBe(true);
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: "CPU, measured" })).not.toBeInTheDocument();
  });

  it("renders empty and unavailable report states", async () => {
    renderRoutes(async (input) => {
      const path = String(input);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse([]);
      return jsonResponse({}, 404);
    });
    expect(await screen.findByText("No pipeline run yet")).toBeInTheDocument();
  });

  it("renders an intelligence API error", async () => {
    renderRoutes(async (input) => {
      const path = String(input);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse([run]);
      if (path === "/api/runs/run-1/intelligence") return jsonResponse({ detail: "No report" }, 404);
      return jsonResponse({}, 404);
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("No report");
  });

  it("renders Stage 1 priors and the startup diagnostic on Phase 1 fallback", async () => {
    const fallbackIntelligence = {
      ...intelligence,
      execution_mode: "phase1_fallback",
      metric_source: "not_measured",
      phase1_fallback: true,
      startup_diagnostic:
        "Exit code: 1\nLogs:\nModuleNotFoundError: No module named 'cloudforge'",
      calibration: {
        ...intelligence.calibration,
        source: "not_measured",
      },
    };
    renderRoutes(async (input) => {
      const path = String(input);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse([run]);
      if (path === "/api/runs/run-1/intelligence") return jsonResponse(fallbackIntelligence);
      return jsonResponse({}, 404);
    });
    expect(await screen.findByText("/v1/charges")).toBeInTheDocument();
    expect(screen.getByText("list_charges")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(
      /ModuleNotFoundError: No module named 'cloudforge'/,
    );
    expect(screen.queryByRole("columnheader", { name: "CPU, measured" })).not.toBeInTheDocument();
  });

  it("says which starting point each measurement used", async () => {
    renderRoutes(async (input) => {
      const path = String(input);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse([run]);
      if (path === "/api/runs/run-1/intelligence") return jsonResponse({
        ...intelligence,
        calibration: {
          ...intelligence.calibration,
          available: true,
          source: "stage3b_residual_ridge",
          fallback_memory: true,
          cpu_prior_reason: "held-out error 0.04 with code estimates, 0.11 with equal weights",
          memory_prior_reason: "held-out error 0.09 with code estimates, 0.06 with equal weights",
        },
      });
      return jsonResponse({}, 404);
    });
    const cpu = (await screen.findByText("Code estimates")).closest("div");
    expect(cpu).toHaveTextContent("CPU");
    expect(cpu).toHaveTextContent("Held-out error 0.04 with code estimates, 0.11 with equal weights.");
    expect(screen.getByText("Equal weights").closest("div")).toHaveTextContent("Memory");
  });

  it("reports a failed run list instead of claiming there are no runs", async () => {
    renderRoutes(async (input) => {
      const path = String(input);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse({ detail: "Too Many Requests" }, 429);
      return jsonResponse({}, 404);
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Too Many Requests");
    expect(screen.queryByText("No pipeline run yet")).not.toBeInTheDocument();
  });
});
