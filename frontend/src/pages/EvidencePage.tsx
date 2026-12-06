import { useMutation, useQuery } from "@tanstack/react-query";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceArea,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, Database, ShieldAlert, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import type { Simulation } from "../api/types";
import { Card, DataTable, ErrorState, LoadingState, PageHeader, StatusBadge } from "../components/ui";

const tone = {
  forest: "#1d5949",
  sage: "#8aa696",
  amber: "#c07a21",
  red: "#a43e37",
  ink: "#17211d",
  grid: "#e5e9e3",
};

export function EvidencePage() {
  const query = useQuery({ queryKey: ["gate-summary"], queryFn: api.gateSummary });
  const [scenario, setScenario] = useState("S1");
  const [app, setApp] = useState("fastapi");
  const [ticks, setTicks] = useState(16);
  const simulation = useMutation({ mutationFn: api.simulate });
  if (query.isLoading) return <LoadingState label="Loading Gate A–C evidence" />;
  if (query.isError) return <ErrorState error={query.error} />;
  const data = query.data!;
  const gateA = data.gate_a;
  const gateB = data.gate_b;
  const gateC = data.gate_c;
  const pareto = gateC?.pareto ?? [];
  const perCell = gateC?.per_cell ?? [];

  return (
    <div className="page-stack">
      <PageHeader
        eyebrow="Research evidence"
        title="Evidence explorer"
        description="Gate outcomes retain their original execution modes, sources, hashes, and per-cell statistical meaning."
        actions={<StatusBadge tone="simulated">Gate C · calibrated_simulation</StatusBadge>}
      />
      <p className="mode-disclosure">
        While Gate A&apos;s Q-13 uniform fallback is active, Tier 1&apos;s edge over
        Tier 2 is static route discovery and zero-hop telemetry, not AST weight accuracy.
        Phase 1-only and fallback artifacts are never presented as calibrated.
      </p>
      {gateA && (
        <Card className="gate-card gate-card-warning">
          <div className="gate-card-icon"><ShieldAlert size={20} aria-hidden="true" /></div>
          <div className="gate-card-main">
            <div className="gate-card-title">
              <div><p className="eyebrow">Layer 0 · Sprint 1</p><h2>Gate A · valid statistical FAIL</h2></div>
              <StatusBadge tone="warning">Q-13 fallback active</StatusBadge>
            </div>
            <div className="gate-metrics">
              <span><small>Active attempt</small><code>{gateA.attempt_id}</code></span>
              <span><small>CPU Spearman ρ</small><strong>{gateA.rho_cpu.toFixed(4)}</strong></span>
              <span><small>p-value</small><strong>{gateA.p_value_cpu.toFixed(5)}</strong></span>
              <span><small>Fallback</small><strong>CPU + memory</strong></span>
            </div>
            <p className="gate-note">
              The rule requires ρ ≥ 0.60 and p &lt; 0.05. This valid statistical FAIL is not presented as a PASS.
            </p>
          </div>
        </Card>
      )}
      {gateB && (
        <Card className="gate-card gate-card-success">
          <div className="gate-card-icon"><ShieldCheck size={20} aria-hidden="true" /></div>
          <div className="gate-card-main">
            <div className="gate-card-title">
              <div><p className="eyebrow">Live local cluster</p><h2>Gate B · k3d runtime loop</h2></div>
              <StatusBadge tone={gateB.passed ? "success" : "warning"}>{gateB.passed ? "PASS" : "Evidence available"}</StatusBadge>
            </div>
            <p className="gate-note">
              Cluster: <strong>{gateB.cluster}</strong>. This live smoke is separate from Gate C’s simulation.
            </p>
            <div className="check-list">
              {Object.entries(gateB.checks).map(([name, passed]) => (
                <span key={name} className={passed ? "check-item check-passed" : "check-item"}>
                  <i aria-hidden="true" /> {formatCheckName(name)}
                </span>
              ))}
            </div>
          </div>
        </Card>
      )}
      {gateC && (
        <>
          <section className="metric-grid">
            <Card className="metric-card"><span>Full matrix</span><strong>{gateC.total_runs}</strong><small>12 configurations × 2 apps × 4 scenarios × 5 seeds</small></Card>
            <Card className="metric-card"><span>Metric source</span><strong className="metric-word">simulated_samples</strong><small>Not a live-cluster 480-run claim</small></Card>
            <Card className="metric-card"><span>Calibration input</span><strong className="metric-word">Stage 3a/3b</strong><small>Four real WSL2 artifacts</small></Card>
          </section>
          <Card className="chart-card">
            <div className="card-heading">
              <div><p className="eyebrow">Gate C · cost and performance</p><h2>480-run Pareto frontier</h2></div>
              <StatusBadge tone="simulated">{gateC.execution_mode} · {gateC.metric_source}</StatusBadge>
            </div>
            <div className="chart-frame chart-frame-tall" role="img" aria-label="Scatter plot of allocated memory byte-seconds and p99 latency by arm">
              <ResponsiveContainer width="100%" height="100%">
                <ScatterChart margin={{ top: 16, right: 24, bottom: 24, left: 8 }}>
                  <CartesianGrid stroke={tone.grid} />
                  <XAxis
                    type="number"
                    dataKey="allocated_mem_byte_seconds"
                    name="Allocated memory byte-seconds"
                    tickFormatter={(value: number) => compact(value)}
                    tickLine={false}
                    axisLine={false}
                    label={{ value: "Allocated memory · byte-seconds", position: "insideBottom", offset: -14 }}
                  />
                  <YAxis
                    type="number"
                    dataKey="p99_latency_ms"
                    name="p99 latency"
                    unit=" ms"
                    tickLine={false}
                    axisLine={false}
                  />
                  <Tooltip cursor={{ strokeDasharray: "4 4" }} content={<ParetoTooltip />} />
                  <Legend />
                  <Scatter name="FastAPI" data={pareto.filter((point) => point.app_name === "fastapi")} fill={tone.forest} />
                  <Scatter name="Express" data={pareto.filter((point) => point.app_name === "express")} fill={tone.amber} />
                </ScatterChart>
              </ResponsiveContainer>
            </div>
            <p className="chart-footnote">Each dot is an app/scenario/arm point. Pareto data uses allocated memory byte-seconds versus p99; the full matrix remains calibrated simulation evidence.</p>
          </Card>
          <Card>
            <div className="card-heading">
              <div><p className="eyebrow">Paired statistics</p><h2>Per-cell comparisons</h2></div>
              <span className="table-count">{perCell.length} comparisons</span>
            </div>
            <DataTable label="Gate C per-cell statistical comparisons">
              <table className="data-table evidence-table">
                <thead><tr><th>Baseline</th><th>Metric</th><th>App</th><th>Scenario</th><th>n</th><th>Mean Δ</th><th>95% CI</th><th>Holm p</th></tr></thead>
                <tbody>
                  {perCell.slice(0, 80).map((cell, index) => (
                    <tr key={`${String(cell.baseline_arm)}-${String(cell.metric)}-${String(cell.app_name)}-${String(cell.scenario)}-${index}`}>
                      <td>{String(cell.baseline_arm)}</td>
                      <td><code>{String(cell.metric)}</code></td>
                      <td>{String(cell.app_name)}</td>
                      <td>{String(cell.scenario)}</td>
                      <td className="numeric">{String(cell.n_pairs)}</td>
                      <td className="numeric">{number(cell.mean_delta, 4)}</td>
                      <td className="numeric">[{number(cell.ci_95_low, 3)}, {number(cell.ci_95_high, 3)}]</td>
                      <td className="numeric">{number(cell.holm_adjusted_p_value, 5)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </DataTable>
            {perCell.length > 80 && <p className="table-footnote">Showing first 80 of {perCell.length} rows. Download the raw bundle for the complete analysis.</p>}
          </Card>
        </>
      )}
      <SimulationExplorer
        scenario={scenario}
        app={app}
        ticks={ticks}
        onScenario={setScenario}
        onApp={setApp}
        onTicks={setTicks}
        simulation={simulation.data}
        isPending={simulation.isPending}
        error={simulation.error}
        onRun={() =>
          simulation.mutate({
            scenario,
            app,
            arm: "Arm-G-cloudforge-full",
            seed: 101,
            ticks,
          })
        }
      />
      <Card className="evidence-provenance">
        <div className="card-heading">
          <div><p className="eyebrow">Integrity</p><h2>Evidence hashes</h2></div>
          <Database size={18} aria-hidden="true" />
        </div>
        <div className="hash-list">
          {Object.entries(data.evidence_hashes).map(([name, hash]) => (
            <div key={name}><span>{name}</span><code>{hash}</code></div>
          ))}
          {Object.keys(data.evidence_hashes).length === 0 && <p>No evidence hashes were returned.</p>}
        </div>
      </Card>
      <div className="notice notice-neutral">
        Gate A/B outcomes are reported separately from the Gate C simulation bundle. No evidence source or mode is rewritten in the dashboard.
      </div>
    </div>
  );
}

function SimulationExplorer({
  scenario,
  app,
  ticks,
  onScenario,
  onApp,
  onTicks,
  simulation,
  isPending,
  error,
  onRun,
}: {
  scenario: string;
  app: string;
  ticks: number;
  onScenario: (value: string) => void;
  onApp: (value: string) => void;
  onTicks: (value: number) => void;
  simulation: Simulation | undefined;
  isPending: boolean;
  error: Error | null;
  onRun: () => void;
}) {
  return (
    <Card className="chart-card">
      <div className="card-heading">
        <div><p className="eyebrow">Interactive controller model</p><h2>Holt + EWMA simulator</h2></div>
        <StatusBadge tone="simulated">calibrated_simulation</StatusBadge>
      </div>
      <form className="simulator-controls" onSubmit={(event) => { event.preventDefault(); onRun(); }}>
        <label><span>Scenario</span><select value={scenario} onChange={(event) => onScenario(event.target.value)}>{["S1", "S2", "S3", "S4"].map((item) => <option key={item}>{item}</option>)}</select></label>
        <label><span>Application</span><select value={app} onChange={(event) => onApp(event.target.value)}><option value="fastapi">FastAPI</option><option value="express">Express</option></select></label>
        <label><span>Ticks</span><select value={ticks} onChange={(event) => onTicks(Number(event.target.value))}><option value={8}>8 ticks</option><option value={16}>16 ticks</option></select></label>
        <button className="button button-primary" type="submit" disabled={isPending}>{isPending ? "Simulating…" : "Run simulation"} <Activity size={15} /></button>
      </form>
      {error && <p className="inline-error" role="alert">{error.message}</p>}
      {simulation ? (
        <>
          <div className="mode-disclosure">
            <StatusBadge tone="simulated">{simulation.execution_mode}</StatusBadge>
            <code>{simulation.metric_source}</code>
            <span>Seed {simulation.seed} · {simulation.app} · {simulation.scenario}</span>
          </div>
          <div className="chart-frame chart-frame-tall" role="img" aria-label="Holt forecast and EWMA replica time series">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={simulation.series} margin={{ top: 16, right: 20, bottom: 8, left: 8 }}>
                <CartesianGrid stroke={tone.grid} vertical={false} />
                <XAxis dataKey="tick" tickLine={false} axisLine={false} />
                <YAxis yAxisId="cpu" tickLine={false} axisLine={false} />
                <YAxis yAxisId="replicas" orientation="right" tickLine={false} axisLine={false} allowDecimals={false} />
                <Tooltip />
                <Legend />
                {scenario === "S3" && <ReferenceArea yAxisId="cpu" x1={4.5} x2={5.5} fill="#f3e7d4" fillOpacity={0.55} />}
                <Line yAxisId="cpu" type="monotone" dataKey="l_cpu" name="CPU level" stroke={tone.sage} dot={false} strokeWidth={2} />
                <Line yAxisId="cpu" type="monotone" dataKey="l_hat_cpu" name="CPU forecast" stroke={tone.forest} dot={false} strokeWidth={2.5} />
                <Line yAxisId="replicas" type="stepAfter" dataKey="active_replicas" name="Replicas" stroke={tone.amber} dot={false} strokeWidth={2} />
                <Line yAxisId="cpu" type="monotone" dataKey="shed_429" name="Boot 429 share" stroke={tone.red} dot={false} strokeWidth={1.5} />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <DataTable label="Simulation time series data">
            <table className="data-table"><thead><tr><th>Tick</th><th>RPS</th><th>CPU level</th><th>Forecast</th><th>Replicas</th><th>Boot</th><th>429 share</th><th>EWMA CPU</th></tr></thead><tbody>
              {simulation.series.map((point) => <tr key={point.tick}><td>{point.tick}</td><td className="numeric">{number(point.rps, 1)}</td><td className="numeric">{number(point.l_cpu, 3)}</td><td className="numeric">{number(point.l_hat_cpu, 3)}</td><td className="numeric">{point.active_replicas}</td><td>{point.boot_window_active ? "Active" : "—"}</td><td className="numeric">{number(point.shed_429 * 100, 1)}%</td><td className="numeric">{number(point.ewma_cpu, 3)}</td></tr>)}
            </tbody></table>
          </DataTable>
        </>
      ) : (
        <div className="simulator-empty">
          <p>Explore forecast, replica, boot-admission, and EWMA behavior using the packaged calibration artifacts.</p>
          <p className="chart-footnote">Simulation output is labeled calibrated simulation; it is not live-cluster evidence.</p>
        </div>
      )}
    </Card>
  );
}

function ParetoTooltip({ active, payload }: { active?: boolean; payload?: Array<{ payload?: Record<string, unknown> }> }) {
  if (!active || !payload?.length) return null;
  const item = payload[0]?.payload ?? {};
  return (
    <div className="chart-tooltip">
      <strong>{String(item.config_label ?? item.arm ?? "Run")}</strong>
      <span>{String(item.app_name)} · {String(item.scenario)}</span>
      <span>{compact(Number(item.allocated_mem_byte_seconds))} byte·s</span>
      <span>{number(item.p99_latency_ms, 2)} ms p99</span>
      <span>{item.dominated ? "Dominated point" : "Non-dominated point"}</span>
    </div>
  );
}

function formatCheckName(name: string): string {
  return name.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function number(value: unknown, digits: number): string {
  const parsed = Number(value);
  return Number.isFinite(parsed)
    ? new Intl.NumberFormat(undefined, { maximumFractionDigits: digits }).format(parsed)
    : "—";
}

function compact(value: number): string {
  if (!Number.isFinite(value)) return "—";
  return new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(value);
}
