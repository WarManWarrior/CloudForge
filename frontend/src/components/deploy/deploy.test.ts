import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { DeploymentScalingEvent } from "../../api/types";
import { scalingPoints } from "./ScalingChart";
import { fargateMemory, memoryFor } from "./sizes";

describe("Fargate sizes", () => {
  it("match the table the server compiles from", () => {
    const source = readFileSync("../src/cloudforge/deploy/terraform_compiler.py", "utf8");
    const table = source.slice(source.indexOf("FARGATE_MEMORY_MIB"), source.indexOf("\n}\n", source.indexOf("FARGATE_MEMORY_MIB")));
    const server = Object.fromEntries(
      [...table.matchAll(/(\d+): \(([^)]*)\)/g)].map(([, cpu, list]) => [cpu, list.match(/\d+/g)!.map(Number)]),
    );
    expect(Object.keys(server)).toHaveLength(7);
    expect(fargateMemory).toEqual(server);
  });

  it("keeps the memory when it still fits", () => {
    expect(memoryFor(512, 2048)).toBe(2048);
    expect(memoryFor(2048, 2048)).toBe(4096);
  });
});

describe("Scaling chart data", () => {
  it("runs oldest first and leaves a gap for a failed check", () => {
    const event = (minute: number, patch: Partial<DeploymentScalingEvent>): DeploymentScalingEvent => ({
      id: String(minute),
      deployment_id: "d",
      timestamp: `2026-12-09T10:0${minute}:00Z`,
      observed_cpu_pct: 50,
      observed_mem_pct: 20,
      observed_rps: null,
      forecast_load: null,
      previous_tasks: 1,
      desired_tasks: 2,
      action: "hold",
      reason: "",
      ...patch,
    });
    const points = scalingPoints([
      event(2, {}),
      event(1, { action: "error", observed_cpu_pct: null, observed_mem_pct: null, desired_tasks: 1 }),
    ]);
    expect(points.map((point) => [point.tasks, point.cpu])).toEqual([[null, null], [2, 50]]);
  });
});
