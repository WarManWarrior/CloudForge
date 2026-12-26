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
import { useState } from "react";
import { gateAFailureReason } from "../app/gateA";
import { api } from "../api/client";
import type { GateSummary, Simulation } from "../api/types";
import { Card, DataTable, ErrorState, LoadingState, PageHeader, StatusBadge } from "../components/ui";

const tone = {
  forest: "var(--chart-1)",
  sage: "var(--chart-quiet)",
  amber: "var(--chart-2)",
  red: "var(--danger)",
  grid: "var(--line)",
};

export function EvidencePage() {
  const query = useQuery({ queryKey: ["gate-summary"], queryFn: api.gateSummary });
  const [scenario, setScenario] = useState("S1");
  const [app, setApp] = useState("fastapi");
  const [ticks, setTicks] = useState(16);
  const simulation = useMutation({ mutationFn: api.simulate });
  if (query.isLoading) return <LoadingState label="Loading evidence…" />;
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
        title="Evidence"
        description="Research results behind CloudForge's autoscaler and route estimates. These are experiments, not measurements of your projects."
      />
      <PlainSummary data={data} />
      {gateA && (
        <Card className={`gate-card ${gateA.passed ? "gate-card-success" : "gate-card-warning"}`}>
          <div className="gate-card-main">
            <div className="gate-card-title">
              <h2>Gate A: do the route estimates match reality?</h2>
              <StatusBadge tone={gateA.passed ? "success" : "warning"}>{gateA.passed ? "Passed" : "Failed"}</StatusBadge>
            </div>
            <div className="gate-metrics">
              <span><small>Active attempt</small><code>{gateA.attempt_id}</code></span>
              <span><small>CPU Spearman ρ</small><strong>{gateA.rho_cpu.toFixed(4)}</strong></span>
              <span><small>p-value</small><strong>{gateA.p_value_cpu.toFixed(5)}</strong></span>
              <span><small>Fallback in this study</small><strong>CPU + memory</strong></span>
            </div>
            <p className="gate-note">
              To pass, ρ must be at least 0.60 and p must be below 0.05.
            </p>
          </div>
        </Card>
      )}
      {gateB && (
        <Card className="gate-card gate-card-success">
          <div className="gate-card-main">
            <div className="gate-card-title">
              <h2>Gate B: does the control loop run on a real cluster?</h2>
              <StatusBadge tone={gateB.passed ? "success" : "warning"}>{gateB.passed ? "Passed" : "Not passed"}</StatusBadge>
            </div>
            <p className="gate-note">
              Cluster: <strong>{gateB.cluster}</strong>. A local k3d cluster, separate from the simulation below.
            </p>
            <div className="check-list">
              {Object.entries(gateB.checks).map(([name, passed]) => (
                <span key={name} className={passed ? "check-item check-passed" : "check-item"}>
                  {passed ? "✓" : "✕"} {formatCheckName(name)}<span className="sr-only">{passed ? " passed" : " failed"}</span>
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
              <h2>Gate C: memory against response time</h2>
              <StatusBadge tone="simulated">Simulated</StatusBadge>
            </div>
            <div className="chart-frame chart-frame-tall" role="img" aria-label="Scatter plot of allocated memory byte-seconds and p99 latency by arm">
              <ResponsiveContainer width="100%" height="100%">
                <ScatterChart margin={{ top: 8, right: 24, bottom: 28, left: 8 }}>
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
                  <Legend verticalAlign="top" align="right" height={32} />
                  <Scatter name="FastAPI" data={pareto.filter((point) => point.app_name === "fastapi")} fill={tone.forest} />
                  <Scatter name="Express" data={pareto.filter((point) => point.app_name === "express")} fill={tone.amber} />
                </ScatterChart>
              </ResponsiveContainer>
            </div>
            <p className="chart-footnote">Each dot is one autoscaler setup, app, and traffic pattern. Lower and further left is better.</p>
          </Card>
          <details className="advanced advanced-card">
            <summary>All statistical comparisons <span>{perCell.length} rows</span></summary>
            <div className="advanced-body">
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
            </div>
          </details>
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
          <h2>File hashes</h2>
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

function PlainSummary({ data }: { data: GateSummary }) {
  const { gate_a: gateA, gate_b: gateB, gate_c: gateC } = data;
  // Arms A to C are the standard Kubernetes HPA and KEDA setups; the rest are CloudForge variants.
  const standard = (gateC?.per_cell ?? []).filter((cell) => /^Arm-[ABC]-/.test(String(cell.baseline_arm)));
  const tally = (metric: string) => {
    const cells = standard.filter((cell) => cell.metric === metric);
    const clear = cells.filter((cell) => Number(cell.holm_adjusted_p_value) < 0.05);
    return {
      total: cells.length,
      lower: clear.filter((cell) => Number(cell.mean_delta) < 0).length,
      higher: clear.filter((cell) => Number(cell.mean_delta) > 0).length,
    };
  };
  const memory = tally("allocated_mem_byte_seconds");
  const latency = tally("p99_latency_ms");
  return (
    <Card className="plain-summary" aria-labelledby="plain-summary-title">
      <h2 id="plain-summary-title">What the results say</h2>
      <ul>
        {memory.total > 0 && (
          <li>
            <strong>{memory.lower > memory.higher ? "It uses less memory." : "It doesn't use less memory."}</strong> Against standard autoscaler setups, CloudForge reserved
            less memory in {memory.lower} of {memory.total} comparisons.
          </li>
        )}
        {latency.total > 0 && (
          <li>
            <strong>{latency.higher > latency.lower ? "It is usually slower." : "It is not usually slower."}</strong>{" "}
            The slowest 1% of requests took longer with CloudForge in {latency.higher} of {latency.total} comparisons,
            and less time in {latency.lower}.
          </li>
        )}
        {gateC && (
          <li>
            <strong>Those numbers are simulated.</strong> All {gateC.total_runs} runs used a simulator built from
            sandbox measurements, not a live cluster.
          </li>
        )}
        {gateA && !gateA.passed && (
          <li>
            <strong>The route estimates haven&apos;t passed their accuracy test.</strong> {gateAFailureReason(gateA)}{" "}
            So each pipeline run compares the estimates with that app&apos;s own sandbox measurements before it relies on them.
          </li>
        )}
        {gateB?.passed && (
          <li><strong>The control loop runs on a real local cluster.</strong> That test checks that it works, not how fast it is.</li>
        )}
      </ul>
    </Card>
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
        <h2>Try the autoscaler in a simulation</h2>
        <StatusBadge tone="simulated">Simulated</StatusBadge>
      </div>
      <form className="simulator-controls" onSubmit={(event) => { event.preventDefault(); onRun(); }}>
        <label><span>Scenario</span><select value={scenario} onChange={(event) => onScenario(event.target.value)}>{["S1", "S2", "S3", "S4"].map((item) => <option key={item}>{item}</option>)}</select></label>
        <label><span>Application</span><select value={app} onChange={(event) => onApp(event.target.value)}><option value="fastapi">FastAPI</option><option value="express">Express</option></select></label>
        <label><span>Ticks</span><select value={ticks} onChange={(event) => onTicks(Number(event.target.value))}><option value={8}>8 ticks</option><option value={16}>16 ticks</option></select></label>
        <button className="button button-primary" type="submit" disabled={isPending}>{isPending ? "Simulating…" : "Run simulation"}</button>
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
                {scenario === "S3" && <ReferenceArea yAxisId="cpu" x1={4.5} x2={5.5} fill={tone.amber} fillOpacity={0.12} />}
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
          <p>Pick a traffic pattern to see how the autoscaler forecasts load and adds copies of the app.</p>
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
  return name.replaceAll("_", " ").replace(/^\w/, (letter) => letter.toUpperCase()).replace(/\b(ipv6|ewma)\b/gi, (word) => (word.toLowerCase() === "ipv6" ? "IPv6" : "EWMA"));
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
