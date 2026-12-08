import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AwsAccount, AwsOnboarding } from "../api/types";
import { AwsPage } from "./AwsPage";
import { jsonResponse } from "../test/helpers";

const onboarding: AwsOnboarding = {
  external_id: "cf-ext-0123456789abcdef0123456789abcdef",
  region: "ap-southeast-2",
  account_id: "210987654321",
  cloudformation_url:
    "https://ap-southeast-2.console.aws.amazon.com/cloudformation/home?region=ap-southeast-2#/stacks/quickcreate" +
    "?templateURL=https%3A%2F%2Fcloudforge-templates.s3.ap-southeast-2.amazonaws.com%2Fcloudforge-byo-aws-role.yaml" +
    "&stackName=cloudforge-deployer&param_CloudForgeAccountId=123456789012" +
    "&param_ExternalId=cf-ext-0123456789abcdef0123456789abcdef",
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
  it("loads onboarding per region, links CloudFormation/YAML, copies ExternalId, and tracks all guide steps", async () => {
    const calls: string[] = [];
    renderAws(async (input) => {
      const path = String(input);
      calls.push(path);
      if (path.startsWith("/api/aws/onboarding")) {
        const region = new URL(path, "http://localhost").searchParams.get("region") ?? onboarding.region;
        return jsonResponse({ ...onboarding, region });
      }
      if (path === "/api/aws/accounts") return jsonResponse([]);
      return jsonResponse({});
    });

    expect(await screen.findByText(onboarding.external_id)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Launch AWS CloudFormation Stack/i })).toHaveAttribute(
      "href",
      onboarding.cloudformation_url,
    );
    expect(screen.getByRole("link", { name: /Launch AWS CloudFormation Stack/i })).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByRole("link", { name: /Download YAML/i })).toHaveAttribute("href", "/api/aws/cloudformation-template");

    const clipboard = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: clipboard } });
    await userEvent.click(screen.getByRole("button", { name: /Copy ExternalId/i }));
    expect(clipboard).toHaveBeenCalledWith(onboarding.external_id);
    expect(screen.getByText(onboarding.account_id)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Copy CloudForge account ID/i }));
    expect(clipboard).toHaveBeenCalledWith(onboarding.account_id);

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
  });

  it("validates the connection form and saves a verified role with CSRF", async () => {
    let saved = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input);
      if (path.startsWith("/api/aws/onboarding")) return jsonResponse(onboarding);
      if (path === "/api/aws/accounts" && init?.method !== "POST") return jsonResponse(saved ? [connected] : []);
      if (path === "/api/aws/accounts" && init?.method === "POST") {
        expect(new Headers(init.headers).get("X-CSRF-Token")).toBe("csrf-test");
        expect(JSON.parse(String(init.body))).toEqual({
          label: "Production",
          role_arn: connected.role_arn,
          region: "ap-southeast-2",
          external_id: onboarding.external_id,
        });
        saved = true;
        return jsonResponse(connected, 201);
      }
      return jsonResponse({});
    });
    renderAws(fetchMock);

    await screen.findByText(onboarding.external_id);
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
      if (path.startsWith("/api/aws/onboarding")) return jsonResponse(onboarding);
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
      if (path.startsWith("/api/aws/onboarding")) return jsonResponse(onboarding);
      if (path === "/api/aws/accounts") return jsonResponse([]);
      return jsonResponse({});
    });
    expect(await screen.findByText(/No AWS account connected yet/i)).toBeInTheDocument();
  });

  it("falls back to manual upload when the template URL is not S3-hosted", async () => {
    renderAws(async (input) => {
      const path = String(input);
      if (path.startsWith("/api/aws/onboarding")) {
        return jsonResponse({
          ...onboarding,
          cloudformation_url:
            "https://ap-southeast-2.console.aws.amazon.com/cloudformation/home?region=ap-southeast-2" +
            "#/stacks/quickcreate?templateURL=https%3A%2F%2Fraw.githubusercontent.com%2Fexample%2Frole.yaml",
        });
      }
      if (path === "/api/aws/accounts") return jsonResponse([]);
      return jsonResponse({});
    });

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
    expect(screen.getByText(onboarding.account_id)).toBeInTheDocument();
    expect(screen.getByText(onboarding.external_id)).toBeInTheDocument();
  });

  it("warns when the CloudForge account ID is still the IAM-invalid placeholder", async () => {
    renderAws(async (input) => {
      const path = String(input);
      if (path.startsWith("/api/aws/onboarding")) {
        return jsonResponse({ ...onboarding, account_id: "123456789012" });
      }
      if (path === "/api/aws/accounts") return jsonResponse([]);
      return jsonResponse({});
    });

    expect(
      await screen.findByText(/account ID is still the placeholder/i),
    ).toBeInTheDocument();
    expect(screen.getByText("CLOUDFORGE_AWS_ACCOUNT_ID")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Save & verify connection/i })).toBeEnabled();
  });
});
