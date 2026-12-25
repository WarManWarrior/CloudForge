import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, api } from "../../api/client";
import type { Deployment, DeploymentAutoscaling, DeploymentScalingEvent } from "../../api/types";
import { toast } from "../toast";
import { ScalingChart } from "./ScalingChart";

export function AutoscalerPanel({ deployment }: { deployment: Deployment }) {
  const queryClient = useQueryClient();
  const [draftMin, setDraftMin] = useState<number | null>(null);
  const [draftMax, setDraftMax] = useState<number | null>(null);
  const autoscaling = useQuery({
    queryKey: ["deployment-autoscaling", deployment.id],
    queryFn: () => api.deploymentAutoscaling(deployment.id),
    enabled: deployment.status !== "destroyed",
    refetchInterval: 30_000,
  });
  const update = useMutation({
    mutationFn: (body: { enabled?: boolean; min_tasks?: number; max_tasks?: number }) =>
      api.updateDeploymentAutoscaling(deployment.id, body),
    onSuccess: async () => {
      setDraftMin(null);
      setDraftMax(null);
      await queryClient.invalidateQueries({ queryKey: ["deployment-autoscaling", deployment.id] });
      await queryClient.invalidateQueries({ queryKey: ["deployments", deployment.project_id] });
      await queryClient.invalidateQueries({ queryKey: ["deployment", deployment.id] });
      toast.success("Autoscaler updated");
    },
    onError: (cause) =>
      toast.error("Autoscaler update failed", {
        description: cause instanceof ApiError ? cause.message : "Try again.",
      }),
  });

  const data: DeploymentAutoscaling | undefined = autoscaling.data;
  const live = deployment.mode === "live";
  const enabled = data?.enabled ?? deployment.autoscaling_enabled;
  const minTasks = data?.min_tasks ?? deployment.min_tasks;
  const maxTasks = data?.max_tasks ?? deployment.max_tasks;
  const nextMin = draftMin ?? minTasks;
  const nextMax = draftMax ?? maxTasks;
  const latest: DeploymentScalingEvent | null = data?.latest ?? null;
  const events = data?.events ?? [];
  const currentTasks = latestTaskCount(events, deployment.desired_count);
  const status = !live ? "Dry run" : enabled ? "Active" : "Paused";

  return (
    <section className="card autoscaler-card" aria-labelledby="autoscaler-title">
      <header className="studio-head">
        <div>
          <h2 id="autoscaler-title">Autoscaling</h2>
        </div>
        <span className={`autoscaler-pill autoscaler-pill-${status.toLowerCase().replace(" ", "-")}`}>
          {status}
        </span>
      </header>

      {autoscaling.isError ? (
        <div className="notice notice-warning" role="status">Autoscaler status is unavailable.</div>
      ) : null}

      <div className="autoscaler-summary">
        <div><small>{live ? "Current tasks" : "Starts with"}</small><strong>{currentTasks}</strong></div>
        <div><small>Limits</small><strong>{minTasks}–{maxTasks}</strong></div>
        <div><small>Checks every</small><strong>{data?.interval_sec ?? 60} s</strong></div>
        {live && <div><small>Last action</small><strong>{latest ? latest.action.replace("_", " ") : "—"}</strong></div>}
      </div>

      {live ? (
        <div className="autoscaler-controls">
          <button
            className="button button-secondary button-small"
            type="button"
            onClick={() => update.mutate({ enabled: !enabled })}
            disabled={update.isPending}
          >
            {enabled ? "Pause autoscaling" : "Resume autoscaling"}
          </button>
          <label>
            <span>Autoscaler min tasks</span>
            <input
              type="number"
              min={1}
              max={10}
              value={nextMin}
              onChange={(event) => setDraftMin(Math.max(1, Math.min(10, Number(event.target.value) || 1)))}
            />
          </label>
          <label>
            <span>Autoscaler max tasks</span>
            <input
              type="number"
              min={1}
              max={10}
              value={nextMax}
              onChange={(event) => setDraftMax(Math.max(1, Math.min(10, Number(event.target.value) || 1)))}
            />
          </label>
          <button
            className="button button-primary button-small"
            type="button"
            onClick={() => update.mutate({ min_tasks: nextMin, max_tasks: nextMax })}
            disabled={update.isPending || nextMin > nextMax}
          >
            Save bounds
          </button>
        </div>
      ) : null}

      {live ? (
        <>
      <dl className="autoscaler-telemetry">
        <div><dt>CPU</dt><dd>{latest?.observed_cpu_pct != null ? `${latest.observed_cpu_pct.toFixed(1)}%` : "—"}</dd></div>
        <div><dt>Memory</dt><dd>{latest?.observed_mem_pct != null ? `${latest.observed_mem_pct.toFixed(1)}%` : "—"}</dd></div>
        <div><dt>Requests / s</dt><dd>{latest?.observed_rps != null ? latest.observed_rps.toFixed(2) : "—"}</dd></div>
        <div><dt>Forecast load</dt><dd>{latest?.forecast_load != null ? `${latest.forecast_load.toFixed(1)}%` : "—"}</dd></div>
      </dl>

      <ScalingChart events={events} minTasks={minTasks} maxTasks={maxTasks} />
      <div className="autoscaler-events">
        <div className="autoscaler-events-head">
          <h3>Checks and scaling</h3>
          <span>{events.length ? `${events.length} recorded` : "no decisions yet"}</span>
        </div>
        {events.length === 0 ? (
          <p className="autoscaler-empty">The controller records a decision on every interval once the deployment is live.</p>
        ) : (
          <ul className="scaling-events">
            {events.map((event) => (
              <li key={event.id} className="scaling-event">
                <span className="event-time">{new Date(event.timestamp).toLocaleTimeString()}</span>
                <span className={`action-badge action-${event.action}`}>{event.action.replace("_", " ")}</span>
                <span className="event-replicas">{event.previous_tasks} → {event.desired_tasks}</span>
                <small>{event.reason}</small>
              </li>
            ))}
          </ul>
        )}
      </div>
        </>
      ) : (
        <p className="autoscaler-empty">Traffic and scaling decisions appear here after a live deployment.</p>
      )}
    </section>
  );
}

function latestTaskCount(events: DeploymentScalingEvent[], fallback: number): number {
  const observed = events.find((event) => event.action !== "error");
  if (!observed) return fallback;
  return observed.action === "hold" ? observed.previous_tasks : observed.desired_tasks;
}
