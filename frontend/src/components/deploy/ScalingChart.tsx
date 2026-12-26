import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { DeploymentScalingEvent } from "../../api/types";

const ink = { grid: "var(--line)", muted: "var(--muted)", tasks: "var(--chart-1)", cpu: "var(--chart-1)", memory: "var(--chart-2)" };
const axisText = { fill: ink.muted, fontSize: 12 };
const margin = { top: 16, right: 16, bottom: 0, left: 0 };

export interface ScalingPoint {
  time: number;
  tasks: number | null;
  cpu: number | null;
  memory: number | null;
}

/** Oldest first. A failed check observed nothing, so it leaves a gap. */
export function scalingPoints(events: DeploymentScalingEvent[]): ScalingPoint[] {
  return events
    .map((event) => ({
      time: new Date(event.timestamp).getTime(),
      tasks: event.action === "error" ? null : event.desired_tasks,
      cpu: event.observed_cpu_pct,
      memory: event.observed_mem_pct,
    }))
    .sort((a, b) => a.time - b.time);
}

const clock = (value: number) =>
  new Date(value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

/**
 * Two charts because tasks and percentages don't share a scale. The forecast
 * stays out: it compares total demand with one task, not with these averages.
 */
export function ScalingChart({
  events,
  minTasks,
  maxTasks,
}: {
  events: DeploymentScalingEvent[];
  minTasks: number;
  maxTasks: number;
}) {
  const points = scalingPoints(events);
  if (points.length < 2) return null;
  const top = Math.max(maxTasks, ...points.map((point) => point.tasks ?? 0));
  const step = top < 6 ? 1 : 2;
  const ticks = Array.from({ length: Math.ceil((top + 1) / step) + 1 }, (_, index) => index * step);
  const loadTop = Math.max(100, ...points.map((point) => Math.max(point.cpu ?? 0, point.memory ?? 0)));
  const xAxis = (
    <XAxis
      dataKey="time"
      type="number"
      scale="time"
      domain={["dataMin", "dataMax"]}
      tickFormatter={clock}
      tick={axisText}
      tickLine={false}
      axisLine={{ stroke: ink.grid }}
      minTickGap={48}
    />
  );
  return (
    <div className="scaling-charts">
      <figure>
        <figcaption>Tasks running</figcaption>
        <div className="scaling-chart" role="img" aria-label={`Line chart of running tasks from ${clock(points[0].time)} to ${clock(points[points.length - 1].time)}. The same numbers are in the list below.`}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={margin} syncId="scaling">
              <CartesianGrid stroke={ink.grid} vertical={false} />
              {xAxis}
              <YAxis domain={[0, ticks[ticks.length - 1]]} ticks={ticks} interval={0} width={36} tick={axisText} tickLine={false} axisLine={false} />
              <Tooltip content={<ScalingTooltip />} cursor={{ stroke: ink.muted }} />
              <ReferenceLine y={maxTasks} stroke={ink.muted} strokeWidth={1.5} strokeDasharray="6 4" label={{ value: `Max ${maxTasks}`, position: "insideTopRight", ...axisText }} />
              {minTasks !== maxTasks ? (
                <ReferenceLine y={minTasks} stroke={ink.muted} strokeWidth={1.5} strokeDasharray="6 4" label={{ value: `Min ${minTasks}`, position: "insideBottomRight", ...axisText }} />
              ) : null}
              <Line name="Tasks" type="stepAfter" dataKey="tasks" stroke={ink.tasks} strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </figure>
      <figure>
        <figcaption>Average load per task</figcaption>
        <div className="scaling-chart" role="img" aria-label="Line chart of average CPU and memory use per task, in percent. Each check is in the list below.">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={margin} syncId="scaling">
              <CartesianGrid stroke={ink.grid} vertical={false} />
              {xAxis}
              <YAxis domain={[0, loadTop]} width={44} unit="%" tick={axisText} tickLine={false} axisLine={false} />
              <Tooltip content={<ScalingTooltip />} cursor={{ stroke: ink.muted }} />
              <Legend verticalAlign="top" align="right" height={24} iconType="plainline" formatter={(value: string) => <span className="chart-legend">{value}</span>} />
              <Line name="CPU" dataKey="cpu" stroke={ink.cpu} strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
              <Line name="Memory" dataKey="memory" stroke={ink.memory} strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </figure>
    </div>
  );
}

function ScalingTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ name?: string; value?: number | null; color?: string }>;
  label?: number;
}) {
  if (!active || !payload?.length || label === undefined) return null;
  return (
    <div className="chart-tooltip">
      <span>{new Date(label).toLocaleTimeString()}</span>
      {payload.map((item) => (
        <span className="chart-tooltip-row" key={item.name}>
          <i aria-hidden="true" style={{ background: item.color }} />
          <strong>{item.value == null ? "—" : item.name === "Tasks" ? item.value : `${item.value.toFixed(1)}%`}</strong>
          {item.name}
        </span>
      ))}
    </div>
  );
}
