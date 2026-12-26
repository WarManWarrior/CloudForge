import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

afterEach(() => {
  window.history.pushState({}, "", "/");
  vi.unstubAllGlobals();
});

describe("public routing", () => {
  it("renders the landing page at the root instead of redirecting to login", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/auth/me") || url.includes("/api/auth/refresh")) {
          return new Response(JSON.stringify({ detail: "Authentication required" }), {
            status: 401,
            headers: { "content-type": "application/json" },
          });
        }
        return new Response("{}", {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }),
    );
    window.history.pushState({}, "", "/");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: /Know the bill before you deploy/i }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Get started/i })).toHaveAttribute("href", "/signup");
    expect(screen.getAllByRole("link", { name: /Sign in/i }).some((link) => link.getAttribute("href") === "/login")).toBe(true);
    expect(screen.queryByRole("link", { name: /Operator console/i })).not.toBeInTheDocument();
    expect(document.title).toMatch(/CloudForge$/);
    expect(screen.getByRole("heading", { name: /From repository to your account/i })).toBeInTheDocument();
    // The cost demo and the example report respond to their controls.
    expect(document.querySelector("output")).toHaveTextContent("$35.48");
    fireEvent.click(screen.getByRole("radio", { name: /Large/ }));
    expect(document.querySelector("output")).toHaveTextContent("$62.");
    fireEvent.click(screen.getByRole("button", { name: "Show a failure" }));
    expect(screen.getByText("Stopped. Nothing was created.")).toBeInTheDocument();
  });

  it("keeps the admin console out of an authenticated member session", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path === "/api/auth/me") {
        return new Response(JSON.stringify({ id: "member-1", username: "member", role: "user" }), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }
      if (path === "/api/capabilities") {
        return new Response(JSON.stringify({ research_ui: false }), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ detail: "Not found" }), {
        status: 404,
        headers: { "content-type": "application/json" },
      });
    }));
    window.history.pushState({}, "", "/admin");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Operator sign-in" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Admin console" })).not.toBeInTheDocument();
  });

  it("redirects member sessions from /admin to the separate operator login", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path === "/api/auth/me") {
        return new Response(JSON.stringify({ id: "member-1", username: "member", role: "user" }), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }
      if (path === "/api/capabilities") {
        return new Response(JSON.stringify({ research_ui: false }), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }
      return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
    }));
    window.history.pushState({}, "", "/admin");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Operator sign-in" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Admin console" })).not.toBeInTheDocument();
  });

  it("shows a not-found page instead of silently redirecting", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 401 })));
    window.history.pushState({}, "", "/no-such-page");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(screen.getByText("/no-such-page")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/no-such-page");
  });
});
