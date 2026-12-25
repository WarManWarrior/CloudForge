import type { PipelineRun } from "../api/types";

export function runTone(status: string): "success" | "danger" | "warning" {
  return status === "completed" ? "success" : status === "failed" ? "danger" : "warning";
}

/** Where the run's numbers came from, so a simulation never reads as a measurement. */
export function resultLabel(run: Pick<PipelineRun, "metric_source" | "status">): string {
  if (run.status === "failed") return "None";
  if (run.metric_source === "simulated_samples") return "Simulated";
  if (run.metric_source === "not_measured") return "Estimates only";
  return run.status === "completed" ? "Measured" : "Not ready yet";
}

export function runDuration(run: Pick<PipelineRun, "created_at" | "updated_at" | "status">): string {
  if (run.status !== "completed" && run.status !== "failed") return "—";
  const seconds = Math.round((Date.parse(run.updated_at) - Date.parse(run.created_at)) / 1000);
  if (!Number.isFinite(seconds) || seconds < 0) return "—";
  if (seconds < 1) return "Under 1 s";
  if (seconds < 60) return `${seconds} s`;
  return `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}
