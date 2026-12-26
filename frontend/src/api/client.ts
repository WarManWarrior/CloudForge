import { z } from "zod";
import type {
  AdminDeployment,
  AdminOverview,
  AdminProject,
  AdminRun,
  AdminUser,
  Artifact,
  AuditEvent,
  AwsAccount,
  AwsAccountCreate,
  AwsOnboarding,
  Capabilities,
  ChatReply,
  ChatSession,
  Deployment,
  DeploymentAutoscaling,
  DeploymentCreateInput,
  DeploymentFiles,
  GateEvidence,
  GateSummary,
  PipelineRun,
  PullRequest,
  PreflightSummary,
  Project,
  ProjectUpdateInput,
  RegisterInput,
  RouteIntelligenceResponse,
  Simulation,
  User,
} from "./types";

export class ApiError extends Error {
  status: number;
  errorId?: string;

  constructor(message: string, status: number, errorId?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.errorId = errorId;
  }
}

const objectSchema = z.record(z.string(), z.unknown());

/** Dispatched when a refresh attempt fails, so the auth provider can sign out. */
export const SESSION_EXPIRED_EVENT = "cloudforge:session-expired";

const AUTH_PATHS = ["/api/auth/", "/api/admin/login"];

function isSessionBearingPath(path: string): boolean {
  // Unlike the rest of /api/auth/, changing a password needs a live session.
  if (path === "/api/auth/password") return true;
  return !AUTH_PATHS.some((prefix) => path === prefix || path.startsWith(prefix));
}

type RefreshResult = "refreshed" | "expired" | "unavailable";

let refreshPromise: Promise<RefreshResult> | null = null;

async function refreshSession(): Promise<RefreshResult> {
  if (!refreshPromise) {
    refreshPromise = fetch("/api/auth/refresh", {
      method: "POST",
      credentials: "include",
      redirect: "error",
    })
      .then((response): RefreshResult => {
        if (response.ok) return "refreshed";
        // Rate limits and server faults say nothing about the session itself.
        return response.status === 429 || response.status >= 500 ? "unavailable" : "expired";
      })
      .catch((): RefreshResult => "unavailable")
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

function csrfToken(): string | undefined {
  const entry = document.cookie
    .split("; ")
    .find((cookie) => cookie.startsWith("cf_csrf="));
  if (!entry) return undefined;
  return decodeURIComponent(entry.slice("cf_csrf=".length));
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  if (!path.startsWith("/") || path.startsWith("//")) {
    throw new Error("API paths must be same-origin relative paths");
  }
  // Rebuilt per attempt so a rotated CSRF cookie is picked up after a refresh.
  const perform = (): Promise<Response> => {
    const method = (options.method ?? "GET").toUpperCase();
    const headers = new Headers(options.headers);
    if (options.body && !(options.body instanceof FormData)) {
      headers.set("Content-Type", "application/json");
    }
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      const csrf = csrfToken();
      if (csrf) headers.set("X-CSRF-Token", csrf);
    }
    return fetch(path, {
      ...options,
      method,
      headers,
      credentials: "include",
      redirect: "error",
    });
  };

  let response = await perform();
  if (response.status === 401 && isSessionBearingPath(path)) {
    const refreshed = await refreshSession();
    if (refreshed === "refreshed") {
      response = await perform();
    } else if (refreshed === "expired") {
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    }
  }
  const contentType = response.headers.get("content-type") ?? "";
  const payload: unknown = contentType.includes("application/json")
    ? await response.json()
    : await response.text();
  if (!response.ok) {
    const parsed = objectSchema.safeParse(payload);
    const detail = parsed.success ? parsed.data.detail : undefined;
    const structuredDetail =
      detail && typeof detail === "object"
        ? (detail as Record<string, unknown>)
        : null;
    const message =
      parsed.success && typeof parsed.data.message === "string"
        ? parsed.data.message
        : parsed.success && typeof parsed.data.detail === "string"
          ? parsed.data.detail
          : typeof structuredDetail?.message === "string"
            ? structuredDetail.message
            : `Request failed (${response.status})`;
    const errorId =
      parsed.success && typeof parsed.data.error_id === "string"
        ? parsed.data.error_id
        : undefined;
    throw new ApiError(message, response.status, errorId);
  }
  return payload as T;
}

function queryString(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export const api = {
  me: () => apiFetch<User>("/api/auth/me"),
  capabilities: () => apiFetch<Capabilities>("/api/capabilities"),
  refresh: () => apiFetch<User>("/api/auth/refresh", { method: "POST" }),
  login: (identifier: string, password: string) =>
    apiFetch<User>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username: identifier, password }),
    }),
  adminLogin: (identifier: string, password: string) =>
    apiFetch<User>("/api/admin/login", {
      method: "POST",
      body: JSON.stringify({ username: identifier, password }),
    }),
  register: (input: RegisterInput) =>
    apiFetch<User>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({
        username: input.username,
        email: input.email,
        full_name: input.full_name || undefined,
        password: input.password,
      }),
    }),
  logout: () => apiFetch<{ status: string }>("/api/auth/logout", { method: "POST" }),
  projects: () => apiFetch<Project[]>("/api/projects"),
  project: (id: string) => apiFetch<Project>(`/api/projects/${encodeURIComponent(id)}`),
  createProject: (body: Record<string, unknown>) =>
    apiFetch<Project>("/api/projects", { method: "POST", body: JSON.stringify(body) }),
  updateProject: (id: string, body: ProjectUpdateInput) =>
    apiFetch<Project>(`/api/projects/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteProject: (id: string) =>
    apiFetch<{ status: string }>(`/api/projects/${encodeURIComponent(id)}`, { method: "DELETE" }),
  changePassword: (currentPassword: string, newPassword: string) =>
    apiFetch<{ status: string }>("/api/auth/password", {
      method: "POST",
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    }),
  projectRuns: (projectId: string) =>
    apiFetch<PipelineRun[]>(
      `/api/projects/${encodeURIComponent(projectId)}/runs`,
    ),
  startRun: (projectId: string) =>
    apiFetch<PipelineRun>(`/api/projects/${encodeURIComponent(projectId)}/runs`, {
      method: "POST",
    }),
  run: (id: string) => apiFetch<PipelineRun>(`/api/runs/${encodeURIComponent(id)}`),
  artifacts: (runId: string) =>
    apiFetch<Artifact[]>(`/api/runs/${encodeURIComponent(runId)}/artifacts`),
  intelligence: (runId: string) =>
    apiFetch<RouteIntelligenceResponse>(
      `/api/runs/${encodeURIComponent(runId)}/intelligence`,
    ),
  gateSummary: () => apiFetch<GateSummary>("/api/gates/summary"),
  gateEvidence: (projectId: string, gate: string) =>
    apiFetch<GateEvidence>(
      `/api/projects/${encodeURIComponent(projectId)}/gates/${gate}`,
    ),
  awsOnboarding: (region: string, accountId?: string) =>
    apiFetch<AwsOnboarding>(
      `/api/aws/onboarding${queryString({ region, account_id: accountId })}`,
    ),
  awsAccounts: () => apiFetch<AwsAccount[]>("/api/aws/accounts"),
  createAwsAccount: (body: AwsAccountCreate) =>
    apiFetch<AwsAccount>("/api/aws/accounts", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  verifyAwsAccount: (id: string) =>
    apiFetch<AwsAccount>(`/api/aws/accounts/${encodeURIComponent(id)}/verify`, {
      method: "POST",
    }),
  disconnectAwsAccount: (id: string) =>
    apiFetch<{ status: string }>(`/api/aws/accounts/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
  deploymentPreflight: (
    projectId: string,
    params: {
      deployment_id?: string;
      cpu?: number;
      memory?: number;
      desired_count?: number;
      max_tasks?: number;
      aws_account_id?: string;
      container_port?: number;
      health_check_path?: string;
    },
  ) =>
    apiFetch<PreflightSummary>(
      `/api/projects/${encodeURIComponent(projectId)}/deployments/preflight${queryString(params)}`,
    ),
  createDeployment: (projectId: string, body: DeploymentCreateInput) =>
    apiFetch<Deployment>(
      `/api/projects/${encodeURIComponent(projectId)}/deployments`,
      { method: "POST", body: JSON.stringify(body) },
    ),
  projectDeployments: (projectId: string) =>
    apiFetch<Deployment[]>(
      `/api/projects/${encodeURIComponent(projectId)}/deployments`,
    ),
  deploymentAutoscaling: (id: string) =>
    apiFetch<DeploymentAutoscaling>(
      `/api/deployments/${encodeURIComponent(id)}/autoscaling`,
    ),
  updateDeploymentAutoscaling: (
    id: string,
    body: { enabled?: boolean; min_tasks?: number; max_tasks?: number },
  ) =>
    apiFetch<DeploymentAutoscaling>(
      `/api/deployments/${encodeURIComponent(id)}/autoscaling`,
      { method: "PATCH", body: JSON.stringify(body) },
    ),
  deployment: (id: string) =>
    apiFetch<Deployment>(`/api/deployments/${encodeURIComponent(id)}`),
  deploymentFiles: (id: string) =>
    apiFetch<DeploymentFiles>(`/api/deployments/${encodeURIComponent(id)}/files`),
  destroyDeployment: (id: string) =>
    apiFetch<Deployment>(`/api/deployments/${encodeURIComponent(id)}/destroy`, {
      method: "POST",
    }),
  deleteDeployment: (id: string) =>
    apiFetch<{ status: string }>(`/api/deployments/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
  createChatSession: (projectId: string) =>
    apiFetch<ChatSession>("/api/chat/sessions", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId }),
    }),
  chatSession: (id: string) =>
    apiFetch<ChatSession>(`/api/chat/sessions/${encodeURIComponent(id)}`),
  sendChat: (
    sessionId: string,
    message: string,
    uiContext: { page: string; project_id?: string; run_id?: string },
  ) =>
    apiFetch<ChatReply>(
      `/api/chat/sessions/${encodeURIComponent(sessionId)}/messages`,
      {
        method: "POST",
        body: JSON.stringify({ message, ui_context: uiContext }),
      },
    ),
  simulate: (body: {
    scenario: string;
    app: string;
    arm: string;
    seed: number;
    ticks: number;
  }) =>
    apiFetch<Simulation>("/api/simulations/holt", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  adminOverview: () => apiFetch<AdminOverview>("/api/admin/overview"),
  adminUsers: () => apiFetch<AdminUser[]>("/api/admin/users"),
  updateAdminUser: (id: string, body: { role?: string; disabled?: boolean }) =>
    apiFetch<{ status: string }>(`/api/admin/users/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  adminProjects: () => apiFetch<AdminProject[]>("/api/admin/projects"),
  adminDeployments: () => apiFetch<AdminDeployment[]>("/api/admin/deployments"),
  adminRuns: () => apiFetch<AdminRun[]>("/api/admin/runs"),
  adminAudit: () => apiFetch<AuditEvent[]>("/api/admin/audit"),
  createPr: (runId: string, githubPat: string, title: string, body: string) =>
    apiFetch<{ pr_url: string; pull_request: PullRequest }>(`/api/runs/${encodeURIComponent(runId)}/pr`, {
      method: "POST",
      body: JSON.stringify({ github_pat: githubPat, title, body }),
    }),
  pullRequest: (runId: string, refresh = false) =>
    apiFetch<PullRequest>(`/api/runs/${encodeURIComponent(runId)}/pr${refresh ? "?refresh=true" : ""}`),
};
