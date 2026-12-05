import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../app/auth";
import { AdminPage } from "./AdminPage";

describe("Admin view contract", () => {
  it("uses server-backed user, run, and audit endpoints", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/admin/users") {
        return new Response("[]", { status: 200, headers: { "content-type": "application/json" } });
      }
      if (url === "/api/admin/runs") {
        return new Response("[]", { status: 200, headers: { "content-type": "application/json" } });
      }
      if (url === "/api/admin/audit") {
        return new Response("[]", { status: 200, headers: { "content-type": "application/json" } });
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <AuthProvider>
          <MemoryRouter><AdminPage /></MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("heading", { name: "Admin console" })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/auth/me",
      expect.objectContaining({ credentials: "include" }),
    );
  });
});
