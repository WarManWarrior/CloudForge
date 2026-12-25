import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  AwsAccount,
  Deployment,
  DeploymentAutoscaling,
  DeploymentScalingEvent,
  PreflightSummary,
  Project,
} from "../api/types";
import { DeployPage } from "./DeployPage";
import { DeploymentPage } from "./DeploymentPage";
import { NewDeploymentPage } from "./NewDeploymentPage";
import { jsonResponse } from "../test/helpers";

const project: Project = {
  id: "project-1",
  name: "Ledger API",
  repo_url: "https://github.com/acme/ledger-api",
  source_kind: "github",
  framework: "fastapi",
  status: "ready",
  compatibility: {
    supported: true,
    framework: "fastapi",
    candidates: [],
    needs_selection: false,
    reason: null,
  },
  network_policy_egress_allowlist: [],
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
};

const awsAccount: AwsAccount = {
  id: "aws-1",
  label: "Production",
  role_arn: "arn:aws:iam::123456789012:role/CloudForgeDeployerRole",
  aws_account_id: "123456789012",
  region: "ap-southeast-2",
  status: "verified",
  last_error: null,
  last_verified_at: "2026-12-01T10:00:00Z",
  created_at: "2026-12-01T09:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
};

const preflight: PreflightSummary = {
  name_prefix: "cloudforge-ledger-12345678",
  aws_region: "ap-southeast-2",
  resources: [
    { address: "aws_ecs_service.app", kind: "aws_ecs_service" },
    { address: "aws_lb.app", kind: "aws_lb" },
    { address: "aws_ecr_repository.app", kind: "aws_ecr_repository" },
  ],
  data_sources: ["data.aws_vpc.default"],
  cpu: 256,
  memory: 512,
  desired_count: 1,
  estimated_monthly_usd: 35.48,
  starter_credit_usd: 100,
  remaining_starter_credit_usd: 64.52,
  within_starter_credits: true,
  notes: ["Estimate excludes data transfer."],
};

function makeDeployment(overrides: Partial<Deployment> = {}): Deployment {
  return {
    id: "deployment-1234",
    project_id: project.id,
    aws_account_id: awsAccount.id,
    mode: "dry_run",
    status: "planned",
    region: awsAccount.region,
    cpu: 256,
    memory: 512,
    desired_count: 1,
    container_port: 8000,
    health_check_path: "/health",
    env_vars: {},
    autoscaling_enabled: true,
    min_tasks: 1,
    max_tasks: 4,
    plan_summary: {
      mode: "dry_run",
      env_var_keys: [],
      estimated_monthly_usd: 35.48,
      within_starter_credits: true,
      resources: preflight.resources,
      validation: {
        status: "passed",
        structural: {
          terraform_present: true,
          aws_provider_constraint: true,
          no_hardcoded_credentials: true,
          no_public_ssh: true,
          cloudforge_naming_prefix: true,
          required_tags: true,
        },
        checks: {
          terraform_init: { status: "skipped", output: "external validation disabled" },
          terraform_validate: { status: "skipped", output: "external validation disabled" },
          tflint: { status: "skipped", output: "tflint not found" },
          checkov: { status: "skipped", output: "checkov not found" },
        },
        errors: [],
      },
    },
    outputs: {},
    logs: ["Compiled 5 Terraform files.", "Dry run complete; no AWS role was assumed."],
    error_message: null,
    last_event: "Dry run complete; review the plan before going live.",
    created_at: "2026-12-08T10:00:00Z",
    updated_at: "2026-12-08T10:01:00Z",
    completed_at: "2026-12-08T10:01:00Z",
    ...overrides,
  };
}

const generatedFiles = {
  "main.tf": "resource \"aws_ecs_service\" \"app\" {}\n",
  "variables.tf": "variable \"aws_region\" { type = string }\n",
  "outputs.tf": "output \"public_url\" { value = \"http://example\" }\n",
  "terraform.tfvars.json": "{\n  \"aws_region\": \"ap-southeast-2\"\n}\n",
};

function setupDeploy({
  accounts = [awsAccount],
  initialDeployments = [] as Deployment[],
  failPreflight = false,
  preflightOverride,
  projectOverride,
  autoscalingOverride,
  liveEnabled = true,
  at = initialDeployments[0]?.id ?? "new",
}: {
  accounts?: AwsAccount[];
  initialDeployments?: Deployment[];
  failPreflight?: boolean;
  preflightOverride?: Partial<PreflightSummary>;
  projectOverride?: Project;
  autoscalingOverride?: Partial<DeploymentAutoscaling>;
  liveEnabled?: boolean;
  /** What follows /deploy/ in the URL; empty for the list. */
  at?: string;
} = {}) {
  const activeProject = projectOverride ?? project;
  let deployments = [...initialDeployments];
  let autoscaling: DeploymentAutoscaling = {
    deployment_id: "deployment-1234",
    enabled: true,
    min_tasks: 1,
    max_tasks: 4,
    interval_sec: 60,
    latest: null,
    events: [],
    ...autoscalingOverride,
  };
  const calls: Array<{ path: string; method: string; body?: Record<string, unknown> }> = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input);
    const method = (init?.method ?? "GET").toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : undefined;
    calls.push({ path, method, body });

    if (path === `/api/projects/${project.id}`) return jsonResponse(activeProject);
    if (path === "/api/capabilities") {
      return jsonResponse({ research_ui: false, live_deployments_enabled: liveEnabled });
    }
    const one = deployments.find((item) => path === `/api/deployments/${item.id}`);
    if (one && method === "GET") return jsonResponse(one);
    if (path === "/api/aws/accounts") return jsonResponse(accounts);
    if (path.startsWith(`/api/projects/${project.id}/deployments/preflight`)) {
      if (failPreflight) return jsonResponse({ detail: "preflight unavailable" }, 503);
      return jsonResponse({ ...preflight, ...preflightOverride });
    }
    if (path === `/api/projects/${project.id}/deployments` && method === "GET") {
      return jsonResponse(deployments);
    }
    if (path === `/api/projects/${project.id}/deployments` && method === "POST") {
      const selected = makeDeployment({
        id: "deployment-created",
        mode: (body?.mode as Deployment["mode"]) ?? "dry_run",
        env_vars: (body?.env_vars as Record<string, string>) ?? {},
        plan_summary: {
          ...makeDeployment().plan_summary,
          env_var_keys: Object.keys((body?.env_vars as Record<string, string>) ?? {}),
        },
      });
      deployments = [selected, ...deployments];
      return jsonResponse(selected, 202);
    }
    if (path === "/api/deployments/deployment-created/files") {
      return jsonResponse({
        deployment_id: "deployment-created",
        name_prefix: "cloudforge-ledger-12345678",
        files: generatedFiles,
      });
    }
    if (path === "/api/deployments/deployment-1234/files") {
      return jsonResponse({
        deployment_id: "deployment-1234",
        name_prefix: "cloudforge-ledger-12345678",
        files: generatedFiles,
      });
    }
    if (path.endsWith("/autoscaling") && method === "GET") {
      return jsonResponse(autoscaling);
    }
    if (path.endsWith("/autoscaling") && method === "PATCH") {
      autoscaling = { ...autoscaling, ...(body ?? {}) } as DeploymentAutoscaling;
      return jsonResponse(autoscaling);
    }
    if (path.endsWith("/destroy") && method === "POST") {
      const destroyed = makeDeployment({
        id: "deployment-1234",
        mode: "live",
        status: "destroyed",
        outputs: {},
        logs: ["terraform destroy: exit 0"],
        last_event: "Deployment resources were destroyed.",
      });
      deployments = deployments.map((item) => item.id === destroyed.id ? destroyed : item);
      return jsonResponse({ ...destroyed, status: "destroying" }, 202);
    }
    if (path === "/api/deployments/deployment-1234" && method === "DELETE") {
      deployments = deployments.filter((item) => item.id !== "deployment-1234");
      return jsonResponse({ status: "deleted" });
    }
    return jsonResponse({ detail: `Unexpected request ${method} ${path}` }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[`/projects/${project.id}/deploy${at && `/${at}`}`]}>
        <Routes>
          <Route path="/projects/:projectId/deploy" element={<DeployPage />} />
          <Route path="/projects/:projectId/deploy/new" element={<NewDeploymentPage />} />
          <Route path="/projects/:projectId/deploy/:deploymentId" element={<DeploymentPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { calls, fetchMock, queryClient };
}

afterEach(() => vi.unstubAllGlobals());

describe("Deploy flow", () => {
  it("shows a verified-account selector and the resource/cost/credit preview", async () => {
    setupDeploy();
    expect(await screen.findByRole("combobox", { name: /^AWS account/i })).toHaveValue("aws-1");
    expect(await screen.findByRole("heading", { name: "Estimated cost" })).toBeInTheDocument();
    expect(screen.getByText("$35.48")).toBeInTheDocument();
    expect(screen.getByText(/Within \$100 credit/i)).toBeInTheDocument();
    expect(screen.getByText("aws_ecs_service.app")).toBeInTheDocument();
    expect(screen.getByText("512 MiB", { selector: "strong" })).toBeInTheDocument();
  });

  it("shows the AWS empty state when no verified account exists", async () => {
    setupDeploy({ accounts: [] });
    expect(await screen.findByText("Connect AWS first")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Connect AWS$/i })).toHaveAttribute("href", "/aws");
  });

  it("edits environment rows and creates a dry-run deployment", async () => {
    const { calls } = setupDeploy();
    await screen.findByRole("heading", { name: "Estimated cost" });
    const envName = screen.getByRole("textbox", { name: "Environment variable name" });
    await userEvent.clear(envName);
    await userEvent.type(envName, "LOG_LEVEL");
    await userEvent.clear(screen.getByRole("textbox", { name: "Value for LOG_LEVEL" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Value for LOG_LEVEL" }), "info");
    await userEvent.click(screen.getByRole("button", { name: /Add key/i }));
    const nameInputs = screen.getAllByRole("textbox", { name: "Environment variable name" });
    await userEvent.type(nameInputs[1], "FEATURE_FLAG");
    await userEvent.type(screen.getByRole("textbox", { name: "Value for FEATURE_FLAG" }), "enabled");
    expect(nameInputs).toHaveLength(2);
    await userEvent.click(screen.getAllByRole("button", { name: "Remove environment variable" })[1]);
    expect(screen.getAllByRole("textbox", { name: "Environment variable name" })).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: /Start dry run/i }));
    expect(await screen.findByRole("heading", { name: "Review the plan" })).toBeInTheDocument();
    expect(screen.getByText("terraform validate")).toBeInTheDocument();
    expect(screen.getByText("Built-in policy checks")).toBeInTheDocument();
    expect(await screen.findByRole("tab", { name: /main\.tf/i })).toBeInTheDocument();
    expect(await screen.findByText(/resource "aws_ecs_service"/)).toBeInTheDocument();
    expect(screen.getByText(/Dry run complete; no AWS role was assumed/)).toBeInTheDocument();
    const createCall = calls.find((call) => call.method === "POST" && call.path.endsWith("/deployments"));
    expect(createCall?.body).toMatchObject({
      aws_account_id: "aws-1",
      mode: "dry_run",
      desired_count: 1,
      container_port: 8000,
      autoscaling_enabled: true,
      min_tasks: 1,
      max_tasks: 4,
      health_check_path: "/health",
      env_vars: { LOG_LEVEL: "info" },
    });
  });

  it("renders the predictive autoscaler panel and pauses it", async () => {
    const live = makeDeployment({ mode: "live", status: "live" });
    const event: DeploymentScalingEvent = {
      id: "event-1",
      deployment_id: live.id,
      timestamp: "2026-12-09T10:00:00Z",
      observed_cpu_pct: 82.5,
      observed_mem_pct: 41.2,
      observed_rps: 12.5,
      forecast_load: 91.0,
      previous_tasks: 1,
      desired_tasks: 2,
      action: "scale_out",
      reason: "Holt scale_up on cpu",
    };
    const { calls } = setupDeploy({
      initialDeployments: [live],
      autoscalingOverride: { latest: event, events: [event] },
    });

    const panel = await screen.findByRole("region", { name: "Autoscaling" });
    expect(within(panel).getByText("Active")).toBeInTheDocument();
    expect(await within(panel).findByText("82.5%")).toBeInTheDocument();
    expect(await within(panel).findByText("12.50")).toBeInTheDocument();
    expect(await within(panel).findByText("91.0%")).toBeInTheDocument();
    expect(within(panel).getAllByText("scale out").length).toBeGreaterThan(0);
    const replicas = panel.querySelector(".event-replicas")?.textContent ?? "";
    expect(replicas).toMatch(/1\D+2/);
    expect(
      await within(panel).findByText(/Holt scale_up on cpu/),
    ).toBeInTheDocument();

    await userEvent.click(within(panel).getByRole("button", { name: "Pause autoscaling" }));
    await waitFor(() => {
      const patch = calls.find(
        (call) => call.method === "PATCH" && call.path.endsWith("/autoscaling"),
      );
      expect(patch?.body).toEqual({ enabled: false });
    });
    expect(await within(panel).findByText("Paused")).toBeInTheDocument();
  });

  it("marks dry-run deployments with a Dry Run autoscaler status and no controls", async () => {
    setupDeploy({ initialDeployments: [makeDeployment()] });

    const panel = await screen.findByRole("region", { name: "Autoscaling" });
    expect(within(panel).getByText("Dry run")).toBeInTheDocument();
    expect(within(panel).queryByText("Requests / s")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What a live deployment would create" })).toBeInTheDocument();
    expect(
      within(panel).queryByRole("button", { name: /autoscaling/i }),
    ).not.toBeInTheDocument();
  });

  it("pre-fills the detected container port, refetches preflight, and submits an edit", async () => {
    const detectedProject: Project = {
      ...project,
      support_diagnostics: {
        ...project.compatibility,
        supported: true,
        framework: "express",
        candidates: [],
        needs_selection: false,
        reason: null,
        port: 3000,
      },
    };
    const { calls } = setupDeploy({ projectOverride: detectedProject });

    const portInput = await screen.findByLabelText(/Container port/i);
    await waitFor(() => expect(portInput).toHaveValue(3000));
    await waitFor(() =>
      expect(
        calls.some((call) => call.path.includes("container_port=3000")),
      ).toBe(true),
    );

    fireEvent.change(portInput, { target: { value: "8080" } });
    expect(portInput).toHaveValue(8080);
    await waitFor(() =>
      expect(
        calls.some((call) => call.path.includes("container_port=8080")),
      ).toBe(true),
    );
    await userEvent.click(screen.getByRole("button", { name: /Start dry run/i }));
    const createCall = calls.find((call) => call.method === "POST" && call.path.endsWith("/deployments"));
    expect(createCall?.body).toMatchObject({ container_port: 8080 });
  });

  it("rejects malformed env keys before submit", async () => {
    const { calls } = setupDeploy();
    await screen.findByRole("heading", { name: "Estimated cost" });
    const desiredInput = screen.getByLabelText(/Tasks to start with/i);
    await userEvent.clear(desiredInput);
    await userEvent.type(desiredInput, "3");
    await userEvent.click(screen.getByRole("button", { name: /Add key/i }));
    await userEvent.type(screen.getAllByRole("textbox", { name: "Environment variable name" })[1], "BAD KEY");
    await userEvent.click(screen.getByRole("button", { name: /Start dry run/i }));
    expect(await screen.findByText(/not a valid environment variable/i)).toHaveAttribute("role", "alert");
    expect(calls.some((call) => call.method === "POST" && call.path.endsWith("/deployments"))).toBe(false);
  });

  it("confirms live teardown and record deletion separately", async () => {
    const live = makeDeployment({
      mode: "live",
      status: "live",
      outputs: {
        public_url: "http://cloudforge-test.example",
        ecs_cluster_name: "cloudforge-ledger-12345678",
        ecs_service_name: "cloudforge-ledger-12345678",
        ecr_repository_url: "123456789012.dkr.ecr.ap-southeast-2.amazonaws.com/cloudforge-ledger-12345678",
      },
    });
    setupDeploy({ initialDeployments: [live] });
    expect(await screen.findByRole("heading", { name: "Live on AWS" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open public URL/i })).toHaveAttribute("href", live.outputs.public_url);

    await userEvent.click(screen.getByRole("button", { name: /^Tear down$/i }));
    expect(screen.getByRole("dialog", { name: /Tear down this live deployment/i })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /^Tear down$/i }));
    await userEvent.click(screen.getByRole("button", { name: /Tear down resources/i }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("requires teardown confirmation before deleting a deployment record", async () => {
    setupDeploy({ initialDeployments: [makeDeployment()] });
    expect(await screen.findByRole("heading", { name: "Review the plan" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Delete record/i }));
    expect(screen.getByRole("dialog", { name: /Delete this deployment record/i })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("renders a preflight service error without blocking the form", async () => {
    setupDeploy({ failPreflight: true });
    expect(await screen.findByText(/cost estimate is unavailable/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Start dry run/i })).toBeEnabled();
  });

  it("deploys a reviewed plan live with the same settings, after a confirmation", async () => {
    const { calls } = setupDeploy({
      initialDeployments: [makeDeployment({ cpu: 1024, memory: 3072, env_vars: { LOG_LEVEL: "info" }, desired_count: 2 })],
      preflightOverride: { max_tasks: 4, estimated_monthly_max_usd: 73.46 },
    });
    expect(await screen.findByText(/Up to \$73\.46 at 4 tasks/)).toBeInTheDocument();
    expect(calls.some((call) => call.path.includes("cpu=1024") && call.path.includes("memory=3072"))).toBe(true);
    const post = () => calls.find((call) => call.method === "POST" && call.path.endsWith("/deployments"));

    const button = screen.getByRole("button", { name: "Deploy this plan live" });
    await waitFor(() => expect(button).toBeEnabled());
    await userEvent.click(button);
    const dialog = screen.getByRole("dialog", { name: /Create these resources in AWS/i });
    expect(dialog).toHaveTextContent("123456789012");
    expect(dialog).toHaveTextContent("ap-southeast-2");
    expect(dialog).toHaveTextContent("up to $73.46 if autoscaling holds 4 tasks");
    expect(dialog).toHaveTextContent("security scanners didn't check this plan");
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(post()).toBeUndefined();

    await userEvent.click(button);
    await userEvent.click(screen.getByRole("button", { name: "Create resources" }));
    await waitFor(() =>
      expect(post()?.body).toMatchObject({
        mode: "live",
        aws_account_id: "aws-1",
        cpu: 1024,
        memory: 3072,
        desired_count: 2,
        env_vars: { LOG_LEVEL: "info" },
      }),
    );
    expect(await screen.findByText(/Deployment deployme in Production/)).toBeInTheDocument();
  });

  it("explains why a plan can't go live when the server only allows dry runs", async () => {
    setupDeploy({ initialDeployments: [makeDeployment()], liveEnabled: false });
    expect(await screen.findByText(/Live deployments are turned off on this server/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Deploy this plan live" })).toBeDisabled();
  });

  it("doesn't offer to deploy a dry run that failed", async () => {
    setupDeploy({ initialDeployments: [makeDeployment({ status: "failed", error_message: "tflint failed" })] });
    expect(await screen.findByText("tflint failed")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Deploy this plan live" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Change settings" })).toHaveAttribute(
      "href",
      "/projects/project-1/deploy/new?from=deployment-1234",
    );
  });

  it("only offers memory that fits the chosen CPU, and sends the pair", async () => {
    const { calls } = setupDeploy();
    await screen.findByRole("heading", { name: "Estimated cost" });
    const memory = screen.getByRole("combobox", { name: /Memory per task/ });
    expect(memory).toHaveValue("512");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /CPU per task/ }), "1024");
    expect(memory).toHaveValue("2048");
    expect(within(memory).queryByRole("option", { name: "512 MiB" })).not.toBeInTheDocument();
    await userEvent.selectOptions(memory, "4096");
    await waitFor(() =>
      expect(calls.some((call) => call.path.includes("cpu=1024&memory=4096"))).toBe(true),
    );
    await userEvent.click(screen.getByRole("button", { name: /Start dry run/i }));
    const post = calls.find((call) => call.method === "POST" && call.path.endsWith("/deployments"));
    expect(post?.body).toMatchObject({ mode: "dry_run", cpu: 1024, memory: 4096 });
  });

  it("starts from an earlier dry run's settings", async () => {
    setupDeploy({
      initialDeployments: [makeDeployment({ cpu: 512, memory: 2048, container_port: 9100, env_vars: { REGION_HINT: "apac" } })],
      at: "new?from=deployment-1234",
    });
    expect(await screen.findByRole("combobox", { name: /CPU per task/ })).toHaveValue("512");
    expect(screen.getByRole("combobox", { name: /Memory per task/ })).toHaveValue("2048");
    expect(screen.getByLabelText(/Container port/)).toHaveValue(9100);
    expect(screen.getByRole("textbox", { name: "Value for REGION_HINT" })).toHaveValue("apac");
  });

  it("lists deployments with a page for each", async () => {
    setupDeploy({ initialDeployments: [makeDeployment({ mode: "live", status: "live" })], at: "" });
    const table = await screen.findByRole("region", { name: "Deployments" });
    expect(within(table).getByRole("link", { name: "deployme" })).toHaveAttribute(
      "href",
      "/projects/project-1/deploy/deployment-1234",
    );
    expect(screen.getByRole("link", { name: "New deployment" })).toHaveAttribute("href", "/projects/project-1/deploy/new");
  });

  it("asks for a service before deploying a repository with several", async () => {
    setupDeploy({
      projectOverride: { ...project, support_diagnostics: { ...project.compatibility, needs_selection: true } },
    });
    expect(await screen.findByRole("link", { name: "Choose a service" })).toHaveAttribute("href", "/projects/project-1/settings");
    expect(screen.queryByRole("button", { name: /Start dry run/ })).not.toBeInTheDocument();
  });

  it("pre-fills the project's health check path", async () => {
    setupDeploy({ projectOverride: { ...project, health_path_override: "/ready" } });
    expect(await screen.findByDisplayValue("/ready")).toBeInTheDocument();
  });

  it("shows the task count from the last observation, not the starting count", async () => {
    const live = makeDeployment({ mode: "live", status: "live" });
    const base: DeploymentScalingEvent = {
      id: "event-2",
      deployment_id: live.id,
      timestamp: "2026-12-09T10:00:00Z",
      observed_cpu_pct: 82.5,
      observed_mem_pct: 41.2,
      observed_rps: 12.5,
      forecast_load: 91.0,
      previous_tasks: 1,
      desired_tasks: 3,
      action: "scale_out",
      reason: "scale",
    };
    const failed: DeploymentScalingEvent = {
      ...base,
      id: "event-3",
      action: "error",
      previous_tasks: 1,
      desired_tasks: 1,
      reason: "throttled",
    };
    setupDeploy({
      initialDeployments: [live],
      autoscalingOverride: { latest: failed, events: [failed, base] },
    });
    const panel = await screen.findByRole("region", { name: "Autoscaling" });
    await waitFor(() =>
      expect(within(panel).getByText("Current tasks").nextSibling).toHaveTextContent("3"),
    );
  });

  it("does not show a pending validation gate as passed", async () => {
    setupDeploy({ initialDeployments: [makeDeployment({ status: "queued", plan_summary: {} })] });
    expect(await screen.findByText("pending", { selector: ".badge" })).toHaveClass("badge-neutral");
  });
});
