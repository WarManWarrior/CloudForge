import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Check } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Project } from "../api/types";

interface Step {
  title: string;
  body: string;
  done: boolean;
  to: string;
  action: string;
}

/** Every step from a new project to a live app, worked out from what has really happened. */
function useProjectSteps(project: Project): { steps: Step[]; current: number } | null {
  const base = `/projects/${encodeURIComponent(project.id)}`;
  const runs = useQuery({ queryKey: ["project-runs", project.id], queryFn: () => api.projectRuns(project.id) });
  const deployments = useQuery({ queryKey: ["deployments", project.id], queryFn: () => api.projectDeployments(project.id) });
  const accounts = useQuery({ queryKey: ["aws-accounts"], queryFn: api.awsAccounts });
  const run = runs.data?.[0];
  const pullRequest = usePullRequest(run?.id, run?.status === "completed").data;
  if (!runs.data || !deployments.data || !accounts.data) return null;

  const outdated = accounts.data.find((account) => account.needs_update);
  const verified = accounts.data.some((account) => account.status === "verified");
  const planned = deployments.data.find((item) => item.mode === "dry_run" && item.status === "planned");
  const failed = deployments.data[0]?.mode === "live" && deployments.data[0].status === "failed" ? deployments.data[0] : null;
  const live = deployments.data.find((item) => item.status === "live");
  const problems = (pullRequest?.missing?.length ?? 0) + (pullRequest?.changed?.length ?? 0);
  // Files can be in the repository through this run's pull request or an earlier one.
  const filesAdded = Boolean(pullRequest) && !pullRequest?.note && !pullRequest?.missing.length
    && (pullRequest?.state === "merged" || (pullRequest?.state === "none" && pullRequest.expected > 0 && !problems));
  const filesOld = pullRequest?.state === "none" && !pullRequest.note && pullRequest.missing.length < pullRequest.expected;
  const steps: Step[] = [
    {
      title: "Run the pipeline",
      body: "Finds your routes, tests the app in a sandbox, and writes the deployment files.",
      done: run?.status === "completed",
      to: base,
      action: run && !["completed", "failed"].includes(run.status) ? "See progress" : "Go to the pipeline",
    },
    pullRequest?.state === "open"
      ? {
          title: "Merge the pull request",
          body: problems
            ? "Your pull request is open, but some files don't match what CloudForge wrote. Check them, then merge it on GitHub."
            : "Your pull request is open and has every file. Review and merge it on GitHub.",
          done: false,
          to: `${base}/artifacts`,
          action: "Check the pull request",
        }
      : {
          title: filesOld && !filesAdded ? "Update the files in your repository" : "Add the files to your repository",
          body: pullRequest?.state === "closed"
            ? "The last pull request was closed without merging, so the files aren't in your repository. Open a new one."
            : filesAdded
              ? "The files are in your repository."
              : pullRequest?.note
                ? "CloudForge can't see this repository, so check on GitHub that the files are there."
                : pullRequest?.state === "merged"
                ? "The pull request was merged, but some files are no longer in your repository."
                : filesOld
                  ? "Your repository has files from an earlier run. Open a pull request to bring them up to date."
                  : "CloudForge opens a pull request with the Dockerfile, Terraform and CI files.",
          done: filesAdded,
          to: `${base}/artifacts`,
          action: pullRequest?.state === "merged" ? "Check the files" : "Open a pull request",
        },
    {
      title: outdated && !verified ? "Update your AWS role" : "Connect your AWS account",
      body: outdated && !verified
        ? "The role in your AWS account is from an older template and lacks permissions CloudForge needs."
        : "One CloudFormation stack in your account. No access keys are shared.",
      done: verified,
      to: "/aws",
      action: outdated && !verified ? "See how to update it" : "Set up AWS",
    },
    {
      title: "Do a dry run",
      body: "Shows the resources, the cost and the check results. Nothing is created in AWS.",
      done: Boolean(planned || live),
      to: `${base}/deploy/new`,
      action: "Start a dry run",
    },
    {
      title: "Deploy to AWS",
      body: failed
        ? "The last deployment failed and may have left resources behind. Open it to see why and what to do."
        : "Creates the resources in your account and gives you a public URL. AWS charges start here.",
      done: Boolean(live),
      to: failed ? `${base}/deploy/${failed.id}` : planned ? `${base}/deploy/${planned.id}` : `${base}/deploy`,
      action: failed ? "See what failed" : "Review the plan and deploy",
    },
  ];
  // Deploying doesn't need the files in the repository, so don't hold people at that step
  // once they've moved past it, or when GitHub won't say where the pull request stands.
  const pastFiles = Boolean(planned || failed || live) || Boolean(pullRequest?.note);
  const next = steps.findIndex((step, index) => !step.done && !(index === 1 && pastFiles));
  return { steps, current: next === -1 ? steps.length : next };
}

export function usePullRequest(runId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["pull-request", runId],
    queryFn: () => api.pullRequest(runId!),
    enabled: Boolean(runId) && enabled,
    staleTime: 60_000,
    retry: false,
  });
}

/** The full list, on the project's overview. */
export function NextSteps({ project, startPipeline }: { project: Project; startPipeline: ReactNode }) {
  const flow = useProjectSteps(project);
  if (!flow || flow.current === flow.steps.length) return null;
  return (
    <section className="card project-next-card" aria-labelledby="next-title">
      <div className="section-heading">
        <h2 id="next-title">What to do next</h2>
        <span className="count-label">{flow.steps.filter((step) => step.done).length} of {flow.steps.length} done</span>
      </div>
      <ol className="next-flow">
        {flow.steps.map((step, index) => {
          const current = index === flow.current;
          return (
            <li
              key={step.title}
              className={`next-step${step.done ? " next-step-done" : current ? " next-step-current" : ""}`}
              aria-current={current ? "step" : undefined}
            >
              <span className="next-index">
                {step.done ? <Check size={14} aria-label="Done" /> : index + 1}
              </span>
              <div>
                <strong>{step.title}</strong>
                <p>{step.body}</p>
                {step.done ? null : index === 0 && startPipeline ? startPipeline : (
                  <Link className={current ? "button button-primary button-small" : undefined} to={step.to}>
                    {step.action} <ArrowRight size={13} aria-hidden="true" />
                  </Link>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

/** One line with the next step, for the other project pages. `here` hides it on its own page. */
export function NextStepBar({ project, here }: { project: Project; here?: string }) {
  const flow = useProjectSteps(project);
  const step = flow?.steps[flow.current];
  if (!flow || !step || step.to === here) return null;
  return (
    <div className="next-bar" role="note">
      <span>
        <small>Next, step {flow.current + 1} of {flow.steps.length}</small>
        <strong>{step.title}</strong>
      </span>
      <Link className="button button-secondary button-small" to={step.to}>
        {step.action} <ArrowRight size={13} aria-hidden="true" />
      </Link>
    </div>
  );
}
