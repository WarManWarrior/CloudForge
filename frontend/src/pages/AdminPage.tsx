import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import type { AdminUser } from "../api/types";
import { Button, Card, DataTable, ErrorState, LoadingState, PageHeader, StatusBadge } from "../components/ui";

type AdminTab = "users" | "runs" | "audit";

export function AdminPage() {
  const [tab, setTab] = useState<AdminTab>("users");
  const users = useQuery({ queryKey: ["admin-users"], queryFn: api.adminUsers, enabled: tab === "users" });
  const runs = useQuery({ queryKey: ["admin-runs"], queryFn: api.adminRuns, enabled: tab === "runs" });
  const audit = useQuery({ queryKey: ["admin-audit"], queryFn: api.audit, enabled: tab === "audit" });

  return (
    <div className="page-stack">
      <PageHeader eyebrow="Administration" title="Admin console" description="Manage accounts and review global pipeline activity. Server-side admin authorization remains authoritative." />
      <div className="view-tabs" role="tablist" aria-label="Admin views">
        {(["users", "runs", "audit"] as const).map((view) => (
          <button key={view} type="button" role="tab" aria-selected={tab === view} className={tab === view ? "view-tab view-tab-active" : "view-tab"} onClick={() => setTab(view)}>
            {view === "users" ? "Users" : view === "runs" ? "Global runs" : "Audit log"}
          </button>
        ))}
      </div>
      {tab === "users" && (
        <AdminUsers query={users} />
      )}
      {tab === "runs" && (
        runs.isLoading ? <LoadingState /> : runs.isError ? <ErrorState error={runs.error} /> : (
          <Card><DataTable label="Global pipeline runs"><table className="data-table"><thead><tr><th>Run</th><th>Project</th><th>Tier</th><th>Status</th><th>Stage</th><th>Mode</th><th>Metric source</th><th>Created</th></tr></thead><tbody>
            {(runs.data ?? []).map((run) => <tr key={run.id}><td><code>{run.id.slice(0, 8)}</code></td><td><code>{run.project_id.slice(0, 8)}</code></td><td>{run.support_tier ?? "—"}</td><td>{run.status}</td><td>{run.stage}</td><td><StatusBadge tone={run.execution_mode === "calibrated_simulation" ? "simulated" : "live"}>{run.execution_mode}</StatusBadge></td><td><code>{run.metric_source}</code></td><td>{new Date(run.created_at).toLocaleString()}</td></tr>)}
          </tbody></table></DataTable></Card>
        )
      )}
      {tab === "audit" && (
        audit.isLoading ? <LoadingState /> : audit.isError ? <ErrorState error={audit.error} /> : (
          <Card><DataTable label="Audit event log"><table className="data-table"><thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Target</th><th>Source</th></tr></thead><tbody>
            {(audit.data ?? []).map((item) => <tr key={item.id}><td>{new Date(item.created_at).toLocaleString()}</td><td><code>{item.actor_id?.slice(0, 8) ?? "system"}</code></td><td>{item.action}</td><td>{item.target}</td><td>{item.ip ?? "—"}</td></tr>)}
          </tbody></table></DataTable></Card>
        )
      )}
    </div>
  );
}

function AdminUsers({ query }: { query: ReturnType<typeof useQuery<AdminUser[]>> }) {
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: ({ id, disabled }: { id: string; disabled: boolean }) =>
      api.updateAdminUser(id, { disabled }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["admin-users"] }),
  });
  if (query.isLoading) return <LoadingState />;
  if (query.isError) return <ErrorState error={query.error} />;
  return (
    <Card>
      <div className="card-heading"><div><p className="eyebrow">Access management</p><h2>Workspace users</h2></div><span className="table-count">{query.data?.length ?? 0} accounts</span></div>
      <DataTable label="Workspace user accounts">
        <table className="data-table"><thead><tr><th>User</th><th>Role</th><th>State</th><th>Created</th><th>Action</th></tr></thead><tbody>
          {(query.data ?? []).map((user) => <tr key={user.id}>
            <td><strong>{user.username}</strong></td>
            <td><StatusBadge tone={user.role === "admin" ? "warning" : "neutral"}>{user.role}</StatusBadge></td>
            <td>{user.disabled ? "Disabled" : "Active"}</td>
            <td>{new Date(user.created_at).toLocaleDateString()}</td>
            <td><Button variant="ghost" className="button-small" disabled={mutation.isPending} onClick={() => mutation.mutate({ id: user.id, disabled: !user.disabled })}>{user.disabled ? "Enable" : "Disable"}</Button></td>
          </tr>)}
        </tbody></table>
      </DataTable>
      {mutation.isError && <p className="inline-error" role="alert">{mutation.error instanceof Error ? mutation.error.message : "Update failed"}</p>}
    </Card>
  );
}
