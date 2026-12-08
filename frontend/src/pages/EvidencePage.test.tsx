import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EvidencePage } from "./EvidencePage";
import { installFetch, jsonResponse, renderWithApp } from "../test/helpers";

const summary = {
  gate_a: {
    status: "valid_fail",
    attempt_id: "attempt-123",
    valid: true,
    passed: false,
    rho_cpu: 0.41,
    p_value_cpu: 0.01,
    fallback: { cpu: true, memory: true },
  },
  gate_b: {
    passed: true,
    cluster: "cloudforge-local",
    checks: { runtime_loop: true, cgroup_metrics: true },
  },
  gate_c: {
    total_runs: 480,
    execution_mode: "calibrated_simulation",
    metric_source: "simulated_samples",
    pareto: [{
      app_name: "fastapi",
      config_label: "Arm G",
      scenario: "S1",
      allocated_mem_byte_seconds: 1000,
      p99_latency_ms: 75,
      dominated: false,
    }],
    per_cell: [{
      baseline_arm: "Arm A",
      metric: "p99",
      app_name: "fastapi",
      scenario: "S1",
      n_pairs: 5,
      mean_delta: -1.2,
      ci_95_low: -2,
      ci_95_high: -0.5,
      holm_adjusted_p_value: 0.02,
    }],
  },
  evidence_hashes: { "gate-c.json": "a".repeat(64) },
};

const simulation = {
  execution_mode: "calibrated_simulation",
  metric_source: "simulated_samples",
  app: "fastapi",
  scenario: "S1",
  arm: "Arm-G-cloudforge-full",
  seed: 101,
  series: [{
    tick: 1,
    rps: 10,
    l_cpu: 0.4,
    l_hat_cpu: 0.45,
    desired_replicas: 1,
    active_replicas: 1,
    boot_window_active: false,
    shed_429: 0,
    ewma_cpu: 0.4,
    throttle_ratio: 0.01,
  }],
};

function renderEvidence(handler: (input: RequestInfo | URL, init?: RequestInit) => Response | Promise<Response>) {
  installFetch(handler);
  return renderWithApp(<EvidencePage />);
}

afterEach(() => vi.unstubAllGlobals());

describe("Evidence Explorer", () => {
  it("shows truthful Gate A/B/C cards, comparisons, and evidence hashes", async () => {
    renderEvidence(async (input) => {
      if (String(input) === "/api/gates/summary") return jsonResponse(summary);
      return jsonResponse({}, 404);
    });
    expect(await screen.findByRole("heading", { name: "Evidence explorer" })).toBeInTheDocument();
    expect(screen.getByText("Gate A · valid statistical FAIL")).toBeInTheDocument();
    expect(screen.getByText("Q-13 fallback active")).toBeInTheDocument();
    expect(screen.getByText("Gate B · k3d runtime loop")).toBeInTheDocument();
    expect(screen.getByText("480-run Pareto frontier")).toBeInTheDocument();
    expect(screen.getByText("Arm A")).toBeInTheDocument();
    expect(screen.getByText("a".repeat(64))).toBeInTheDocument();
  });

  it("changes simulation controls and submits a simulation request", async () => {
    const calls: Array<{ path: string; body?: Record<string, unknown> }> = [];
    renderEvidence(async (input, init) => {
      const path = String(input);
      const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : undefined;
      calls.push({ path, body });
      if (path === "/api/gates/summary") return jsonResponse({ ...summary, gate_b: null, gate_c: null });
      if (path === "/api/simulations/holt") return jsonResponse(simulation);
      return jsonResponse({}, 404);
    });
    await screen.findByRole("heading", { name: "Holt + EWMA simulator" });
    await userEvent.selectOptions(screen.getByLabelText("Scenario"), "S3");
    await userEvent.selectOptions(screen.getByLabelText("Application"), "express");
    await userEvent.selectOptions(screen.getByLabelText("Ticks"), "8");
    await userEvent.click(screen.getByRole("button", { name: /Run simulation/i }));
    expect(await screen.findByText(/Seed 101/)).toBeInTheDocument();
    expect(calls.find((call) => call.path === "/api/simulations/holt")?.body).toMatchObject({
      scenario: "S3",
      app: "express",
      ticks: 8,
      seed: 101,
    });
    expect(screen.getByRole("region", { name: /Simulation time series data/i })).toBeInTheDocument();
  });

  it("renders evidence errors and empty evidence sections", async () => {
    renderEvidence(async () => jsonResponse({ detail: "Gate evidence unavailable" }, 503));
    expect(await screen.findByRole("alert")).toHaveTextContent("Gate evidence unavailable");
  });
});
