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
import { ArrowLeft, ArrowRight, ShieldAlert } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { ProjectTabs } from "../components/ProjectTabs";
import { Card, DataTable, EmptyState, ErrorState, LoadingState, PageHeader, StatusBadge } from "../components/ui";
import { TierBadge } from "../components/TierBadge";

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
  const gatesQuery = useQuery({
    queryKey: ["gate-summary"],
    queryFn: api.gateSummary,
    retry: false,
  });

  if (projectQuery.isLoading || runsQuery.isLoading) return <LoadingState />;
  if (projectQuery.isError) return <ErrorState error={projectQuery.error} />;
  if (runsQuery.isError) return <ErrorState error={runsQuery.error} />;
  const project = projectQuery.data!;
  const intelligence = intelligenceQuery.data;
  const routes = intelligence?.routes ?? [];
  const chartData = routes.map((route) => ({
    route: route.path,
    "AST prior": route.w_cpu_static,
    "Calibrated": route.w_cpu_cal,
  }));
  const gateA = gatesQuery.data?.gate_a;

  return (
    <div className="page-stack">
      <PageHeader
        eyebrow={project.name}
        title="Route intelligence"
        description="Compare code-derived priors with measured calibration. Units and evidence source stay visible."
        actions={
          <span className="badge-row">
            <TierBadge tier={project.support_tier} />
            <Link className="button button-secondary" to={`/projects/${projectId}/artifacts`}>
              <ArrowRight size={15} /> Artifacts
            </Link>
          </span>
        }
      />
      <ProjectTabs projectId={projectId} />
      {intelligence?.startup_diagnostic && (
        <div className="notice notice-danger" role="alert">
          <ShieldAlert size={18} aria-hidden="true" />
          <div>
            <strong>Sandbox boot failed — Phase 1 fallback active</strong>
            <p>
              Stage 3a calibration could not run. Stage 1 AST route priors are still shown
              below; calibrated columns are intentionally blank. Redacted startup diagnostic:
            </p>
            <pre className="code-content"><code>{intelligence.startup_diagnostic}</code></pre>
          </div>
        </div>
      )}
      {gateA && (
        <div className="notice notice-warning">
          <ShieldAlert size={18} aria-hidden="true" />
          <div>
            <strong>Gate A: valid statistical FAIL · Q-13 fallback active</strong>
            <p>
              Attempt {gateA.attempt_id}: ρ={gateA.rho_cpu.toFixed(3)}, p={gateA.p_value_cpu.toFixed(5)}.
              CPU fallback {String(gateA.fallback.cpu)}; memory fallback {String(gateA.fallback.memory)}.
            </p>
          </div>
        </div>
      )}
      {!latestRun ? (
        <Card>
          <EmptyState
            title="No pipeline run yet"
            description="Start a run from the project overview to populate Stage 1 route scores and Stage 3b calibration."
            action={<Link className="button button-primary" to={`/projects/${projectId}`}><ArrowLeft size={15} /> Project overview</Link>}
          />
        </Card>
      ) : intelligenceQuery.isLoading ? (
        <LoadingState label="Loading route and calibration data" />
      ) : intelligenceQuery.isError ? (
        <ErrorState error={intelligenceQuery.error} />
      ) : !intelligence?.routes.length ? (
        <Card><EmptyState title="Route report unavailable" description="This run did not produce structured route intelligence." /></Card>
      ) : (
        <>
          <div className="metric-grid">
            <MetricCard label="Calibrated capacity · CPU" value={formatNumber(intelligence.calibration.c_max_cpu_cores, 3)} unit="cores" />
            <MetricCard label="Calibrated capacity · memory" value={formatBytes(intelligence.calibration.c_max_mem_bytes)} unit="bytes" />
            <MetricCard label="Boot window Δt_boot" value={formatNumber(intelligence.calibration.delta_t_boot_seconds, 2)} unit="seconds" />
            <MetricCard label="Calibration source" value={intelligence.calibration.available ? "Stage 3b" : "Not measured"} unit={intelligence.calibration.source} />
          </div>
          {!intelligence.calibration.available && (
            <div className="notice notice-neutral">
              This run has no measured Stage 3b calibration. AST priors are shown as-is;
              calibrated values are intentionally blank.
              {intelligence.execution_mode === "phase1_fallback"
                ? " The sandbox boot failed, so this is a Phase 1 fallback rather than a calibration result."
                : " Phase 1-only runs are never presented as calibrated."}
            </div>
          )}
          <Card className="chart-card">
            <div className="card-heading">
              <div><p className="eyebrow">CPU · cores/request</p><h2>Static prior vs calibrated weight</h2></div>
              <StatusBadge tone={intelligence.execution_mode === "calibrated_simulation" ? "simulated" : "live"}>
                {intelligence.execution_mode} · {intelligence.metric_source}
              </StatusBadge>
            </div>
            <div className="chart-frame chart-frame-tall" role="img" aria-label="Bar chart comparing AST CPU prior and calibrated CPU weight by route">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 16, right: 12, bottom: 8, left: 4 }}>
                  <CartesianGrid stroke="#2b3842" vertical={false} />
                  <XAxis dataKey="route" tickLine={false} axisLine={false} tick={{ fontSize: 11 }} />
                  <YAxis tickLine={false} axisLine={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="AST prior" fill="#8ca99a" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Calibrated" fill="#56d3ae" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
          <Card>
            <div className="card-heading">
              <div><p className="eyebrow">Stage 1 → Stage 3b</p><h2>Route weights</h2></div>
              <span className="provenance-hash">SHA · {intelligence.calibration.artifact_sha256?.slice(0, 12) ?? "not available"}</span>
            </div>
            <DataTable label="Route intelligence and calibration values">
              <table className="data-table">
                <thead><tr><th>Route</th><th>Handler</th><th>Static CPU</th><th>Calibrated CPU</th><th>Static memory</th><th>Calibrated memory</th></tr></thead>
                <tbody>
                  {routes.map((route) => (
                    <tr key={route.route_id}>
                      <td><span className="method-chip">{route.method}</span> <code>{route.path}</code></td>
                      <td>{route.handler_name}</td>
                      <td className="numeric">{formatNumber(route.w_cpu_static, 6)}</td>
                      <td className="numeric">{formatNumber(route.w_cpu_cal, 6)}</td>
                      <td className="numeric">{formatNumber(route.w_mem_static, 2)} B·s/req</td>
                      <td className="numeric">{formatNumber(route.w_mem_cal, 2)} B·s/req</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </DataTable>
            <p className="table-footnote">CPU values are CPU-seconds/request. Memory values are byte-seconds/request. Missing measurements are displayed as “—”, not inferred.</p>
          </Card>
        </>
      )}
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
