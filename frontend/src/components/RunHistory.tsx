import { useState } from "react";
import { Link } from "react-router-dom";
import type { PipelineRun } from "../api/types";
import { resultLabel, runDuration, runTone } from "../app/runs";
import { DataTable, StatusBadge } from "./ui";

const firstPage = 5;

export function RunHistory({
  projectId,
  runs,
  shownRun,
  onShow,
}: {
  projectId: string;
  runs: PipelineRun[];
  shownRun?: string;
  onShow: (runId: string) => void;
}) {
  const [showAll, setShowAll] = useState(false);
  const rows = showAll ? runs : runs.slice(0, firstPage);
  return (
    <section className="card" aria-labelledby="run-history-title">
      <header className="studio-head">
        <h2 id="run-history-title">Pipeline runs</h2>
        <span className="count-label">{runs.length}</span>
      </header>
      <DataTable label="Run list">
        <table className="data-table">
          <thead><tr><th>Run</th><th>Status</th><th>Numbers</th><th>Started</th><th>Took</th><th>View</th></tr></thead>
          <tbody>
            {rows.map((run) => (
              <tr key={run.id}>
                <td><code>{run.id.slice(0, 8)}</code></td>
                <td><StatusBadge tone={runTone(run.status)}>{run.status}</StatusBadge></td>
                <td>{resultLabel(run)}</td>
                <td>{new Date(run.created_at).toLocaleString()}</td>
                <td>{runDuration(run)}</td>
                <td>
                  <span className="row-actions">
                    <button
                      className="link-button"
                      type="button"
                      aria-label={`Show steps of run ${run.id.slice(0, 8)}`}
                      aria-pressed={run.id === shownRun}
                      onClick={() => {
                        onShow(run.id);
                        document.querySelector(".run-progress")?.scrollIntoView?.({ block: "center" });
                      }}
                    >
                      Steps
                    </button>
                    {run.status === "completed" ? (
                      <Link
                        aria-label={`Open files of run ${run.id.slice(0, 8)}`}
                        to={`/projects/${encodeURIComponent(projectId)}/artifacts?run=${encodeURIComponent(run.id)}`}
                      >
                        Files
                      </Link>
                    ) : null}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </DataTable>
      {runs.length > firstPage ? (
        <button className="button button-ghost button-small" type="button" onClick={() => setShowAll((value) => !value)}>
          {showAll ? "Show fewer" : `Show all ${runs.length} runs`}
        </button>
      ) : null}
    </section>
  );
}
