import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Circle, LoaderCircle, Radio } from "lucide-react";
import { api } from "../api/client";
import type { RunEvent } from "../api/types";

const stages = [
  { key: "stage1", label: "Stage 1", detail: "Repository intelligence" },
  { key: "stage2_phase1", label: "Stage 2 · Phase 1", detail: "Initial artifacts" },
  { key: "stage3a", label: "Stage 3a", detail: "Sandbox profiling" },
  { key: "stage3b", label: "Stage 3b", detail: "Calibration" },
  { key: "stage2_phase2", label: "Stage 2 · Phase 2", detail: "Calibrated manifests" },
];

export function RunProgress({ runId }: { runId: string }) {
  const queryClient = useQueryClient();
  const [events, setEvents] = useState<RunEvent[]>([]);
  const runQuery = useQuery({
    queryKey: ["run", runId],
    queryFn: () => api.run(runId),
    refetchInterval: (query) =>
      ["completed", "failed"].includes(query.state.data?.status ?? "") ? false : 2000,
  });

  useEffect(() => {
    const stream = new EventSource(`/api/runs/${encodeURIComponent(runId)}/events`, {
      withCredentials: true,
    });
    const handle = (event: MessageEvent<string>) => {
      try {
        const parsed = JSON.parse(event.data) as RunEvent;
        if (parsed.event_id) {
          setEvents((current) =>
            current.some((existing) => existing.event_id === parsed.event_id)
              ? current
              : [...current, parsed],
          );
        }
        void runQuery.refetch();
      } catch {
        // Polling remains the fallback if an event frame is malformed.
      }
    };
    stream.addEventListener("progress", handle as EventListener);
    // Without this, EventSource treats the finished stream as a drop and reconnects forever.
    stream.addEventListener("done", () => {
      stream.close();
      void runQuery.refetch();
    });
    stream.onerror = () => {
      // EventSource reconnects automatically; the query keeps the view current if it cannot.
      void runQuery.refetch();
    };
    return () => stream.close();
  }, [runId, runQuery.refetch]);

  const status = runQuery.data?.status;
  const projectId = runQuery.data?.project_id;
  const wasActive = useRef(false);
  useEffect(() => {
    if (!status) return;
    const active = !["completed", "failed"].includes(status);
    if (wasActive.current && !active) {
      void queryClient.invalidateQueries({ queryKey: ["project-runs", projectId] });
    }
    wasActive.current = active;
  }, [status, projectId, queryClient]);

  const currentStage = runQuery.data?.stage ?? events.at(-1)?.stage ?? "queued";
  const completed = runQuery.data?.status === "completed";
  const failed = runQuery.data?.status === "failed";
  const phase1Only =
    runQuery.data?.execution_mode === "phase1_only" ||
    runQuery.data?.execution_mode === "phase1_validation_only";
  const phase1Fallback =
    runQuery.data?.phase1_fallback === true ||
    runQuery.data?.execution_mode === "phase1_fallback";
  const statusText = phase1Fallback
    ? "Phase 1 fallback — no calibration measured"
    : phase1Only
      ? "Phase 1 artifacts only"
      : completed
        ? "Run complete"
        : failed
          ? "Run needs attention"
          : "Pipeline in progress";

  return (
    <section className="run-progress" aria-label="Pipeline stage progress">
      <div className="run-progress-heading">
        <div>
          <p className="eyebrow">Run {runId.slice(0, 8)}</p>
          <h3>{statusText}</h3>
        </div>
        <span className="live-indicator">
          <Radio size={14} aria-hidden="true" />
          {phase1Fallback
            ? "Phase 1 fallback"
            : phase1Only
              ? "Phase 1 only"
              : runQuery.data?.execution_mode === "calibrated_simulation"
                ? "Calibrated simulation"
                : "Live evidence"}
        </span>
      </div>
      <ol className="stage-list">
        {stages.map((stage, index) => {
          const event = [...events].reverse().find((item) => item.stage === stage.key);
          const isCurrent = currentStage === stage.key;
          const done =
            completed ||
            events.some(
              (item) =>
                item.stage === stage.key &&
                ["completed", "simulated", "skipped"].includes(item.status),
            );
          return (
            <li
              key={stage.key}
              className={`stage-item${done ? " stage-done" : ""}${isCurrent ? " stage-current" : ""}`}
            >
              <span className="stage-icon" aria-hidden="true">
                {done ? (
                  <Check size={15} />
                ) : isCurrent && !failed ? (
                  <LoaderCircle size={16} className="icon-spin" />
                ) : (
                  <Circle size={14} />
                )}
              </span>
              <span className="stage-copy">
                <strong>{stage.label}</strong>
                <small>{event?.detail || stage.detail}</small>
              </span>
              {index < stages.length - 1 && <span className="stage-connector" aria-hidden="true" />}
            </li>
          );
        })}
      </ol>
      {failed && (
        <p className="inline-error" role="alert">
          Run failed. Reference error {runQuery.data?.error_id ?? "unavailable"} when requesting support.
        </p>
      )}
      {runQuery.data?.execution_mode === "calibrated_simulation" && (
        <p className="mode-disclosure">
          This run is calibrated simulation data, not a live-cluster measurement.
          Metric source: <code>{runQuery.data.metric_source}</code>.
        </p>
      )}
      {(phase1Only || phase1Fallback) && (
        <p className="mode-disclosure">
          {phase1Fallback
            ? "Sandbox boot failed; Phase 1 artifacts were emitted without calibration."
            : "Phase 1 artifacts only; no sandbox calibration was measured."}{" "}
          Metric source: <code>{runQuery.data?.metric_source ?? "not_measured"}</code>.
          {runQuery.data?.startup_diagnostic && " Redacted startup diagnostic attached below."}
        </p>
      )}
      {runQuery.data?.startup_diagnostic && (
        <pre className="code-content"><code>{runQuery.data.startup_diagnostic}</code></pre>
      )}
    </section>
  );
}
