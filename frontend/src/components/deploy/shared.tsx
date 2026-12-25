import type { UseQueryResult } from "@tanstack/react-query";
import type { Deployment, DeploymentStatus, PreflightSummary } from "../../api/types";
import { StatusBadge } from "../ui";
import { memoryLabel } from "./sizes";

const activeStatuses: DeploymentStatus[] = ["queued", "compiling", "validating", "applying", "destroying"];

export function isActive(deployment: Deployment): boolean {
  return activeStatuses.includes(deployment.status);
}

const steps = ["Configure", "Review", "Deploy"] as const;

/** Where this deployment is in the flow. A dry run waits at Review. */
export function DeploySteps({ current }: { current: 1 | 2 | 3 }) {
  return (
    <ol className="deploy-steps" aria-label="Deployment steps">
      {steps.map((label, index) => (
        <li
          key={label}
          className={index + 1 === current ? "deploy-step deploy-step-current" : index + 1 < current ? "deploy-step deploy-step-done" : "deploy-step"}
          aria-current={index + 1 === current ? "step" : undefined}
        >
          <span aria-hidden="true">{index + 1}</span> {label}
        </li>
      ))}
    </ol>
  );
}

export function PreflightPanel({ query }: { query: UseQueryResult<PreflightSummary> }) {
  if (query.isLoading) {
    return <div className="skeleton-panel" aria-label="Loading preflight preview" />;
  }
  if (query.isError) {
    return <div className="notice notice-warning" role="status">The cost estimate is unavailable right now. The checks still run when you deploy.</div>;
  }
  if (!query.data) return null;
  const data = query.data;
  return (
    <section className="card preflight-card" aria-labelledby="preflight-title">
      <header className="studio-head">
        <h2 id="preflight-title">Estimated cost</h2>
        <span className={data.within_starter_credits ? "badge cost-badge badge-success" : "badge cost-badge badge-warning"}>
          {data.within_starter_credits ? "Within $100 credit" : "Above $100 credit"}
        </span>
      </header>
      <div className="preflight-grid">
        <div className="preflight-cost">
          <strong>{money(data.estimated_monthly_usd)}</strong>
          <span>a month with {data.desired_count} {data.desired_count === 1 ? "task" : "tasks"}</span>
          {data.estimated_monthly_max_usd ? (
            <span>Up to {money(data.estimated_monthly_max_usd)} at {data.max_tasks} tasks</span>
          ) : null}
        </div>
        <div className="preflight-sizing">
          <span><small>CPU</small><strong>{data.cpu / 1024} vCPU</strong></span>
          <span><small>Memory</small><strong>{memoryLabel(data.memory)}</strong></span>
          <span><small>Region</small><strong>{data.aws_region}</strong></span>
        </div>
      </div>
      <details className="advanced">
        <summary>{data.resources.length} AWS resources</summary>
        <div className="advanced-body resource-chips">
          {data.resources.map((resource) => <code key={resource.address}>{resource.address}</code>)}
        </div>
      </details>
      <p className="preflight-note">{data.notes.join(" ")}</p>
    </section>
  );
}

export function costSentence(summary: PreflightSummary | undefined): string {
  if (!summary) return "The cost estimate is unavailable right now.";
  const base = `Estimated cost is ${money(summary.estimated_monthly_usd)} a month`;
  return summary.estimated_monthly_max_usd
    ? `${base}, up to ${money(summary.estimated_monthly_max_usd)} if autoscaling holds ${summary.max_tasks} tasks.`
    : `${base}.`;
}

export function StatusPill({ status }: { status: DeploymentStatus }) {
  const tone =
    status === "live" ? "success"
      : status === "failed" ? "danger"
        : ["queued", "compiling", "validating", "applying", "destroying"].includes(status) ? "warning"
          : "neutral";
  return <StatusBadge tone={tone}>{status.replaceAll("_", " ")}</StatusBadge>;
}

export function money(value: number): string {
  return new Intl.NumberFormat(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 2 }).format(value);
}
