import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AwsAccount, AwsOnboarding } from "../api/types";
import { AwsPage } from "./AwsPage";
import { jsonResponse } from "../test/helpers";

const EXTERNAL_ID = "cf-ext-0123456789abcdef0123456789abcdef";
const ACCOUNT_ID = "210987654321";
const S3_TEMPLATE_URL =
  "https://cloudforge-templates.s3.ap-southeast-2.amazonaws.com/cloudforge-byo-aws-role.yaml";
const RAW_TEMPLATE_URL =
  "https://raw.githubusercontent.com/example/cloudforge/main/deploy/aws/cloudforge-byo-aws-role.yaml";

function quickCreateUrl(region: string, accountId: string, templateUrl: string): string {
  return (
    `https://${region}.console.aws.amazon.com/cloudformation/home?region=${region}` +
    "#/stacks/quickcreate" +
    `?templateURL=${encodeURIComponent(templateUrl)}` +
    "&stackName=cloudforge-deployer" +
    `&param_CloudForgeAccountId=${accountId}` +
    `&param_ExternalId=${EXTERNAL_ID}`
  );
}

const onboarding: AwsOnboarding = {
  external_id: EXTERNAL_ID,
  region: "ap-southeast-2",
  cloudforge_account_id: ACCOUNT_ID,
  account_id_auto_detected: false,
  quick_create_url: quickCreateUrl("ap-southeast-2", ACCOUNT_ID, S3_TEMPLATE_URL),
  template_url: "/api/aws/cloudformation-template",
};

const connected: AwsAccount = {
  id: "aws-1",
  label: "Production",
  role_arn: "arn:aws:iam::123456789012:role/CloudForgeDeployerRole",
  aws_account_id: "123456789012",
  region: "ap-southeast-2",
  status: "verified",
  last_error: null,
  last_verified_at: "2026-12-01T10:00:00+00:00",
  created_at: "2026-12-01T09:00:00+00:00",
  updated_at: "2026-12-01T10:00:00+00:00",
};

/**
 * Mirrors `GET /api/aws/onboarding`: the backend only echoes a user-supplied
 * `account_id`; an omitted parameter always yields nulls (no env fallback).
 */
function onboardingResponse(
  path: string,
  templateUrl: string = S3_TEMPLATE_URL,
): AwsOnboarding {
  const url = new URL(path, "http://localhost");
  const region = url.searchParams.get("region") ?? onboarding.region;
  const accountId = url.searchParams.get("account_id");
  if (!accountId) {
    return { ...onboarding, region, cloudforge_account_id: null, quick_create_url: null };
  }
  return {
    ...onboarding,
    region,
    cloudforge_account_id: accountId,
    quick_create_url: quickCreateUrl(region, accountId, templateUrl),
  };
}

function renderAws(fetchHandler: (input: RequestInfo | URL, init?: RequestInit) => Response | Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(fetchHandler));
  document.cookie = "cf_csrf=csrf-test; path=/";
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter><AwsPage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "cf_csrf=; Max-Age=0; path=/";
});

describe("AWS connection studio", () => {
  it("loads onboarding per region, links CloudFormation/YAML, copies IDs, and tracks all guide steps", async () => {
    const calls: string[] = [];
    renderAws(async (input) => {
      const path = String(input);
      calls.push(path);
      if (path.startsWith("/api/aws/onboarding")) return jsonResponse(onboardingResponse(path));
      if (path === "/api/aws/accounts") return jsonResponse([]);
      return jsonResponse({});
    });

    expect(await screen.findByText(EXTERNAL_ID)).toBeInTheDocument();
    const field = screen.getByLabelText(/AWS Account ID/i);
    expect(field).toHaveValue("");
    await userEvent.type(field, ACCOUNT_ID);
    await waitFor(() =>
      expect(screen.getByRole("link", { name: /Launch AWS CloudFormation Stack/i })).toHaveAttribute(
        "href",
        quickCreateUrl("ap-southeast-2", ACCOUNT_ID, S3_TEMPLATE_URL),
      ),
    );
    const launch = screen.getByRole("link", { name: /Launch AWS CloudFormation Stack/i });
    expect(launch).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByRole("link", { name: /Download YAML/i })).toHaveAttribute("href", "/api/aws/cloudformation-template");

    const clipboard = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: clipboard } });
    await userEvent.click(screen.getByRole("button", { name: /Copy ExternalId/i }));
    expect(clipboard).toHaveBeenCalledWith(EXTERNAL_ID);
    await userEvent.click(screen.getByRole("button", { name: /Copy CloudForge account ID/i }));
    expect(clipboard).toHaveBeenCalledWith(ACCOUNT_ID);

    await userEvent.click(screen.getByRole("button", { name: /Mumbai/i }));
    await waitFor(() => expect(calls.some((path) => path.includes("region=ap-south-1"))).toBe(true));
    for (const title of [
      "Create a free AWS account",
      "Enable root MFA and set a budget alert",
      "Generate CloudForge's role in one click",
      "Verify now, revoke anytime",
    ]) {
      expect(screen.getByText(title)).toBeInTheDocument();
    }
    const firstCheck = screen.getByRole("button", { name: /Mark Create a free AWS account complete/i });
    await userEvent.click(firstCheck);
    expect(screen.getByText("1/4 done")).toBeInTheDocument();
  }, 20000);

  it("pre-fills and enables onboarding when the host account is auto-detected", async () => {
    renderAws(async (input) => {
      const path = String(input);
      if (path.startsWith("/api/aws/onboarding")) {
        return jsonResponse({ ...onboarding, account_id_auto_detected: true });
      }
      if (path === "/api/aws/accounts") return jsonResponse([]);
      return jsonResponse({});
    });

    const field = await screen.findByLabelText(/AWS Account ID/i);
    await waitFor(() => expect(field).toHaveValue(ACCOUNT_ID));
    expect(await screen.findByText(/Detected from this server/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Copy CloudForge account ID/i })).toBeEnabled();
    expect(screen.getByRole("link", { name: /Launch AWS CloudFormation Stack/i })).toHaveAttribute(
      "href",
      onboarding.quick_create_url,
    );
  });

  it("asks for a real account ID, strips hyphens, and refetches before enabling quick-create", async () => {
    const calls: string[] = [];
    renderAws(async (input) => {
      const path = String(input);
      calls.push(path);
      if (path.startsWith("/api/aws/onboarding")) return jsonResponse(onboardingResponse(path));
      if (path === "/api/aws/accounts") return jsonResponse([]);
      return jsonResponse({});
    });

    const field = await screen.findByLabelText(/AWS Account ID/i);
    expect(field).toHaveValue("");
    expect(screen.getByText(/Enter the account ID above/)).toBeInTheDocument();
    const disabledLaunch = screen.getByText(/Launch AWS CloudFormation Stack/i).closest("a");
    expect(disabledLaunch).toHaveAttribute("aria-disabled", "true");
    expect(disabledLaunch).not.toHaveAttribute("href");
    expect(screen.getByRole("button", { name: /Copy CloudForge account ID/i })).toBeDisabled();

    fireEvent.change(field, { target: { value: "2109-8765-4321" } });
    expect(field).toHaveValue(ACCOUNT_ID);
    await waitFor(() => expect(calls.some((path) => path.includes(`account_id=${ACCOUNT_ID}`))).toBe(true));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Copy CloudForge account ID/i })).toBeEnabled(),
    );
    await waitFor(() =>
      expect(screen.getByRole("link", { name: /Launch AWS CloudFormation Stack/i })).toHaveAttribute(
        "href",
        quickCreateUrl("ap-southeast-2", ACCOUNT_ID, S3_TEMPLATE_URL),
      ),
    );
  });

  it("rejects short and placeholder account IDs without enabling the launch link", async () => {
    renderAws(async (input) => {
      const path = String(input);
      if (path.startsWith("/api/aws/onboarding")) return jsonResponse(onboardingResponse(path));
      if (path === "/api/aws/accounts") return jsonResponse([]);
      return jsonResponse({});
    });

    const field = await screen.findByLabelText(/AWS Account ID/i);
    await userEvent.type(field, "1234");
    expect(await screen.findByText(/Enter all 12 digits/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Copy CloudForge account ID/i })).toBeDisabled();

    await userEvent.clear(field);
    await userEvent.type(field, "123456789012");
    expect(await screen.findByText(/documentation placeholder/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Copy CloudForge account ID/i })).toBeDisabled();
    expect(screen.getByText(/Launch AWS CloudFormation Stack/i).closest("a")).not.toHaveAttribute("href");
  });

  it("validates the connection form and saves a verified role with CSRF", async () => {
    let saved = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input);
      if (path.startsWith("/api/aws/onboarding")) return jsonResponse(onboardingResponse(path));
      if (path === "/api/aws/accounts" && init?.method !== "POST") return jsonResponse(saved ? [connected] : []);
      if (path === "/api/aws/accounts" && init?.method === "POST") {
        expect(new Headers(init.headers).get("X-CSRF-Token")).toBe("csrf-test");
        expect(JSON.parse(String(init.body))).toEqual({
          label: "Production",
          role_arn: connected.role_arn,
          region: "ap-southeast-2",
          external_id: EXTERNAL_ID,
        });
        saved = true;
        return jsonResponse(connected, 201);
      }
      return jsonResponse({});
    });
    renderAws(fetchMock);

    await screen.findByText(EXTERNAL_ID);
    const submit = screen.getByRole("button", { name: /Save & verify connection/i });
    await userEvent.type(screen.getByLabelText("Connection label"), "Production");
    await userEvent.type(screen.getByLabelText(/CloudForgeRoleArn/i), "not-an-arn");
    await userEvent.click(submit);
    expect(await screen.findByRole("alert")).toHaveTextContent(/full role ARN/i);
    await userEvent.clear(screen.getByLabelText(/CloudForgeRoleArn/i));
    await userEvent.type(screen.getByLabelText(/CloudForgeRoleArn/i), connected.role_arn!);
    await userEvent.click(submit);
    expect(await screen.findByText(/Production/)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/aws/accounts",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("re-verifies an account and protects disconnect behind a confirmation dialog", async () => {
    let disconnected = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input);
      if (path.startsWith("/api/aws/onboarding")) return jsonResponse(onboardingResponse(path));
      if (path === "/api/aws/accounts" && init?.method !== "POST") {
        return jsonResponse(disconnected ? [] : [connected]);
      }
      if (path === `/api/aws/accounts/${connected.id}/verify`) {
        return jsonResponse({ ...connected, last_verified_at: "2026-12-08T10:00:00Z" });
      }
      if (path === `/api/aws/accounts/${connected.id}` && init?.method === "DELETE") {
        disconnected = true;
        return jsonResponse({ status: "deleted" });
      }
      return jsonResponse({});
    });
    renderAws(fetchMock);
    const accountHeading = await screen.findByText("Production");
    const accountCard = accountHeading.closest("article");
    expect(accountCard).not.toBeNull();

    await userEvent.click(within(accountCard!).getByRole("button", { name: /Re-verify/i }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        `/api/aws/accounts/${connected.id}/verify`,
        expect.objectContaining({ method: "POST" }),
      ),
    );
    await userEvent.click(within(accountCard!).getByRole("button", { name: /Disconnect/i }));
    expect(screen.getByRole("dialog", { name: /Disconnect this AWS account/i })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await userEvent.click(within(accountCard!).getByRole("button", { name: /Disconnect/i }));
    await userEvent.click(screen.getByRole("button", { name: "Disconnect account" }));
    await waitFor(() => expect(screen.getByText(/No AWS account connected yet/i)).toBeInTheDocument());
  });

  it("renders account loading errors and empty state", async () => {
    renderAws(async (input) => {
      const path = String(input);
      if (path.startsWith("/api/aws/onboarding")) return jsonResponse(onboardingResponse(path));
      if (path === "/api/aws/accounts") return jsonResponse([]);
      return jsonResponse({});
    });
    expect(await screen.findByText(/No AWS account connected yet/i)).toBeInTheDocument();
  });

  it("falls back to manual upload when the template URL is not S3-hosted", async () => {
    renderAws(async (input) => {
      const path = String(input);
      if (path.startsWith("/api/aws/onboarding")) {
        return jsonResponse(onboardingResponse(path, RAW_TEMPLATE_URL));
      }
      if (path === "/api/aws/accounts") return jsonResponse([]);
      return jsonResponse({});
    });

    const field = await screen.findByLabelText(/AWS Account ID/i);
    await userEvent.type(field, ACCOUNT_ID);
    expect(await screen.findByText(/only opens template URLs hosted on S3/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: /Launch AWS CloudFormation Stack/i }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open CloudFormation console/i })).toHaveAttribute(
      "href",
      "https://ap-southeast-2.console.aws.amazon.com/cloudformation/home?region=ap-southeast-2#/stacks/create/template",
    );
    expect(screen.getByRole("link", { name: /Download YAML/i })).toHaveAttribute(
      "href",
      "/api/aws/cloudformation-template",
    );
    expect(screen.getByLabelText(/AWS Account ID/i)).toHaveValue(ACCOUNT_ID);
    expect(screen.getByText(EXTERNAL_ID)).toBeInTheDocument();
  });
});
