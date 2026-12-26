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
  email?: string | null;
  full_name?: string | null;
  is_active?: boolean;
}

export interface RegisterInput {
  username: string;
  email: string;
  password: string;
  full_name?: string;
}

export interface Capabilities {
  research_ui: boolean;
  /** False when the server only allows dry runs. */
  live_deployments_enabled?: boolean;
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
  startup_warnings?: string[];
  manager?: string;
  native_addons?: string[];
  port?: number | null;
  health_path?: string | null;
  backing_services?: BackingService[];
  byod_dockerfile?: boolean;
  /** The chosen folder in a repository with several services. */
  service_path?: string;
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

/** Omitted fields stay as they are; null clears an optional one. */
export interface ProjectUpdateInput {
  service_path?: string;
  stateless_confirmed?: boolean;
  relaxed_security_context?: boolean;
  acknowledge_relaxed_security?: boolean;
  port_override?: number | null;
  health_path_override?: string | null;
  network_policy_egress_allowlist?: Project["network_policy_egress_allowlist"];
  iac_enabled?: boolean;
  aws_region?: string;
  environment?: string;
  hostname?: string | null;
  oidc_role_arn?: string | null;
}

/** What GitHub last said about a run's pull request, and which of its files arrived. */
export interface PullRequest {
  state: "none" | "open" | "merged" | "closed" | "unknown";
  url: string | null;
  branch: string | null;
  expected: number;
  missing: string[];
  changed: string[];
  note: string | null;
  checked_at: string;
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

export interface AdminRun extends PipelineRun {
  project_name: string;
  owner_username: string;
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
  /** Why CPU and memory started from code estimates or equal weights. */
  cpu_prior_reason?: string | null;
  memory_prior_reason?: string | null;
}

export interface RouteIntelligenceResponse {
  run_id: string;
  execution_mode: ExecutionMode;
  metric_source: MetricSource;
  routes: RouteIntelligence[];
  calibration: CalibrationSummary;
  phase1_fallback?: boolean;
  startup_diagnostic?: string | null;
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
  email?: string | null;
  full_name?: string | null;
  is_active?: boolean;
  disabled: boolean;
  project_count?: number;
  created_at: string;
}

export interface AuditEvent {
  id: string;
  actor_id: string | null;
  actor_username?: string | null;
  action: string;
  target: string;
  ip: string | null;
  created_at: string;
}

export type AwsAccountStatus = "pending" | "verified" | "error";

export interface AwsAccount {
  id: string;
  label: string;
  role_arn: string | null;
  aws_account_id: string | null;
  region: string;
  status: AwsAccountStatus;
  last_error: string | null;
  needs_update?: boolean;
  last_verified_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AwsOnboarding {
  external_id: string;
  region: string;
  cloudforge_account_id: string | null;
  account_id_auto_detected: boolean;
  quick_create_url: string | null;
  template_url: string;
}

export interface AwsAccountCreate {
  label: string;
  role_arn: string;
  region: string;
  external_id: string;
}

export type DeploymentMode = "dry_run" | "live";
export type DeploymentStatus =
  | "queued"
  | "compiling"
  | "validating"
  | "planned"
  | "applying"
  | "live"
  | "failed"
  | "destroying"
  | "destroyed";

export interface ValidationCheck {
  status: "passed" | "failed" | "skipped" | "unavailable";
  output: string;
}

export interface ValidationReport {
  status: "passed" | "failed";
  structural: Record<string, boolean>;
  checks: Record<string, ValidationCheck>;
  errors: string[];
}

export interface DeploymentResource {
  address: string;
  kind?: string;
}

export interface PreflightSummary {
  name_prefix: string;
  aws_region: string;
  resources: DeploymentResource[];
  data_sources: string[];
  cpu: number;
  memory: number;
  desired_count: number;
  estimated_monthly_usd: number;
  estimated_monthly_cost_usd?: number;
  max_tasks?: number | null;
  estimated_monthly_max_usd?: number | null;
  starter_credit_usd: number;
  remaining_starter_credit_usd: number;
  within_starter_credits: boolean;
  credits_sufficient?: boolean;
  notes: string[];
}

export interface DeploymentPlanSummary extends Partial<PreflightSummary> {
  mode?: DeploymentMode;
  env_var_keys?: string[];
  validation?: ValidationReport;
}

export interface Deployment {
  id: string;
  project_id: string;
  aws_account_id: string;
  mode: DeploymentMode;
  status: DeploymentStatus;
  region: string;
  cpu: number;
  memory: number;
  desired_count: number;
  container_port: number;
  health_check_path: string;
  env_vars: Record<string, string>;
  autoscaling_enabled: boolean;
  min_tasks: number;
  max_tasks: number;
  plan_summary: DeploymentPlanSummary;
  outputs: Record<string, string>;
  logs: string[];
  error_message: string | null;
  last_event: string;
  created_at: string;
  updated_at: string;
  started_at?: string | null;
  completed_at?: string | null;
}

export interface AdminDeployment extends Deployment {
  project_name: string;
  owner_username: string;
}

export interface DeploymentCreateInput {
  aws_account_id: string;
  mode?: DeploymentMode;
  cpu?: number;
  memory?: number;
  desired_count?: number;
  container_port?: number;
  health_check_path?: string;
  env_vars?: Record<string, string>;
  autoscaling_enabled?: boolean;
  min_tasks?: number;
  max_tasks?: number;
}

export type ScalingAction = "scale_out" | "scale_in" | "hold" | "error";

export interface DeploymentScalingEvent {
  id: string;
  deployment_id: string;
  timestamp: string;
  observed_cpu_pct: number | null;
  observed_mem_pct: number | null;
  observed_rps: number | null;
  forecast_load: number | null;
  previous_tasks: number;
  desired_tasks: number;
  action: ScalingAction;
  reason: string;
}

export interface DeploymentAutoscaling {
  deployment_id: string;
  enabled: boolean;
  min_tasks: number;
  max_tasks: number;
  interval_sec: number;
  latest: DeploymentScalingEvent | null;
  events: DeploymentScalingEvent[];
}

export interface DeploymentFiles {
  deployment_id: string;
  name_prefix: string;
  files: Record<string, string>;
}

export interface AdminOverview {
  total_users: number;
  active_projects: number;
  total_runs: number;
  failed_runs: number;
  connected_aws_accounts: number;
  active_deployments: number;
}

export interface AdminProject {
  id: string;
  owner_id: string;
  owner_username: string;
  name: string;
  repo_url: string;
  framework: string | null;
  status: string;
  latest_run_status: string | null;
  created_at: string;
  updated_at: string;
}
