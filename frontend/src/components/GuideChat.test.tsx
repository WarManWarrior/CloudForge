import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GuideChat, isSafeDeepLink } from "./GuideChat";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CloudForge Guide", () => {
  it("accepts only same-origin application deep links", () => {
    expect(isSafeDeepLink("/projects/abc/routes")).toBe(true);
    expect(isSafeDeepLink("/projects/abc/artifacts?run=run-1")).toBe(true);
    expect(isSafeDeepLink("https://evil.example/")).toBe(false);
    expect(isSafeDeepLink("javascript:alert(1)")).toBe(false);
    expect(isSafeDeepLink("//evil.example/")).toBe(false);
    expect(isSafeDeepLink("/\\evil.example")).toBe(false);
  });

  it("renders response prompts, provider badge, and safe deep links", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/chat/sessions") {
        return new Response(
          JSON.stringify({
            id: "session-1",
            project_id: "project-1",
            provider: "fallback",
            created_at: new Date().toISOString(),
          }),
          { status: 201, headers: { "content-type": "application/json" } },
        );
      }
      if (url === "/api/chat/sessions/session-1/messages") {
        return new Response(
          JSON.stringify({
            reply: "Inspect Gate C evidence next.",
            suggested_prompts: ["Explain the p99 chart"],
            deep_links: ["/projects/project-1/artifacts?run=run-1", "javascript:alert(1)"],
            provider: "fallback",
          }),
          { status: 200, headers: { "content-type": "application/json" } },
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/projects/project-1/routes"]}>
          <GuideChat />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    await userEvent.click(screen.getByRole("button", { name: /ask cloudforge guide/i }));
    await userEvent.type(screen.getByLabelText("Ask CloudForge Guide"), "What next?");
    await userEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByText("Inspect Gate C evidence next.")).toBeInTheDocument();
    expect(screen.getByText("fallback")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /artifacts/i })).toBeInTheDocument();
    expect(screen.queryByText("javascript:alert(1)")).not.toBeInTheDocument();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  });

  it("supports Escape to close and restore focus to the launcher", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/projects/project-1/routes"]}>
          <GuideChat />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const launcher = screen.getByRole("button", { name: /ask cloudforge guide/i });
    await userEvent.click(launcher);
    expect(screen.getByRole("dialog", { name: "CloudForge Guide" })).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(launcher).toHaveFocus();
  });
});
