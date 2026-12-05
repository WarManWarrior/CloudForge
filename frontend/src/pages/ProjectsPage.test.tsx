import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProjectsPage } from "./ProjectsPage";

afterEach(() => {
  vi.restoreAllMocks();
});

function renderProjects() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <ProjectsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Projects onboarding", () => {
  it("shows compatibility guidance for supported backend scope", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify([]), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      ),
    );
    renderProjects();
    expect(await screen.findByText(/CloudForge analyzes FastAPI, Flask, and Express API tiers/i)).toBeInTheDocument();
    expect(screen.getByText(/pure React SPA/i)).toBeInTheDocument();
  });

  it("allows selecting the built-in benchmark without exposing a PAT field", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify([]), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      ),
    );
    renderProjects();
    await screen.findByRole("heading", { name: "Projects" });
    await userEvent.click(screen.getByRole("button", { name: /built-in benchmark/i }));
    expect(screen.getByRole("combobox")).toHaveValue("fastapi");
    expect(screen.queryByLabelText(/private repository pat/i)).not.toBeInTheDocument();
  });
});
