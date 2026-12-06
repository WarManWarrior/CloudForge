import { z } from "zod";
import type {
  AdminUser,
  Artifact,
  AuditEvent,
  Capabilities,
  ChatReply,
  ChatSession,
  GateEvidence,
  GateSummary,
  PipelineRun,
  Project,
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
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = csrfToken();
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  const response = await fetch(path, {
    ...options,
    method,
    headers,
    credentials: "include",
    redirect: "error",
  });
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

export const api = {
  me: () => apiFetch<User>("/api/auth/me"),
  capabilities: () => apiFetch<Capabilities>("/api/capabilities"),
  refresh: () => apiFetch<User>("/api/auth/refresh", { method: "POST" }),
  login: (username: string, password: string) =>
    apiFetch<User>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  register: (username: string, password: string) =>
    apiFetch<User>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  logout: () => apiFetch<{ status: string }>("/api/auth/logout", { method: "POST" }),
  projects: () => apiFetch<Project[]>("/api/projects"),
  project: (id: string) => apiFetch<Project>(`/api/projects/${encodeURIComponent(id)}`),
  createProject: (body: Record<string, unknown>) =>
    apiFetch<Project>("/api/projects", { method: "POST", body: JSON.stringify(body) }),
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
  adminUsers: () => apiFetch<AdminUser[]>("/api/admin/users"),
  updateAdminUser: (id: string, body: { role?: string; disabled?: boolean }) =>
    apiFetch<{ status: string }>(`/api/admin/users/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  adminRuns: () => apiFetch<PipelineRun[]>("/api/admin/runs"),
  audit: () => apiFetch<AuditEvent[]>("/api/admin/audit"),
  createPr: (runId: string, githubPat: string, title: string, body: string) =>
    apiFetch<{ pr_url: string }>(`/api/runs/${encodeURIComponent(runId)}/pr`, {
      method: "POST",
      body: JSON.stringify({ github_pat: githubPat, title, body }),
    }),
};
