const labels: Record<string, string> = {
  "admin.login": "Signed in as admin",
  "admin.user_update": "Changed a user",
  "deployment.create": "Started a deployment",
  "deployment.delete": "Deleted a deployment record",
  "deployment.destroy": "Tore down a deployment",
  "project.clone_failed": "Repository could not be read",
  "project.create": "Added a project",
  "project.delete": "Deleted a project",
  "project.update": "Changed project settings",
  "run.pr": "Opened a pull request",
  "run.start": "Started a pipeline",
  "user.login": "Signed in",
  "user.password_change": "Changed password",
  "user.register": "Signed up",
};

/** An action without a label is shown as the server named it. */
export function auditLabel(action: string): string {
  return labels[action] ?? action;
}
