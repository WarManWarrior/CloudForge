import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { installFetch, jsonResponse, renderWithApp } from "../test/helpers";
import { parseEgressRows } from "../components/EgressEditor";
import { NewProjectPage } from "./NewProjectPage";
import { ProjectsPage } from "./ProjectsPage";

const project = {
  id: "p-1",
  name: "Ledger API",
  repo_url: "https://github.com/acme/ledger",
  framework: "fastapi",
  status: "ready",
  support_tier: "tier1_native",
  compatibility: null,
  network_policy_egress_allowlist: [],
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-02T10:00:00Z",
};

afterEach(() => vi.unstubAllGlobals());

describe("Projects", () => {
  it("points a new user to the add-project page", async () => {
    installFetch(async () => jsonResponse([]));
    renderWithApp(<ProjectsPage />);
    expect(await screen.findByText("Add your first project")).toBeInTheDocument();
    for (const link of screen.getAllByRole("link", { name: "Add project" })) {
      expect(link).toHaveAttribute("href", "/projects/new");
    }
  });

  it("filters projects by name", async () => {
    installFetch(async () => jsonResponse([project, { ...project, id: "p-2", name: "Billing API", repo_url: "https://github.com/acme/billing" }]));
    renderWithApp(<ProjectsPage />);
    await userEvent.type(await screen.findByLabelText("Search projects"), "ledger");
    expect(screen.getByRole("heading", { name: "Ledger API" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Billing API" })).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("1 project");
  });
});

describe("Add project", () => {
  it("offers the sample app without asking for a token", async () => {
    installFetch(async () => jsonResponse([]));
    renderWithApp(<NewProjectPage />);
    expect(screen.getByLabelText(/GitHub access token/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /sample app/i }));
    expect(screen.getByRole("combobox", { name: "Sample app" })).toHaveValue("fastapi");
    expect(screen.queryByLabelText(/GitHub access token/i)).not.toBeInTheDocument();
  });

  it("sends outbound rules from the form as structured data", async () => {
    let body: Record<string, unknown> = {};
    installFetch(async (_input, init) => {
      if (init?.method === "POST") body = JSON.parse(String(init.body)) as Record<string, unknown>;
      return jsonResponse(init?.method === "POST" ? project : []);
    });
    renderWithApp(<NewProjectPage />);
    await userEvent.type(screen.getByLabelText("Repository URL"), "https://github.com/acme/ledger");
    await userEvent.click(screen.getByText("Advanced options"));
    await userEvent.click(screen.getByRole("button", { name: "Add IP range" }));
    await userEvent.type(screen.getByLabelText("IP range"), "203.0.113.0/24");
    await userEvent.type(screen.getByLabelText("Ports"), ", 5432");
    await userEvent.click(screen.getByRole("button", { name: "Add project" }));
    await vi.waitFor(() => expect(body.source_kind).toBe("github"));
    expect(body.network_policy_egress_allowlist).toEqual([
      { cidr: "203.0.113.0/24", ports: [443, 5432], protocol: "TCP" },
    ]);
  });

  it("rejects domain names and bad ports in outbound rules", () => {
    const row = { id: "1", cidr: "api.example.com", ports: "443", protocol: "TCP" as const };
    expect(parseEgressRows([row]).error).toMatch(/isn't an IP range/);
    expect(parseEgressRows([{ ...row, cidr: "10.0.0.0/8", ports: "99999" }]).error).toMatch(/Ports for/);
    expect(parseEgressRows([{ ...row, cidr: " " }])).toEqual({ rules: [] });
  });
});
