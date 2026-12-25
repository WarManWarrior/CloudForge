import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Boxes,
  CloudCog,
  ExternalLink,
  Play,
  Rocket,
  ScrollText,
  Search,
  ShieldCheck,
  Users,
} from "lucide-react";
import { useDeferredValue, useMemo, useState } from "react";
import { toast } from "../components/toast";
import { ApiError, api } from "../api/client";
import type { AdminDeployment, AdminProject, AdminRun, AdminUser, AuditEvent, DeploymentStatus } from "../api/types";
import { useAuth } from "../app/auth";
import { auditLabel } from "../app/audit";
import { usePageTitle } from "../app/pageTitle";
import { resultLabel, runDuration, runTone } from "../app/runs";
import { StatusBadge } from "../components/ui";

type AdminTab = "overview" | "users" | "projects" | "runs" | "deployments" | "audit";

const tabs: Array<{ id: AdminTab; label: string; icon: typeof Activity }> = [
  { id: "overview", label: "Overview", icon: Activity },
  { id: "users", label: "Users", icon: Users },
  { id: "projects", label: "Projects", icon: Boxes },
  { id: "runs", label: "Runs", icon: Play },
  { id: "deployments", label: "Deployments", icon: Rocket },
  { id: "audit", label: "Audit log", icon: ScrollText },
];

export function AdminPage() {
  usePageTitle("Admin console");
  const [tab, setTab] = useState<AdminTab>("overview");
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search.trim().toLowerCase());
  const { user } = useAuth();
  const queryClient = useQueryClient();

  const overview = useQuery({ queryKey: ["admin-overview"], queryFn: api.adminOverview });
  const users = useQuery({ queryKey: ["admin-users"], queryFn: api.adminUsers, enabled: tab === "users" });
  const projects = useQuery({ queryKey: ["admin-projects"], queryFn: api.adminProjects, enabled: tab === "projects" });
  const deployments = useQuery({ queryKey: ["admin-deployments"], queryFn: api.adminDeployments, enabled: tab === "deployments" });
  const runs = useQuery({ queryKey: ["admin-runs"], queryFn: api.adminRuns, enabled: tab === "runs" });
  const audit = useQuery({ queryKey: ["admin-audit"], queryFn: api.adminAudit, enabled: tab === "audit" });

  const updateUser = useMutation({
    mutationFn: ({ id, disabled }: { id: string; disabled: boolean }) =>
      api.updateAdminUser(id, { disabled }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-users"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
      toast.success("User status updated");
    },
    onError: (cause) =>
      toast.error("User update failed", {
        description: cause instanceof ApiError ? cause.message : "Try again.",
      }),
  });

  const filteredUsers = useMemo(() => {
    const rows = users.data ?? [];
    if (!deferredSearch) return rows;
    return rows.filter((item) =>
      [item.username, item.email, item.full_name, item.id]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(deferredSearch)),
    );
  }, [deferredSearch, users.data]);

  const filteredProjects = useMemo(() => {
    const rows = projects.data ?? [];
    if (!deferredSearch) return rows;
    return rows.filter((item) =>
      [item.name, item.owner_username, item.repo_url, item.status]
        .some((value) => value.toLowerCase().includes(deferredSearch)),
    );
  }, [deferredSearch, projects.data]);

  const filteredDeployments = useMemo(() => {
    const rows = deployments.data ?? [];
    if (!deferredSearch) return rows;
    return rows.filter((item) =>
      [item.project_name, item.owner_username, item.region, item.mode, item.status, item.outputs.public_url]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(deferredSearch)),
    );
  }, [deferredSearch, deployments.data]);

  const filteredRuns = useMemo(
    () =>
      (runs.data ?? []).filter((item) =>
        [item.project_name, item.owner_username, item.status, item.id, item.error_id]
          .filter(Boolean)
          .some((value) => String(value).toLowerCase().includes(deferredSearch)),
      ),
    [deferredSearch, runs.data],
  );

  const filteredAudit = useMemo(
    () =>
      (audit.data ?? []).filter((item) =>
        [auditLabel(item.action), item.action, item.actor_username, item.target, item.ip]
          .filter(Boolean)
          .some((value) => String(value).toLowerCase().includes(deferredSearch)),
      ),
    [deferredSearch, audit.data],
  );

  const counts = {
    overview: undefined,
    users: users.data?.length,
    projects: projects.data?.length,
    runs: runs.data?.length,
    deployments: deployments.data?.length,
    audit: audit.data?.length,
  } as const;

  return (
    <div className="admin-page">
      <header className="admin-page-head">
        <div>
          <p className="admin-kicker">Platform operations</p>
          <h1>Admin console</h1>
          <p>Cross-tenant visibility for accounts, projects, and deployments. Every action is server-authorized and audited.</p>
        </div>
        <span className="admin-scope"><ShieldCheck size={15} /> Operator scope</span>
      </header>

      <nav className="admin-tabs" aria-label="Operator views">
        {tabs.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            className={tab === id ? "admin-tab admin-tab-active" : "admin-tab"}
            aria-current={tab === id ? "page" : undefined}
            aria-label={label}
            onClick={() => { setTab(id); setSearch(""); }}
          >
            <Icon size={15} aria-hidden="true" />
            <span>{label}</span>
            {counts[id] !== undefined ? <em>{counts[id]}</em> : null}
          </button>
        ))}
      </nav>

      {tab !== "overview" ? (
        <label className="admin-search">
          <Search size={16} aria-hidden="true" />
          <span className="sr-only">Search {tabs.find((item) => item.id === tab)!.label.toLowerCase()}</span>
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder={`Search ${tabs.find((item) => item.id === tab)!.label.toLowerCase()}…`}
            autoComplete="off"
          />
        </label>
      ) : null}

      {tab === "overview" ? (
        <AdminOverview query={overview} />
      ) : tab === "users" ? (
        <UsersPanel
          query={users}
          rows={filteredUsers}
          selfId={user?.id}
          onToggle={(target) => updateUser.mutate({ id: target.id, disabled: !target.disabled })}
          pending={updateUser.isPending}
        />
      ) : tab === "projects" ? (
        <ProjectsPanel query={projects} rows={filteredProjects} />
      ) : tab === "runs" ? (
        <RunsPanel query={runs} rows={filteredRuns} />
      ) : tab === "audit" ? (
        <AuditPanel query={audit} rows={filteredAudit} />
      ) : (
        <DeploymentsPanel query={deployments} rows={filteredDeployments} />
      )}
    </div>
  );
}

function AdminOverview({ query }: { query: ReturnType<typeof useQuery> }) {
  if (query.isLoading) return <AdminSkeleton />;
  if (query.isError || !query.data) return <div className="admin-error">Platform totals are unavailable.</div>;
  const data = query.data as import("../api/types").AdminOverview;
  const cards = [
    { label: "Total users", value: data.total_users, hint: "Member + operator accounts", icon: Users },
    { label: "Active projects", value: data.active_projects, hint: "Ready for pipeline runs", icon: Boxes },
    { label: "Total runs", value: data.total_runs, hint: "All pipeline attempts", icon: Activity },
    { label: "Failed runs", value: data.failed_runs, hint: "Needs operator attention", icon: Activity },
    { label: "Connected AWS", value: data.connected_aws_accounts, hint: "Verified AssumeRole connections", icon: CloudCog },
    { label: "Active deployments", value: data.active_deployments, hint: "Status is live on AWS", icon: Rocket },
  ];
  return (
    <div className="admin-kpi-grid">
      {cards.map(({ label, value, hint, icon: Icon }) => (
        <article className="admin-kpi" key={label}>
          <span className="admin-kpi-icon"><Icon size={17} aria-hidden="true" /></span>
          <span>{label}</span>
          <strong>{value.toLocaleString()}</strong>
          <small>{hint}</small>
        </article>
      ))}
    </div>
  );
}

function UsersPanel({
  query,
  rows,
  selfId,
  onToggle,
  pending,
}: {
  query: ReturnType<typeof useQuery>;
  rows: AdminUser[];
  selfId?: string;
  onToggle: (user: AdminUser) => void;
  pending: boolean;
}) {
  if (query.isLoading) return <AdminSkeleton />;
  if (query.isError) return <div className="admin-error">User accounts are unavailable.</div>;
  return (
    <section className="admin-panel">
      <div className="admin-panel-head"><div><p className="admin-kicker">Access</p><h2>Users</h2></div><span>{rows.length} shown</span></div>
      {rows.length === 0 ? <div className="admin-empty">No users match that search.</div> : (
        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead><tr><th>User</th><th>Role</th><th>Projects</th><th>Status</th><th>Created</th><th>Action</th></tr></thead>
            <tbody>
              {rows.map((item) => {
                const self = item.id === selfId;
                return (
                  <tr key={item.id}>
                    <td><span className="admin-user-cell"><strong title={item.username}>{item.username}</strong><small title={item.email ?? undefined}>{item.email ?? "No email"}</small></span></td>
                    <td><StatusBadge tone={item.role === "admin" ? "warning" : "neutral"}>{item.role}</StatusBadge></td>
                    <td className="admin-number">{item.project_count ?? 0}</td>
                    <td><StatusBadge tone={item.disabled ? "danger" : "success"}>{item.disabled ? "Suspended" : "Active"}</StatusBadge></td>
                    <td>{new Date(item.created_at).toLocaleDateString()}</td>
                    <td>
                      <button
                        className="admin-action"
                        type="button"
                        disabled={self || pending}
                        title={self ? "You cannot suspend your own account" : undefined}
                        onClick={() => onToggle(item)}
                      >
                        {item.disabled ? "Reactivate" : "Suspend"}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function ProjectsPanel({ query, rows }: { query: ReturnType<typeof useQuery>; rows: AdminProject[] }) {
  if (query.isLoading) return <AdminSkeleton />;
  if (query.isError) return <div className="admin-error">Cross-tenant projects are unavailable.</div>;
  return (
    <section className="admin-panel">
      <div className="admin-panel-head"><div><p className="admin-kicker">Cross-tenant</p><h2>Projects</h2></div><span>{rows.length} shown</span></div>
      {rows.length === 0 ? <div className="admin-empty">No projects match that search.</div> : (
        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead><tr><th>Project</th><th>Owner</th><th>Framework</th><th>Status</th><th>Latest run</th><th>Updated</th></tr></thead>
            <tbody>
              {rows.map((item) => (
                <tr key={item.id}>
                  <td><span className="admin-user-cell"><strong title={item.name}>{item.name}</strong><small title={item.repo_url}>{item.repo_url}</small></span></td>
                  <td>{item.owner_username}</td>
                  <td>{item.framework ?? "—"}</td>
                  <td><StatusBadge tone={item.status === "ready" ? "success" : item.status === "unsupported" ? "warning" : "neutral"}>{item.status.replaceAll("_", " ")}</StatusBadge></td>
                  <td>{item.latest_run_status ? <StatusBadge tone={item.latest_run_status === "failed" ? "danger" : item.latest_run_status === "completed" ? "success" : "warning"}>{item.latest_run_status}</StatusBadge> : "—"}</td>
                  <td>{new Date(item.updated_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function DeploymentsPanel({ query, rows }: { query: ReturnType<typeof useQuery>; rows: AdminDeployment[] }) {
  if (query.isLoading) return <AdminSkeleton />;
  if (query.isError) return <div className="admin-error">Cross-tenant deployments are unavailable.</div>;
  return (
    <section className="admin-panel">
      <div className="admin-panel-head"><div><p className="admin-kicker">Runtime</p><h2>Deployments</h2></div><span>{rows.length} shown</span></div>
      {rows.length === 0 ? <div className="admin-empty">No deployments match that search.</div> : (
        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead><tr><th>Project</th><th>Owner</th><th>Region</th><th>Mode</th><th>Status</th><th>Public URL</th></tr></thead>
            <tbody>
              {rows.map((item) => (
                <tr key={item.id}>
                  <td><span className="admin-user-cell"><strong title={item.project_name}>{item.project_name}</strong><small>{item.id.slice(0, 8)}</small></span></td>
                  <td>{item.owner_username}</td>
                  <td><code>{item.region}</code></td>
                  <td><StatusBadge tone={item.mode === "live" ? "live" : "neutral"}>{item.mode}</StatusBadge></td>
                  <td><StatusBadge tone={statusTone(item.status)}>{item.status.replaceAll("_", " ")}</StatusBadge></td>
                  <td>{item.outputs.public_url ? <a className="admin-url" href={item.outputs.public_url} target="_blank" rel="noopener noreferrer" title={item.outputs.public_url}>Open <ExternalLink size={12} /></a> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** The server returns the newest rows only, so say when the list is cut. */
const listLimit = 200;

function RunsPanel({ query, rows }: { query: ReturnType<typeof useQuery>; rows: AdminRun[] }) {
  if (query.isLoading) return <AdminSkeleton />;
  if (query.isError) return <div className="admin-error">Pipeline runs are unavailable.</div>;
  return (
    <section className="admin-panel">
      <div className="admin-panel-head"><h2>Runs</h2><span>{rows.length} shown</span></div>
      {rows.length === 0 ? <div className="admin-empty">No runs to show.</div> : (
        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead><tr><th>Project</th><th>Owner</th><th>Status</th><th>Numbers</th><th>Started</th><th>Took</th><th>Error ID</th></tr></thead>
            <tbody>
              {rows.map((item) => (
                <tr key={item.id}>
                  <td><span className="admin-user-cell"><strong title={item.project_name}>{item.project_name}</strong><small>{item.id.slice(0, 8)}</small></span></td>
                  <td>{item.owner_username}</td>
                  <td><StatusBadge tone={runTone(item.status)}>{item.status}</StatusBadge></td>
                  <td>{resultLabel(item)}</td>
                  <td>{new Date(item.created_at).toLocaleString()}</td>
                  <td>{runDuration(item)}</td>
                  <td>{item.error_id ? <code>{item.error_id}</code> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {(query.data as AdminRun[]).length >= listLimit ? <p className="table-footnote admin-footnote">Showing the newest {listLimit} runs.</p> : null}
    </section>
  );
}

function AuditPanel({ query, rows }: { query: ReturnType<typeof useQuery>; rows: AuditEvent[] }) {
  if (query.isLoading) return <AdminSkeleton />;
  if (query.isError) return <div className="admin-error">The audit log is unavailable.</div>;
  return (
    <section className="admin-panel">
      <div className="admin-panel-head"><h2>Audit log</h2><span>{rows.length} shown</span></div>
      {rows.length === 0 ? <div className="admin-empty">No events to show.</div> : (
        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead><tr><th>When</th><th>Who</th><th>What</th><th>Target</th><th>IP address</th></tr></thead>
            <tbody>
              {rows.map((item) => (
                <tr key={item.id}>
                  <td>{new Date(item.created_at).toLocaleString()}</td>
                  <td>{item.actor_username ?? (item.actor_id ? "Deleted user" : "System")}</td>
                  <td>{auditLabel(item.action)}</td>
                  <td><code>{item.target}</code></td>
                  <td>{item.ip ? <code>{item.ip}</code> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {(query.data as AuditEvent[]).length >= listLimit ? <p className="table-footnote admin-footnote">Showing the newest {listLimit} events.</p> : null}
    </section>
  );
}

function statusTone(status: DeploymentStatus): "success" | "danger" | "warning" | "neutral" | "live" {
  if (status === "live") return "success";
  if (status === "failed") return "danger";
  if (["queued", "compiling", "validating", "applying", "destroying"].includes(status)) return "warning";
  if (status === "planned") return "live";
  return "neutral";
}

function AdminSkeleton() {
  return (
    <div className="admin-kpi-grid" aria-label="Loading operator data">
      {Array.from({ length: 6 }, (_, index) => <div className="admin-skeleton" key={index} />)}
    </div>
  );
}
