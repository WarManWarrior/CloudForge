import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, SESSION_EXPIRED_EVENT, apiFetch } from "./client";

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "cf_csrf=; Max-Age=0; path=/";
});

describe("apiFetch session refresh", () => {
  it("refreshes once, retries the expired request, and reuses the rotated CSRF token", async () => {
    const calls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input);
      calls.push(`${init?.method ?? "GET"} ${path}`);
      if (path === "/api/projects/p-1/deployments" && calls.length === 1) {
        return json({ detail: "Authentication required" }, 401);
      }
      if (path === "/api/auth/refresh") {
        document.cookie = "cf_csrf=fresh-token; path=/";
        return json({ id: "u1", username: "member", role: "user" });
      }
      return json({ id: "deployment-1", status: "queued" }, 201);
    });
    vi.stubGlobal("fetch", fetchMock);
    document.cookie = "cf_csrf=stale-token; path=/";

    const result = await apiFetch<{ id: string }>("/api/projects/p-1/deployments", {
      method: "POST",
      body: JSON.stringify({ mode: "dry_run" }),
    });

    expect(result).toMatchObject({ id: "deployment-1" });
    expect(calls).toEqual([
      "POST /api/projects/p-1/deployments",
      "POST /api/auth/refresh",
      "POST /api/projects/p-1/deployments",
    ]);
    const retry = fetchMock.mock.calls[2][1] as RequestInit;
    expect(new Headers(retry.headers).get("X-CSRF-Token")).toBe("fresh-token");
  });

  it("surfaces the original error and announces expiry when the refresh fails", async () => {
    const events: Event[] = [];
    const listener = (event: Event) => events.push(event);
    window.addEventListener(SESSION_EXPIRED_EVENT, listener);
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path === "/api/auth/refresh") {
        return json({ detail: "Refresh token expired" }, 401);
      }
      return json({ detail: "Authentication required" }, 401);
    });
    vi.stubGlobal("fetch", fetchMock);

    try {
      await expect(apiFetch("/api/projects")).rejects.toMatchObject({
        status: 401,
        message: "Authentication required",
      } satisfies Partial<ApiError>);
      expect(events).toHaveLength(1);
      expect(fetchMock).toHaveBeenCalledTimes(2);
    } finally {
      window.removeEventListener(SESSION_EXPIRED_EVENT, listener);
    }
  });

  it("never tries to refresh for authentication endpoints", async () => {
    const fetchMock = vi.fn(async () =>
      json({ detail: "Invalid username or password" }, 401),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      apiFetch("/api/auth/login", { method: "POST", body: JSON.stringify({}) }),
    ).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("shares one refresh across concurrent expired requests", async () => {
    let refreshed = false;
    let refreshCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path === "/api/auth/refresh") {
        refreshCalls += 1;
        await new Promise((resolve) => setTimeout(resolve, 5));
        refreshed = true;
        return json({ id: "u1", username: "member", role: "user" });
      }
      if (!refreshed) return json({ detail: "Authentication required" }, 401);
      return json([]);
    });
    vi.stubGlobal("fetch", fetchMock);

    const [projects, accounts] = await Promise.all([
      apiFetch<unknown[]>("/api/projects"),
      apiFetch<unknown[]>("/api/aws/accounts"),
    ]);

    expect(projects).toEqual([]);
    expect(accounts).toEqual([]);
    expect(refreshCalls).toBe(1);
  });
});
