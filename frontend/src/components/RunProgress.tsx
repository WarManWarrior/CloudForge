import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Circle, LoaderCircle, Radio } from "lucide-react";
import { api } from "../api/client";
import type { RunEvent } from "../api/types";

const stages = [
  { key: "stage1", label: "Read the code", detail: "Framework, routes, and port" },
  { key: "stage2_phase1", label: "Write files", detail: "First version, from estimates" },
  { key: "stage3a", label: "Test in a sandbox", detail: "CPU, memory, and startup" },
  { key: "stage3b", label: "Compare", detail: "Measurements against estimates" },
  { key: "stage2_phase2", label: "Update files", detail: "Final version" },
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
      ? "Run complete, not measured"
      : completed
        ? "Run complete"
        : failed
          ? "Run needs attention"
          : "Pipeline in progress";

  return (
    <section className="run-progress" aria-label="Pipeline stage progress">
      <div className="run-progress-heading">
        <div>
          <h2>{statusText}</h2>
          <p>Run {runId.slice(0, 8)}</p>
        </div>
        <span className="live-indicator">
          <Radio size={14} aria-hidden="true" />
          {phase1Fallback
            ? "Estimates only"
            : phase1Only
              ? "Estimates only"
              : runQuery.data?.execution_mode === "calibrated_simulation"
                ? "Simulated"
                : "Measured"}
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
          These numbers are simulated. They weren&apos;t measured on a running copy of your app.
        </p>
      )}
      {(phase1Only || phase1Fallback) && (
        <p className="mode-disclosure">
          {phase1Fallback
            ? "The app didn't start in the sandbox, so the files use estimates only."
            : "The sandbox test didn't run, so the files use estimates only."}{" "}
          {runQuery.data?.startup_diagnostic && " The app's startup log is below, with secrets removed."}
        </p>
      )}
      {runQuery.data?.startup_diagnostic && (
        <pre className="code-content"><code>{runQuery.data.startup_diagnostic}</code></pre>
      )}
    </section>
  );
}
