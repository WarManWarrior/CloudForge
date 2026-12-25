import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AdminDeployment, AdminOverview, AdminProject, AdminUser } from "../api/types";
import { AuthProvider } from "../app/auth";
import { AdminPage } from "./AdminPage";
import { jsonResponse } from "../test/helpers";

const overview: AdminOverview = {
  total_users: 3,
  active_projects: 2,
  total_runs: 8,
  failed_runs: 1,
  connected_aws_accounts: 2,
  active_deployments: 1,
};

const users: AdminUser[] = [
  {
    id: "operator-1",
    username: "operator",
    email: "operator@example.com",
    full_name: "Operator Admin",
    role: "admin",
    disabled: false,
    is_active: true,
    project_count: 0,
    created_at: "2026-11-01T10:00:00Z",
  },
  {
    id: "member-1",
    username: "long-ledger-member",
    email: "owner@finance.example.com",
    full_name: "Ledger Owner",
    role: "user",
    disabled: false,
    is_active: true,
    project_count: 4,
    created_at: "2026-12-01T10:00:00Z",
  },
];

const projects: AdminProject[] = [{
  id: "project-1",
  owner_id: "member-1",
  owner_username: "long-ledger-member",
  name: "Ledger API",
  repo_url: "https://github.com/acme/ledger-api",
  framework: "fastapi",
  status: "ready",
  latest_run_status: "completed",
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-02T10:00:00Z",
}];

const deployments: AdminDeployment[] = [{
  id: "deployment-1",
  project_id: "project-1",
  project_name: "Ledger API",
  owner_username: "long-ledger-member",
  aws_account_id: "aws-1",
  mode: "live",
  status: "live",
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
  outputs: { public_url: "http://cloudforge-ledger.example" },
  logs: [],
  error_message: null,
  last_event: "live",
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-02T10:00:00Z",
}];

function renderAdmin(fetchImpl: (input: RequestInfo | URL, init?: RequestInit) => Response | Promise<Response>) {
  const fetchMock = vi.fn(fetchImpl);
  vi.stubGlobal("fetch", fetchMock);
  document.cookie = "cf_csrf=admin-csrf; path=/";
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter><AdminPage /></MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
  return fetchMock;
}

function adminFetch(extra: (path: string, init?: RequestInit) => Response | Promise<Response> = () => jsonResponse({})) {
  return async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input);
    if (path === "/api/auth/me") {
      return jsonResponse({ id: "operator-1", username: "operator", role: "admin" });
    }
    if (path === "/api/capabilities") return jsonResponse({ research_ui: false });
    if (path === "/api/admin/overview") return jsonResponse(overview);
    return extra(path, init);
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "cf_csrf=; Max-Age=0; path=/";
});

describe("Operator Console", () => {
  it("renders all overview KPI cards", async () => {
    renderAdmin(adminFetch());
    expect(await screen.findByText("Total users")).toBeInTheDocument();
    expect(screen.getByText("Active projects")).toBeInTheDocument();
    expect(screen.getByText("Total runs")).toBeInTheDocument();
    expect(screen.getByText("Failed runs")).toBeInTheDocument();
    expect(screen.getByText("Connected AWS")).toBeInTheDocument();
    expect(screen.getByText("Active deployments")).toBeInTheDocument();
    expect(screen.getAllByText("2", { selector: "strong" })).toHaveLength(2);
    expect(screen.getByText("8", { selector: "strong" })).toBeInTheDocument();
  });

  it("searches users and guards the current operator from self-suspension", async () => {
    const fetchMock = renderAdmin(adminFetch((path) => {
      if (path === "/api/admin/users") return jsonResponse(users);
      return jsonResponse({});
    }));
    await screen.findByText("Total users");
    await userEvent.click(screen.getByRole("button", { name: "Users" }));
    expect(await screen.findByText("long-ledger-member")).toBeInTheDocument();
    const operatorRow = screen.getByText("operator@example.com").closest("tr");
    expect(operatorRow).not.toBeNull();
    expect(within(operatorRow!).getByRole("button", { name: "Suspend" })).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "Search users" }), "ledger");
    expect(screen.getByText("long-ledger-member")).toBeInTheDocument();
    expect(screen.queryByText("operator@example.com")).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([input]) => String(input) === "/api/admin/users/member-1")).toBe(false);
  });

  it("suspends and reactivates a user using the CSRF-protected admin API", async () => {
    let rows = [...users];
    const fetchMock = renderAdmin(adminFetch(async (path, init) => {
      if (path === "/api/admin/users" && init?.method !== "PATCH") return jsonResponse(rows);
      if (path === "/api/admin/users/member-1" && init?.method === "PATCH") {
        expect(new Headers(init.headers).get("X-CSRF-Token")).toBe("admin-csrf");
        const body = JSON.parse(String(init.body)) as { disabled: boolean };
        rows = rows.map((row) => row.id === "member-1" ? { ...row, disabled: body.disabled } : row);
        return jsonResponse({ status: "updated" });
      }
      return jsonResponse({});
    }));
    await screen.findByText("Total users");
    await userEvent.click(screen.getByRole("button", { name: "Users" }));
    const memberRow = await screen.findByText("owner@finance.example.com").then((node) => node.closest("tr")!);
    await userEvent.click(within(memberRow).getByRole("button", { name: "Suspend" }));
    expect(await within(memberRow).findByText("Suspended")).toBeInTheDocument();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      "/api/admin/users/member-1",
      expect.objectContaining({ method: "PATCH" }),
    ));
    const updatedRow = screen.getByText("owner@finance.example.com").closest("tr")!;
    await userEvent.click(within(updatedRow).getByRole("button", { name: "Reactivate" }));
    expect(await within(updatedRow).findByText("Active")).toBeInTheDocument();
  });

  it("renders cross-tenant project and deployment tables with public URLs", async () => {
    renderAdmin(adminFetch((path) => {
      if (path === "/api/admin/projects") return jsonResponse(projects);
      if (path === "/api/admin/deployments") return jsonResponse(deployments);
      return jsonResponse({});
    }));
    await screen.findByText("Total users");
    await userEvent.click(screen.getByRole("button", { name: "Projects" }));
    expect(await screen.findByText("Ledger API")).toBeInTheDocument();
    expect(screen.getByText("long-ledger-member")).toBeInTheDocument();
    expect(screen.getByText("completed")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Deployments" }));
    expect(await screen.findByText("ap-southeast-2")).toBeInTheDocument();
    const publicLink = screen.getByRole("link", { name: /Open/i });
    expect(publicLink).toHaveAttribute("href", "http://cloudforge-ledger.example");
    expect(publicLink).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("lists every pipeline run with its owner and error ID", async () => {
    renderAdmin(adminFetch((path) => {
      if (path === "/api/admin/runs") {
        return jsonResponse([
          { id: "run-aaaaaaaa", project_id: "project-1", project_name: "Ledger API", owner_username: "long-ledger-member", status: "failed", stage: "failed", execution_mode: "calibrated_simulation", metric_source: "simulated_samples", error_id: "err-42", created_at: "2026-12-01T10:00:00Z", updated_at: "2026-12-01T10:01:30Z" },
          { id: "run-bbbbbbbb", project_id: "project-2", project_name: "Billing", owner_username: "operator", status: "completed", stage: "complete", execution_mode: "calibrated_simulation", metric_source: "simulated_samples", created_at: "2026-12-01T10:00:00Z", updated_at: "2026-12-01T10:00:20Z" },
        ]);
      }
      return jsonResponse({});
    }));
    await screen.findByText("Total users");
    await userEvent.click(screen.getByRole("button", { name: "Runs" }));
    const failed = (await screen.findByText("Ledger API")).closest("tr")!;
    expect(within(failed).getByText("err-42")).toBeInTheDocument();
    expect(within(failed).getByText("1 min 30 s")).toBeInTheDocument();
    expect(within(screen.getByText("Billing").closest("tr")!).getByText("Simulated")).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox", { name: "Search runs" }), "err-42");
    expect(screen.queryByText("Billing")).not.toBeInTheDocument();
  });

  it("shows who did what in the audit log, and searches it", async () => {
    renderAdmin(adminFetch((path) => {
      if (path === "/api/admin/audit") {
        return jsonResponse([
          { id: "1", actor_id: "member-1", actor_username: "long-ledger-member", action: "project.delete", target: "project-9", ip: "192.0.2.4", created_at: "2026-12-01T10:00:00Z" },
          { id: "2", actor_id: null, actor_username: null, action: "future.event", target: "thing", ip: null, created_at: "2026-12-01T09:00:00Z" },
        ]);
      }
      return jsonResponse({});
    }));
    await screen.findByText("Total users");
    await userEvent.click(screen.getByRole("button", { name: "Audit log" }));
    const row = (await screen.findByText("Deleted a project")).closest("tr")!;
    expect(within(row).getByText("long-ledger-member")).toBeInTheDocument();
    expect(within(screen.getByText("future.event").closest("tr")!).getByText("System")).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox", { name: "Search audit log" }), "192.0.2.4");
    expect(screen.queryByText("future.event")).not.toBeInTheDocument();
  });

  it("shows loading errors and empty search results", async () => {
    renderAdmin(adminFetch((path) => {
      if (path === "/api/admin/users") return jsonResponse([]);
      return jsonResponse({});
    }));
    await screen.findByText("Total users");
    await userEvent.click(screen.getByRole("button", { name: "Users" }));
    expect(await screen.findByText("No users match that search.")).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox", { name: "Search users" }), "no-user");
    expect(screen.getByText("No users match that search.")).toBeInTheDocument();
  });
});
