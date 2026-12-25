import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GuideChat, isSafeDeepLink, openGuide } from "./GuideChat";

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
          <button type="button" onClick={openGuide}>Help</button>
          <GuideChat />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    await userEvent.click(screen.getByRole("button", { name: "Help" }));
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
          <button type="button" onClick={openGuide}>Help</button>
          <GuideChat />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const launcher = screen.getByRole("button", { name: "Help" });
    await userEvent.click(launcher);
    expect(screen.getByRole("dialog", { name: "CloudForge Guide" })).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(launcher).toHaveFocus();
  });

  it("starts a new session when the project changes and keeps the user's message", async () => {
    const created: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const json = (body: unknown) =>
        new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
      if (String(input) === "/api/chat/sessions") {
        const id = (JSON.parse(String(init?.body)) as { project_id: string }).project_id;
        created.push(id);
        return json({ id: `s-${id}`, project_id: id, provider: "fallback", created_at: "" });
      }
      return json({ reply: `via ${String(input)}`, suggested_prompts: [], deep_links: [], provider: "fallback" });
    }));
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/projects/one"]}>
          <Link to="/projects/two">Switch project</Link>
          <button type="button" onClick={openGuide}>Help</button>
          <GuideChat />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "Help" }));
    await userEvent.type(screen.getByLabelText("Ask CloudForge Guide"), "First question");
    await userEvent.click(screen.getByRole("button", { name: "Send message" }));
    expect(await screen.findByText(/s-one/)).toBeInTheDocument();
    expect(screen.getByText("First question")).toBeInTheDocument();

    await userEvent.click(screen.getByText("Switch project"));
    await waitFor(() => expect(screen.queryByText("First question")).not.toBeInTheDocument());
    await userEvent.type(screen.getByLabelText("Ask CloudForge Guide"), "Second question");
    await userEvent.click(screen.getByRole("button", { name: "Send message" }));
    expect(await screen.findByText(/s-two/)).toBeInTheDocument();
    expect(created).toEqual(["one", "two"]);
  });
});
