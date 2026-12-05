import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../app/auth";
import { AppShell } from "./AppShell";

function renderShell(role: "user" | "admin") {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ id: "user-1", username: "operator", role }),
        { status: 200, headers: { "content-type": "application/json" } },
      ),
    ),
  );
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <AuthProvider>
        <MemoryRouter initialEntries={["/projects"]}>
          <AppShell><h1>Test view</h1></AppShell>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe("role-aware app navigation", () => {
  it("does not show Admin Console to a user role", async () => {
    renderShell("user");
    await screen.findByText("operator");
    expect(screen.queryByRole("link", { name: /admin console/i })).not.toBeInTheDocument();
  });

  it("shows Admin Console for an admin role", async () => {
    renderShell("admin");
    await waitFor(() => {
      expect(screen.getByRole("link", { name: /admin console/i })).toBeInTheDocument();
    });
  });
});
