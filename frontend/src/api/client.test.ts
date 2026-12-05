import { afterEach, describe, expect, it, vi } from "vitest";
import { api, apiFetch } from "./client";

afterEach(() => {
  vi.restoreAllMocks();
  document.cookie = "cf_csrf=; Max-Age=0; path=/";
});

describe("same-origin API client security", () => {
  it("uses cookie credentials and double-submit CSRF on mutations", async () => {
    document.cookie = "cf_csrf=csrf-test-token; path=/";
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: "ok" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await apiFetch("/api/projects", {
      method: "POST",
      body: JSON.stringify({ name: "test" }),
    });

    const [, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(options.credentials).toBe("include");
    expect(new Headers(options.headers).get("X-CSRF-Token")).toBe("csrf-test-token");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/projects");
  });

  it("does not send a CSRF header on safe reads", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    await apiFetch("/api/projects");
    const [, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(new Headers(options.headers).has("X-CSRF-Token")).toBe(false);
    expect(options.credentials).toBe("include");
  });

  it("rejects non-relative or protocol-relative API paths", async () => {
    await expect(apiFetch("https://evil.example/api")).rejects.toThrow(
      "API paths must be same-origin",
    );
    await expect(apiFetch("//evil.example/api")).rejects.toThrow(
      "API paths must be same-origin",
    );
  });

  it("sends a GitHub PAT only in the one-shot API request body", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ pr_url: "https://github.com/acme/api/pull/4" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const pat = "ghp_example-one-request-only";
    const result = await api.createPr("run-1", pat, "Review", "Generated files");
    expect(result.pr_url).toBe("https://github.com/acme/api/pull/4");
    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/runs/run-1/pr");
    expect(String(options.body)).toContain(pat);
    expect(document.cookie).not.toContain(pat);
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });
});
