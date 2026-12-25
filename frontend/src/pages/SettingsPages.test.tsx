import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Project } from "../api/types";
import { AuthProvider } from "../app/auth";
import { installFetch, jsonResponse, renderWithApp } from "../test/helpers";
import { AccountPage } from "./AccountPage";
import { ProjectSettingsPage } from "./ProjectSettingsPage";

const report = {
  supported: true,
  framework: "fastapi",
  candidates: [
    { framework: "fastapi", path: "services/api" },
    { framework: "express", path: "services/web" },
  ],
  needs_selection: true,
  reason: null,
  port: 8000,
};

const project: Project = {
  id: "p-1",
  name: "Ledger API",
  repo_url: "https://github.com/acme/ledger-api",
  framework: "fastapi",
  status: "ready",
  compatibility: report,
  support_diagnostics: report,
  port_override: 9000,
  aws_region: "us-east-1",
  environment: "prod",
  network_policy_egress_allowlist: [{ cidr: "203.0.113.0/24", ports: [443, 5432], protocol: "TCP" }],
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-02T10:00:00Z",
};

function setup(overrides: Partial<Project> = {}, deleteResponse = () => jsonResponse({ status: "deleted" })) {
  const bodies: Array<Record<string, unknown>> = [];
  const methods: string[] = [];
  let current = { ...project, ...overrides };
  installFetch((_input, init) => {
    const method = init?.method ?? "GET";
    methods.push(method);
    if (method === "DELETE") return deleteResponse();
    if (method === "PATCH") {
      const body = JSON.parse(String(init!.body)) as Record<string, unknown>;
      bodies.push(body);
      current = { ...current, ...(body as Partial<Project>), updated_at: "2026-12-03T10:00:00Z" };
    }
    return jsonResponse(current);
  });
  renderWithApp(<ProjectSettingsPage />, { route: "/projects/p-1/settings", routePattern: "/projects/:projectId/settings" });
  return { bodies, methods };
}

afterEach(() => vi.unstubAllGlobals());

describe("Project settings", () => {
  it("chooses one service of a repository with several", async () => {
    const { bodies } = setup();
    const save = await screen.findByRole("button", { name: "Use this service" });
    expect(save).toBeDisabled();
    await userEvent.click(screen.getByRole("radio", { name: /services\/web/ }));
    await userEvent.click(save);
    await waitFor(() => expect(bodies).toEqual([{ service_path: "services/web" }]));
  });

  it("clears the port with null and keeps the outbound rules", async () => {
    const { bodies } = setup();
    const port = await screen.findByRole("spinbutton", { name: /^Port/ });
    expect(port).toHaveValue(9000);
    await userEvent.clear(port);
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toMatchObject({
      port_override: null,
      health_path_override: null,
      relaxed_security_context: false,
      network_policy_egress_allowlist: project.network_policy_egress_allowlist,
    });
  });

  it("asks before relaxing security", async () => {
    const { bodies } = setup();
    await userEvent.click(await screen.findByLabelText(/must run as root/));
    const accept = screen.getByLabelText(/turns off two security protections/);
    expect(accept).toBeRequired();
    await userEvent.click(accept);
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));
    await waitFor(() =>
      expect(bodies[0]).toMatchObject({ relaxed_security_context: true, acknowledge_relaxed_security: true }),
    );
  });

  it("deletes only after the name is typed, and shows why a delete was refused", async () => {
    const { methods } = setup({}, () => jsonResponse({ detail: "Tear it down first." }, 409));
    await userEvent.click(await screen.findByRole("button", { name: "Delete project" }));
    const dialog = screen.getByRole("dialog", { name: "Delete Ledger API?" });
    const confirm = within(dialog).getByRole("button", { name: "Delete project" });
    await userEvent.click(confirm);
    expect(within(dialog).getByRole("alert")).toHaveTextContent("doesn't match");
    expect(methods).not.toContain("DELETE");
    await userEvent.type(within(dialog).getByRole("textbox"), "Ledger API");
    await userEvent.click(confirm);
    expect(await within(dialog).findByText("Tear it down first.")).toBeInTheDocument();
  });
});

describe("Account", () => {
  function renderAccount(status = 200) {
    const bodies: unknown[] = [];
    installFetch((input, init) => {
      const path = String(input);
      if (path === "/api/auth/password") {
        bodies.push(JSON.parse(String(init!.body)));
        return jsonResponse(status === 200 ? { status: "updated" } : { detail: "Current password is incorrect" }, status);
      }
      if (path === "/api/auth/me") return jsonResponse({ id: "u", username: "alice", role: "user" });
      return jsonResponse({ research_ui: false });
    });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AuthProvider><MemoryRouter><AccountPage /></MemoryRouter></AuthProvider>
      </QueryClientProvider>,
    );
    return bodies;
  }

  async function fill(repeat: string) {
    await userEvent.type(screen.getByLabelText("Current password"), "old password here");
    await userEvent.type(screen.getByLabelText(/^New password(?! again)/), "a new long phrase");
    await userEvent.type(screen.getByLabelText("New password again"), repeat);
    await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  }

  it("catches a mistyped repeat before sending", async () => {
    const bodies = renderAccount();
    await fill("a new long phrasf");
    expect(screen.getByRole("alert")).toHaveTextContent("don't match");
    expect(bodies).toHaveLength(0);
  });

  it("shows the server's reason and stays signed in", async () => {
    const bodies = renderAccount(403);
    await fill("a new long phrase");
    expect(await screen.findByText("Current password is incorrect")).toBeInTheDocument();
    expect(bodies).toEqual([{ current_password: "old password here", new_password: "a new long phrase" }]);
    expect(await screen.findByText("alice")).toBeInTheDocument();
  });
});
