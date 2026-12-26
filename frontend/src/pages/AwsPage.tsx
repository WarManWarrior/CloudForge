import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  ChevronRight,
  Download,
  ExternalLink,
  LoaderCircle,
  RefreshCw,
  ShieldCheck,
  Trash2,
  TriangleAlert,
} from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { toast } from "../components/toast";
import { ApiError, api } from "../api/client";
import type { AwsAccount } from "../api/types";
import { CopyButton } from "../components/CopyButton";
import { RoleUpdateHelp } from "../components/RoleUpdateHelp";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { PageHeader, StatusBadge } from "../components/ui";

const regions = [
  { value: "ap-southeast-2", label: "Sydney", hint: "ap-southeast-2" },
  { value: "ap-south-1", label: "Mumbai", hint: "ap-south-1" },
  { value: "us-east-1", label: "N. Virginia", hint: "us-east-1" },
  { value: "us-east-2", label: "Ohio", hint: "us-east-2" },
  { value: "eu-west-1", label: "Ireland", hint: "eu-west-1" },
];

function quickCreateTemplateUrl(consoleUrl: string | undefined): string | null {
  if (!consoleUrl) return null;
  // The console URL carries two query strings: `home?region=…#/stacks/quickcreate?templateURL=…`.
  const queryStart = consoleUrl.lastIndexOf("?");
  if (queryStart === -1) return null;
  return new URLSearchParams(consoleUrl.slice(queryStart + 1)).get("templateURL");
}

function isS3TemplateUrl(templateUrl: string | null): boolean {
  if (!templateUrl) return false;
  try {
    const host = new URL(templateUrl).hostname.toLowerCase();
    return (
      host === "s3.amazonaws.com" ||
      /^s3[.-][a-z0-9-]+\.amazonaws\.com$/.test(host) ||
      /\.s3(?:[.-][a-z0-9-]+)?\.amazonaws\.com$/.test(host)
    );
  } catch {
    return false;
  }
}

const guideSteps = [
  {
    title: "Create a free AWS account",
    body: "Start on the Free Plan: $100 in instant credits plus up to $100 more by completing onboarding tasks. You are not charged unless you upgrade to a Paid Plan.",
    action: { label: "Open AWS Free Plan", href: "https://aws.amazon.com/free/" },
  },
  {
    title: "Enable root MFA and set a budget alert",
    body: "Protect the root account before adding a deployment role. A budget alert is also part of the onboarding-credit checklist.",
    action: {
      label: "Root MFA guide",
      href: "https://docs.aws.amazon.com/IAM/latest/UserGuide/enable-mfa-for-root.html",
    },
  },
  {
    title: "Generate CloudForge's role in one click",
    body: "CloudFormation creates a scoped role that trusts only CloudForge and requires the ExternalId shown here. This replaces raw access keys with sts:AssumeRole, and you keep the IAM checkbox enabled.",
    action: { label: "Open assume-role docs", href: "https://docs.aws.amazon.com/STS/latest/APIReference/API_AssumeRole.html" },
  },
  {
    title: "Verify now, revoke anytime",
    body: "Delete the cloudforge-deployer stack in CloudFormation to revoke CloudForge immediately. Re-verification can be run whenever the role or account changes.",
    action: {
      label: "Delete a stack",
      href: "https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/console_delete_stack.html",
    },
  },
] as const;

export function AwsPage() {
  const queryClient = useQueryClient();
  const [region, setRegion] = useState("ap-southeast-2");
  const [label, setLabel] = useState("");
  const [accountId, setAccountId] = useState("");
  const [roleArn, setRoleArn] = useState("");
  const [externalId, setExternalId] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [guideProgress, setGuideProgress] = useState<Set<number>>(new Set());
  const [disconnectTarget, setDisconnectTarget] = useState<AwsAccount | null>(null);

  const accountIdValid = /^\d{12}$/.test(accountId) && accountId !== "123456789012";
  const accountIdError =
    accountId.length === 0
      ? null
      : accountId === "123456789012"
        ? "123456789012 is a documentation placeholder. Enter the real account ID CloudForge runs in."
        : /^\d{12}$/.test(accountId)
          ? null
          : "Enter all 12 digits of the AWS account ID.";

  const onboarding = useQuery({
    queryKey: ["aws-onboarding", region, accountIdValid ? accountId : ""],
    queryFn: () => api.awsOnboarding(region, accountIdValid ? accountId : undefined),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
  const accounts = useQuery({ queryKey: ["aws-accounts"], queryFn: api.awsAccounts });

  useEffect(() => {
    if (onboarding.data?.external_id) setExternalId(onboarding.data.external_id);
  }, [onboarding.data?.external_id]);

  useEffect(() => {
    const configured = onboarding.data?.cloudforge_account_id;
    if (!accountId && configured) setAccountId(configured);
  }, [accountId, onboarding.data?.cloudforge_account_id]);

  const connect = useMutation({
    mutationFn: api.createAwsAccount,
    onSuccess: async (account) => {
      setLabel("");
      setRoleArn("");
      setFormError(null);
      await queryClient.invalidateQueries({ queryKey: ["aws-accounts"] });
      if (account.status === "verified") {
        toast.success("AWS account verified", {
          description: `${account.aws_account_id} is ready for deployments.`,
        });
      } else {
        toast.error("Connection saved, but verification failed", {
          description: account.last_error ?? "Check the role ARN and ExternalId.",
        });
      }
    },
    onError: (cause) => {
      const message = cause instanceof ApiError ? cause.message : "Could not save this AWS connection.";
      setFormError(message);
      toast.error("AWS connection failed", { description: message });
    },
  });

  const verify = useMutation({
    mutationFn: api.verifyAwsAccount,
    onSuccess: async (account) => {
      await queryClient.invalidateQueries({ queryKey: ["aws-accounts"] });
      if (account.status === "verified") {
        toast.success("Role re-verified", { description: "AssumeRole succeeded." });
      } else {
        toast.error("Re-verification failed", { description: account.last_error ?? "Access was denied." });
      }
    },
    onError: (cause) =>
      toast.error("Re-verification failed", {
        description: cause instanceof ApiError ? cause.message : "Unable to reach AWS.",
      }),
  });

  const disconnect = useMutation({
    mutationFn: api.disconnectAwsAccount,
    onSuccess: async () => {
      setDisconnectTarget(null);
      await queryClient.invalidateQueries({ queryKey: ["aws-accounts"] });
      toast.success("AWS account disconnected");
    },
    onError: (cause) => {
      toast.error("Disconnect failed", {
        description: cause instanceof ApiError ? cause.message : "Try again.",
      });
    },
  });

  function submitForm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    if (!label.trim()) {
      setFormError("Give this connection a short label.");
      return;
    }
    if (!/^arn:aws:iam::\d{12}:role\/[\w+=,.@-]+$/.test(roleArn.trim())) {
      setFormError("Paste the full role ARN from the CloudFormation Outputs tab.");
      return;
    }
    if (externalId.trim().length < 16) {
      setFormError("ExternalId must be at least 16 characters.");
      return;
    }
    connect.mutate({
      label: label.trim(),
      role_arn: roleArn.trim(),
      region,
      external_id: externalId.trim(),
    });
  }

  function toggleStep(index: number) {
    setGuideProgress((current) => {
      const next = new Set(current);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  }

  const onboardingData = onboarding.data;
  // Only trust a quick-create link the backend built for the ID currently in the field,
  // so a previous response can never leave a link pointing at a different account.
  const confirmedAccountId = onboardingData?.cloudforge_account_id ?? null;
  const quickCreateUrl =
    confirmedAccountId !== null && confirmedAccountId === accountId
      ? (onboardingData?.quick_create_url ?? null)
      : null;
  const manualUpload = Boolean(quickCreateUrl) && !isS3TemplateUrl(quickCreateTemplateUrl(quickCreateUrl ?? undefined));

  return (
    <div className="page-stack aws-page">
      <PageHeader
        title="AWS accounts"
        description="CloudForge deploys through a role you create in your own account. Delete the role's stack at any time to remove its access."
      />

      <section className="section-block" aria-labelledby="connected-accounts-title">
        <div className="section-heading">
          <div>
            <h2 id="connected-accounts-title">Connected accounts</h2>
          </div>
          <span className="count-label">{accounts.data?.length ?? 0} connected</span>
        </div>
        {accounts.isLoading ? (
          <div className="skeleton-stack" aria-label="Loading AWS accounts">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        ) : accounts.isError ? (
          <div className="notice notice-danger" role="alert">Could not load AWS accounts.</div>
        ) : (accounts.data ?? []).length === 0 ? (
          <div className="notice notice-neutral">No AWS account connected yet. Follow the steps below to connect one.</div>
        ) : (
          <div className="account-grid">
            {(accounts.data ?? []).map((account) => (
              <article className="card account-card" key={account.id}>
                <header className="account-head">
                  <span className="account-identity">
                    <span className="aws-mark" aria-hidden="true">aws</span>
                    <span>
                      <strong>{account.label}</strong>
                      <small>{account.region} · {account.aws_account_id ?? "account id unknown"}</small>
                    </span>
                  </span>
                  <StatusBadge tone={account.status === "verified" ? "success" : account.status === "error" ? "danger" : "warning"}>
                    {account.needs_update ? "update needed" : account.status}
                  </StatusBadge>
                </header>
                <code className="account-arn" title={account.role_arn ?? ""}>{account.role_arn ?? "No role ARN"}</code>
                {account.last_error ? (
                  <div className="notice notice-danger account-error" role="status">
                    <TriangleAlert size={15} aria-hidden="true" />
                    <span>{account.last_error}</span>
                  </div>
                ) : null}
                {account.needs_update ? <RoleUpdateHelp region={account.region} /> : null}
                <div className="account-meta">
                  <span>Last verified: {account.last_verified_at ? new Date(account.last_verified_at).toLocaleString() : "never"}</span>
                </div>
                <div className="account-actions">
                  <button
                    className={`button ${account.needs_update ? "button-primary" : "button-secondary"} button-small`}
                    type="button"
                    onClick={() => verify.mutate(account.id)}
                    disabled={verify.isPending}
                  >
                    <RefreshCw size={14} aria-hidden="true" /> Re-verify
                  </button>
                  <button
                    className="button button-ghost button-small"
                    type="button"
                    onClick={() => setDisconnectTarget(account)}
                  >
                    <Trash2 size={14} aria-hidden="true" /> Disconnect
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <div className="aws-layout">
        <section className="card aws-studio" aria-labelledby="connection-studio-title">
          <header className="studio-head">
            <div>
              <h2 id="connection-studio-title">Connect an account</h2>
            </div>
          </header>

          <div className="setup-step">
          <h3><span>1</span>Choose where to deploy</h3>
          <div className="region-picker" role="group" aria-label="AWS region">
            {regions.map((item) => (
              <button
                key={item.value}
                type="button"
                className={region === item.value ? "region-option region-option-active" : "region-option"}
                aria-pressed={region === item.value}
                onClick={() => setRegion(item.value)}
              >
                <strong>{item.label}</strong>
                <small>{item.hint}</small>
              </button>
            ))}
          </div>
          </div>

          {onboarding.isError ? (
            <div className="notice notice-danger" role="alert">
              Could not create an onboarding request. Check the control-plane connection.
            </div>
          ) : null}

          <div className="setup-step">
          <h3><span>2</span>Create the role in AWS</h3>
          <div className="aws-account-field">
            <label>
              <span>CloudForge&apos;s AWS account ID</span>
              <span className="input-with-action">
              <input
                value={accountId}
                onChange={(event) => setAccountId(event.target.value.replace(/[\s-]/g, "").slice(0, 12))}
                placeholder="12-digit account ID"
                inputMode="numeric"
                autoComplete="off"
                spellCheck={false}
                aria-invalid={Boolean(accountIdError)}
                aria-describedby="aws-account-id-help"
              />
              <CopyButton value={accountIdValid ? accountId : ""} label="Copy CloudForge account ID" />
              </span>
              <small id="aws-account-id-help">
                The 12-digit ID of the account this CloudForge server runs in, not the account you&apos;re connecting.
                Your new role trusts only this account.
              </small>
              {onboardingData?.account_id_auto_detected ? (
                <small className="account-auto-note">
                  Detected from this server&apos;s AWS credentials, so you can leave it as it is.
                </small>
              ) : null}
            </label>
            {accountIdError ? <p className="inline-error" role="alert">{accountIdError}</p> : null}
          </div>

          <p>
            {!quickCreateUrl
              ? "Enter the account ID above to get a link with the settings filled in."
              : manualUpload
                ? "CloudFormation only opens template URLs hosted on S3, so download the template and upload it in the console."
                : "The link opens AWS with everything filled in. Tick the IAM checkbox there, then choose Create stack."}
          </p>
            <div className="launch-actions">
              {manualUpload ? (
                <a
                  className="button button-primary"
                  href={`https://${region}.console.aws.amazon.com/cloudformation/home?region=${region}#/stacks/create/template`}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Open CloudFormation console <ExternalLink size={15} aria-hidden="true" />
                </a>
              ) : (
                <a
                  className={quickCreateUrl ? "button button-primary" : "button button-primary is-disabled"}
                  href={quickCreateUrl ?? undefined}
                  target="_blank"
                  rel="noopener noreferrer"
                  aria-disabled={!quickCreateUrl}
                  onClick={(event) => {
                    if (!quickCreateUrl) event.preventDefault();
                  }}
                >
                  Launch AWS CloudFormation Stack <ExternalLink size={15} aria-hidden="true" />
                </a>
              )}
              <a
                className={manualUpload ? "button button-secondary" : "button button-secondary"}
                href="/api/aws/cloudformation-template"
                download
              >
                <Download size={15} aria-hidden="true" /> Download YAML
              </a>
            </div>

          {manualUpload ? (
            <div className="notice notice-warning" role="status">
              <TriangleAlert size={15} aria-hidden="true" />
              <span>
                Choose <strong>Upload a template file</strong>, then enter the two values below as the stack parameters{" "}
                <code>CloudForgeAccountId</code> and <code>ExternalId</code>.
              </span>
            </div>
          ) : null}

          <div className="aws-identity-stack">
            <div className="external-id-block">
              <span>
                <small>ExternalId</small>
                <code title={externalId}>{externalId || "Preparing…"}</code>
              </span>
              <CopyButton value={externalId} label="Copy ExternalId" />
            </div>
          </div>

          </div>

          <form className="setup-step" onSubmit={submitForm}>
            <h3><span>3</span>Paste the role and verify</h3>
              <label>
                <span>Connection label</span>
                <input
                  value={label}
                  onChange={(event) => setLabel(event.target.value)}
                  placeholder="Production AWS"
                  maxLength={80}
                  required
                />
              </label>
              <label>
                <span>CloudForgeRoleArn from the stack&apos;s Outputs tab</span>
                <input
                  value={roleArn}
                  onChange={(event) => setRoleArn(event.target.value)}
                  placeholder="arn:aws:iam::123456789012:role/CloudForgeDeployerRole"
                  spellCheck={false}
                  autoComplete="off"
                  required
                />
              </label>
              <details className="advanced">
                <summary>My stack uses a different ExternalId</summary>
                <div className="advanced-body">
              <label>
                <span>ExternalId on the stack</span>
                <input
                  value={externalId}
                  onChange={(event) => setExternalId(event.target.value)}
                  minLength={16}
                  maxLength={128}
                  spellCheck={false}
                  autoComplete="off"
                  required
                />
                <small>Change this only if you created the stack earlier, or in another region.</small>
              </label>
                </div>
              </details>
            {formError ? <p className="inline-error" role="alert">{formError}</p> : null}
            <div className="form-footer">
              <p>CloudForge never asks for an AWS access key or root sign-in.</p>
              <button className="button button-primary" type="submit" disabled={connect.isPending}>
                {connect.isPending ? <LoaderCircle className="icon-spin" size={15} /> : <ShieldCheck size={15} />}
                {connect.isPending ? "Verifying…" : "Save & verify connection"}
              </button>
            </div>
          </form>
        </section>

        <section className="card aws-guide" aria-labelledby="aws-guide-title">
          <header className="guide-title">
            <div>
              <h2 id="aws-guide-title">New to AWS?</h2>
            </div>
            <span className="guide-progress">{guideProgress.size}/4 done</span>
          </header>
          <div className="guide-progress-track" aria-hidden="true">
            <span style={{ width: `${(guideProgress.size / 4) * 100}%` }} />
          </div>
          <ol className="aws-guide-list">
            {guideSteps.map((step, index) => {
              const done = guideProgress.has(index);
              return (
                <li key={step.title} className={done ? "guide-step guide-step-done" : "guide-step"}>
                  <button
                    type="button"
                    className="guide-check"
                    aria-pressed={done}
                    aria-label={done ? `Mark ${step.title} incomplete` : `Mark ${step.title} complete`}
                    onClick={() => toggleStep(index)}
                  >
                    {done ? <Check size={14} aria-hidden="true" /> : <span>{index + 1}</span>}
                  </button>
                  <div className="guide-step-copy">
                    <div className="guide-step-heading">
                      <strong>{step.title}</strong>
                    </div>
                    <p>{step.body}</p>
                    <a href={step.action.href} target="_blank" rel="noopener noreferrer">
                      {step.action.label} <ChevronRight size={13} aria-hidden="true" />
                    </a>
                  </div>
                </li>
              );
            })}
          </ol>
        </section>
      </div>

      <ConfirmDialog
        open={Boolean(disconnectTarget)}
        title="Disconnect this AWS account?"
        description="CloudForge will delete its local connection record. To revoke the actual role in AWS, delete the cloudforge-deployer stack. Existing deployment records may remain until you tear them down."
        confirmLabel="Disconnect account"
        busy={disconnect.isPending}
        onClose={() => setDisconnectTarget(null)}
        onConfirm={() => {
          if (disconnectTarget) disconnect.mutate(disconnectTarget.id);
        }}
      >
        {disconnectTarget ? (
          <code className="confirm-code" title={disconnectTarget.role_arn ?? ""}>{disconnectTarget.role_arn ?? disconnectTarget.id}</code>
        ) : null}
      </ConfirmDialog>
    </div>
  );
}
