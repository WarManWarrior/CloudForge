import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import type { PullRequest } from "../api/types";
import { usePullRequest } from "./NextSteps";
import { StatusBadge } from "./ui";

const tones = { open: "warning", merged: "success", closed: "danger", none: "neutral", unknown: "neutral" } as const;

export function githubUrl(value: string | null | undefined): string | null {
  try {
    const url = new URL(value ?? "");
    return url.protocol === "https:" && url.hostname === "github.com" ? url.href : null;
  } catch {
    return null;
  }
}

function explain(pull: PullRequest): string {
  const target = pull.branch ? `the ${pull.branch} branch` : "your repository";
  const present = pull.expected - pull.missing.length;
  switch (pull.state) {
    case "open":
      return `${present} of ${pull.expected} files are on the pull request. They reach ${target} once you merge it.`;
    case "merged":
      return `${present} of ${pull.expected} files are on ${target}.`;
    case "closed":
      return "It was closed without merging, so its files aren't in your repository. Open a new pull request to add them.";
    case "none":
      if (present === 0 || pull.note) return "This run has no pull request yet. Its files exist only in CloudForge until you open one.";
      return pull.missing.length || pull.changed.length
        ? `This run has no pull request yet. Your repository already has ${present} of its ${pull.expected} files, but some are out of date or missing.`
        : "Your repository already has every file from this run, so you don't need a pull request.";
    default:
      return "CloudForge can't tell whether the files are in your repository.";
  }
}

/** What GitHub says about this run's pull request, and whether each file arrived. */
export function PullRequestCard({ runId }: { runId: string }) {
  const queryClient = useQueryClient();
  const query = usePullRequest(runId);
  const check = useMutation({
    mutationFn: () => api.pullRequest(runId, true),
    onSuccess: (pull) => queryClient.setQueryData(["pull-request", runId], pull),
  });
  const pull = query.data;
  if (!pull) return null;
  const url = githubUrl(pull.url);
  const checked = !pull.note || pull.missing.length || pull.changed.length;
  return (
    <section className="card pr-card" aria-labelledby="pr-card-title">
      <div className="section-heading">
        <h2 id="pr-card-title">Pull request</h2>
        <StatusBadge tone={tones[pull.state]}>{pull.state === "none" ? "not opened" : pull.state}</StatusBadge>
      </div>
      {checked || pull.state === "unknown" ? <p>{explain(pull)}</p> : null}
      {pull.note ? <p>{pull.note}{url ? " Open it on GitHub to check." : ""}</p> : null}
      <FileList title="Missing" files={pull.missing} />
      <FileList title="Different from what CloudForge wrote" files={pull.changed} />
      <div className="pr-card-actions">
        {url ? (
          <a className="button button-secondary button-small" href={url} target="_blank" rel="noopener noreferrer">
            {pull.state === "open" ? "Review and merge on GitHub" : "Open on GitHub"} <ExternalLink size={13} aria-hidden="true" />
          </a>
        ) : null}
        <button className="button button-ghost button-small" type="button" onClick={() => check.mutate()} disabled={check.isPending}>
          <RefreshCw size={13} aria-hidden="true" /> {check.isPending ? "Checking…" : "Check again"}
        </button>
        <small role="status">{check.isError ? "The check didn't work. Try again." : `Checked ${new Date(pull.checked_at).toLocaleTimeString()}`}</small>
      </div>
    </section>
  );
}

function FileList({ title, files }: { title: string; files: string[] }) {
  if (!files.length) return null;
  return (
    <details className="advanced pr-list" open={files.length <= 6 || undefined}>
      <summary>{title} <span>{files.length}</span></summary>
      <ul className="pr-files">{files.map((file) => <li key={file}><code>{file}</code></li>)}</ul>
    </details>
  );
}
