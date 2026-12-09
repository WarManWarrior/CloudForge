import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ResearchGate } from "./App";
import { AuthProvider } from "./auth";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function renderGate() {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={["/evidence"]}>
        <Routes>
          <Route
            path="/evidence"
            element={
              <ResearchGate>
                <h1>Research area</h1>
              </ResearchGate>
            }
          />
          <Route path="/projects" element={<h1>Projects home</h1>} />
        </Routes>
      </MemoryRouter>
    </AuthProvider>,
  );
}

function sessionFetch(capabilities: Promise<Response>) {
  return vi.fn(async (input: RequestInfo | URL) => {
    const path = String(input);
    if (path === "/api/auth/me") {
      return jsonResponse({ id: "u1", username: "member", role: "user" });
    }
    if (path === "/api/capabilities") return capabilities;
    return jsonResponse({}, 404);
  });
}

afterEach(() => vi.unstubAllGlobals());

describe("ResearchGate capability loading", () => {
  it("waits for capabilities before rendering the research view", async () => {
    let resolveCapabilities!: (response: Response) => void;
    const capabilities = new Promise<Response>((resolve) => {
      resolveCapabilities = resolve;
    });
    vi.stubGlobal("fetch", sessionFetch(capabilities));

    renderGate();

    expect(await screen.findByText("Checking research access")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Projects home" })).not.toBeInTheDocument();

    resolveCapabilities(jsonResponse({ research_ui: true }));

    expect(await screen.findByRole("heading", { name: "Research area" })).toBeInTheDocument();
  });

  it("redirects only after capabilities resolve with research disabled", async () => {
    vi.stubGlobal("fetch", sessionFetch(Promise.resolve(jsonResponse({ research_ui: false }))));

    renderGate();

    expect(await screen.findByRole("heading", { name: "Projects home" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Research area" })).not.toBeInTheDocument();
  });
});
