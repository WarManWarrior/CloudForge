import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ShieldAlert } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { NextStepBar } from "../components/NextSteps";
import { ProjectTabs } from "../components/ProjectTabs";
import { Card, DataTable, EmptyState, ErrorState, LoadingState, PageHeader, StatusBadge } from "../components/ui";

export function RoutesPage() {
  const { projectId = "" } = useParams();
  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api.project(projectId),
    enabled: Boolean(projectId),
  });
  const runsQuery = useQuery({
    queryKey: ["project-runs", projectId],
    queryFn: () => api.projectRuns(projectId),
    enabled: Boolean(projectId),
  });
  const latestRun = runsQuery.data?.[0];
  const intelligenceQuery = useQuery({
    queryKey: ["intelligence", latestRun?.id],
    queryFn: () => api.intelligence(latestRun!.id),
    enabled: Boolean(latestRun?.id),
  });

  if (projectQuery.isLoading || runsQuery.isLoading) return <LoadingState />;
  if (projectQuery.isError) return <ErrorState error={projectQuery.error} />;
  if (runsQuery.isError) return <ErrorState error={runsQuery.error} />;
  const project = projectQuery.data!;
  const intelligence = intelligenceQuery.data;
  const routes = intelligence?.routes ?? [];
  const chartData = routes.map((route) => ({
    route: route.path,
    "Estimated from code": route.w_cpu_static,
    "Measured": route.w_cpu_cal,
  }));
  const measured = Boolean(intelligence?.calibration.available);

  return (
    <div className="page-stack">
      <ProjectTabs projectId={projectId} name={project.name} />
      <PageHeader
        title="Routes"
        context={project.name}
        description="How much CPU and memory each route needs: estimated from the code, then measured in a sandbox when that step runs."
      />
      <NextStepBar project={project} />
      {intelligence?.startup_diagnostic && (
        <div className="notice notice-danger" role="alert">
          <ShieldAlert size={18} aria-hidden="true" />
          <div>
            <strong>The app didn't start in the sandbox</strong>
            <p>
              Nothing could be measured, so the table below shows estimates from the code only. This is what
              the app logged, with secrets removed:
            </p>
            <pre className="code-content"><code>{intelligence.startup_diagnostic}</code></pre>
          </div>
        </div>
      )}
      {!latestRun ? (
        <Card>
          <EmptyState
            title="No pipeline run yet"
            description="Run the pipeline from the project overview to find this project's routes."
            action={<Link className="button button-primary" to={`/projects/${projectId}`}>Go to the overview</Link>}
          />
        </Card>
      ) : intelligenceQuery.isLoading ? (
        <LoadingState label="Loading routes…" />
      ) : intelligenceQuery.isError ? (
        <ErrorState error={intelligenceQuery.error} />
      ) : !intelligence?.routes.length ? (
        <Card><EmptyState title="No routes found" description="This run finished without a route report. Check the run on the project overview." /></Card>
      ) : (
        <>
          {measured ? (
          <>
          <div className="metric-grid">
            <MetricCard label="Largest CPU capacity" value={formatNumber(intelligence.calibration.c_max_cpu_cores, 3)} unit="cores per replica" />
            <MetricCard label="Largest memory capacity" value={formatBytes(intelligence.calibration.c_max_mem_bytes)} unit="per replica" />
            <MetricCard label="Startup time" value={formatNumber(intelligence.calibration.delta_t_boot_seconds, 2)} unit="seconds" />
          </div>
          <Card className="chart-card">
            <div className="card-heading">
              <h2>CPU time per request, by route</h2>
              <StatusBadge tone={intelligence.execution_mode === "calibrated_simulation" ? "simulated" : "success"}>
                {intelligence.execution_mode === "calibrated_simulation" ? "Simulated measurements" : "Measured in the sandbox"}
              </StatusBadge>
            </div>
            <div className="chart-frame chart-frame-tall" role="img" aria-label="Bar chart comparing estimated and measured CPU time by route">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 16, right: 12, bottom: 8, left: 4 }}>
                  <CartesianGrid stroke="var(--line)" vertical={false} />
                  <XAxis dataKey="route" tickLine={false} axisLine={false} tick={{ fill: "var(--muted)", fontSize: 12 }} />
                  <YAxis tickLine={false} axisLine={false} tick={{ fill: "var(--muted)", fontSize: 12 }} />
                  <Tooltip cursor={{ fill: "var(--surface-3)" }} contentStyle={{ background: "var(--surface-2)", border: "1px solid var(--line-strong)", borderRadius: 8 }} itemStyle={{ color: "var(--ink)" }} />
                  <Legend formatter={(value: string) => <span className="chart-legend">{value}</span>} />
                  <Bar dataKey="Estimated from code" fill="var(--chart-quiet)" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Measured" fill="var(--chart-1)" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
          {intelligence.calibration.cpu_prior_reason || intelligence.calibration.memory_prior_reason ? (
            <Card>
              <h2 className="card-title">Where the fit started</h2>
              <p className="card-copy">
                The sandbox measures the whole app under different mixes of requests. To split that between
                routes, CloudForge starts from the code estimates, or from equal weights when those predict this
                app&apos;s measurements better.
              </p>
              <dl className="starting-points">
                <StartingPoint name="CPU" equal={intelligence.calibration.fallback_cpu} reason={intelligence.calibration.cpu_prior_reason} />
                <StartingPoint name="Memory" equal={intelligence.calibration.fallback_memory} reason={intelligence.calibration.memory_prior_reason} />
              </dl>
            </Card>
          ) : null}
          </>
          ) : (
            <div className="notice notice-neutral" role="status">
              <span><strong>Not measured.</strong> This run has estimates from the code only.</span>
            </div>
          )}
          <Card>
            <div className="card-heading">
              <h2>All routes</h2>
              <span className="count-label">{routes.length} {routes.length === 1 ? "route" : "routes"}</span>
            </div>
            <DataTable label="Route intelligence and calibration values">
              <table className="data-table">
                <thead><tr><th>Route</th><th>Handler</th><th className="numeric">CPU, estimated</th>{measured && <th className="numeric">CPU, measured</th>}<th className="numeric">Memory, estimated</th>{measured && <th className="numeric">Memory, measured</th>}</tr></thead>
                <tbody>
                  {routes.map((route) => (
                    <tr key={route.route_id}>
                      <td><span className="method-chip">{route.method}</span> <code>{route.path}</code></td>
                      <td>{route.handler_name}</td>
                      <td className="numeric">{formatNumber(route.w_cpu_static, 6)}</td>
                      {measured && <td className="numeric">{formatNumber(route.w_cpu_cal, 6)}</td>}
                      <td className="numeric">{formatNumber(route.w_mem_static, 2)}</td>
                      {measured && <td className="numeric">{formatNumber(route.w_mem_cal, 2)}</td>}
                    </tr>
                  ))}
                </tbody>
              </table>
            </DataTable>
            <p className="table-footnote">
              CPU is in CPU-seconds per request and memory in byte-seconds per request.
              {measured && " A dash means that route wasn't measured."}
              {intelligence.calibration.artifact_sha256 && <> Measurement file: <code>{intelligence.calibration.artifact_sha256.slice(0, 12)}</code></>}
            </p>
          </Card>
        </>
      )}
    </div>
  );
}

function StartingPoint({ name, equal, reason }: { name: string; equal: boolean; reason?: string | null }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>
        <strong>{equal ? "Equal weights" : "Code estimates"}</strong>
        {reason ? <small>{reason.charAt(0).toUpperCase() + reason.slice(1)}.</small> : null}
      </dd>
    </div>
  );
}

function MetricCard({ label, value, unit }: { label: string; value: string; unit: string }) {
  return <Card className="metric-card"><span>{label}</span><strong>{value}</strong><small>{unit}</small></Card>;
}

function formatNumber(value: number | null | undefined, digits = 2): string {
  return value == null || !Number.isFinite(value)
    ? "—"
    : new Intl.NumberFormat(undefined, { maximumFractionDigits: digits }).format(value);
}

function formatBytes(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  const units = ["B", "KiB", "MiB", "GiB"];
  let amount = value;
  let unitIndex = 0;
  while (amount >= 1024 && unitIndex < units.length - 1) {
    amount /= 1024;
    unitIndex += 1;
  }
  return `${formatNumber(amount, 2)} ${units[unitIndex]}`;
}
