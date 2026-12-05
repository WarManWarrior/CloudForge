import type { Project } from "../api/types";

export type StressMode = "demo" | "worst" | "empty" | "one" | "many";

const longName = (
  "Payments Platform — North America & International Settlement Reconciliation Service / "
  + "Multi-region Treasury API Integration"
).slice(0, 100);
const longOwner = "payments-platform-infrastructure-and-integration-engineering";
const longRepo = "multi-region-ledger-reconciliation-and-provider-adapter-service";

function fixtureProject(index: number, overrides: Partial<Project> = {}): Project {
  const id = `stress-project-${index}`;
  return {
    id,
    name: overrides.name ?? `CloudForge service ${index}`,
    repo_url:
      overrides.repo_url ??
      `https://github.com/cloudforge-example/service-${index}`,
    source_kind: "github",
    framework: overrides.framework ?? "fastapi",
    status: overrides.status ?? "ready",
    compatibility: overrides.compatibility ?? {
      supported: true,
      framework: "fastapi",
      candidates: [{ framework: "fastapi", path: "." }],
      needs_selection: false,
      reason: null,
    },
    network_policy_egress_allowlist: [],
    created_at: "2026-04-04T12:00:00+00:00",
    updated_at: "2026-04-04T12:00:00+00:00",
  };
}

export function getStressProjects(mode: StressMode): Project[] {
  if (mode === "empty") return [];
  if (mode === "one") return [fixtureProject(1, { name: "API" })];
  if (mode === "many") {
    return Array.from({ length: 200 }, (_, index) =>
      fixtureProject(index + 1, {
        status: index % 17 === 0 ? "unsupported" : "ready",
      }),
    );
  }
  if (mode === "worst") {
    return [
      fixtureProject(1, {
        name: longName,
        repo_url: `https://github.com/${longOwner}/${longRepo}.git`,
      }),
      fixtureProject(2, { name: "A", framework: null, status: "unsupported" }),
      fixtureProject(3, {
        name: "Flask · monorepo candidate",
        compatibility: {
          supported: true,
          framework: "fastapi",
          candidates: [
            { framework: "fastapi", path: "services/api" },
            { framework: "express", path: "apps/gateway" },
          ],
          needs_selection: true,
          reason: "Multiple backends detected. Select the target service.",
        },
      }),
      fixtureProject(4, {
        name: "Unsupported frontend-only repository",
        framework: null,
        status: "unsupported",
        compatibility: {
          supported: false,
          framework: null,
          candidates: [{ framework: "react", path: "." }],
          needs_selection: false,
          reason: "Pure React SPA is not an API backend supported by this pipeline.",
        },
      }),
    ];
  }
  return [];
}

export function StressDataSwitch({
  value,
  onChange,
}: {
  value: StressMode;
  onChange: (mode: StressMode) => void;
}) {
  const modes: StressMode[] = ["demo", "worst", "empty", "one", "many"];
  return (
    <div className="stress-switch" role="group" aria-label="Development stress data">
      <span>Dev data</span>
      {modes.map((mode) => (
        <button
          key={mode}
          type="button"
          aria-pressed={value === mode}
          onClick={() => onChange(mode)}
        >
          {mode === "many" ? "200 rows" : mode[0].toUpperCase() + mode.slice(1)}
        </button>
      ))}
    </div>
  );
}
