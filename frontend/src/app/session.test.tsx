import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { jsonResponse } from "../test/helpers";

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.pushState({}, "", "/");
});

describe("session check", () => {
  it("offers a retry instead of the login page when the check is rate limited", async () => {
    let limited = true;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path === "/api/auth/me") {
        return limited
          ? jsonResponse({ detail: "Too Many Requests" }, 429)
          : jsonResponse({ id: "u1", username: "member", role: "user" });
      }
      if (path === "/api/capabilities") return jsonResponse({ research_ui: false });
      return jsonResponse([]);
    }));
    window.history.pushState({}, "", "/projects");
    render(<App />);
    expect(await screen.findByText(/couldn't check your session/i)).toBeInTheDocument();
    expect(window.location.pathname).toBe("/projects");

    limited = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Projects" })).toBeInTheDocument();
  });
});
