import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Project } from "../api/types";
import { AwsPage } from "../pages/AwsPage";
import { DeploymentPage } from "../pages/DeploymentPage";
import { NewDeploymentPage } from "../pages/NewDeploymentPage";
import { installFetch, jsonResponse, renderWithApp } from "../test/helpers";
import { NextStepBar } from "./NextSteps";

const at = "2026-12-02T10:00:00Z";
const project = { id: "p-1", name: "Ledger", repo_url: "https://github.com/acme/ledger", status: "ready", framework: "fastapi" } as unknown as Project;
const run = { id: "run-1", project_id: "p-1", status: "completed", created_at: at };
const pull = { state: "merged", url: null, branch: "main", expected: 2, missing: [], changed: [], note: null, checked_at: at };
const outdated = {
  id: "aws-1", label: "Main", role_arn: null, aws_account_id: "111122223333", region: "ap-south-1", status: "error",
  last_error: "This role was created from an older CloudForge template and can't deploy yet.", needs_update: true,
  last_verified_at: null, created_at: at, updated_at: at,
};
const verified = { ...outdated, status: "verified", last_error: null, needs_update: false };
const failed = {
  id: "d-1", project_id: "p-1", aws_account_id: "aws-1", mode: "live", status: "failed", region: "ap-south-1", cpu: 256, memory: 512,
  desired_count: 1, container_port: 8000, health_check_path: "/health", env_vars: {}, autoscaling_enabled: false, min_tasks: 1, max_tasks: 1,
  plan_summary: {}, outputs: {}, logs: [], last_event: "x", created_at: at, updated_at: at,
  error_message: "Your AWS role isn't allowed to do this yet. Update the role's CloudFormation stack.\n\nError: reading log groups",
};

function serve(over: Record<string, unknown>) {
  const answers: Record<string, unknown> = {
    "/api/projects/p-1": project,
    "/api/projects/p-1/runs": [run],
    "/api/projects/p-1/deployments": [],
    "/api/runs/run-1/pr": pull,
    "/api/aws/accounts": [verified],
    ...over,
  };
  installFetch(async (input) => {
    const path = String(input);
    if (path in answers) return jsonResponse(answers[path]);
    if (path.startsWith("/api/aws/onboarding")) {
      return jsonResponse({
        external_id: "x".repeat(32), region: "ap-south-1", cloudforge_account_id: "444455556666", account_id_auto_detected: true, template_url: "/t",
        quick_create_url: "https://console.aws.amazon.com/cloudformation/home?region=ap-south-1#/stacks/quickcreate?templateURL=https%3A%2F%2Fb.s3.amazonaws.com%2Frole.yaml&stackName=x",
      });
    }
    return jsonResponse({}, 404);
  });
}

afterEach(() => vi.unstubAllGlobals());

describe("next step guidance", () => {
  it.each([
    ["the pipeline", { "/api/projects/p-1/runs": [] }, "Run the pipeline"],
    ["the pull request", { "/api/runs/run-1/pr": { ...pull, state: "none", missing: ["a", "b"] } }, "Add the files to your repository"],
    ["an update", { "/api/runs/run-1/pr": { ...pull, state: "none", changed: ["Dockerfile"] } }, "Update the files in your repository"],
    ["the merge", { "/api/runs/run-1/pr": { ...pull, state: "open" } }, "Merge the pull request"],
    ["files lost after a merge", { "/api/runs/run-1/pr": { ...pull, missing: ["Dockerfile"] } }, "Add the files to your repository"],
    ["an outdated role", { "/api/aws/accounts": [outdated] }, "Update your AWS role"],
    ["the dry run when GitHub can't be read", { "/api/runs/run-1/pr": { ...pull, state: "unknown", note: "private" } }, "Do a dry run"],
    ["the failure after a skipped pull request", { "/api/runs/run-1/pr": { ...pull, state: "none", missing: ["a", "b"] }, "/api/projects/p-1/deployments": [failed, { ...failed, id: "d-0", mode: "dry_run", status: "planned" }] }, "Deploy to AWS"],
    ["the dry run", {}, "Do a dry run"],
    ["the live deployment", { "/api/projects/p-1/deployments": [{ ...failed, mode: "dry_run", status: "planned" }] }, "Deploy to AWS"],
  ])("points at %s", async (_name, over, title) => {
    serve(over);
    renderWithApp(<NextStepBar project={project} />);
    expect(await screen.findByText(title)).toBeInTheDocument();
  });

  it("explains how to update an outdated role instead of asking to connect again", async () => {
    serve({ "/api/aws/accounts": [outdated] });
    const page = renderWithApp(<NewDeploymentPage />, { route: "/projects/p-1/deploy/new", routePattern: "/projects/:projectId/deploy/new" });
    expect(await screen.findByRole("heading", { name: "Update your AWS role first" })).toBeInTheDocument();
    page.unmount();
    renderWithApp(<AwsPage />, { route: "/aws", routePattern: "/aws" });
    expect(await screen.findByText("Update the role in AWS")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Copy template address" })).toBeInTheDocument();
  });

  it("turns a refused deployment into a reason, a fix and the full error", async () => {
    serve({ "/api/deployments/d-1": failed });
    renderWithApp(<DeploymentPage />, { route: "/projects/p-1/deploy/d-1", routePattern: "/projects/:projectId/deploy/:deploymentId" });
    expect(await screen.findByText(/isn't allowed to do this yet/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See how to update the role" })).toHaveAttribute("href", "/aws");
    expect(screen.getByText(/Tear it down before you try again/)).toBeInTheDocument();
    expect(screen.getByText("Error: reading log groups")).toBeInTheDocument();
  });
});
