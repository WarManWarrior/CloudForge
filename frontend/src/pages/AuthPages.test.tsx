import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuthProvider } from "../app/auth";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AdminLoginPage } from "./AdminLoginPage";
import { LoginPage } from "./LoginPage";
import { SignupPage } from "./SignupPage";
import { jsonResponse } from "../test/helpers";

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "cf_csrf=; Max-Age=0; path=/";
});

function LocationText() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}</output>;
}

function renderAuth(
  page: "login" | "signup" | "admin",
  fetchHandler: (input: RequestInfo | URL, init?: RequestInit) => Response | Promise<Response>,
  initialRoute?: string,
) {
  vi.stubGlobal("fetch", vi.fn(fetchHandler));
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const route = initialRoute ?? (page === "login" ? "/login" : page === "signup" ? "/signup" : "/admin/login");
  return render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <MemoryRouter initialEntries={[route]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/signup" element={<SignupPage />} />
            <Route path="/admin/login" element={<AdminLoginPage />} />
            <Route path="/projects" element={<h1>Workspace projects</h1>} />
            <Route path="/admin" element={<h1>Operator overview</h1>} />
          </Routes>
          <LocationText />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

const unauthenticated = async (input: RequestInfo | URL) => {
  const path = String(input);
  if (path === "/api/auth/me" || path === "/api/auth/refresh") {
    return jsonResponse({ detail: "Authentication required" }, 401);
  }
  if (path === "/api/auth/login" || path === "/api/admin/login") {
    return jsonResponse({ detail: "Invalid credentials" }, 401);
  }
  return jsonResponse({}, 200);
};

describe("customer authentication", () => {
  it("submits username-or-email credentials and redirects into the workspace", async () => {
    const calls: string[] = [];
    renderAuth("login", async (input, init) => {
      const path = String(input);
      calls.push(path);
      if (path === "/api/auth/login") {
        expect(JSON.parse(String(init?.body))).toEqual({
          username: "user@example.com",
          password: "correct horse battery",
        });
        return jsonResponse({ id: "u-1", username: "user", role: "user" });
      }
      if (path.includes("/api/auth/")) return jsonResponse({ detail: "Authentication required" }, 401);
      return jsonResponse({});
    });

    await userEvent.type(screen.getByLabelText("Username or email"), "user@example.com");
    await userEvent.type(document.querySelector<HTMLInputElement>('input[autocomplete="current-password"]')!, "correct horse battery");
    await userEvent.click(screen.getByRole("button", { name: /^Sign in$/ }));

    expect(await screen.findByRole("heading", { name: "Workspace projects" })).toBeInTheDocument();
    expect(calls).toContain("/api/auth/login");
  });

  it("renders distinct invalid-credentials and suspended-account responses", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(unauthenticated);
    renderAuth("login", fetchMock);
    await user.type(screen.getByLabelText("Username or email"), "person");
    await user.type(document.querySelector<HTMLInputElement>('input[autocomplete="current-password"]')!, "password");
    await user.click(screen.getByRole("button", { name: /^Sign in$/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/combination is not valid/i);

    fetchMock.mockImplementation(async (input) => {
      if (String(input) === "/api/auth/login") {
        return jsonResponse({ detail: "Account is suspended" }, 403);
      }
      return jsonResponse({ detail: "Authentication required" }, 401);
    });
    await user.click(screen.getByRole("button", { name: /^Sign in$/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/account is suspended/i);
  });

  it("validates signup password length live and posts member registration fields", async () => {
    const calls: Array<{ path: string; body?: Record<string, unknown> }> = [];
    renderAuth("signup", async (input, init) => {
      const path = String(input);
      const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : undefined;
      calls.push({ path, body });
      if (path === "/api/auth/register") {
        return jsonResponse({ id: "u-1", username: "newuser", role: "user" }, 201);
      }
      if (path === "/api/auth/login") {
        return jsonResponse({ id: "u-1", username: "newuser", role: "user" });
      }
      return jsonResponse({ detail: "Authentication required" }, 401);
    });

    const submit = screen.getByRole("button", { name: /Create workspace/i });
    expect(submit).toBeDisabled();
    await userEvent.type(document.querySelector<HTMLInputElement>('input[autocomplete="username"]')!, "newuser");
    await userEvent.type(screen.getByLabelText("Email"), "newuser@example.com");
    await userEvent.type(screen.getByLabelText("Full name optional"), "New User");
    await userEvent.type(document.querySelector<HTMLInputElement>('input[autocomplete="new-password"]')!, "short");
    expect(screen.getByText(/more characters/i)).toBeInTheDocument();
    expect(submit).toBeDisabled();
    await userEvent.clear(document.querySelector<HTMLInputElement>('input[autocomplete="new-password"]')!);
    await userEvent.type(document.querySelector<HTMLInputElement>('input[autocomplete="new-password"]')!, "correct horse battery");
    expect(submit).toBeEnabled();
    await userEvent.click(submit);

    expect(await screen.findByRole("heading", { name: "Workspace projects" })).toBeInTheDocument();
    const registration = calls.find((call) => call.path === "/api/auth/register");
    expect(registration?.body).toMatchObject({
      username: "newuser",
      email: "newuser@example.com",
      full_name: "New User",
      password: "correct horse battery",
    });
  });
});

describe("operator authentication boundary", () => {
  it("uses only the admin login endpoint and reports a non-admin rejection", async () => {
    const calls: string[] = [];
    renderAuth("admin", async (input) => {
      const path = String(input);
      calls.push(path);
      if (path === "/api/admin/login") return jsonResponse({ detail: "Administrator access required" }, 403);
      return jsonResponse({ detail: "Authentication required" }, 401);
    });
    await userEvent.type(screen.getByLabelText("Operator username or email"), "member");
    await userEvent.type(screen.getByLabelText("Password"), "password");
    await userEvent.click(screen.getByRole("button", { name: /Open operator console/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/does not have operator access/i);
    expect(calls).toContain("/api/admin/login");
    expect(calls).not.toContain("/api/auth/login");
  });

});
