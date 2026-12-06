export type Role = "user" | "admin";
export type Provider = "gemini" | "bedrock" | "fallback";
export type ExecutionMode =
  | "calibrated_simulation"
  | "live_k3d"
  | "stage3a_docker_cgroups"
  | "phase1_only"
  | "phase1_validation_only"
  | "phase1_fallback";
export type MetricSource =
  | "simulated_samples"
  | "live_k6_prometheus_cgroup"
  | "not_measured";
export type SupportTier =
  | "tier1_native"
  | "tier2_universal"
  | "tier3_phase1_only"
  | "phase1_fallback";
export type BackingServiceName = "redis" | "postgres" | "mongodb";

export interface BackingService {
  name: BackingServiceName;
  port: number;
  evidence: string[];
  driver?: string | null;
}

export interface User {
  id: string;
  username: string;
  role: Role;
}

export interface Capabilities {
  research_ui: boolean;
}

export interface CompatibilityReport {
  supported: boolean;
  framework: string | null;
  candidates: Array<{ framework: string; path: string }>;
  needs_selection: boolean;
  reason: string | null;
  support_tier?: SupportTier;
  diagnostic_code?: string;
  diagnostic_message?: string;
  manager?: string;
  native_addons?: string[];
  port?: number | null;
  health_path?: string | null;
  backing_services?: BackingService[];
  byod_dockerfile?: boolean;
  writable_paths?: string[];
  blocked_reasons?: string[];
}

export interface Project {
  id: string;
  name: string;
  repo_url: string;
  source_kind?: "github" | "builtin";
  framework: string | null;
  status: string;
  support_tier?: SupportTier;
  support_diagnostics?: CompatibilityReport;
  stateless_confirmed?: boolean;
  relaxed_security_context?: boolean;
  port_override?: number | null;
  health_path_override?: string | null;
  compatibility: CompatibilityReport;
  network_policy_egress_allowlist: Array<{
    cidr: string;
    ports: number[];
    protocol: "TCP" | "UDP";
  }>;
  iac_enabled?: boolean;
  aws_region?: string;
  environment?: string;
  hostname?: string | null;
  oidc_role_arn?: string | null;
  created_at: string;
  updated_at: string;
}

export interface PipelineRun {
  id: string;
  project_id: string;
  status: string;
  stage: string;
  execution_mode: ExecutionMode;
  metric_source: MetricSource;
  support_tier?: SupportTier;
  phase1_fallback?: boolean;
  startup_diagnostic?: string | null;
  diagnostic_code?: string | null;
  error_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface RunEvent {
  event_id: number;
  run_id: string;
  stage: string;
  status: "started" | "completed" | "simulated" | "skipped" | "failed";
  detail: string;
  execution_mode: ExecutionMode;
  metric_source: MetricSource;
  created_at: string;
}

export interface Artifact {
  id: string;
  run_id: string;
  name: string;
  path?: string;
  content: string;
  sha256: string;
  media_type: string;
  created_at: string;
  validator_status?: Record<
    string,
    "passed" | "failed" | "skipped" | "unavailable" | "warned"
  >;
}

export interface RouteIntelligence {
  route_id: string;
  framework: string;
  method: string;
  path: string;
  handler_name: string;
  static_cpu_score: number;
  static_mem_score: number;
  w_cpu_static: number;
  w_mem_static: number;
  w_cpu_cal: number | null;
  w_mem_cal: number | null;
}

export interface CalibrationSummary {
  available: boolean;
  source: string;
  artifact_sha256: string | null;
  calibration_id: string | null;
  c_max_cpu_cores: number | null;
  c_max_mem_bytes: number | null;
  m_idle_bytes: number | null;
  m_peak_bytes: number | null;
  delta_t_boot_seconds: number | null;
  fallback_cpu: boolean;
  fallback_memory: boolean;
}

export interface RouteIntelligenceResponse {
  run_id: string;
  execution_mode: ExecutionMode;
  metric_source: MetricSource;
  routes: RouteIntelligence[];
  calibration: CalibrationSummary;
}

export interface GateEvidence {
  gate: string;
  content: string;
  sha256: string;
  execution_mode: string;
  metric_source: string;
  created_at: string;
}

export interface GateSummary {
  gate_a: {
    status: string;
    attempt_id: string;
    valid: boolean;
    passed: boolean;
    rho_cpu: number;
    p_value_cpu: number;
    fallback: { cpu: boolean; memory: boolean };
  } | null;
  gate_b: {
    passed: boolean;
    cluster: string;
    checks: Record<string, boolean>;
  } | null;
  gate_c: {
    total_runs: number;
    execution_mode: string;
    metric_source: string;
    pareto: Array<Record<string, string | number | boolean>>;
    per_cell: Array<Record<string, string | number | boolean>>;
  } | null;
  evidence_hashes: Record<string, string>;
}

export interface ChatSession {
  id: string;
  project_id: string;
  provider: Provider;
  created_at: string;
  messages?: Array<{ role: "user" | "assistant"; content: string; created_at: string }>;
}

export interface ChatReply {
  reply: string;
  suggested_prompts: string[];
  deep_links: string[];
  provider: Provider;
}

export interface SimulationPoint {
  tick: number;
  rps: number;
  l_cpu: number;
  l_hat_cpu: number;
  desired_replicas: number;
  active_replicas: number;
  boot_window_active: boolean;
  shed_429: number;
  ewma_cpu: number;
  throttle_ratio: number;
}

export interface Simulation {
  execution_mode: "calibrated_simulation";
  metric_source: "simulated_samples";
  app: string;
  scenario: string;
  arm: string;
  seed: number;
  series: SimulationPoint[];
}

export interface AdminUser {
  id: string;
  username: string;
  role: Role;
  disabled: boolean;
  created_at: string;
}

export interface AuditEvent {
  id: string;
  actor_id: string | null;
  action: string;
  target: string;
  ip: string | null;
  created_at: string;
}
