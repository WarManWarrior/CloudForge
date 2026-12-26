import { useQuery } from "@tanstack/react-query";
import {
  CheckCircle2,
  ExternalLink,
  FileCode2,
  MinusCircle,
  ScanLine,
  Terminal,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import type { Deployment, ValidationCheck } from "../../api/types";
import { CopyButton } from "../CopyButton";
import { StatusBadge } from "../ui";
import { AutoscalerPanel } from "./AutoscalerPanel";
import { cpuLabel, memoryLabel } from "./sizes";

const fileOrder = ["main.tf", "variables.tf", "outputs.tf", "terraform.tfvars.json"];

/** Checks, resources, autoscaling, Terraform files and log of one deployment. */
export function DeploymentDetails({ deployment }: { deployment: Deployment }) {
  const [selectedFile, setSelectedFile] = useState("main.tf");
  const filesQuery = useQuery({
    queryKey: ["deployment-files", deployment.id],
    queryFn: () => api.deploymentFiles(deployment.id),
    staleTime: 60_000,
  });
  const files = filesQuery.data?.files;
  const filesLoading = filesQuery.isLoading;
  const filesError = filesQuery.isError;
  const validation = deployment.plan_summary.validation;
  const publicUrl = deployment.outputs.public_url;
  const missing = deployment.mode === "live" && deployment.status !== "destroyed" ? "Not available yet" : "None";
  const toolChecksRan = Object.values(validation?.checks ?? {}).some((check) => check?.status === "passed");
  const availableFiles = Object.keys(files ?? {});
  return (
    <>
      {/* Nothing scales until the service is up. */}
      {deployment.status === "live" ? <AutoscalerPanel deployment={deployment} /> : null}
      <div className="deployment-detail-grid">
        <div className="card deploy-gates-card">
          <header className="studio-head">
            <h2>Checks</h2>
            <StatusBadge tone={validation?.status === "failed" ? "danger" : validation?.status === "passed" ? "success" : "neutral"}>
              {validation?.status === "passed" && !toolChecksRan ? "Built-in checks passed" : validation?.status ?? "pending"}
            </StatusBadge>
          </header>
          {validation?.status === "passed" && !toolChecksRan ? (
            <div className="notice notice-warning" role="status">
              Terraform and the security scanners didn&apos;t run, so this plan has only passed the built-in checks.
            </div>
          ) : null}
          <div className="gate-card-grid">
            <GateCard label="Terraform parse" check={validation?.checks.terraform_init} />
            <GateCard label="terraform validate" check={validation?.checks.terraform_validate} />
            <GateCard label="tflint" check={validation?.checks.tflint} />
            <GateCard label="checkov" check={validation?.checks.checkov} />
          </div>
          <div className="structural-gate">
            <div className="structural-head"><ScanLine size={16} /><strong>Built-in policy checks</strong><span>always runs</span></div>
            <div className="structural-grid">
              {Object.entries(validation?.structural ?? {}).map(([name, passed]) => (
                <span key={name} className={passed ? "structural-item structural-pass" : "structural-item structural-fail"}>
                  {passed ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
                  {humanize(name)}
                </span>
              ))}
              {!validation?.structural ? <span className="structural-item">Waiting for the validator.</span> : null}
            </div>
          </div>
          {validation?.errors?.length ? (
            <div className="notice notice-danger" role="status">{validation.errors.join(" ")}</div>
          ) : null}
        </div>

        <div className="card deploy-output-card">
          <header className="studio-head"><h2>{deployment.status === "live" ? "What was created" : deployment.mode === "live" ? "What this deployment creates" : "What a live deployment would create"}</h2></header>
          <dl className="output-list">
            <div><dt>Region</dt><dd>{deployment.region}</dd></div>
            <div><dt>Size</dt><dd>{cpuLabel(deployment.cpu)}, {memoryLabel(deployment.memory)}</dd></div>
            <div><dt>Tasks</dt><dd>{deployment.desired_count}{deployment.autoscaling_enabled ? `, scaling between ${deployment.min_tasks} and ${deployment.max_tasks}` : ""}</dd></div>
            <div><dt>Port and health check</dt><dd>{deployment.container_port}, {deployment.health_check_path}</dd></div>
            <div><dt>Cluster</dt><dd>{deployment.outputs.ecs_cluster_name ?? missing}</dd></div>
            <div><dt>Service</dt><dd>{deployment.outputs.ecs_service_name ?? missing}</dd></div>
            <div><dt>ECR repository</dt><dd className="output-break">{deployment.outputs.ecr_repository_url ?? missing}</dd></div>
            <div><dt>Public URL</dt><dd>{publicUrl ? <a href={publicUrl} target="_blank" rel="noopener noreferrer">{publicUrl} <ExternalLink size={12} /></a> : missing}</dd></div>
            <div><dt>Env keys</dt><dd>{deployment.plan_summary.env_var_keys?.length ? deployment.plan_summary.env_var_keys.join(", ") : "PORT only"}</dd></div>
          </dl>
        </div>
      </div>

      {deployment.mode === "live" ? null : <AutoscalerPanel deployment={deployment} />}

      <div className="card file-viewer-card">
        <header className="studio-head">
          <h2>Terraform files</h2>
          <CopyButton value={files?.[selectedFile] ?? ""} label="Copy file" />
        </header>
        {filesLoading ? <div className="skeleton-panel" /> : filesError ? (
          <div className="notice notice-warning">The generated file bundle could not be loaded.</div>
        ) : (
          <>
            <div className="file-tabs" role="tablist" aria-label="Generated Terraform files">
              {fileOrder.map((file) => {
                const exists = availableFiles.includes(file);
                return (
                  <button
                    key={file}
                    type="button"
                    role="tab"
                    aria-selected={selectedFile === file}
                    className={selectedFile === file ? "file-tab file-tab-active" : "file-tab"}
                    onClick={() => setSelectedFile(file)}
                    disabled={!exists}
                  >
                    <FileCode2 size={14} /> {file}
                  </button>
                );
              })}
            </div>
            <pre className="code-viewer"><code>{files?.[selectedFile] ?? "File not emitted."}</code></pre>
          </>
        )}
      </div>

      <div className="card terminal-card">
        <header className="studio-head">
          <h2>Log</h2>
          <span className={deployment.status === "failed" ? "terminal-live terminal-failed" : "terminal-live"}><i aria-hidden="true" /> {deployment.status}</span>
        </header>
        <div className="terminal-window" aria-live="polite">
          <div className="terminal-title"><Terminal size={14} /> cloudforge-deploy · {deployment.id.slice(0, 8)}</div>
          <pre><code>{(deployment.logs.length ? deployment.logs : [deployment.last_event || "Waiting for deployment event…"])
            .map((line) => `$ ${line}`)
            .join("\n")}</code></pre>
        </div>
      </div>
    </>
  );
}

function GateCard({ label, check }: { label: string; check?: ValidationCheck }) {
  const status = check?.status ?? "skipped";
  const Icon = status === "passed" ? CheckCircle2 : status === "failed" ? XCircle : MinusCircle;
  return (
    <article className="gate-mini">
      <span className={`gate-mini-icon gate-mini-${status}`}><Icon size={16} aria-hidden="true" /></span>
      <div><strong>{label}</strong><small>{status === "unavailable" ? "tool unavailable" : status === "skipped" ? "not run" : status}</small></div>
    </article>
  );
}

function humanize(value: string): string {
  return value
    .replaceAll("_", " ")
    .replace(/^\w/, (character) => character.toUpperCase())
    .replace(/\b(aws|ssh|iam|ecr|alb)\b/gi, (word) => word.toUpperCase())
    .replace(/cloudforge/i, "CloudForge");
}
