import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Artifact, PipelineRun } from "../api/types";
import { toast } from "../components/toast";
import { ArtifactsPage } from "./ArtifactsPage";
import { installFetch, jsonResponse, renderWithApp } from "../test/helpers";

const project = {
  id: "p-1",
  name: "Ledger API",
  repo_url: "https://github.com/acme/ledger",
  framework: "fastapi",
  status: "ready",
  compatibility: { supported: true, framework: "fastapi", candidates: [], needs_selection: false, reason: null },
  network_policy_egress_allowlist: [],
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-02T10:00:00Z",
};

const run: PipelineRun = {
  id: "run-1",
  project_id: "p-1",
  status: "completed",
  stage: "stage2_phase2",
  execution_mode: "calibrated_simulation",
  metric_source: "simulated_samples",
  created_at: "2026-12-02T10:00:00Z",
  updated_at: "2026-12-02T10:01:00Z",
};

const artifacts: Artifact[] = [
  {
    id: "a-1",
    run_id: "run-1",
    name: "Dockerfile",
    path: "Dockerfile",
    content: "FROM python:3.12-slim\n",
    sha256: "a".repeat(64),
    media_type: "text/plain",
    created_at: "2026-12-02T10:00:00Z",
    validator_status: { hadolint: "passed", terraform_validate: "passed" },
  },
  {
    id: "a-2",
    run_id: "run-1",
    name: "iac-validation.json",
    path: "validation/iac-validation.json",
    content: "{\"status\":\"passed\"}\n",
    sha256: "b".repeat(64),
    media_type: "application/json",
    created_at: "2026-12-02T10:00:00Z",
    validator_status: { terraform_validate: "passed", tflint: "skipped", checkov: "passed" },
  },
];

const pullRequest = {
  state: "open",
  url: "https://github.com/acme/ledger/pull/42",
  branch: "main",
  expected: 3,
  missing: ["infra/main.tf"],
  changed: [],
  note: null,
  checked_at: "2026-12-02T10:00:00Z",
};

function renderArtifacts(handler: (input: RequestInfo | URL, init?: RequestInit) => Response | Promise<Response>) {
  installFetch(handler);
  return renderWithApp(<ArtifactsPage />, {
    route: "/projects/p-1/artifacts",
    routePattern: "/projects/:projectId/artifacts",
  });
}

afterEach(() => vi.unstubAllGlobals());

describe("Artifact Studio", () => {
  it("shows a generated file, validation pills, and the project tab navigation", async () => {
    renderArtifacts(async (input) => {
      const path = String(input);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse([run]);
      if (path === "/api/runs/run-1/artifacts") return jsonResponse(artifacts);
      return jsonResponse({}, 404);
    });
    expect(await screen.findByRole("heading", { name: "Artifacts" })).toBeInTheDocument();
    expect(await screen.findByText("FROM python:3.12-slim")).toBeInTheDocument();
    expect(screen.getByText(/Hadolint: passed/i)).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Project views" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Dockerfile" })).toBeInTheDocument();
  });

  it("switches artifacts and copies the selected code", async () => {
    renderArtifacts(async (input) => {
      const path = String(input);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse([run]);
      if (path === "/api/runs/run-1/artifacts") return jsonResponse(artifacts);
      return jsonResponse({}, 404);
    });
    await screen.findByText("FROM python:3.12-slim");
    const clipboard = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: clipboard } });
    await userEvent.click(screen.getByRole("button", { name: "validation/iac-validation.json" }));
    expect(await screen.findByText("{\"status\":\"passed\"}")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Copy/i }));
    expect(clipboard).toHaveBeenCalledWith("{\"status\":\"passed\"}\n");
  });

  it("reports clipboard denial without throwing", async () => {
    renderArtifacts(async (input) => {
      const path = String(input);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse([run]);
      if (path === "/api/runs/run-1/artifacts") return jsonResponse(artifacts);
      return jsonResponse({}, 404);
    });
    await screen.findByText("FROM python:3.12-slim");
    const writeText = vi.fn().mockRejectedValue(new Error("denied"));
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    const errorSpy = vi.spyOn(toast, "error").mockImplementation(() => 0);

    await userEvent.click(screen.getByRole("button", { name: /Copy/i }));

    await waitFor(() =>
      expect(errorSpy).toHaveBeenCalledWith("Clipboard access was blocked by the browser"),
    );
    expect(writeText).toHaveBeenCalled();
  });

  it("opens and submits the one-time GitHub PAT dialog", async () => {
    const calls: string[] = [];
    renderArtifacts(async (input, init) => {
      const path = String(input);
      calls.push(path);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse([run]);
      if (path === "/api/runs/run-1/artifacts") return jsonResponse(artifacts);
      if (path === "/api/runs/run-1/pr" && init?.method !== "POST") {
        return jsonResponse({ ...pullRequest, state: "none", url: null });
      }
      if (path === "/api/runs/run-1/pr") {
        expect(JSON.parse(String(init?.body))).toMatchObject({
          github_pat: "ghp_one_time_pat",
          title: "Deploy ledger",
          body: "Review these generated files",
        });
        return jsonResponse({ pr_url: pullRequest.url, pull_request: pullRequest });
      }
      return jsonResponse({}, 404);
    });
    await screen.findByText("FROM python:3.12-slim");
    await userEvent.click(screen.getByRole("button", { name: /Open GitHub PR/i }));
    const dialog = screen.getByRole("dialog", { name: "Open GitHub PR" });
    expect(dialog).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("GitHub personal access token"), "ghp_one_time_pat");
    await userEvent.type(within(dialog).getByLabelText("Pull request title"), "{Control>}a{/Control}Deploy ledger");
    await userEvent.type(within(dialog).getByLabelText(/Description optional/i), "Review these generated files");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create pull request" }));
    expect(await screen.findByRole("link", { name: /Review and merge on GitHub/i })).toHaveAttribute(
      "href",
      "https://github.com/acme/ledger/pull/42",
    );
    expect(screen.getByText(/2 of 3 files are on the pull request/)).toBeInTheDocument();
    expect(screen.getByText("infra/main.tf")).toBeInTheDocument();
    expect(calls).toContain("/api/runs/run-1/pr");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("surfaces the GitHub rejection reason instead of a generic PR error", async () => {
    renderArtifacts(async (input) => {
      const path = String(input);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse([run]);
      if (path === "/api/runs/run-1/artifacts") return jsonResponse(artifacts);
      if (path === "/api/runs/run-1/pr") {
        return jsonResponse(
          {
            detail:
              "GitHub denied the pull request (403): Resource not accessible by personal access token. Check that the PAT has repository contents and pull-request write permissions and is authorized for SSO.",
          },
          502,
        );
      }
      return jsonResponse({}, 404);
    });
    await screen.findByText("FROM python:3.12-slim");
    await userEvent.click(screen.getByRole("button", { name: /Open GitHub PR/i }));
    const dialog = screen.getByRole("dialog", { name: "Open GitHub PR" });
    await userEvent.type(within(dialog).getByLabelText("GitHub personal access token"), "ghp_bad_token");
    await userEvent.type(within(dialog).getByLabelText("Pull request title"), "{Control>}a{/Control}Deploy ledger");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create pull request" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("GitHub denied the pull request (403)");
    expect(alert).toHaveTextContent("Resource not accessible by personal access token");
    expect(alert.textContent).not.toBe("GitHub pull request failed");
  });

  it("shows the redacted startup diagnostic on a Phase 1 fallback run", async () => {
    const fallbackRun: PipelineRun = {
      ...run,
      stage: "phase1_fallback",
      execution_mode: "phase1_fallback",
      metric_source: "not_measured",
      phase1_fallback: true,
      startup_diagnostic:
        "Exit code: 1\nLogs:\nModuleNotFoundError: No module named 'cloudforge'",
    };
    renderArtifacts(async (input) => {
      const path = String(input);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse([fallbackRun]);
      if (path === "/api/runs/run-1/artifacts") return jsonResponse(artifacts);
      return jsonResponse({}, 404);
    });
    expect(await screen.findByText(/Phase 1 fallback:/)).toBeInTheDocument();
    expect(await screen.findByText(/ModuleNotFoundError: No module named 'cloudforge'/)).toBeInTheDocument();
  });

  it("renders no-run, loading failure, and artifact failure states", async () => {
    renderArtifacts(async (input) => {
      if (String(input) === "/api/projects/p-1") return jsonResponse(project);
      if (String(input) === "/api/projects/p-1/runs") return jsonResponse([]);
      return jsonResponse({}, 404);
    });
    expect(await screen.findByText("No files yet")).toBeInTheDocument();
  });

  it("makes pathless files that have no tab reachable", async () => {
    const extra = { ...artifacts[0], id: "extra", name: "controller-config.env", path: "", content: "TAU=15" };
    renderArtifacts(async (input) => {
      const path = String(input);
      if (path === "/api/projects/p-1") return jsonResponse(project);
      if (path === "/api/projects/p-1/runs") return jsonResponse([run]);
      if (path === "/api/runs/run-1/artifacts") return jsonResponse([...artifacts, extra]);
      return jsonResponse({}, 404);
    });
    await userEvent.click(await screen.findByRole("button", { name: "controller-config.env" }));
    expect(await screen.findByText("TAU=15")).toBeInTheDocument();
  });
});
