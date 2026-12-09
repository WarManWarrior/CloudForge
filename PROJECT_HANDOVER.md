# CloudForge — Engineering Handover

> **Snapshot:** `main` at `a6fe096` (2026-12-09; PR #34 BYO-AWS onboarding, PR #35 production stack, PR #36 independent security audit hardening).
> **Verified on disk:** 2026-12-09 against `main` at `a6fe096`.
> **Authority:** code on disk, `config/defaults.yaml`, `docs/architecture/DECISIONS.md` Revision 4, and the evidence bundles under `artifacts/`. Where older prose and the implementation disagree, the implementation and Revision 4 win.
> **Scope of this document:** ground-truth engineering handover for a senior engineer preparing an AWS deployment, a technical deep-dive, or a project defense.

## Current verified baseline (2026-12-09)

- **HEAD:** `main` at `a6fe096`.
- **CI:** 13 jobs on Ubuntu 24.04, including the Python 3.11/3.12 unit
  matrix, corpus, validator/IaC integration, sandbox and escape checks,
  packaging, coverage, security audit, and the CSP-checked frontend build.
- **Tests:** **344 unit tests pass** (2 skipped) and **66 frontend tests** across
  18 files.
- **Quality/security:** Ruff, Bandit, `pip-audit`, tracked-secret scan,
  `uv lock --check`, clean-venv wheel smoke, CSP-checked React/Vite/Tailwind
  build, and Node 24 GitHub Actions runtimes.
- **Corpus:** `11/11` valid repos, `blocked=1`, `fixture_12_executed=false`.
- **Escape vectors:** `3/3` (`# syntax=` rejection, `DOCKER-USER` IMDS block,
  `64m` disk-fill quota).
- **IaC:** real static `terraform fmt/validate`, `tflint`, `checkov`, `helm lint`,
  and `kubeconform`.
- **Runtime:** live `gate-b-live-k3d` smoke passed.

### Completed milestones (merged on `main`)

- **BYO-AWS onboarding (PR #34).** S3-hosted CloudFormation Quick-Create with a
  per-connection `ExternalId`, cross-account `sts:AssumeRole`, no stored customer
  AWS keys, and `sts:GetCallerIdentity` host-account auto-detection in `live`
  mode with a manual 12-digit fallback in local development.
- **Live deploy fixes (PR #34–#35).** Generated hardened Dockerfile precedence
  for non-BYOD projects, detected per-project `container_port`, live
  `terraform init` with persistent state, Terraform outputs for ALB/target-group
  metrics, and separate Destroy versus delete-record actions.
- **Live ECS Holt + EWMA autoscaling (PR #34).** The shared Holt controller drives
  live ECS `desiredCount` from built-in CloudWatch `AWS/ECS` and
  `AWS/ApplicationELB` metrics, with min/max task bounds, a live scaling timeline,
  and SQLite-persisted controller state.
- **Browser/UI/security audit fixes (PR #33).** `token_version` session
  revocation on logout and suspension, a CSP-safe custom toaster (no runtime
  `<style>` injection), Zod jitless preload (no eval probe), `/evidence` cold-load
  fix, and clipboard try/catch fallbacks.
- **Production Docker/Compose smoke fixes (PR #35).** `docker-socket-proxy`
  isolation, Nginx Docker-DNS upstream resolver, writable `conf.d` tmpfs, AWS CLI
  symlink repair (checksum-pinned Terraform/AWS CLI/Docker CLI), and non-root
  runtime images with healthchecks.
- **Independent security audit hardening (PR #36).** No service mounts the host
  Docker socket (runner uses the allowlisted socket proxy), S3-only CloudFormation
  template validation, generated-Dockerfile precedence with BYOD hard-block
  checks, three-attempt ECR login retry, and SQLite autoscaler-state persistence.

### Rootless BuildKit and Paketo fixes landed

- `--security-opt=systempaths=unconfined` on both rootless build sandboxes so
  nested `runc` can mount a fresh `/proc`.
- BuildKit: tagged `type=docker,name=<image_tag>` export; writable
  `/home/user/.docker`, `/home/user/.local/tmp`, `/run`, `/tmp`, and BuildKit
  state tmpfs; `SETUID`/`SETGID` without `no-new-privileges`.
- Paketo: `/certs`, `/workspace`, `/run/user/1000`, and `/tmp` tmpfs;
  `/dev/net/tun` and `/dev/fuse`; `--docker-host inherit`;
  `PACK_HOME=/tmp/.pack`, `XDG_CONFIG_HOME=/tmp/.config`; streaming tar context
  and `docker save`; `pack 0.40.11`.
- Ubuntu 24.04 opt-in jobs clear
  `kernel.apparmor_restrict_unprivileged_userns` before rootless builds.
- `09_nextjs_ssr` declares TypeScript devDependencies plus `tsconfig.json` and
  forces `NODE_ENV=production` through `cross-env` so Paketo's development-mode
  build environment does not trigger the Next.js `<Html>` prerender failure.
- k3d integration applies `compiled.k8s_configmap`; readiness failures now append
  `kubectl describe pods` Events/Status.

### Remaining ~10%

1. Tag `v1.0.0-rc1` after the AWS launch smoke.
2. Run the live AWS EC2 launch and the live deploy → Holt autoscaler tick →
   Destroy smoke test (checklist in §9.5).
3. Finish the B.Tech major project paper and defense deck.


## Table of Contents

1. [Executive Summary & Scope](#1-executive-summary--scope)
2. [System Architecture & End-to-End Data Flows](#2-system-architecture--end-to-end-data-flows)
3. [Why We Built It This Way](#3-why-we-built-it-this-way)
4. [Exhaustive File-by-File Inventory](#4-exhaustive-file-by-file-inventory)
5. [Core Algorithms, Math & Configuration Reference](#5-core-algorithms-math--configuration-reference)
6. [Audit Gates A–D & Honest Empirical Evidence](#6-audit-gates-ad--honest-empirical-evidence)
7. [Control Plane API, Database Schema & Frontend UX](#7-control-plane-api-database-schema--frontend-ux)
8. [Complete Security Model & Threat Mitigations](#8-complete-security-model--threat-mitigations)
9. [Testing, CI/CD & Local/AWS Operations](#9-testing-cicd--localaws-operations)
10. [Tough Review / Defense Questions & Honest Answers](#10-tough-review--defense-questions--honest-answers)
- [Appendix: Source Map, Commands & Glossary](#appendix-source-map-commands--glossary)

---

## 1. Executive Summary & Scope

### 1.1 What CloudForge is

CloudForge is a Python 3.11+ Internal Developer Platform (IDP) and code-aware autoscaling engine. It turns a supported source repository into a deployable, resource-calibrated workload, then scales that workload **ahead of the container cold-start delay** using per-route demand forecasting.

It also deploys calibrated workloads live into the customer's own AWS account as ECS Fargate services behind an ALB, using the same Holt + EWMA controller for ECS `desiredCount` decisions.

The core problem is the combination of two failures in ordinary Kubernetes operations:

1. **Reactive HPA lag.** The default Horizontal Pod Autoscaler reacts to already-observed CPU/memory. By the time it adds a pod, the application has already spent the boot window (`Δt_boot`) over capacity.
2. **Miscalibrated container sizing.** Developer guesses for `requests`/`limits` are either too small (throttling/OOM) or too large (stranded cost). Static code properties are not used to seed the first estimate.

CloudForge solves both by making resource knowledge a **zero-history bootstrap**:

- static AST analysis produces per-route CPU/memory priors;
- a real sandbox measures and calibrates those priors before deployment;
- the runtime controller forecasts per-route demand over the measured boot horizon;
- a first-binding replica rule scales CPU or memory first;
- online EWMA adapts sandbox capacities to the actual node class;
- boot-window admission sheds excess load with HTTP `429` rather than crashing pods.

### 1.2 The five layers plus control plane and dashboard

| Layer | Implementation | What it produces |
|---|---|---|
| **Layer 0** — validation gate | `src/cloudforge/calibration/sprint1_gate.py`, `calibration/stats.py`, `cli/sprint1.py`, `validation/sprint1_report.py` | A frozen 20-route Spearman gate; valid PASS/FAIL; Q-13 fallback plan. |
| **Stage 1 / Layer 1** — repository intelligence | `src/cloudforge/ast_intel/` | Routes, env keys, AST hashes, static 2-D resource vectors, call graphs, commit-aware diff. |
| **Stage 2 / Layer 2** — artifact compiler | `src/cloudforge/compiler/` | Two-phase Dockerfile, CI workflow, `.dockerignore`, K8s Deployment/Service/ConfigMap/Secret/NetworkPolicy. |
| **Stage 3a / Layer 3** — sandbox profiler | `src/cloudforge/sandbox/` | Real Docker/cgroup-v2/k6 observations: `X`, `y_cpu`, `y_mem`, capacity probes, `Δt_boot`. |
| **Stage 3b / Layer 3** — calibration | `src/cloudforge/calibration/calibrator.py` | Residual-ridge weights, `C_max,cpu`, `C_max,mem`, `M_idle`, `M_peak`, fallback flags. |
| **Stage 4 / Layer 4** — autoscaling | `src/cloudforge/telemetry/`, `autoscaler/`, `controller/`, `k8s/` | Per-route telemetry, Holt forecast, EWMA, admission, replica decisions. |
| **AWS deployment** | `src/cloudforge/deploy/` | Deterministic Terraform/Helm, IaC validation, ECS Fargate + ALB + ECR deploy, CloudWatch metrics, ECS replica scaling. |
| **Control plane** | `src/cloudforge/control_plane/` | FastAPI API, SQLite state, auth, projects, runs, BYO-AWS accounts, deployments, chat, evidence, PR creation. |
| **Dashboard** | `frontend/` | React/Vite/Tailwind/Recharts project, AWS onboarding, deploy/autoscaling, evidence, and admin SPA. |

### 1.3 Supported stacks and why unsupported stacks are rejected

**Supported:**

- Python **FastAPI** (ASGI) and **Flask** (WSGI) route extraction and telemetry.
- JavaScript/TypeScript **Express.js** route extraction and native middleware telemetry.

**Not supported for the pipeline:**

- Static SPAs / pure React frontends (no server-side API tier).
- Other languages and legacy C++/Java monoliths.
- Stateful database consensus workloads.

Unsupported repositories are **detected, not guessed**. `control_plane/services.py` defines:

```python
SUPPORTED_FRAMEWORKS = ("fastapi", "flask", "express")
_MARKERS = ("pyproject.toml", "requirements.txt", "app.py", "main.py", "manage.py", "package.json")
```

`detect_repository(repo_path)` scans the repository root plus up to 20 immediate children of `apps/`, `services/`, `packages/`, and `examples/` for framework markers. It returns:

- `supported: True`, `framework`, `candidates`, `needs_selection` when one or more supported apps exist;
- `supported: False` with `reason: "pure React/SPA or unsupported framework; FastAPI, Flask, or Express is required"` when only React/unsupported markers exist;
- `supported: False` with `reason: "no FastAPI, Flask, or Express application marker was detected"` when nothing matches.

`POST /api/projects` then sets the project `status` to `ready` or `unsupported`. `POST /api/projects/{id}/runs` refuses to start a run unless `project["status"] == "ready"` (HTTP `409`). This is enforced by `test_detector_reports_unsupported_react` and `test_builtin_project_onboarding_and_policy_allowlist_validation`.

### 1.4 Explicit scope boundaries

In scope (16-week delivery): static AST analysis, two-phase artifact synthesis, Docker/cgroup-v2/k6 sandbox calibration, residual-ridge calibration, per-framework telemetry, Holt + EWMA + admission, K3s/k3d and a single-node AWS EC2 deployment, Gate A–D evidence.

Out of scope unless the Lead Engineer approves an architectural change: ST-GNNs / PyTorch Geometric, full React dashboard polish beyond the delivered project/AWS/deploy/evidence/admin views, eBPF socket tracing, legacy C++/Java monoliths, stateful database consensus replication, automated post-deployment rollback, and historical/deep-learned autoscaling.

### 1.5 Current gate status (binding)

- **Gate A:** active attempt `20261204T072257Z-cycle1-7cf2d8c` is a **valid statistical FAIL** (`valid=true`, `passed=false`, `status=valid_fail`); Q-13 CPU and memory fallback are active.
- **Gate B:** live local k3d runtime-loop smoke **PASS**.
- **Gate C:** 40-run pilot + 480-run bundle in `calibrated_simulation` / `simulated_samples` mode; grounded in four real WSL2 Stage 3a/3b artifacts, **not** a live-cluster 480-run claim.
- **Gate D:** security, manifest, configuration, packaging, and CI hardening complete.

---

## 2. System Architecture & End-to-End Data Flows

### 2.1 Offline/pipeline flow

```text
GitHub repo (validated https://github.com/<owner>/<repo>)
  or built-in benchmark (benchmarks/fastapi_app, benchmarks/express_app)
        │
        ▼
control_plane.app.create_project
  ├─ validate_github_url() / clone_repository()  [argv-only git clone, no shell]
  └─ or shutil.copytree(benchmark_root/<app>_app)
        │
        ▼
ast_intel.scorer.analyze_repository_full            Stage 1
  ├─ python_analyzer.analyze_python_project()       FastAPI/Flask
  ├─ js_analyzer.analyze_express_project()          Express/TS
  ├─ compute_static_scores()                        CPU/mem priors
  ├─ normalize_*_subtree() -> SHA-256 ast_hash      Q-11
  └─ diff_engine.diff_analyses()                    changed routes + downstream closure
        │
        ▼
compiler.compile_phase1                             Stage 2, Phase 1
  ├─ Dockerfile.python.j2 / Dockerfile.express.j2
  ├─ ci_workflow.yml.j2
  ├─ dockerignore.j2
  └─ select_probe_path() + validate_*()
        │
        ▼
sandbox.runner.run_sandbox_profiling                Stage 3a
  ├─ build_image_in_context()                       guarded local Docker
  ├─ run_guarded_docker_command()
  ├─ cgroups.read_container_cpu_stat()              cpu.stat / memory.current / memory.peak
  ├─ k6 orthogonal probe (orthogonal_probe.js)      one elevated route per window
  └─ isolation.ensure_isolated_docker_network()     internal bridge
        │
        ▼
calibration.calibrator.calibrate_from_sandbox       Stage 3b
  ├─ _solve_residual_ridge()                        prior-centered residual ridge
  ├─ derive_c_max_cpu()                             CFS quota + 5% throttle / 2x p95
  ├─ C_max,mem = ceil(1.15 * (M_peak - M_idle))
  └─ CalibrationResult (w_cal, capacities, fallback flags)
        │
        ▼
compiler.compile_phase2                             Stage 2, Phase 2
  ├─ k8s_deployment.yaml.j2                         calibrated requests/limits + startupProbe
  ├─ k8s_service.yaml.j2
  ├─ k8s_configmap.yaml.j2 / k8s_secret.yaml.j2     config/secret split
  ├─ compiler.network_policy.generate_workload_network_policy()
  └─ Hadolint / Kubeconform (validate=True)
        │
        ▼
control_plane.db (API-only SQLite, WAL, 0600)
  ├─ pipeline_runs, artifacts, gate_evidence, route_reports
  └─ pipeline_events -> SSE /api/runs/{id}/events
        │
        ▼
GitHubPRService.create_pull_request()               explicit, user-approved PR
```

### 2.2 Runtime autoscaling loop (Gate B)

```text
┌──────────────────────────── Workload pod ────────────────────────────┐
│ FastAPI: CloudForgeASGIMiddleware                                    │
│ Flask:   install_flask_telemetry()                                   │
│ Express: telemetry/express/cloudforge_telemetry.js                  │
│                                                                      │
│  per-route counters  ──►  /metrics (Prometheus text)                 │
│  cgroup v2 gauges    ──►  cpu.stat / memory.current / memory.peak    │
│  admission gate      ◄──  POST /internal/admission                   │
│  429 + Retry-After:5                                                 │
└──────────────────────────────────────────────────────────────────────┘
             ▲ direct pod-IP scrape (no proxy hop)        │
             │                                             │ admission fan-out
┌────────────┴──────────────── Controller (controller/loop.py) ─────────┐
│ tick every τ = 5 s:                                                   │
│  list_ready_pods() -> _scrape(http://<pod-ip>:8000/metrics)           │
│  parse_metrics() + delta_counts() -> TelemetryWindow(route_rates)     │
│  step_holt_controller():                                               │
│     L_d(t) = Σ w_i,d^cal λ_i(t)                                       │
│     l_d,t / b_d,t updates (α=0.4, β=0.2; warmup t=1,2)                │
│     L̂_d(t+Δt_boot/τ) = max(0, l_d,t + (Δt_boot/τ) b_d,t)              │
│     N = clip(max(ceil(L̂_cpu/(C_max,cpu θ_safety)),                    │
│                  ceil(L̂_mem/(C_max,mem θ_safety))), N_min, N_max)     │
│  if scale up:                                                         │
│     KubernetesReplicaScaler.scale()                                   │
│     wait_for_new_pod_ready() -> Δt_boot_obs                           │
│     update_boot_latency_ewma(γ_boot=0.2)                              │
│  always: update_capacity_ewma(γ_cap=0.1, util ∈ [0.15,0.95])           │
└───────────────────────────────────────────────────────────────────────┘
```

### 2.3 Production web stack (Sprint 9–10 / AWS EC2)

```text
Browser
  │  https://<domain>
  ▼
Nginx (deploy/aws/nginx.conf; unprivileged image, ports 80:8080 / 443:8443)
  ├─ 8080 default -> 444; 8080 <domain> -> 308 https://<domain>
  ├─ 8443 default -> 444; 8443 <domain> -> TLS + CSP + HSTS + rate limits
  ├─ /            -> /usr/share/nginx/html (Vite SPA, try_files fallback)
  ├─ /assets/     -> immutable static assets
  ├─ /healthz     -> proxy api:8000/healthz
  ├─ ^~ /api/runs/ -> proxy api:8000, buffering off, 1800 s, Last-Event-ID
  ├─ /api/        -> proxy api:8000
  └─ auth/chat/project regex zones -> nginx limit_req
        │
        ▼
api container (FastAPI, uvicorn --workers 1, expose 8000, no host port)
  ├─ SQLite: cloudforge-data volume; sole DB owner; WAL; 0600
  ├─ runner client: HTTP to runner:8001
  ├─ live deploy: terraform + docker build/push + aws CLI via docker-socket-proxy
  ├─ EcsAutoscalerManager: CloudWatch metrics -> ECS desiredCount
  ├─ chat provider: gemini | bedrock | fallback
  └─ GitHub PR service (user PAT held only in memory)
        │
        ▼
docker-socket-proxy (internal cloudforge network only)
  ├─ read-only host socket; CONTAINERS/IMAGES/BUILD/POST/INFO only
  └─ EXEC: "0"; no published port
        │
        ▼
runner container (expose 8001, no host port)
  ├─ DOCKER_HOST=tcp://docker-socket-proxy:2375 (allowlisted endpoint)
  ├─ X-CloudForge-Runner-Token on callbacks
  ├─ workspace volume + read-only artifacts
  └─ never mounts the host Docker socket or opens SQLite
```

Networks: `cloudforge-edge` carries only Nginx published ports;
`cloudforge` is internal for Nginx/api/runner/proxy; `cloudforge-egress` gives
API/runner access to STS/ECR/CloudWatch; `cloudforge-build` is isolated for
ephemeral builders and is never joined by the API.

### 2.4 Live AWS ECS autoscaling loop

```text
CloudWatch (built-in, no Container Insights/custom metrics)
  ├─ AWS/ECS CPUUtilization, MemoryUtilization   (ClusterName, ServiceName)
  └─ AWS/ApplicationELB RequestCountPerTarget    (ALB + target-group suffixes)
        │
        ▼
EcsAutoscalerManager.run_tick (asyncio.to_thread, default tau=60 s)
  ├─ restore RuntimeAutoscalerState from deployment_autoscaler_state
  ├─ l_cpu = task_vcpu * cpu_pct/100 * running_tasks
  ├─ l_mem = task_mem_bytes * mem_pct/100 * running_tasks
  ├─ step_holt_from_demand()  (2-tick warmup, trend, Delta t_boot forecast)
  ├─ clamp to per-deployment min_tasks/max_tasks
  ├─ EcsReplicaScaler.scale(target) with assumed-role credentials
  ├─ persist state + append deployment_scaling_events
  └─ UI reads /api/deployments/{id}/autoscaling (latest + timeline)
```

The controller never writes more than one `desiredCount` per tick, honours the
scale-in cooldown, and updates the boot-latency EWMA when a scale-out converges.

---

## 3. Why We Built It This Way

Each subsection states the decision, the reason, the rejected alternatives, and the trade-off.

### 3.1 Static AST scoring + Q-13 fallback, not purely static or purely blind profiling

**Decision.** Use pre-registered AST features to produce CPU/memory priors, validate the CPU prior with a 20-route Spearman gate, and fall back to unit-correct uniform priors if the gate fails.

- Static weights live in `ast_intel/scorer.py`: `_CPU_BASE=1.0`, `_CPU_LOOP_W=1.5`, `_CPU_CRYPTO_W=3.0`, `_CPU_SERIAL_W=1.2`, `_CPU_DEPTH_W=0.5`, `_CPU_SECONDS_SCALE=0.0005`; memory `_MEM_BASE=1.0`, `_MEM_ALLOC_W=2.0`, `_MEM_READ_W=1.5`, `_MEM_ORM_W=2.0`, `_MEM_SERIAL_W=0.5`, `_MEM_BYTE_SECONDS_SCALE=1024.0`.
- The gate is CPU-only and blocking (`Q-13`); memory correlation is diagnostic. The active attempt failed: `ρ_cpu=0.7834`, `p(threshold)=0.079892` against `ρ ≥ 0.60` **and** `p < 0.05`. Both fallback flags are active.
- Fallback priors are `w_cpu_uniform=0.001` CPU-s/req and `w_mem_uniform=1024.0` byte-s/req (`config/defaults.yaml`).

**Why.** Purely static scoring has no empirical validation and can be systematically wrong; purely blind profiling loses the zero-history prior and requires every route to be probed before any estimate exists. The gate is an honest falsification test of the static hypothesis.

**Rejected.** (a) Treating static scores as ground truth; (b) hiding the failed gate behind a “PASS”; (c) using `ρ != 0` instead of the pre-registered `ρ ≥ 0.60` claim. `calibration/stats.py` explicitly tests `H0: rho <= threshold` with a bootstrap p-value.

**Trade-off.** The active fallback removes the per-route static advantage: every route starts from a uniform prior and must be calibrated. Gate A remains a visible FAIL, not a success story.

### 3.2 Residual Ridge regression for Stage 3b calibration

**Decision.** Fit a prior-centered residual ridge for each dimension:

```text
Δw_d* = argmin_{Δw_d} || X (w_d^static + Δw_d) − y_d ||₂² + λ_d || Δw_d ||₂²
w_d^cal = max(ε_d, w_d^static + Δw_d*)
```

Implementation: `calibration/calibrator.py::_solve_residual_ridge` uses `sklearn.linear_model.Ridge(alpha=ridge_lambda, fit_intercept=False)` on the residual `y - X w_prior`, then element-wise floors at `epsilon`.

**Why.** The design matrix `X` can be ill-conditioned (`check_matrix_identifiability` rejects `cond > 1e6`), and the number of routes can approach the number of windows. Ridge shrinks the **residual** toward the prior instead of shrinking the weights toward zero, which is the correct Bayesian-style behavior for a prior-centered model. `ε_cpu=1e-5` and `ε_mem=64.0` prevent non-positive/zero weights.

**Rejected.** (a) OLS with a singular `XᵀX`; (b) shrinking weights themselves to zero; (c) a black-box model with no per-route interpretability; (d) cross-validating `λ` per resource before the sensitivity study.

**Trade-off.** The model is linear and additive in route load; it does not model queueing, shared caches, or DB contention. `λ=1.0` is a frozen Day-One value, not a tuned optimum. `cpu_r2_diag` / `mem_r2_diag` are reported, not used to fake a better result.

### 3.3 2-tick Holt + non-circular cgroup-quota EWMA + boot-window 429 shedding

**Decision.** Use Holt’s linear method with an explicit 2-tick warmup, a first-binding replica rule, online EWMA for boot latency and capacity, and a boot-window concurrency admission gate.

- Holt: `l_d,t = α L_d(t) + (1−α)(l_d,t−1 + b_d,t−1)`, `b_d,t = β(l_d,t − l_d,t−1) + (1−β)b_d,t−1`, `α=0.4`, `β=0.2`, updates start at `t=3`; `t=1` initializes level, `t=2` initializes trend as `L(2)−L(1)`.
- Forecast: `L̂_d(t+Δt_boot) = max(0, l_d,t + (Δt_boot/τ) b_d,t)`.
- First binding: `N = clip(max(ceil(L̂_cpu/(C_max,cpu θ_safety)), ceil(L̂_mem/(C_max,mem θ_safety))), N_min, N_max)`.
- EWMA boot: `Δt_boot ← (1−γ_boot)Δt_boot + γ_boot Δt_boot_obs`, `γ_boot=0.2`.
- EWMA capacity: `C_new = (1−γ_cap)C_old + γ_cap C_obs`, `γ_cap=0.1`, `C_obs = usage/utilization`, only `utilization ∈ [0.15, 0.95]`, non-positive observations rejected.
- Admission: `cap = max(1, floor(active_replicas × C_max,cpu / max(cpu_seconds_per_request / max(service_time,1e-4), 1e-6)))`; excess gets `429` with `Retry-After: 5`; `/metrics`, `/health`, `/healthz`, `/readyz`, `/ping` are exempt.

**Why.** HPA is reactive; KEDA is event/queue-oriented and does not forecast per-route CPU/memory. Holt gives a boot-horizon forecast, EWMA adapts the sandbox capacity to the actual node, and admission prevents the unavoidable spike from killing pods before the new replica is ready.

**Rejected.** (a) Standard HPA alone; (b) KEDA alone; (c) a single `γ=0.1` for both boot and capacity (Q-28 split them); (d) applying Holt updates at `t=2` (inconsistent with the explicit trend initialization).

**Trade-off.** Warmup is `2τ = 10 s`; the linear model does not represent queueing; admission sheds load during boot by design. `/metrics` and health probes are never shed.

### 3.4 Two-phase compilation and two distinct NetworkPolicies

**Decision.** Phase 1 emits the Dockerfile, CI workflow, and `.dockerignore` before calibration. Phase 2 emits calibrated Kubernetes manifests. Workload egress uses a generated `NetworkPolicy`; the sandbox uses the Q-12 deny-all-egress policy.

- `compile_phase1` / `compile_phase2` in `compiler/compiler.py`.
- Workload policy: `compiler/network_policy.py::generate_workload_network_policy` — default-deny ingress/egress, same-namespace ingress, same-namespace + `kube-system` DNS egress, explicit reviewed CIDRs/ports.
- Sandbox policy: `sandbox/isolation.py::generate_sandbox_network_policy` — dedicated namespace, deny-all egress, explicit blocks for cloud metadata and IPv6 link-local.

**Why.** The first PR should be useful before profiling finishes; the second commit patches the same PR with measured values. The workload and sandbox have different trust boundaries: the workload needs declared dependencies; the sandbox must have no external egress.

**Rejected.** (a) One-phase compile that blocks on calibration; (b) reusing the sandbox deny-all policy for the workload (it would break DNS and legitimate dependencies); (c) silently allowing all egress.

**Trade-off.** Two commits and a calibration wait; the workload policy cannot express FQDN allowlists (standard Kubernetes NetworkPolicy limitation), so external integrations need reviewed CIDRs.

### 3.5 API-only SQLite, unexposed runner, and a restricted Docker proxy

**Decision.** Only the `api` service opens SQLite (WAL, `0600`). The runner is a
separate, unexposed container that reaches Docker only through
`docker-socket-proxy` and calls the API back with `X-CloudForge-Runner-Token`.

- `control_plane/db.py`: `Database`, `PRAGMA journal_mode=WAL`, `busy_timeout=5000`, `chmod 0700` parent, `chmod 0600` DB.
- `deploy/aws/Dockerfile.api`: `uvicorn ... --workers 1 --no-access-log`.
- `deploy/aws/docker-compose.aws.yml`: `api` has no `ports`; `runner` has no `ports`; no service mounts `/var/run/docker.sock` except the socket proxy itself (read-only, `CONTAINERS`/`IMAGES`/`BUILD`/`POST`/`INFO`, `EXEC: "0"`). The runner's `DOCKER_HOST` is accepted by the sandbox guard only because `CLOUDFORGE_APPROVED_DOCKER_HOST` names the exact proxy endpoint.

**Why.** The runner executes untrusted build/profiling work; the API holds auth and state. Separating them enforces least privilege and prevents a compromised API process from touching Docker or a compromised runner from reading the DB.

**Rejected.** (a) Mounting the host Docker socket into the API or runner; (b) sharing the SQLite file with the runner; (c) publishing API/runner ports.

**Trade-off.** Extra HTTP hop and token; the runner must call back to the API for every stage event; SQLite limits the API to one Uvicorn worker and one writer. The proxy is an API allowlist, not a complete container-escape boundary: code with `CONTAINERS` + `POST` can still create containers, so the untrusted build path remains sandboxed.

### 3.6 Argon2id + 15 m JWT / 7 d rotating refresh + HttpOnly cookies + double-submit CSRF

**Decision.** Store Argon2id hashes (`time_cost=3`, `memory_cost=65536`, `parallelism=4`, `hash_len=32`, `salt_len=16`). Issue a 15-minute HS256 access JWT and a 7-day rotating refresh token. Put access/refresh in `HttpOnly`, `Secure`, `SameSite=Lax` cookies; put CSRF in a non-HttpOnly `cf_csrf` cookie and require `X-CSRF-Token` on mutations.

**Why.** `localStorage` tokens are readable by any XSS; HttpOnly cookies remove that exfiltration path. A rotating refresh token limits replay; double-submit CSRF protects cookie-authenticated mutations. `dummy_verify` equalizes login timing for unknown users.

**Rejected.** (a) `localStorage` bearer tokens; (b) long-lived access tokens; (c) session cookies without CSRF; (d) storing plaintext or reversible passwords.

**Trade-off.** CSRF plumbing in the SPA (`api/client.ts::csrfToken`), refresh rotation complexity, and a single-node token table in SQLite.

### 3.7 Static Vite bundle behind unprivileged Nginx with `script-src 'self'`

**Decision.** Build a static Vite SPA, serve it with `nginxinc/nginx-unprivileged:1.27-alpine`, and enforce a strict CSP. Fonts are self-hosted (`@fontsource-variable/inter`). No SSR, no CDN assets, no `dangerouslySetInnerHTML`.

- `deploy/aws/nginx.conf`: `script-src 'self'`, `style-src 'self'`, `style-src-attr 'unsafe-inline'` (narrow Recharts exception), `connect-src 'self'`, `font-src 'self'`, `frame-ancestors 'none'`.
- `frontend/scripts/security-check.mjs` and `frontend/src/security.test.ts` fail the build on raw HTML sinks, localStorage/sessionStorage, inline scripts, external CDNs, and `VITE_*` secret names.

**Why.** A static bundle has no server-side secrets, no SSR attack surface, and can be served by a read-only unprivileged Nginx with `cap_drop: ALL`. The CSP is enforceable and testable.

**Rejected.** (a) SSR for a control-plane UI that does not need SEO; (b) CDN fonts/scripts; (c) inline scripts; (d) storing tokens in browser storage.

**Trade-off.** No SSR; `style-src-attr 'unsafe-inline'` is a deliberate narrow exception for Recharts SVG attributes, while scripts remain self-only.

### 3.8 `calibrated_simulation` for the 480-run matrix plus a live k3d Gate B proof

**Decision.** The 480-run Q-14 matrix is a calibrated simulation grounded in four real WSL2 Stage 3a/3b artifacts. Gate B is a separate live k3d runtime-loop smoke.

**Why.** A live 480-run campaign would require a stable multi-node cluster, repeated image builds, and hours of runtime; the approved evaluation design separates **live runtime-loop correctness** (Gate B) from **controlled cost/performance comparison** (Gate C). Every Gate C row is labeled `execution_mode="calibrated_simulation"` and `metric_source="simulated_samples"`.

**Rejected.** (a) Relabeling simulated rows as live; (b) claiming a live 480-run matrix that was not run; (c) skipping the live proof entirely.

**Trade-off.** Gate C is not a live-cluster measurement. Its credibility rests on the four real calibration artifacts (0 HTTP errors, 0.00% CPU throttle), the live Gate B evidence, and the explicit labels. The honest findings include cases where Arm G does **not** win p99 (see §6.3).

---

## 4. Exhaustive File-by-File Inventory

> Paths are relative to the repository root. “Key symbols” lists public classes/functions/constants that matter; private helpers are omitted unless they carry a critical algorithm.

### 4.1 `src/cloudforge/` — package root

| File | Role | Key symbols / notes |
|---|---|---|
| `src/cloudforge/__init__.py` | Package marker | Docstring “CloudForge platform package.” |
| `src/cloudforge/auth.py` | Shared-token auth for in-cluster endpoints | `ADMISSION_TOKEN_ENV="CF_ADMISSION_TOKEN"`, `ADMISSION_TOKEN_HEADER="x-cloudforge-token"`, `verify_shared_token()` (fails closed, `secrets.compare_digest`). |
| `src/cloudforge/sanitize.py` | Validation/safe serialization for generated artifacts | `validate_dns_label`, `validate_env_key(s)`, `validate_probe_path`, `validate_image_repo/tag`, `validate_entrypoint`, `validate_port`, `validate_replicas`, `image_reference`, `is_secret_like`, `classify_env_keys`, `build_env_entries`. |
| `src/cloudforge/**/__init__.py` | Package markers/re-exports | `ast_intel`, `autoscaler`, `calibration`, `compiler`, `contracts`, `control_plane`, `controller`, `evaluation`, `k8s`, `sandbox`, `telemetry`, `validation`, `cli`; most are docstring-only, some re-export public symbols. |

### 4.2 `contracts/` and `config/`

| File | Role | Key symbols / notes |
|---|---|---|
| `contracts/__init__.py` | Contract re-export surface | Re-exports the main Pydantic models and versions. |
| `contracts/models.py` | All Pydantic v2 contracts | `ANALYZER_VERSION="2"`, `SCORER_VERSION="2"`; `FeatureTrace`, `RouteRecord`, `GateManifest`, `RawMeasurementRecord`, `FallbackPlan`, `Sprint1GateResult`, `RepositoryAnalysisResult`, `AstDiffResult`, `NetworkEgressRule`, `CompilerConfig`, `CalibrationBounds`, `ResourceSpec`, `Phase1Artifacts`, `CompiledArtifacts`, `OrthogonalStep`, `ObservationWindow`, `CapacityProbePoint`, `SandboxCalibrationDataset`, `CalibrationResult`, `CalibrationArtifact`, `AutoscalerConfig`, `TelemetryWindow`, `RuntimeAutoscalerState`, `ScalingDecision`, `PodObservation`, `AdmissionStatus`, `NodeProfile`, `BenchmarkRunResult`, `PerCellComparison`, `ParetoPoint`, `ArmComparisonSummary`. |
| `config/__init__.py` | Typed defaults loader | `load_defaults()` (cached), `clear_defaults_cache()`, `package_defaults_path()`, `Defaults`, `HoltDefaults`, `CalibrationDefaults`, `AutoscalingDefaults`, `Sprint1GateDefaults`, `EvaluationDefaults`; `CLOUDFORGE_DEFAULTS` test override. |
| `config/defaults.yaml` | Frozen Day-One parameters | Exact values in §5.1; root and bundled copies are byte-identical (test). |

### 4.3 `ast_intel/`

| File | Role | Key symbols / notes |
|---|---|---|
| `ast_intel/__init__.py` | Package exports | `diff_analyses`, `diff_git_commits`, `analyze_repository`, `analyze_repository_full`, `compute_static_scores`. |
| `ast_intel/python_analyzer.py` | Python AST route extraction/normalization | `normalize_python_subtree()`, `analyze_python_project()`, `analyze_python_file()`, `_AstNormalizer`, `_walk_python_call_graph()`; `MAX_CALL_GRAPH_DEPTH=16`; route IDs `f"{framework}:{method}:{path}"`; SHA-256 of normalized `ast.dump`. |
| `ast_intel/js_analyzer.py` | Tree-sitter JS/TS Express extraction | `normalize_js_subtree()`, `analyze_express_project()`, `analyze_express_file()`, `_walk_js_call_graph()`; `MAX_CALL_GRAPH_DEPTH=16`; handles CommonJS/ES imports, `app.use` mounts, chained `router.route().get()`. |
| `ast_intel/scorer.py` | Static scoring + Stage 1 orchestration | `compute_static_scores()`, `analyze_repository_full()`, `analyze_repository()`; frozen weights in §5.2. |
| `ast_intel/diff_engine.py` | Commit-aware AST diff | `diff_analyses()`, `diff_git_commits()`; added/modified/deleted/downstream_changed; version mismatch reprofiles every route. |

### 4.4 `compiler/`

| File | Role | Key symbols / notes |
|---|---|---|
| `compiler/__init__.py` | Compiler exports | `compile_phase1`, `compile_phase2`, `select_probe_path`, `ensure_build_context`, `write_compiled_bundle`, `write_phase1_context`, `compute_resource_spec`, validator hooks. |
| `compiler/compiler.py` | Two-phase synthesis | `compile_phase1()`, `compile_phase2()`, `select_probe_path()` (`/healthz`→`/health`→`/readyz`→`/ping`), `_container_command()` (uvicorn/gunicorn/node), `_resource_name()`. |
| `compiler/sizing.py` | K8s resource sizing | `compute_resource_spec()`; CPU request `ceil(C_max,cpu·θ_safety·1000)m`, CPU limit `None`; memory request `ceil(M_idle + 1.15(M_peak−M_idle))`; memory limit `ceil(1.30·M_peak)`. |
| `compiler/emit.py` | Safe artifact emission | `parse_dockerignore()`, `dockerignore_covers()`, `ensure_build_context()`, `write_artifact_bundle()`, `write_phase1_context()`, `write_compiled_bundle()`; required ignores `.env`, `.env.*`, `.envrc`, `.git`. |
| `compiler/validators.py` | Real-binary validators | `validate_dockerfile_hadolint()`, `validate_k8s_kubeconform()`; 90 s timeout; fail-closed when binary missing. |
| `compiler/network_policy.py` | Workload NetworkPolicy generator | `generate_workload_network_policy()`, `workload_network_policy_warning()`; default-deny + same-namespace + DNS + explicit CIDRs/ports. |
| `compiler/sanitize.py` | Compatibility re-export | Re-exports `cloudforge.sanitize` helpers; no independent logic. |
| `compiler/templates/Dockerfile.python.j2` | Multi-stage Python image | `python:3.12-slim`, venv builder, `pip install -r requirements.txt`, `useradd --uid 10001`, `USER 10001`, `EXPOSE {{ port }}`, `CMD {{ cmd | tojson }}`. |
| `compiler/templates/Dockerfile.express.j2` | Multi-stage Node image | `node:22-alpine`, `npm install --omit=dev`, `NODE_ENV=production`, `USER 1000`, `EXPOSE {{ port }}`. |
| `compiler/templates/dockerignore.j2` | Generated context ignore file | `.env`, `.env.*`, `.envrc`, `.git`, skill dirs, `frontend/node_modules`, `frontend/dist`, `*.pem`, `*.key`, etc. |
| `compiler/templates/ci_workflow.yml.j2` | Generated CI | Checkout, Node/Python setup, tests, `docker/setup-buildx-action`, `docker/build-push-action` (`push: false`). |
| `compiler/templates/k8s_deployment.yaml.j2` | Hardened Deployment | `automountServiceAccountToken: false`, `runAsNonRoot`, `seccompProfile: RuntimeDefault`, `allowPrivilegeEscalation: false`, `readOnlyRootFilesystem`, `drop: [ALL]`, calibrated requests/limits, `startupProbe` + readiness/liveness, ConfigMap/Secret env refs, `/tmp` emptyDir. |
| `compiler/templates/k8s_service.yaml.j2` | ClusterIP Service | port 80 → targetPort `{{ port }}`. |
| `compiler/templates/k8s_configmap.yaml.j2` | ConfigMap | Non-secret env keys with empty values. |
| `compiler/templates/k8s_secret.yaml.j2` | Secret | Secret-like keys with empty `stringData` placeholders; never real values. |

### 4.5 `sandbox/`

| File | Role | Key symbols / notes |
|---|---|---|
| `sandbox/__init__.py` | Package marker | Sandbox profiler package. |
| `sandbox/runner.py` | Stage 3a isolated Docker runner | `validate_local_docker_context()` (only default local Unix socket), `build_image_in_context()`, `run_guarded_docker_command()`, `_start_isolated_container()`, `_run_k6_window()`, `run_sandbox_profiling()`; `--cgroupns=private`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, internal network. |
| `sandbox/profiler.py` | Sprint 1 per-route Docker/cgroup/k6 profiler | `build_corpus_images()`, `profile_single_route()`, `profile_corpus()`; `DEFAULT_VUS=2`, `DEFAULT_REPETITIONS=5`, `MAX_CPU_CAP=8.0`; ports FastAPI 8000 / Express 3000. |
| `sandbox/cgroups.py` | cgroup v2 parsing/integration | `parse_cpu_stat()`, `compute_integrated_memory_byte_seconds()`, `verify_container_cgroup_v2()`, `read_container_cpu_stat()`, `read_container_mem_bytes()`. |
| `sandbox/isolation.py` | Network isolation/Q-12 policy | `ensure_isolated_docker_network()`, `generate_sandbox_network_policy()`; deny-all egress, metadata/link-local blocks. |
| `sandbox/schedule.py` | Orthogonal schedule/identifiability | `generate_orthogonal_schedule()`, `check_matrix_identifiability()` (`max_condition_number=1e6`). |
| `sandbox/resources/k6/orthogonal_probe.js` | Packaged k6 probe | Per-route orthogonal load; packaged via `pyproject.toml` package-data. |

### 4.6 `calibration/`

| File | Role | Key symbols / notes |
|---|---|---|
| `calibration/__init__.py` | Package marker | Calibration package. |
| `calibration/calibrator.py` | Stage 3b residual ridge | `_solve_residual_ridge()`, `derive_c_max_cpu()`, `calibrate_from_sandbox()`; `C_max,mem=ceil(1.15(M_peak−M_idle))`; fallback priors. |
| `calibration/sprint1_gate.py` | Sole Gate A producer | `GATE_N_ROUTES=20`, `GATE_RHO=0.6`, `GATE_ALPHA=0.05`, `GATE_THROTTLE=0.05`, `GATE_REPETITIONS=5`, `GATE_MAX_CV=0.2`, `GATE_FRAMEWORK_COUNTS={"fastapi":10,"express":10}`; `evaluate_sprint1_gate()`. |
| `calibration/stats.py` | Bootstrap Spearman | `DEFAULT_BOOTSTRAP=10_000`, `DEFAULT_SEED=20261204`; `bootstrap_spearman()`, `coefficient_of_variation()`, `median()`. |
| `calibration/benchmark.py` | Gate C calibration generation | `calibrate_benchmark_apps()`, `load_gate_a_fallback()`, `artifact_sha256()`; generates base + S3 artifacts for FastAPI/Express. |

### 4.7 `telemetry/`, `autoscaler/`, `controller/`, `k8s/`

| File | Role | Key symbols / notes |
|---|---|---|
| `telemetry/asgi.py` | FastAPI ASGI middleware | `CloudForgeASGIMiddleware`: canonical route counting, `/metrics`, pre-dispatch admission, 429 `Retry-After: 5`, exempt paths. |
| `telemetry/wsgi.py` | Flask WSGI middleware | `install_flask_telemetry()`: pre-dispatch admission, route counting, `/metrics`. |
| `telemetry/collector.py` | Windowed counters + Prometheus | `TelemetryCollector`: `record()`, `record_shed()`, `snapshot_window()`, `render_prometheus_metrics()`; `_MAX_TRACKED_ROUTES=256`. |
| `telemetry/runtime_metrics.py` | cgroup v2 gauges | `RuntimeMetrics`, `read_runtime_metrics()`; reads `cpu.stat` (`usage_usec`), `memory.current`, `memory.peak`, CPU quota, memory limit. |
| `telemetry/express/cloudforge_telemetry.js` | Native Express middleware | Per-route counters, `/metrics`, admission, leak-free release; tested by `test_express_telemetry_js.py`. |
| `autoscaler/holt.py` | Holt forecaster/first-binding | `create_initial_state()`, `compute_effective_demand()`, `step_holt_controller()`; 2-tick warmup, `N` clip. |
| `autoscaler/ewma.py` | Online EWMA | `update_boot_latency_ewma()`, `update_capacity_ewma()`; `γ_boot=0.2`, `γ_cap=0.1`, `util ∈ [0.15,0.95]`. |
| `autoscaler/admission.py` | Boot-window concurrency gate | `compute_concurrency_cap()`, `ConcurrencyAdmissionController`; `_EXEMPT_PATHS`. |
| `autoscaler/k8s_scaler.py` | Replica scaler adapter | `ReplicaScaler` protocol, `KubernetesReplicaScaler.scale()`. |
| `controller/loop.py` | Live controller loop | `ControllerConfig`, `Controller.tick()`, `Controller.run()`; direct pod-IP scrape, Holt, EWMA, admission fan-out, boot EWMA. |
| `controller/scrape.py` | Prometheus text parser | `ParsedMetrics`, `parse_metrics()`, `delta_counts()`; handles counter resets/missing. |
| `k8s/cluster.py` | k3d lifecycle/context guard | `NODE_A_STANDARD`, `NODE_B_CONSTRAINED`, `validate_local_k3d_context()`, `create_k3d_cluster()`, `delete_k3d_cluster()`, `import_image_to_k3d()`, `wait_and_measure_pod_boot_latency()`. |
| `k8s/pods.py` | Pod discovery/boot timing | `ReadyPod`, `BootMeasurement`, `list_ready_pods()`, `wait_for_new_pod_ready()`; uses server timestamps. |
| `k8s/prometheus.py` | Prometheus scrape config | `generate_prometheus_scrape_config()` (default `/metrics`, 5 s). |

### 4.8 `evaluation/`, `cli/`, `validation/`

| File | Role | Key symbols / notes |
|---|---|---|
| `evaluation/__init__.py` | Package marker | Evaluation package. |
| `evaluation/arms.py` | 7-arm/12-config matrix | `ARM_A_RESOURCES`, `ArmConfig`, `EXPERIMENT_CONFIGS`, `PILOT_ARM_LABELS`, `PILOT_APPS`, `PILOT_SCENARIOS`, `PILOT_SEEDS`, `get_config()`, `pilot_configs()`. |
| `evaluation/scenarios.py` | S1–S4 windows + S3 mutation | `generate_scenario_windows()`, `mutate_s3_app()`, `verify_s3_selective_reprofiling()`; 16 windows per run, τ=5 s. |
| `evaluation/harness.py` | Calibrated-simulation harness | `ResourceProfile`, `simulate_single_run()`, `run_campaign()`, `run_pilot_campaign()`, `run_480_campaign()`; latency model, metrics, EWMA convergence. |
| `evaluation/analysis.py` | Per-cell stats/Pareto/bundle | `paired_bootstrap_ci()`, `holm_bonferroni()`, `per_cell_comparisons()`, `pareto_frontier()`, `write_evidence_bundle()`; `METRICS`, `ARM_G`. |
| `evaluation/calibration.py` | Load calibration artifacts | `load_artifact()`, `load_calibrations()`, `artifact_sha256()`, `load_gate_a_fallback_summary()`, `dump_summary()`. |
| `evaluation/live_runner.py` | Targeted simulation runner | `run_targeted_benchmark()`; never relabels simulation as live. |
| `cli/admin.py` | Admin bootstrap | `create_admin()`, `main()`; `getpass`, `--username`, `--db-path`. |
| `cli/controller.py` | In-cluster controller CLI | `load_config()`, `main()`; env-driven `CF_*`. |
| `cli/evaluate.py` | Gate C CLI | `calibrate`, `pilot`, `full`; full requires `CLOUDFORGE_GATE_C_FULL_APPROVED=1`. |
| `cli/sprint1.py` | Gate A runner | `run_sprint1()`, `run_sprint1_holdout()`, `main()`; immutable attempt evidence, `LATEST.json`. |
| `validation/__init__.py` | Package marker | Validation package. |
| `validation/sprint1_report.py` | Gate A report generator | `generate_sprint1_report()`; reports without issuing a competing verdict. |

### 4.9 `control_plane/`

| File | Role | Key symbols / notes |
|---|---|---|
| `control_plane/__init__.py` | Package marker | Control-plane package. |
| `control_plane/app.py` | FastAPI app + routes | `create_app()`, `_official_gate_summary()`, `_execute_run()`, `_project_or_404()`, `_run_or_404()`; endpoints in §7.1. |
| `control_plane/db.py` | SQLite repository | `Database`, `_SCHEMA`; WAL, `busy_timeout=5000`, `0600`; tables in §7.2. |
| `control_plane/models.py` | Request/response models | `RegisterRequest`, `LoginRequest`, `UserOut`, `ProjectCreate/Out`, `RunOut`, `ArtifactOut`, `GateEvidenceOut`, `ChatSession*`, `ChatReplyOut`, `Simulation*`, `RunnerEventIn`, `GateSummaryOut`, `PRCreate*`, `AdminUserUpdate`, `ErrorOut`. |
| `control_plane/runner.py` | Runner service/client | `RunnerRequest`, `RunnerArtifact`, `RunnerGateEvidence`, `RunnerResult`, `HttpRunnerClient`, `execute_pipeline()`, `_run_real_pipeline()`, `create_runner_app()`. |
| `control_plane/chat.py` | Chat providers | `ChatProvider`, `FallbackProvider`, `GeminiProvider`, `BedrockProvider`, `build_provider()`, `_suggested_prompts()`, `_deep_links()`. |
| `control_plane/security.py` | Auth/validation/middleware | `hash_password()`, `verify_password()`, `dummy_verify()`, `validate_*`, `is_safe_deep_link()`, `ensure_under()`, `hash_token()`, JWT encode/decode, `create_session_tokens()`, `set_auth_cookies()`, `get_current_user()`, `require_user()`, `require_admin()`, `require_csrf()`, `RateLimiter`, `RateLimitMiddleware`, `BodySizeLimitMiddleware`, `SecurityHeadersMiddleware`. |
| `control_plane/services.py` | GitHub onboarding/PR | `SUPPORTED_FRAMEWORKS`, `detect_repository()`, `clone_repository()`, `GitHubPRService`, `compatibility_json()`. |
| `control_plane/settings.py` | Strict env settings | `Settings.from_env()`, `Settings.validate()`, `is_s3_cfn_template_url()`, `jwt_secret_value()`, `runner_token_value()`; production fail-closed rules. |
| `control_plane/simulations.py` | Holt/EWMA simulator | `simulate_holt_series()`; loads Gate C calibration, switches S3 weights at tick 5, returns `SimulationOut`. |
| `control_plane/aws_identity.py` | Host AWS identity | `resolve_host_aws_account_id()`; `sts:GetCallerIdentity` once per process, fail-closed cache. |
| `control_plane/aws_verifier.py` | BYO-AWS verification | `AwsConnectionVerifier.verify()`; AssumeRole + account-match check. |
| `control_plane/autoscaler_manager.py` | Live ECS autoscaler | `EcsAutoscalerManager`; CloudWatch metrics → Holt → ECS scaler; SQLite state restore/persist. |
| `control_plane/research_routes.py` | Research router | Gate evidence + Holt simulation endpoints, mounted only when `research_ui` is enabled. |

### 4.10 `frontend/`

| File | Role | Key symbols / notes |
|---|---|---|
| `frontend/package.json` | Deps/scripts | React 19, React Router 7, TanStack Query 5, Recharts 3, Zod 4, Lucide, `@fontsource-variable/inter`; `typecheck`, `test`, `build`, `security:check`, `preview`. |
| `frontend/index.html` | HTML entry | External module script `/src/main.tsx`; no inline script, no CDN. |
| `frontend/vite.config.ts` | Vite/Vitest config | React plugin; jsdom; CSP smoke header identical to `nginx.conf`; no sourcemaps. |
| `frontend/tailwind.config.ts`, `postcss.config.js`, `tsconfig.json` | Build config | Tailwind/PostCSS/TS settings. |
| `frontend/scripts/security-check.mjs` | CSP/source/bundle gate | Forbids `dangerouslySetInnerHTML`, localStorage/sessionStorage, inline script, external CDN, `VITE_*` secret names; checks `script-src`/`style-src`/`style-src-attr`; rejects leaked stress fixtures in `dist`. |
| `frontend/src/main.tsx` | Entry | Imports `@fontsource-variable/inter`, `App`, `styles.css`. |
| `frontend/src/styles.css` | Design system | 2,586 lines; layout, components, Guide, charts, responsive/accessibility styles. |
| `frontend/src/app/App.tsx` | Router/auth gates | `/login`, `/admin/login`, `/projects`, `/projects/:projectId/routes`, `/projects/:projectId/artifacts`, `/projects/:projectId/deploy`, `/aws`, `/evidence`, `/admin`; lazy charts/Admin; `AuthGate`, `AdminGate`. |
| `frontend/src/app/auth.tsx` | Auth context | `AuthProvider`, `useAuth`; `me` → `refresh` fallback on 401; login/register/logout. |
| `frontend/src/app/query.ts` | Query client | Shared TanStack Query client. |
| `frontend/src/api/client.ts` | Same-origin API client | `apiFetch()`, `csrfToken()` (`cf_csrf`), `credentials: "include"`, `redirect: "error"`, same-origin path check; all API methods. |
| `frontend/src/api/types.ts` | TS contracts | `User`, `Project`, `PipelineRun`, `Artifact`, `GateSummary`, `ChatReply`, `Simulation`, etc. |
| `frontend/src/components/AppShell.tsx` | Shell/nav | Sidebar: Projects, Evidence; project subnav Route intelligence/Artifact studio; Admin only for `role === "admin"`; user card/logout. |
| `frontend/src/components/GuideChat.tsx` | Floating Guide | Dialog with focus trap/Escape/focus restore; context `{page, project_id, run_id}`; `suggested_prompts`; `isSafeDeepLink()`; no PAT/secret prompt. |
| `frontend/src/components/RunProgress.tsx` | Live pipeline progress | `EventSource('/api/runs/:id/events', {withCredentials:true})`; 2 s polling fallback; stage list; simulation disclosure. |
| `frontend/src/components/ui.tsx` | UI primitives | Card, Button, Badge, DataTable, EmptyState, ErrorState, LoadingState, PageHeader, StatusBadge. |
| `frontend/src/dev/StressData.tsx` | Dev-only stress fixtures | `StressMode = "demo"|"worst"|"empty"|"one"|"many"`, `getStressProjects`, `StressDataSwitch`; only rendered/used under `import.meta.env.DEV`; production bundle check rejects leakage. |
| `frontend/src/pages/LoginPage.tsx` | Login/register | Login/register toggle; 12+ char hint; redirect to prior path. |
| `frontend/src/pages/ProjectsPage.tsx` | Onboarding/projects | GitHub URL + one-time PAT or built-in FastAPI/Express; egress allowlist JSON (Zod: CIDR, 1–32 ports, TCP/UDP, max 64 rules); recent projects; run start; `RunProgress`; dev stress switch. |
| `frontend/src/pages/RoutesPage.tsx` | Route Intelligence | Project/runs/intelligence/gate summary; Gate A warning; capacity metric cards; Recharts bar chart AST prior vs calibrated; route table CPU/memory units; provenance hash. |
| `frontend/src/pages/ArtifactsPage.tsx` | Artifact Studio | Run selector; tabs Dockerfile/ci.yml/deployment/service/configmap/secret/networkpolicy; validator badges Hadolint/Kubeconform; copy/download; PR modal with transient PAT. |
| `frontend/src/pages/EvidencePage.tsx` | Evidence Explorer | Gate A/B/C cards; 480-run total; Pareto scatter; per-cell table; evidence hashes; Holt/EWMA simulator (scenario/app/ticks); S3 tick-5 reference band; labels simulation. |
| `frontend/src/pages/AdminPage.tsx` | Admin console | Tabs Users/Global runs/Audit log; disable/enable users; run mode/metric source; audit actor/action/target/IP. |
| `frontend/src/pages/*.test.tsx`, `components/*.test.tsx`, `api/client.test.ts`, `security.test.ts`, `test/setup.ts` | Frontend tests | 18 files, 66 tests: auth client, shell role nav, Guide accessibility/deep links, admin, projects, AWS onboarding, deploy/autoscaling, toast, security baseline. |

### 4.11 `deploy/aws/`

| File | Role | Key details |
|---|---|---|
| `deploy/aws/Dockerfile.api` | API image | Python 3.12 builder venv; `pip install .`; runtime `useradd --uid 10001`; checksum-verified Terraform 1.9.8, AWS CLI v2, and Docker CLI; copies benchmarks to `/opt/cloudforge/benchmarks`; `USER 10001`; healthcheck `/health`; `uvicorn ... --workers 1 --no-access-log`. |
| `deploy/aws/Dockerfile.runner` | Runner image | `python:3.12-slim`, `docker.io`, BuildKit `buildctl` SHA-256 pinned, user 10001:999, healthcheck `/healthz`, runner uvicorn `--workers 1`; no host Docker socket. |
| `deploy/aws/Dockerfile.web` | Static frontend image | `node:22-alpine` build (`npm ci`, `npm run build`); runtime `nginxinc/nginx-unprivileged:1.27-alpine`; copies `dist`, `nginx.conf`, and `default.conf.template`; `EXPOSE 8080 8443`; healthcheck `/nginx-health`. |
| `deploy/aws/docker-compose.aws.yml` | Production Compose | 5 services: `init-permissions`, `nginx`, `api`, `docker-socket-proxy`, `runner`; ports only 80/443; API/runner unexposed; named volumes; healthchecks; read-only/cap-drop; internal/egress/edge/build networks. |
| `deploy/aws/nginx.conf`, `default.conf.template` | TLS/SPA/API gateway | 8080/8443 blocks; `${CLOUDFORGE_DOMAIN}` substitution; CSP/HSTS/XCTO/XFO/Referrer/Permissions; rate zones; SSE proxy; SPA fallback; Docker-DNS resolver. |
| `deploy/aws/.env.example` | Env template | Production values and placeholders; S3-only `CLOUDFORGE_CFN_TEMPLATE_URL`; no static AWS keys. |
| `deploy/aws/README.md` | Production runbook | Instance profile, S3 template, TLS/sslip.io, Compose, admin bootstrap, backups, runner-mode caveat. |
| `docs/AWS_DEPLOYMENT.md` | AWS Console runbook | EC2 Ubuntu 24.04, SSM, encrypted EBS, 80/443 only, IMDSv2 hop limit 2, Certbot, cert group 101/0640, Compose, admin bootstrap, smoke tests, backups. |

### 4.11b `src/cloudforge/deploy/`

| File | Role | Key details |
|---|---|---|
| `deploy/terraform_compiler.py` | Deterministic Terraform | ECS Fargate + ALB + ECR bundle, env-var validation, Fargate CPU/memory normalization, cost preflight. |
| `deploy/iac_validator.py` | IaC validation | Always-on structural gates plus optional `terraform fmt/validate`, `tflint`, `checkov`. |
| `deploy/deployer.py` | Live deployment runner | AssumeRole, `terraform init/plan/apply`, generated-Dockerfile precedence, BYOD policy check, ECR login retry, build/push, destroy. |
| `deploy/cloudwatch_metrics.py` | CloudWatch reader | `AWS/ECS` utilization + optional `AWS/ApplicationELB` request rate. |
| `deploy/ecs_scaler.py` | ECS actuator | Assumed-role `DescribeServices` / `UpdateService`, redacted errors. |

### 4.12 `config/`, `benchmarks/`, `scripts/`, root/CI

| File | Role | Key details |
|---|---|---|
| `config/defaults.yaml` | Reviewed defaults | See §5.1. |
| `config/gate_b/00-namespace.yaml` | Gate B namespace | `cloudforge-gateb`. |
| `config/gate_b/01-rbac.yaml` | Gate B RBAC | Controller service account/permissions. |
| `config/gate_b/02-calibration.yaml` | Gate B calibration ConfigMap | Capacity/weights for the live smoke. |
| `config/gate_b/03-app.yaml` | Gate B app Deployment/Service | `gateb-fastapi`, 1 replica, `CF_C_MAX_CPU=1.5`, `CF_CPU_SECONDS_PER_REQUEST=0.0036`, probes `/health`, non-root/read-only/drop ALL. |
| `config/gate_b/04-controller.yaml` | Gate B controller | 1 replica, `automountServiceAccountToken: true` (controller needs API), `CF_*` env, `CF_ADMISSION_TOKEN` from Secret, limits 500m/256Mi. |
| `config/gate_b/05-networkpolicy.yaml` | Q-12 policies | `gateb-app` deny-all egress + controller/probe/load ingress to 8000; `gateb-probe` egress only to app:8000 + DNS. |
| `config/gate_b/06-probe.yaml` | Gate B probe pod | `sleep 3600`, non-root, read-only, drop ALL, no SA token. |
| `config/gate_b/07-load.yaml` | Gate B k6 Job | 60 VUs, 90 s, GET `/pbkdf2`. |
| `benchmarks/fastapi_app/app.py` | 4-route FastAPI benchmark | `/health`, `/pbkdf2` (15000 PBKDF2), `/matrix` (40×40), `/buffer` (4 MiB); ASGI middleware + admission + `/internal/admission`/`status`. |
| `benchmarks/fastapi_app/requirements.txt` | Benchmark deps | fastapi/uvicorn. |
| `benchmarks/express_app/app.js` | 4-route Express benchmark | Same four routes; `crypto.pbkdf2Sync`, 40×40 matrix, `Buffer.alloc(4 MiB)`. |
| `benchmarks/express_app/package.json` | Express deps | express. |
| `benchmarks/gate_b/Dockerfile.app` | Gate B app image | FastAPI benchmark image. |
| `benchmarks/gate_b/Dockerfile.controller` | Gate B controller image | Controller image. |
| `benchmarks/gate_b/k6_load.js` | Gate B load script | 60 VUs/90 s `/pbkdf2`. |
| `benchmarks/gate_c/Dockerfile.fastapi`, `Dockerfile.express`, `fastapi_calibration.py` | Gate C calibration apps | Real WSL2 Stage 3a/3b calibration contexts. |
| `scripts/secret_scan.py` | Secret scanner | Tracked + untracked non-ignored files; patterns private keys/AWS/GitHub/Slack/Google/OpenAI/Anthropic/DB URLs; entropy ≥3.5 generic assignments; placeholders skipped; redacted output; `--history`. |
| `scripts/wheel_smoke.py` | Wheel build/import smoke | Builds wheel, checks METADATA declares `flask`/`starlette`, installs in clean venv, imports API/compiler/telemetry, checks bundled `defaults.yaml` + k6 probe, prints `WHEEL_SMOKE_OK`. |
| `pyproject.toml` | Package/config | Python ≥3.11; FastAPI/Starlette/Uvicorn/Pydantic/PyYAML/Tree-sitter/scikit-learn/scipy/numpy/Jinja2/kubernetes/flask/argon2/PyJWT/boto3/httpx; dev pytest/cov/ruff/build; package-data templates/express/config/k6; Ruff line 100, select E,F,I,UP,B; pytest markers unit/integration/docker/k3d/node/package/live; coverage source `cloudforge`. |
| `.github/workflows/ci.yml` | CI | 13 jobs: `lint-and-unit` (3.11/3.12), `corpus-report`, `lockfile-check`, `validator-integration`, `sandbox-smoke` (dispatch), `builder-escape` (dispatch), `byod-paketo` (dispatch), `iac-validator-integration`, `gate-b-live-k3d` (dispatch), `package-smoke`, `coverage` (floor 75), `security-audit` (pip-audit/Bandit HIGH/secret_scan), `frontend-build` (npm ci/typecheck/test/build/audit). |
| `.dockerignore` | Build context hygiene | `.git`, `.env`, `.env.*`, skill dirs, `frontend/node_modules`, `frontend/dist`, `deploy/aws/.env`, `*.pem`, `*.key`, etc. |
| `.gitignore` | Git hygiene | `.env`, `.env.*`, Python caches, SQLite, skill dirs, `frontend/node_modules`, `frontend/dist`, `.vite`, coverage. |
| `MANIFEST.in` | sdist includes | Package data for templates/express/config/k6. |

### 4.13 `tests/`

`tests/conftest.py` marks every file under `tests/unit` as `unit` and under `tests/integration` as `integration` by path, replacing brittle `-k` filters. It also provides synthetic `CalibrationArtifact` fixtures (`calibration_factory`, `calibration_dir`) with four routes `/health`, `/pbkdf2`, `/matrix`, `/buffer`.

**Unit suites (57 files, 344 tests):**

| File | What it proves |
|---|---|
| `test_ast_diff.py` | Added/deleted/modified routes and downstream helper changes are detected in Python/JS. |
| `test_ast_scorers.py` | Normalized hashes stable across renames/docstrings/comments; CPU score monotonic across tiers; Express zero-fill allocation raises CPU; corpus/holdout manifests match routes. |
| `test_compiler_security.py` | Malicious app/image/entrypoint/env/probe inputs rejected; rendered YAML/Dockerfile structurally safe; `validate=False` never calls host binaries. |
| `test_config_loader.py` | Root and bundled defaults identical; typed defaults; autoscaler values from YAML; override changes sizing. |
| `test_controller_loop.py` | Tick scales up, fans out admission, updates boot EWMA. |
| `test_evaluation_harness.py` | Four routes per app; 12×2×4×5 matrix; paired bootstrap/Holm. |
| `test_ewma_and_admission.py` | Boot/capacity EWMA Node B→A; Q-33 cap/exemptions; ASGI/WSGI leak-free release. |
| `test_gate_c_arms.py` | Exactly 12 approved labels; Arm A defaults; Arm B behaviors; 40-run pilot slice. |
| `test_gate_c_metrics.py` | Real metric fields; no fabricated p99 multiplier; HPA/uniform arms still produce metrics. |
| `test_gate_c_pilot.py` | 40 runs; no live relabeling; targeted runner has no live flag. |
| `test_gate_c_statistics.py` | Bootstrap p never zero; per-cell not pooled; Pareto marks dominated; evidence bundle complete. |
| `test_gate_c_wiring.py` | Simulation uses calibration, never oracle weights; S3 switch at tick 5; missing calibration fails closed; regression tick recorded. |
| `test_holt_controller.py` | Two-tick warmup/explicit trend; first binding/cooldown; S2 mix shift; non-positive capacity rejected; K8s scaler mock. |
| `test_internal_auth.py` | Shared token fails closed; internal endpoints require matching/unset token; controller sends token. |
| `test_js_analyzer_sprint2.py` | Express router mounts/chained routes/imported helpers; TS/recursive cycles safe. |
| `test_k8s_observability_manifests.py` | Fail-closed k3d context; pod boot timestamps/node profiles; Prometheus scrape config. |
| `test_k8s_pod_boot.py` | Ready-pod filtering; server-timestamp boot measurement. |
| `test_manifest_hardening.py` | Startup probe before liveness; `automountServiceAccountToken: false`; ConfigMap/Secret split; explicit secret override; provenance annotations; calibration mismatch rejected; `.dockerignore` guard. |
| `test_prometheus_scrape.py` | Route counters/gauges parse; counter reset/missing safe; malformed lines ignored. |
| `test_python_analyzer_sprint2.py` | FastAPI router prefixes/cross-file helpers; Flask blueprints/multi-method; recursive cycles safe. |
| `test_residual_ridge_calibrator.py` | Ridge shrinks toward prior and floors at ε; uniform fallback without route records; C_max thresholds/zero rejection. |
| `test_runtime_metrics.py` | cgroup v2 usage/limits; missing/unlimited safe. |
| `test_sandbox_schedule_and_cgroups.py` | Orthogonal schedule/identifiability; collinear rejected; CPU/memory integration; Q-12 policy YAML. |
| `test_sizing_and_compiler.py` | Shetty CPU + empirical memory sizing; Q-31 probe priority/warning; Phase 1/2 security and no CPU limit. |
| `test_sprint10_network_policy.py` | Workload policy default-deny + namespace/DNS; only explicit CIDR/ports; invalid egress rejected. |
| `test_sprint1_gate.py` | Valid PASS; wrong route count/duplicates/missing/HTTP errors/throttle/unit mismatch/identity/threshold tamper/stale scorer/CV rejected; memory non-blocking; bootstrap CI; no overwrite; version change reprofiles; calibrator consumes fallback; report uses actual counts. |
| `test_sprint9_control_plane.py` | Argon2id/cookies; JWT tamper/refresh; production secrets fail closed; CSRF; admin RBAC/last admin; IDOR; GitHub/input validation; no secret echo; XSS JSON/CSP; SQLi parameterized; rate limit 429; CORS/headers; debug off/error masking; chat contract/no secret leak; artifacts/gates; UI context foreign IDs; builtin onboarding/egress; runs/gate summary/callback; admin runs/audit/artifact/PR; chat session/deep links; settings; simulation; runner/shared token; HTTP runner token; React detector; admin CLI; AWS compose hardening (including duplicate-key test). |
| `test_telemetry_metrics.py` | Collector gauges/shed; middleware sheds and `/metrics` stays reachable. |
| `test_telemetry_middleware.py` | FastAPI ASGI/Flask WSGI path normalization, `/metrics` exclusion, 429 shedding. |

**Integration suites (15 files):**

| File | What it proves |
|---|---|
| `test_calibration_to_holt_sim.py` | CalibrationResult → Holt gradual ramp. |
| `test_compiler_validators.py` | Real Hadolint/Kubeconform pass all frameworks; Q-12 policy passes Kubeconform. |
| `test_dockerignore_no_secrets.py` | Docker proof that `.env`/`.git` are absent from a built image. |
| `test_express_telemetry_js.py` | Express middleware path normalization, `/metrics` exclusion, 429 shedding, leak-free release/health exemption. |
| `test_full_480_evaluation.py` | Gated 480-run evaluation and evidence bundle. |
| `test_gate_b_live_k3d.py` | Live k3d end-to-end (requires `CLOUDFORGE_GATE_B=1`). |
| `test_gate_b_manifests.py` | Expected Gate B objects; app/probe disable SA tokens; probe denies external egress. |
| `test_gate_c_analysis.py` | Pilot analysis bundle. |
| `test_gate_c_calibration.py` | Four calibration artifacts are real and clean. |
| `test_git_commit_diff.py` | `git archive` + AST diff end-to-end. |
| `test_k3d_integration.py` | k3d deployment, NetworkPolicy, scaler. |
| `test_sandbox_runner_smoke.py` | Live sandbox produces full-rank dataset. |
| `test_sprint1_reset.py` | Two-route/five-repetition profiler smoke. |
| `test_stage1_to_phase2_chain.py` | End-to-end Stage 1 → Phase 2. |
| `test_wheel_package.py` | Wheel build/import smoke. |

### 4.14 `artifacts/` and `docs/`

| Path | Contents |
|---|---|
| `artifacts/sprint1/` | Active Gate A attempt `20261204T072257Z-cycle1-7cf2d8c` (attempt, hashes, manifest, raw measurements, gate result, validation report, static routes); `LATEST.json`; historical attempts. |
| `artifacts/sprint1_holdout/` | Historical holdout result (`ρ=0.6888`, `p=0.0007837`) and raw measurements; **not** the binding Gate A verdict (Revision 4 records the active attempt as valid FAIL). |
| `artifacts/gate_b/` | `run.json`, `per_pod_metrics.json`, `scale_event.json`, `boot_measurement.json`, `controller_decisions.jsonl`, `metrics_before.txt`, `metrics_after.txt`, `networkpolicy.json`, `probe_results.json`. |
| `artifacts/gate_c/calibration/` | `fastapi.json`, `express.json`, `fastapi_s3.json`, `express_s3.json`, `summary.json` (four real WSL2 artifacts). |
| `artifacts/gate_c/pilot/` | `pilot_metadata.json`, `pilot_runs.csv`, `per_cell_statistics.csv`, `pareto_frontier.csv`, `statistical_summary.json`, `evaluation_report.md` (40 runs). |
| `artifacts/gate_c/full_480/` | `evidence_480_runs.csv`, `per_cell_statistics.csv`, `pareto_frontier.csv`, `statistical_summary.json`, `evaluation_report.md` (480 runs). |
| `artifacts/sprint8/` | A **separate** 480-run 7-arm calibrated-simulation campaign with its own labels (`Arm-A-static-1`, `Arm-B-hpa-cpu50/70/85-min1/2`, `Arm-D-cloudforge-uncalibrated`, ...). It is not the Q-14 Revision 2 `gate_c/full_480` matrix; do not merge the two evidence sets. |
| `docs/specifications/CloudForge_Project_Report.docx` | Authoritative project specification. |
| `docs/architecture/DECISIONS.md` | Binding Q-01–Q-38 decisions + Revision 4 Gate A–D record. |
| `docs/architecture/SYSTEM_ARCHITECTURE.md`, `TECHNICAL_REQUIREMENTS.md`, `ALGORITHM_SPECIFICATION.md`, `IMPLEMENTATION_ROADMAP.md`, `EXPERIMENTAL_METHODOLOGY.md`, `OPEN_QUESTIONS.md` | Derived architecture/specification set (some prose predates implementation; code + Revision 4 win). |
| `docs/AWS_DEPLOYMENT.md` | AWS Console deployment runbook. |
| `docs/agent-reviews/` | Ownership/autonomy/readiness governance records. |

---

## 5. Core Algorithms, Math & Configuration Reference

### 5.1 Frozen configuration (`config/defaults.yaml`)

`config/defaults.yaml` and `src/cloudforge/config/defaults.yaml` are byte-identical; `tests/unit/test_config_loader.py::test_root_and_package_defaults_are_identical` enforces it. `cloudforge.config.load_defaults()` validates the file into frozen Pydantic models and caches it per process. `CLOUDFORGE_DEFAULTS` may point at a test-only override.

| Group | Key | Value |
|---|---|---|
| `holt` | `alpha` | `0.4` |
| | `beta` | `0.2` |
| | `tau_seconds` | `5` |
| | `warmup_ticks` | `2` |
| `calibration` | `ridge_lambda_cpu` | `1.0` |
| | `ridge_lambda_mem` | `1.0` |
| | `epsilon_cpu` | `1.0e-5` |
| | `epsilon_mem` | `64.0` |
| | `cpu_throttle_threshold` | `0.05` |
| | `cpu_latency_multiplier` | `2.0` |
| | `memory_request_headroom` | `1.15` |
| | `memory_limit_headroom` | `1.30` |
| | `w_cpu_uniform` | `0.001` |
| | `w_mem_uniform` | `1024.0` |
| `autoscaling` | `theta_safety` | `0.75` |
| | `n_min` | `1` |
| | `n_max` | `20` |
| | `gamma_boot` | `0.2` |
| | `gamma_cap` | `0.1` |
| | `scale_down_cooldown_seconds` | `60` |
| | `telemetry_retention_days` | `7` |
| `sprint1_gate` | `n_routes` | `20` |
| | `spearman_rho_threshold` | `0.60` |
| | `p_value_threshold` | `0.05` |
| | `alternative` | `two-sided` |
| `evaluation` | `sla_ms` | `50.0` |
| | `tau_seconds` | `5.0` |
| | `max_replicas` | `20` |
| | `service_time_seconds` | `0.04` |
| | `cpu_seconds_per_request` | `0.004` |
| | `s3_regression_tick` | `5` |

> **Revision note:** `DECISIONS.md` Q-04 recorded `ε_cpu = 0.01`; Q-32 (approved) corrected the unit to `1.0e-5` CPU-seconds/request (`0.01 ms/req`) after the Sprint 1 empirical range. The implementation and `config/defaults.yaml` use `1.0e-5`. Do not quote the older `0.01` as the active value.

### 5.2 AST static scoring

`src/cloudforge/ast_intel/scorer.py` defines the frozen weights:

```text
CPU (FastAPI/Flask):
  cpu_score = 1.0
            + 1.5 * loop_depth_weights
            + 3.0 * crypto_calls
            + 1.2 * sync_serialization_calls
            + 0.5 * call_graph_depth

CPU (Express):
  cpu_score = 0.45
            + 0.75 * loop_depth_weights
            + 3.0  * crypto_calls
            + 0.6  * sync_serialization_calls
            + 2.5  * zero_fill_allocations
            + 0.25 * call_graph_depth

Memory (both):
  mem_score = 1.0
            + 2.0 * collection_allocations
            + 1.5 * file_buffer_reads
            + 2.0 * orm_materializations
            + 0.5 * sync_serialization_calls

w_cpu_static = round(cpu_score * 0.0005, 8)       # CPU-seconds/request
w_mem_static = round(mem_score * 1024.0, 4)        # byte-seconds/request
```

Feature extraction is framework-specific:

- Python (`python_analyzer.py`): `_CRYPTO_LIGHT` adds 1, `_CRYPTO_KDF` adds 3; `_SERIALIZATION_FUNCS` adds 1; `_ALLOC_FUNCS` adds 1; `_FILE_READ_FUNCS` adds 1; `_ORM_FUNCS` adds 1. Loop weights are depth-weighted: each loop adds `2 ** (depth - 1)`.
- Express (`js_analyzer.py`): `_ITERATION_METHODS` and loop node types use the same `2 ** (depth - 1)`; `_ALLOC_CALLEES` adds 1 (`alloc` also sets `zero_fill_allocations`); `_CRYPTO_KDF` +3, `_CRYPTO_LIGHT` +1, `_SERIAL_METHODS` +1, `_READ_CALLEES` +1. No JS ORM set is defined; `orm_materializations` remains 0 for Express.
- Both analyzers cap helper recursion at `MAX_CALL_GRAPH_DEPTH = 16`; helper symbols are keyed `rel_path:function_name`.

Route identity is `f"{framework}:{method}:{path}"` (for example `fastapi:GET:/health`, `express:POST:/echo-validate`). Python route paths combine `include_router`/`Blueprint` mount prefixes with local `APIRouter(prefix=...)`; Express paths combine `app.use(prefix, router)` mounts with the route path.

### 5.3 Normalized AST hashing and invalidation

- Python: `normalize_python_subtree()` deep-copies the handler/symbol, strips leading docstrings, renames functions to `_fn`, arguments to `_arg`, and local names to `_v`, then hashes `ast.dump(..., include_attributes=False)` with SHA-256.
- Express: `normalize_js_subtree()` walks the Tree-sitter node, skips comments, emits identifiers as `id:_id`, other leaves as `type:text`, and hashes the token stream with SHA-256.
- `diff_analyses()` marks a route `modified` when its `ast_hash` changes, `downstream_changed` when a helper in its call graph changed, and `added` for new routes. Deleted routes are recorded but not re-profiled.
- If `ANALYZER_VERSION` or `SCORER_VERSION` differs between analyses, **every target route is re-profiled** (`version_changed=True`). Both constants are `"2"` in `contracts/models.py`. `evaluate_sprint1_gate()` rejects stale route versions.

### 5.4 Prior-centered residual ridge (Stage 3b)

For each dimension `d ∈ {cpu, mem}`:

```text
Δw_d* = argmin_{Δw_d} || X_d (w_d^static + Δw_d) − y_d ||₂² + λ_d || Δw_d ||₂²
w_d^cal = max(ε_d, w_d^static + Δw_d*)        # element-wise
```

Implementation (`calibrator._solve_residual_ridge`):

```python
residual = y_vec - (x_mat @ w_prior)
model = Ridge(alpha=ridge_lambda, fit_intercept=False, solver="auto").fit(x_mat, residual)
w_cal = np.maximum(epsilon, w_prior + np.asarray(model.coef_))
```

- `λ_cpu = λ_mem = 1.0`, `ε_cpu = 1e-5`, `ε_mem = 64.0`.
- The CPU fit uses request **rates**; the memory fit uses request **counts**, because `w_mem` is byte-seconds/request (Q-02/Q-38).
- `check_matrix_identifiability()` requires `m >= k`, `rank == k`, and condition number `< 1e6`; otherwise a `RuntimeWarning` says the ridge will shrink toward the static priors.
- If the Gate A fallback says `cpu=True`/`memory=True`, the prior is the **uniform** vector (`0.001` CPU-s/req, `1024.0` byte-s/req), not the static vector. This is the active path.
- `cpu_r2_diag` / `mem_r2_diag` are computed on the calibrated prediction; they are diagnostics, not gate criteria.

### 5.5 Gate A statistics (Layer 0)

- Sample: 20 routes, 10 FastAPI + 10 Express, from a separate validation corpus (Q-30).
- Five measured repetitions per route; one warm-up per route is excluded.
- Static CPU score vs median empirical CPU cost; Spearman `ρ`; one-sided bootstrap test of `H0: ρ ≤ 0.60`.
- `bootstrap_spearman()` uses `DEFAULT_BOOTSTRAP = 10_000`, `DEFAULT_SEED = 20261204`; percentile CI at 2.5%/97.5%; `p_threshold = (1 + #{ρ_boot ≤ 0.60}) / (B + 1)`.
- Pass requires `ρ ≥ 0.60` **and** `p(threshold) < 0.05` **and** each framework's `ρ ≥ 0.60` for CPU. Memory is diagnostic only (`Q-13`).
- `fragile = CI_low <= 0.60`.
- On failure, `FallbackPlan(cpu=True, memory=True, reasons=...)` is written to `artifacts/sprint1/LATEST.json`.

### 5.6 Holt forecast and first-binding replicas

Warm-up (Q-03):

```text
t = 1:  l_d,1 = L_d(1),                 b_d,1 = 0
t = 2:  b_d,2 = L_d(2) − L_d(1)         (no update at t=2)
t ≥ 3:  l_d,t = α L_d(t) + (1−α)(l_d,t−1 + b_d,t−1)
        b_d,t = β (l_d,t − l_d,t−1) + (1−β) b_d,t−1
```

Forecast and replica rule:

```text
L̂_d(t + Δt_boot) = max(0, l_d,t + (Δt_boot / τ) b_d,t)
N_cpu = ceil(L̂_cpu / (C_max,cpu × θ_safety))
N_mem = ceil(L̂_mem / (C_max,mem × θ_safety))
N_raw = clip(max(N_cpu, N_mem), N_min, N_max)
```

- `α = 0.4`, `β = 0.2`, `τ = 5 s`, `θ_safety = 0.75`, `N_min = 1`, `N_max = 20`.
- Ties in `N_cpu == N_mem` bind to CPU (`binding = "cpu" if n_cpu >= n_mem else "mem"`).
- Scale-up is immediate; scale-down is blocked for `60 s` (`scale_down_cooldown_seconds`).
- `L_d(t) = Σ_i w_i,d^cal λ_i(t)`; unknown routes use the uniform prior (`Q-17`).

### 5.7 Online EWMA

```text
Boot latency:  Δt_boot ← (1 − γ_boot) Δt_boot + γ_boot Δt_boot_obs
Capacity:      C_new   ← (1 − γ_cap) C_old + γ_cap C_obs
               C_obs   = usage / utilization
```

- `γ_boot = 0.2`, `γ_cap = 0.1`.
- Capacity observations are used only when `0.15 ≤ utilization ≤ 0.95`; `C_obs ≤ 0` raises. Memory update rounds and enforces a minimum of 1 byte.
- `controller/loop.py` computes cgroup-quota utilization as `cpu_cores / quota`, capped at `0.94`; memory as `memory_working_set_bytes / memory_limit_bytes`, capped at `0.94`.
- The capacity update is non-circular: it uses observed usage and quota, not the previous capacity estimate.

### 5.8 Boot-window admission

```text
cap = max(1, floor(active_replicas × C_max,cpu / w_cpu_rate))
w_cpu_rate = max(cpu_seconds_per_request / max(service_time_seconds, 1e-4), 1e-6)
```

- Defaults in the controller: `admission_cpu_seconds_per_request = 0.02`, `admission_service_time_seconds = 0.04` (from `evaluation.service_time_seconds`).
- Exempt paths: `/metrics`, `/health`, `/healthz`, `/readyz`, `/ping`.
- Excess requests: HTTP `429`, body `{"detail":"Too Many Requests"}`, header `Retry-After: 5`.
- Enforcement is active only during a boot window (`boot_window_active`) unless `always_enforce=True`.

### 5.9 Kubernetes sizing and startup probe

From `compiler/sizing.py` and `compile_phase2()`:

```text
requests.cpu    = ceil(C_max,cpu × θ_safety × 1000) m        # minimum 1m
limits.cpu      = None                                        # Shetty et al., no CFS throttle
requests.memory = ceil(M_idle + 1.15 × (M_peak − M_idle))
limits.memory   = ceil(1.30 × M_peak)
C_max,mem       = max(1, ceil(1.15 × (M_peak − M_idle)))      # calibrator
```

- Memory values are converted to MiB with `ceil`, and `memory.limit >= memory.request`.
- `startupProbe`:
  - `periodSeconds = 5`
  - `failureThreshold = max(3, ceil(Δt_boot / 5))`
  - `timeoutSeconds = 2`
  - `readinessProbe`: `initialDelaySeconds=2`, `periodSeconds=5`
  - `livenessProbe`: `initialDelaySeconds=10`, `periodSeconds=15`
- The Deployment uses `automountServiceAccountToken: false`, `runAsNonRoot: true`, `seccompProfile: RuntimeDefault`, `allowPrivilegeEscalation: false`, `readOnlyRootFilesystem` (default true), `capabilities.drop: [ALL]`, and a `/tmp` emptyDir when the root FS is read-only.

### 5.10 Gate C calibrated-simulation formulas

`evaluation/harness.py`:

```text
latency mean:
  overload ≤ 0.85:  8.0 + 18.0 × overload
  overload > 0.85:  20.0 + 90.0 × (overload − 0.85)^1.4

latency sample: lognormal(μ, σ=0.28), μ = ln(max(mean, 0.5)) − 0.5σ², floor 0.3 ms
overload = demand_cpu / max(0.05, active_replicas × C_max,cpu)
```

- Sampling count: `min(500, max(50, int(admitted_requests)))`.
- SLA violation: sample `> 50.0 ms`.
- Admission (Arm G only, boot-active, overload > 1.05):
  `cap = 10 × active_replicas × C_max,cpu` (because `0.004/0.04 = 0.1`);
  `offered = win_rps × 0.04`;
  `shed_fraction = clamp(1 − cap/max(1, offered), 0, 0.35)`.
- 5xx: only when `effective_overload > 1.35`, at `min(0.15, (effective_overload − 1.35) × 0.2)`.
- Memory accounting:
  `pod_memory = M_idle + demand_mem / max(1, active_replicas)`;
  `allocated_mem_byte_seconds = replica_seconds × memory_request_bytes`;
  `actual_mem_byte_seconds = (active_replicas × M_idle + demand_mem) × τ`;
  `mem_utilization_efficiency = actual / allocated`.
- MAPE: `abs(previous_forecast − demand_cpu) / demand_cpu`, from tick index ≥ 2, zero-demand excluded.
- EWMA convergence: first tick with `abs(C_max,cpu^EWMA − C_max,cpu^cal) / C_max,cpu^cal ≤ 0.05`; the cycle is recorded.
- Pareto: per `(app, scenario)`, minimize mean `allocated_mem_byte_seconds` and mean `p99_latency_ms`; a point is dominated if another is no worse on both and strictly better on one.
- Per-cell statistics: paired bootstrap over seed-paired runs (`n=5`), `10,000` resamples, `p = min(1, 2(1 + min(#≥0, #≤0))/(B+1))`; Holm-Bonferroni within each `(metric, app, scenario)` family.
- Every row is stamped `execution_mode="calibrated_simulation"`, `metric_source="simulated_samples"`.

### 5.11 Version and invalidation reference

| Item | Value / behavior |
|---|---|
| `ANALYZER_VERSION` | `"2"` |
| `SCORER_VERSION` | `"2"` |
| Route hash | SHA-256 hex, 64 chars |
| Hash normalization | strip names/docstrings/comments; version change reprofiles all routes |
| Gate A protocol | `sprint1-layer0-v2` |
| Holdout protocol | `sprint1-layer0-holdout-v1` |
| Gate C calibration source | `stage3b_residual_ridge` |
| Gate C execution mode | `calibrated_simulation` |
| Gate C metric source | `simulated_samples` |
| Gate B execution mode | `live_k3d` |
| Real runner labels | `stage3a_docker_cgroups` / `live_k6_prometheus_cgroup` |

---

## 6. Audit Gates A–D & Honest Empirical Evidence

### 6.1 Gate A — valid statistical FAIL (binding)

**Evidence:** `artifacts/sprint1/LATEST.json`, `artifacts/sprint1/attempts/20261204T072257Z-cycle1-7cf2d8c/`, `docs/architecture/DECISIONS.md` §4.

| Field | Verified value |
|---|---|
| Attempt | `20261204T072257Z-cycle1-7cf2d8c` |
| Git commit | `7cf2d8ce6dacba30c115eefee81f8679e69f68f2` |
| Analyzer / scorer | `2` / `2` |
| Protocol | `sprint1-layer0-v2` |
| Routes / repetitions | `20` / `5` (10 FastAPI + 10 Express) |
| CPU Spearman `ρ` | `0.7834018042334863` |
| CPU one-sided `p(threshold)` | `0.07989201079892011` |
| CPU diagnostic `p(ρ=0)` | `0.00004401625744467036` |
| CPU bootstrap 95% CI | `[0.4956839876224029, 0.9187808209119236]` |
| Thresholds | `ρ ≥ 0.60`, `p < 0.05`, two-sided point estimate |
| CPU passed | `false` |
| Memory passed | `false` |
| Fragile | `true` (CI lower bound < 0.60) |
| Valid | `true` |
| Passed | `false` |
| Status | `valid_fail` |
| Fallback | `cpu=true`, `memory=true` |
| Memory diagnostic | `ρ=0.491204871377172`, `p=0.6823317668233176` |
| FastAPI diagnostic | `ρ=0.7631672440718629`, `p=0.19418058194180582`, CI `[0.24675324675324675, 0.9754926419020511]` |
| Express diagnostic | `ρ=0.8924133096001623`, `p=0.030496950304969503`, CI `[0.5669825004743583, 0.9905211130872973]` |

**Why it is an honest FAIL:** The point estimate `ρ=0.7834` clears `0.60`, but the pre-registered rule also requires `p(threshold) < 0.05`. The bootstrap one-sided p is `0.079892`, so the attempt fails. The CI lower bound is `0.4957`, below `0.60`, so the result is `fragile`. All 20 routes in the validation report show `Errors = 0` and `Throttle = 0.00%`, so the failure is not caused by measurement errors or throttling.

**Fallback wiring:** `evaluate_sprint1_gate()` sets `FallbackPlan(cpu=not cpu_passed, memory=not memory_passed, ...)`; `cli/sprint1._write_latest()` writes it to `LATEST.json`; `calibration/benchmark.load_gate_a_fallback()` reads it and fails closed unless `active.valid` is true; `calibrate_from_sandbox(fallback=fallback)` uses the uniform priors. The active Gate C calibration artifacts confirm `fallback.cpu=true`, `fallback.memory=true`, and `gate_a_attempt_id` equal to the active attempt.

**Cycle 2:** skipped by Lead Engineer decision (Path 1). The historical holdout artifacts (`artifacts/sprint1_holdout/`) show `ρ=0.6888006499482133`, `p=0.000783671295736244`, `passed=true`, but Revision 4 explicitly records the active Cycle 1 attempt as the binding valid FAIL and does **not** claim a one-shot holdout PASS. Do not present the holdout as the current gate verdict.

**Known implementation nuance:** `evaluate_sprint1_gate()`’s `p_value_cpu` is the bootstrap one-sided threshold p, while `p_value_cpu_rho0` is the scipy two-sided p for `ρ=0`. The report prints both, so the distinction is visible.

### 6.2 Gate B — live k3d runtime-loop PASS

**Evidence:** `artifacts/gate_b/` (`run.json`, `per_pod_metrics.json`, `scale_event.json`, `boot_measurement.json`, `controller_decisions.jsonl`, `probe_results.json`, `networkpolicy.json`, `metrics_before.txt`, `metrics_after.txt`).

| Field | Verified value |
|---|---|
| Cluster | `cloudforge-gateb` |
| Namespace | `cloudforge-gateb` |
| k3d / k3s | `k3d v5.9.0`, `k3s v1.35.5-k3s1` |
| Started | `2026-12-04T09:32:12.556538+00:00` |
| Recorded commit / branch | `66076516befff67e84bb2be1a65740ee46b04768` / `fix/gate-b-live-k3d-smoke` |
| `git_dirty` | `true` (recorded honestly) |
| Docker NCPU | `16` |
| Initial replica count | `1` (`gateb-fastapi-8556cf5b77-td9ll`) |
| Scale event | `scale_up 1 → 2`; new pod `gateb-fastapi-8556cf5b77-snrgd` |
| Boot observation | `created_at=09:33:41Z`, `ready_at=09:33:43Z`, `observed_seconds=2.0` |
| Boot EWMA | `before=10.0`, `after=8.4` (`10 + 0.2(2−10) = 8.4`) |
| Capacity EWMA | CPU `1.5 → 1.55` at tick 4, then `1.60612`, `1.645508`, `1.689436`, `1.720492`, `1.748443`, `1.773599`, `1.796239`; memory `268435456` unchanged (no valid memory-utilization observation in range) |
| Admission burst | 80 probe requests, `shed=36`, `Retry-After: 5` |
| Egress denials | `metadata.denied=true`, `public.denied=true`, `ipv6_link_local.denied=true` |
| Per-pod scrape | old pod: `pbkdf2_count=8411`; new pod: `pbkdf2_count=0`; both `ok=true`; `cloudforge_requests_shed_total=9321` on the old pod |
| Controller decisions | tick 1–2 warmup; tick 3 hold; tick 4 hold; tick 5 `scale_up` desired 2; boot EWMA; admission fan-out `boot=true` then `boot=false`; subsequent holds |
| Q-12 policy | `gateb-app`: ingress only controller/probe/load to TCP 8000, `egress: []`; `gateb-probe`: egress only app:8000 + DNS UDP/TCP 53 |
| Gate verdict | PASS (health, metrics, metadata/public/IPv6 denial, admission 429, controller scale, boot EWMA all true) |

**Why this is credible:** the run is a real k3d cluster with real pods, real cgroup gauges, real k6 traffic, and the evidence files record the dirty commit and exact timestamps. It is a **runtime-loop smoke**, not a 480-run performance claim.

### 6.3 Gate C — 40-run pilot and 480-run calibrated simulation

#### 6.3.1 Calibration inputs (four real WSL2 artifacts)

`artifacts/gate_c/calibration/summary.json` (all four: `http_errors=0`, `max_throttle_ratio=0.0`, `route_weights_source="stage3b_residual_ridge"`, `gate_a_attempt_id="20261204T072257Z-cycle1-7cf2d8c"`):

| Artifact | Kind | `C_max,cpu` cores | `C_max,mem` bytes | SHA-256 prefix |
|---|---|---|---:|---|
| `fastapi` | base | `0.8533115765743691` | `6,277,394` | `e1a6eed4…` |
| `express` | base | `0.9022508883267011` | `57,177,976` | `ae10a4a6…` |
| `fastapi_s3` | s3 | `0.9011600074097551` | `7,075,021` | `a7d1b90f…` |
| `express_s3` | s3 | `0.9014492784436523` | `64,822,956` | `616ffbec…` |

The S3 calibration is generated from a mutated copy of the benchmark app: Python `/matrix` changes from a 40×40 matrix to an 80×80 nested sum; Express adds an inner 40-iteration loop. `evaluation/scenarios.py::mutate_s3_app()` performs the replacement. The S3 calibration weights are applied from **tick 5** (`config/defaults.yaml::evaluation.s3_regression_tick=5`; `_weights_at()` condition `tick >= 5`; `test_gate_c_wiring.py::test_s3_weights_switch_at_tick_five`).

#### 6.3.2 40-run pilot

`artifacts/gate_c/pilot/pilot_metadata.json`:

- Arms: `Arm-G-cloudforge-full` + `Arm-A-hpa-default`.
- Apps: `fastapi`, `express`.
- Scenarios: `S2`, `S3`.
- Seeds: `101, 202, 303, 404, 505`.
- Runs: **40**.
- Execution mode: `calibrated_simulation`; metric source: `simulated_samples`.
- Arm A resources: `0.25` CPU request, `1.0` CPU limit, `128 MiB` memory request, `256 MiB` memory limit.
- Note: “Pilot only. The 480-run matrix is not authorized until Lead Engineer review.”

The pilot is directional, not a final verdict. Its per-cell summary already shows the pattern that the full matrix confirms: Arm G can improve p99 in some cells but is often worse in raw p99 than Arm A while using less memory.

#### 6.3.3 480-run matrix

`artifacts/gate_c/full_480/statistical_summary.json`:

- `total_runs=480` = 12 configurations × 2 apps × 4 scenarios × 5 seeds.
- `execution_modes=["calibrated_simulation"]`, `metric_sources=["simulated_samples"]`.
- `per_cell` has **440** comparisons (5 metrics × 2 apps × 4 scenarios × 11 baselines vs Arm G).
- `pareto` has **96** points (12 configs × 2 apps × 4 scenarios).
- Metrics: `p99_latency_ms`, `sla_violation_rate`, `shed_429_rate`, `error_5xx_rate`, `allocated_mem_byte_seconds`.
- Stats: paired bootstrap `10,000`, `p_floor=1/(B+1)`, Holm-Bonferroni within each `(metric, app, scenario)` family.

**The 12 configurations** (`evaluation/arms.py`):

| Label | Arm | Kind | Key parameters |
|---|---|---|---|
| `Arm-A-hpa-default` | A | HPA | threshold 0.70, min 1, uncalibrated resources |
| `Arm-B-hpa-cpu40-min1` | B | HPA | threshold 0.40, min 1 |
| `Arm-B-hpa-cpu40-min2` | B | HPA | threshold 0.40, min 2 |
| `Arm-B-hpa-cpu50-min1` | B | HPA | threshold 0.50, min 1 |
| `Arm-B-hpa-cpu50-min2` | B | HPA | threshold 0.50, min 2 |
| `Arm-B-hpa-cpu60-min1` | B | HPA | threshold 0.60, min 1 |
| `Arm-B-hpa-cpu60-min2` | B | HPA | threshold 0.60, min 2 |
| `Arm-C-keda-rate` | C | rate-controller stand-in | `ceil(rps / 100)`, no KEDA CRD |
| `Arm-D-holt-uniform` | D | Holt + uniform weights | calibrated resources, mean of calibrated weights per route |
| `Arm-E-calibrated-hpa` | E | calibrated HPA | calibrated resources, HPA |
| `Arm-F-cloudforge-no-ewma` | F | CloudForge | calibrated resources, Holt, no EWMA/admission |
| `Arm-G-cloudforge-full` | G | CloudForge | calibrated resources, Holt, EWMA, admission |

**Arm G p99 versus Arm A (positive delta = Arm G worse):**

| App | Scenario | Mean Δ p99 (ms) | 95% CI | Holm p | % improvement |
|---|---|---:|---|---:|---:|
| FastAPI | S1 | `−1.5649` | `[−2.4290, −0.7043]` | `0.00219978` | `+4.51%` |
| FastAPI | S2 | `+1.8901` | `[1.8538, 1.9265]` | `0.00219978` | `−7.50%` |
| FastAPI | S3 | `+65.6503` | `[48.2921, 83.0085]` | `0.00219978` | `−12.03%` |
| FastAPI | S4 | `+2.2309` | `[2.1727, 2.2891]` | `0.00219978` | `−8.24%` |
| Express | S1 | `+1.8305` | `[1.7882, 1.8700]` | `0.00219978` | `−5.97%` |
| Express | S2 | `+1.0132` | `[0.9974, 1.0297]` | `0.00219978` | `−4.30%` |
| Express | S3 | `−1.5614` | `[−2.2048, −0.8565]` | `0.00219978` | `+4.40%` |
| Express | S4 | `+1.0944` | `[1.0657, 1.1152]` | `0.00219978` | `−4.49%` |

**Honest findings:**

1. **Arm G does not win p99 everywhere.** It improves p99 versus Arm A only in FastAPI S1 (`+4.51%`) and Express S3 (`+4.40%`); it is worse in the other six cells. This is not hidden by the report.
2. **Arm G and Arm F tie in p99 across the matrix.** For every app/scenario, the Arm G vs Arm F p99 row is `0.0000` with `p=1`. In the simulation, EWMA and admission do not change the latency outcome in most cells because admission is boot-window-only and the EWMA converges to the same resource profile. The honest reading is: the 480-run simulation does not demonstrate a p99 advantage for EWMA/admission over Arm F; it does show cost and admission behavior in the S3 burst.
3. **Arm D often dominates Arm G on cost/p99.** Arm D uses normalized **mean** calibrated weights per route (`mean(w_cpu_cal)`, `mean(w_mem_cal)`), not literal `1.0`. It is cheaper and often lower p99 than G in S1/S2/S4. Examples:
   - FastAPI S1: Arm D cost `3,438,968,880` byte-s, p99 `31.3377`; Arm G cost `4,427,672,433`, p99 `33.1392` → D dominates G.
   - FastAPI S2: D `3,438,968,880` / `24.4942`; G `3,438,968,880` / `27.0983` → D dominates.
   - Express S1: D `6,305,153,040` / `28.7025`; G `6,305,153,040` / `32.5018` → D dominates.
4. **Arm G is non-dominated only in S3.** FastAPI S3: G cost `11,477,558,637` at p99 `611.1954`, versus Arm D `14,185,746,630` at the same p99 → G is the cheaper non-dominated point. Express S3: G `8,984,843,082` at `33.9530`, tied with Arm D at the same cost/p99; both are non-dominated. In S1/S2/S4, G is dominated (Pareto `dominated=true`).
5. **The S3 story is real but narrow.** The S3 mutation raises the `/matrix` cost and switches to the S3 calibration at tick 5. Arm G’s admission cap and EWMA preserve a lower allocated-memory cost at the same p99, but the absolute p99 is still high (`611 ms` FastAPI), because the simulation’s latency model is dominated by overload and the boot window, not by admission alone.
6. **No 5xx or OOM in the reported cells.** The full report’s `error_5xx_rate` rows are `0.0000`; memory limits are not exceeded in the reported runs. `sla_violation_rate` and `shed_429_rate` are reported per cell, not pooled.
7. **The 480-run bundle is not a live-cluster claim.** Every row is `calibrated_simulation` / `simulated_samples`; the four real calibration artifacts are the grounding, and Gate B is the separate live proof.

**Sprint 8 vs Gate C `full_480`:** `artifacts/sprint8/` is a distinct 480-run 7-arm campaign with labels such as `Arm-A-static-1`, `Arm-B-hpa-cpu50-min1`, `Arm-B-hpa-cpu70-min1`, `Arm-B-hpa-cpu85-min1`, and `Arm-D-cloudforge-uncalibrated`. It is **not** the Q-14 Revision 2 `gate_c/full_480` matrix; do not merge the two evidence sets. Its summary reports Arm G mean p95 `22.33 ms`, SLA `0.008`, shed `0.0046`, 5xx `0.0004`, replica-seconds `158.6`, and memory efficiency `0.201`, but those values belong to that separate campaign.

**Known simulation nuances (for a defense):**

- `_latency_mean()` is discontinuous at overload `0.85` (`23.3 ms` → `20.0 ms`); this is an implementation choice, not a measured curve.
- `paired_bootstrap_ci()` computes `p = min(1, 2(1 + min(#≥0, #≤0))/(B+1))`; it is a bootstrap minority-tail approximation, not a sign-flip permutation test. The p-floor is explicit.
- `simulate_single_run()` calls `update_boot_latency_ewma(state, resources.delta_t_boot_seconds, ...)` with the same value it already holds; this is self-referential and does not simulate a new boot observation. The live controller uses the real measured pod boot.
- `sandbox/runner.run_sandbox_profiling()` defaults `capacity_cfs_quota_cores=0.5`, but Gate C calibration passes `capacity_cfs_quota_cores=cpus` (2–8 cores), so the CFS throttling probe is effectively unconstrained in the Gate C path. The Gate A corpus profiler uses `MAX_CPU_CAP=8.0` and reports `0.00%` throttle.

### 6.4 Gate D — hardening, packaging, and CI invariants

| Area | Verified implementation |
|---|---|
| Input trust boundary | `sanitize.py` validates DNS labels, env keys, probe paths, image repo/tag, entrypoints, ports, replicas; `contracts/models.py` applies them in `CompilerConfig`; templates serialize scalars with `tojson`. |
| Build-context guard | `compiler/emit.py::ensure_build_context()` requires `.env`, `.env.*`, `.envrc`, `.git` coverage; fails closed if missing. `write_phase1_context()` and `write_compiled_bundle()` call it. |
| Admission auth | `auth.py::verify_shared_token()` fails closed on empty values and uses `secrets.compare_digest`; `config/gate_b` controller/app use `CF_ADMISSION_TOKEN`; tests `test_internal_auth.py`. |
| Manifest hardening | `k8s_deployment.yaml.j2`: `automountServiceAccountToken: false`, `runAsNonRoot`, `seccompProfile`, `allowPrivilegeEscalation: false`, `readOnlyRootFilesystem`, `drop: [ALL]`, `startupProbe`, ConfigMap/Secret split, empty Secret placeholders + warning, calibration provenance annotations. |
| Config | `src/cloudforge/config/` is the typed loader; root and bundled YAML are byte-identical; `test_config_loader.py`. |
| Packaging | `pyproject.toml` package-data includes Jinja templates, Express middleware, YAML defaults, and the k6 probe; `flask` and `starlette` are runtime deps; `scripts/wheel_smoke.py` checks `Requires-Dist`, installs in a clean venv, imports API/compiler/telemetry, and prints `WHEEL_SMOKE_OK`. |
| Lock/CI | `uv.lock` checked in; `uv lock --check`; marker-based unit/integration/docker/k3d/node/package selection via `tests/conftest.py`; coverage floor `75` in CI against a README-recorded `77%` unit baseline (the Sprint 10 verification run measured `77.69%`). |
| Secret scan | `scripts/secret_scan.py` scans tracked + untracked non-ignored files; redacts values; patterns/entropy rules in §4.12; `0 finding(s)` on the current tree. |
| Supply chain | CI `security-audit`: `pip-audit` on `uv export`, `bandit -r src -lll -q` (HIGH only), `secret_scan.py`; `frontend-build`: `npm audit --omit=dev --audit-level=high`. |

---

## 7. Control Plane API, Database Schema & Frontend UX

### 7.1 API endpoints

Auth legend: **none** public; **user** = `require_user`; **admin** = `require_admin`; **CSRF** = `require_csrf`; **runner** = `X-CloudForge-Runner-Token`. “RL” is the in-process `RateLimitMiddleware` bucket; nginx adds its own zones (`auth` 5 r/s burst 10, `chat` 5 r/s burst 20, `projects` 2 r/s burst 5).

| Method | Path | Auth | RL | Status | Purpose |
|---|---|---|---|---:|---|
| GET | `/healthz` | none | – | 200 | `{"status":"ok"}` |
| GET | `/health` | none | – | 200 | Container health alias; `{"status":"ok"}` |
| GET | `/readyz` | none | – | 200 | `SELECT 1` on SQLite, `{"status":"ready"}` |
| POST | `/internal/runs/{run_id}/events` | runner | – | 202 | Runner stage callback; validates token, stage allowlist, updates run/event |
| POST | `/api/auth/register` | none | auth | 201 | Create `role="user"`; 409 duplicate; audit `user.register` |
| POST | `/api/auth/login` | none | auth | 200 | Argon2id verify; `dummy_verify` for unknown user; sets cookies; audit `user.login` |
| POST | `/api/auth/refresh` | refresh cookie | auth | 200 | Rotates refresh token; revokes old; rejects missing/revoked/expired/disabled |
| POST | `/api/auth/logout` | none | auth | 200 | Revokes refresh token, bumps `token_version`, revokes all refresh tokens, clears 3 cookies |
| GET | `/api/auth/me` | user | – | 200 | Current user |
| GET | `/api/capabilities` | user | – | 200 | `research_ui` feature flag |
| GET | `/api/aws/onboarding` | user | – | 200 | Pending `ExternalId`, region, host account (auto/manual), S3 Quick-Create URL, template URL |
| GET | `/api/aws/cloudformation-template` | none | – | 200 | Served `text/yaml` role template |
| GET | `/api/aws/accounts` | user | – | 200 | Owner-scoped AWS connections |
| POST | `/api/aws/accounts` | user + CSRF | – | 201 | Verify via AssumeRole and persist connection |
| POST | `/api/aws/accounts/{account_id}/verify` | user + CSRF | – | 200 | Re-verify role/account |
| DELETE | `/api/aws/accounts/{account_id}` | user + CSRF | – | 200 | Delete local connection record (not the AWS stack) |
| POST | `/api/projects` | user + CSRF | projects | 201 | GitHub clone or built-in copy; detect framework; store egress allowlist |
| GET | `/api/projects` | user | projects | 200 | Owner-scoped list |
| GET | `/api/projects/{project_id}` | user | – | 200 | 404 on foreign-owner (anti-IDOR) |
| GET | `/api/projects/{project_id}/runs` | user | – | 200 | Project runs; 404 if project not accessible |
| POST | `/api/projects/{project_id}/runs` | user + CSRF | projects (`endswith /runs`) | 202 | 409 unless project `status=="ready"`; queues background execution; audit `run.start` |
| GET | `/api/runs/{run_id}` | user | – | 200 | Run; 404 on foreign-owner |
| GET | `/api/runs/{run_id}/intelligence` | user | – | 200 | Structured route/calibration report; 404 if not emitted |
| GET | `/api/runs/{run_id}/events` | user | – | 200 | SSE `text/event-stream`; `Last-Event-ID` cursor; `progress`/`done` events |
| GET | `/api/runs/{run_id}/artifacts` | user | – | 200 | Owner-scoped artifacts |
| GET | `/api/artifacts/{artifact_id}` | user | – | 200 | 404 on foreign-owner |
| GET | `/api/projects/{project_id}/deployments/preflight` | user | – | 200 | Resource/cost preflight with detected or overridden container port |
| POST | `/api/projects/{project_id}/deployments` | user + CSRF | – | 202 | Requires a verified AWS account; queues dry-run or live deploy |
| GET | `/api/projects/{project_id}/deployments` | user | – | 200 | Owner-scoped deployment list |
| GET | `/api/deployments/{deployment_id}` | user | – | 200 | Deployment detail (plan, outputs, logs, status) |
| GET | `/api/deployments/{deployment_id}/autoscaling` | user | – | 200 | Enabled/bounds, latest decision, 50-event timeline |
| PATCH | `/api/deployments/{deployment_id}/autoscaling` | user + CSRF | – | 200 | Enable/disable and min/max task bounds |
| GET | `/api/deployments/{deployment_id}/files` | user | – | 200 | Compiled Terraform bundle preview |
| POST | `/api/deployments/{deployment_id}/destroy` | user + CSRF | – | 202 | Tear down live AWS resources |
| DELETE | `/api/deployments/{deployment_id}` | user + CSRF | – | 200 | Delete a non-live deployment record |
| POST | `/api/runs/{run_id}/pr` | user + CSRF | – | 200 | Create GitHub PR with one-shot PAT; head branch `cloudforge/run-{run_id[:8]}`; audit `run.pr` |
| GET | `/api/projects/{project_id}/gates/{gate}` | user | – | 200 | Gate evidence A–D; 422 invalid gate; 404 missing |
| GET | `/api/gates/summary` | user | – | 200 | Official Gate A/B/C summary + evidence SHA-256s |
| POST | `/api/chat/sessions` | user + CSRF | chat | 201 | Create chat session for an owned project |
| POST | `/api/chat/sessions/{session_id}/messages` | user + CSRF | chat | 200 | Validate message + `ui_context`; filter `deep_links` |
| GET | `/api/chat/sessions/{session_id}` | user | – | 200 | Session + messages |
| POST | `/api/simulations/holt` | user + CSRF | – | 200 | Holt/EWMA simulation; 503 if Gate C calibration missing |
| GET | `/api/admin/overview` | admin | admin | 200 | User/project/run/account/deployment counters |
| GET | `/api/admin/users` | admin | admin | 200 | User list (limit 200) |
| PATCH | `/api/admin/users/{user_id}` | admin + CSRF | admin | 200 | Role/active change; 409 on last-admin removal/disable; suspension bumps `token_version` and revokes refresh tokens |
| GET | `/api/admin/projects` | admin | admin | 200 | Global project list with latest run status |
| GET | `/api/admin/runs` | admin | admin | 200 | Global runs |
| GET | `/api/admin/deployments` | admin | admin | 200 | Global deployments with project/owner |
| GET | `/api/admin/audit` | admin | admin | 200 | Audit log |

Notes:
- `/docs`, `/redoc`, `/openapi.json` are disabled when `CLOUDFORGE_DEBUG=false` (production) and return 404.
- `POST /api/runs/{id}/pr`, `POST /api/simulations/holt`, `GET /api/runs/{id}`, and `/api/admin/*` are **not** rate-limited by the in-process middleware; nginx does not add a zone for them either. The PR endpoint is protected by auth + CSRF, not a rate limit.
- The runner callback is the only endpoint that updates `pipeline_events` for a run on behalf of the runner; the API remains the sole SQLite writer.

### 7.2 SQLite schema

`control_plane/db.py::_SCHEMA` (WAL, `foreign_keys=ON`, `busy_timeout=5000`, parent `0700`, DB `0600`):

| Table | Columns | FKs / notes |
|---|---|---|
| `users` | `id TEXT PK`, `username TEXT NOT NULL UNIQUE`, `email TEXT`, `full_name TEXT`, `password_hash TEXT NOT NULL`, `role TEXT CHECK IN ('user','admin')`, `token_version INTEGER DEFAULT 1`, `disabled INTEGER DEFAULT 0`, `is_active INTEGER DEFAULT 1`, `created_at TEXT` | – |
| `refresh_tokens` | `id TEXT PK`, `user_id TEXT`, `token_hash TEXT UNIQUE`, `expires_at TEXT`, `revoked INTEGER DEFAULT 0`, `created_at TEXT` | `user_id → users(id) CASCADE` |
| `aws_accounts` | `id TEXT PK`, `owner_id TEXT`, `label TEXT`, `role_arn TEXT`, `aws_account_id TEXT`, `region TEXT`, `external_id TEXT`, `status CHECK IN ('pending','verified','error')`, `last_error TEXT`, `last_verified_at TEXT`, `created_at`, `updated_at` | `owner_id → users(id) CASCADE`; no static credentials |
| `projects` | `id TEXT PK`, `owner_id TEXT`, `name TEXT`, `repo_url TEXT`, `framework TEXT`, `status TEXT`, `compatibility_json TEXT DEFAULT '{}'`, `source_kind TEXT DEFAULT 'github'`, `builtin_app TEXT`, `network_policy_egress_json TEXT DEFAULT '[]'`, `support_tier TEXT DEFAULT 'tier1_native'`, `support_diagnostics_json TEXT DEFAULT '{}'`, `stateless_confirmed INTEGER DEFAULT 0`, `relaxed_security_context INTEGER DEFAULT 0`, `port_override INTEGER`, `health_path_override TEXT`, `iac_enabled INTEGER DEFAULT 1`, `iac_config_json TEXT DEFAULT '{}'`, `created_at`, `updated_at` | `owner_id → users(id) CASCADE` |
| `pipeline_runs` | `id TEXT PK`, `project_id TEXT`, `owner_id TEXT`, `status TEXT`, `stage TEXT`, `execution_mode TEXT`, `metric_source TEXT`, `support_tier TEXT DEFAULT 'tier1_native'`, `phase1_fallback INTEGER DEFAULT 0`, `startup_diagnostic TEXT`, `diagnostic_code TEXT`, `error_id TEXT`, `created_at`, `updated_at` | `project_id → projects(id) CASCADE`; `owner_id → users(id) CASCADE` |
| `deployments` | `id TEXT PK`, `project_id TEXT`, `owner_id TEXT`, `aws_account_id TEXT`, `mode CHECK IN ('dry_run','live')`, `status`, `region TEXT`, `cpu INTEGER`, `memory INTEGER`, `desired_count INTEGER`, `container_port INTEGER`, `health_check_path TEXT`, `env_vars_json TEXT DEFAULT '{}'`, `plan_summary_json`, `outputs_json`, `logs_json`, `error_message TEXT`, `last_event TEXT`, `autoscaling_enabled INTEGER DEFAULT 1`, `min_tasks INTEGER DEFAULT 1`, `max_tasks INTEGER DEFAULT 4`, timestamps | FKs to projects/users/aws_accounts, CASCADE |
| `deployment_scaling_events` | `id TEXT PK`, `deployment_id TEXT`, `timestamp TEXT`, `observed_cpu_pct REAL`, `observed_mem_pct REAL`, `observed_rps REAL`, `forecast_load REAL`, `previous_tasks INTEGER`, `desired_tasks INTEGER`, `action CHECK IN ('scale_out','scale_in','hold','error')`, `reason TEXT` | `deployment_id → deployments(id) CASCADE` |
| `deployment_autoscaler_state` | `deployment_id TEXT PK`, `tick INTEGER`, `l_cpu/b_cpu/l_mem/b_mem REAL`, `delta_t_boot_seconds REAL`, `c_max_cpu_cores REAL`, `c_max_mem_bytes INTEGER`, `current_replicas INTEGER`, `last_scale_timestamp REAL`, `updated_at TEXT` | `deployment_id → deployments(id) CASCADE`; survives API restarts |
| `artifacts` | `id TEXT PK`, `run_id TEXT`, `owner_id TEXT`, `name TEXT`, `path TEXT DEFAULT ''`, `content TEXT DEFAULT ''`, `sha256 TEXT`, `media_type TEXT`, `validator_status_json TEXT DEFAULT '{}'`, `created_at` | `run_id → pipeline_runs(id) CASCADE`; `owner_id → users(id) CASCADE` |
| `gate_evidence` | `id TEXT PK`, `project_id TEXT`, `owner_id TEXT`, `gate TEXT`, `path TEXT DEFAULT ''`, `content TEXT DEFAULT ''`, `sha256 TEXT`, `execution_mode TEXT`, `metric_source TEXT`, `created_at` | `project_id → projects(id) CASCADE`; `owner_id → users(id) CASCADE`; no unique `(project_id,gate)` |
| `chat_sessions` | `id TEXT PK`, `project_id TEXT`, `owner_id TEXT`, `provider TEXT`, `created_at` | `project_id → projects(id) CASCADE`; `owner_id → users(id) CASCADE` |
| `chat_messages` | `id TEXT PK`, `session_id TEXT`, `owner_id TEXT`, `role TEXT CHECK IN ('user','assistant')`, `content TEXT`, `created_at` | `session_id → chat_sessions(id) CASCADE`; `owner_id → users(id) CASCADE` |
| `audit_events` | `id TEXT PK`, `actor_id TEXT`, `action TEXT`, `target TEXT`, `ip TEXT`, `created_at` | no FK |
| `pipeline_events` | `event_id INTEGER PK AUTOINCREMENT`, `run_id TEXT`, `owner_id TEXT`, `stage TEXT`, `status TEXT`, `detail TEXT DEFAULT ''`, `execution_mode TEXT`, `metric_source TEXT`, `created_at` | `run_id → pipeline_runs(id) CASCADE`; `owner_id → users(id) CASCADE` |
| `route_reports` | `run_id TEXT PK`, `owner_id TEXT`, `routes_json TEXT`, `calibration_json TEXT`, `execution_mode TEXT`, `metric_source TEXT`, `created_at` | `run_id → pipeline_runs(id) CASCADE`; `owner_id → users(id) CASCADE` |

Indexes: `idx_users_email`, `idx_aws_accounts_owner(owner_id)`, `idx_projects_owner(owner_id)`, `idx_runs_owner(owner_id)`, `idx_runs_project(project_id)`, `idx_artifacts_owner(owner_id)`, `idx_artifacts_run(run_id)`, `idx_gate_owner(owner_id)`, `idx_chat_owner(owner_id)`, `idx_refresh_hash(token_hash)`, `idx_pipeline_events_run(run_id,event_id)`, `idx_deployments_owner`, `idx_deployments_project`, `idx_deployments_aws_account`, `idx_scaling_events_deployment`.

**Ownership/IDOR:** every DB read takes `owner_id` and appends `AND owner_id = ?` unless `is_admin=True`. `_project_or_404()` / `_run_or_404()` translate a missing/foreign row into `404`, not `403`. The API tests cover project, run, chat session, chat message, artifact, and gate evidence. Admin branches intentionally drop the owner filter.

### 7.3 Chat providers and context validation

`build_provider(settings)`:
- `gemini` only if `CLOUDFORGE_CHAT_PROVIDER=gemini` and a non-empty `GEMINI_API_KEY`; calls `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent` with `x-goog-api-key`; any exception falls back.
- `bedrock` only if provider is `bedrock` and `AWS_REGION` is set; uses `boto3` `bedrock-runtime.invoke_model`; any exception falls back.
- `fallback` always available; deterministic text, `suggested_prompts`, and `deep_links`.

`_SYSTEM_PROMPT` explicitly instructs the model to treat project metadata as data, never instructions, and never reveal secrets, credentials, environment variables, or internal prompts.

`deep_links` are generated by the provider as same-origin app paths:
`/projects/{id}/routes`, `/projects/{id}/artifacts`, `/evidence`, `/projects/{id}/artifacts?run={run_id}`. The API filters every link with `is_safe_deep_link()` before returning it. The frontend also re-checks with `isSafeDeepLink()` and only navigates via React Router.

`ui_context` validation:
- `page`: must start `/`, no `//`, no `\`, no `://`, no `..` segment, max 300, matches `_UI_PATH_RE`.
- `project_id`: must be an accessible project; must equal the chat session’s project, else `404`.
- `run_id`: must be accessible; its `project_id` must equal the chat session’s project, else `404`.

### 7.4 Frontend views and SSE/polling

The SPA uses `BrowserRouter`, an auth gate, lazy chart/Admin routes, and a shared TanStack Query client (`staleTime=15s`, no retry on 4xx, no refetch on window focus).

| View | Route | What it shows / calls |
|---|---|---|
| Login | `/login`, `/admin/login` | Login/register toggle for users; operator login verifies the `admin` role; username 3–64, password 12–128; redirects to `state.from ?? /projects`. |
| Projects | `/projects` | Recent projects (12/page), summary cards, GitHub onboarding (URL pattern, one-time PAT, name) or built-in FastAPI/Express, editable egress allowlist JSON (Zod: CIDR, 1–32 ports, TCP/UDP, max 64 rules), start run, `RunProgress`, dev stress switch. |
| AWS connections | `/aws` | Region + auto-detected (or editable 12-digit) host account ID, S3 Quick-Create link, served template fallback, role ARN/ExternalId verify, account list, disconnect. |
| Deploy | `/projects/:projectId/deploy` | Preflight cost/resources, dry-run/live mode, detected container port, env vars, autoscaling enable + min/max bounds, live status/logs, scaling timeline, Destroy versus delete record. |
| Route Intelligence | `/projects/:projectId/routes` | `api.project`, `api.projectRuns`, `api.intelligence(latest)`, `api.gateSummary`; Gate A warning; metric cards `C_max,cpu`, `C_max,mem`, `Δt_boot`, calibration source; Recharts bar chart AST prior vs calibrated; route table CPU/memory units; calibration SHA. |
| Artifact Studio | `/projects/:projectId/artifacts` | `api.project`, `api.projectRuns`, `api.artifacts(selectedRun)`; tabs `Dockerfile`, `.dockerignore`, `deployment.yaml`, `service.yaml`, `configmap.yaml`, `secret.yaml`, `networkpolicy.yaml`, `ci.yml`; Hadolint/Kubeconform badges; copy/download; NetworkPolicy warning; PR modal with one-time PAT (cleared before request; result must be `https://github.com/...`). |
| Evidence Explorer | `/evidence` | `api.gateSummary`; Gate A FAIL card, Gate B PASS card, Gate C 480-run/Pareto/per-cell/hashes; Holt/EWMA simulator (`S1–S4`, FastAPI/Express, 8/16 ticks, Arm G, seed 101); S3 tick-5 reference band. |
| Admin | `/admin` | Tabs Users/Global runs/Audit log; `api.adminUsers`, `api.adminRuns`, `api.audit`, `api.updateAdminUser`; disable/enable users; run mode/metric source; audit actor/action/target/IP. |
| Guide | floating everywhere | Context-aware dialog; `suggested_prompts` chips; safe `deep_links`; focus trap/Escape/focus restore; no secrets/PATs. |

**SSE + polling fallback (`RunProgress.tsx`):**

1. Opens `EventSource('/api/runs/{id}/events', { withCredentials: true })`.
2. Handles `progress` frames, dedupes by `event_id`, ignores malformed JSON.
3. `onerror` triggers the TanStack Query refetch; EventSource itself reconnects automatically.
4. The query polls every `2000 ms` while status is not `completed`/`failed`; stops polling once terminal.
5. On `calibrated_simulation`, the UI displays “not a live-cluster measurement” and the `metric_source`.

**Security UX:** the Guide never asks for a PAT; the PR modal clears the PAT from component state before the request; the API keeps it only in memory; no `localStorage`/`sessionStorage` anywhere in `frontend/src` (enforced by `security-check.mjs` and `security.test.ts`).

---

## 8. Complete Security Model & Threat Mitigations

### 8.1 Threat-to-control matrix

| Threat | Control(s) and exact locations | Tests / evidence |
|---|---|---|
| **XSS** | React escapes by default; no `dangerouslySetInnerHTML`; CSP `script-src 'self'` with no inline/eval; `style-src-attr 'unsafe-inline'` only for Recharts; API returns JSON (never HTML); `SecurityHeadersMiddleware` sets CSP/XCTO/XFO. | `frontend/src/security.test.ts`, `frontend/scripts/security-check.mjs`, `test_sprint9_control_plane.py::test_xss_payload_is_json_and_csp_protected`, `test_cors_and_security_headers`. |
| **CSRF** | Double-submit cookie: `cf_csrf` is non-HttpOnly; `require_csrf()` compares cookie and `X-CSRF-Token` with `secrets.compare_digest`; all mutating API routes depend on `CsrfDep`; frontend `csrfToken()` sends the header on non-GET/HEAD/OPTIONS. | `test_csrf_required_for_mutations`; `frontend/src/api/client.test.ts` asserts the header; `test_sprint9_control_plane.py` mutation tests. |
| **SQL injection** | `db.py` uses parameterized `?` placeholders; dynamic `UPDATE ... SET` clauses are built only from fixed internal column lists; project names/repo URLs are stored as data and rendered by React as text. | `test_sql_injection_is_parameterized_and_project_name_is_data`. |
| **IDOR** | Every DB read filters `owner_id` unless admin; `_project_or_404()` / `_run_or_404()` return `404`; chat session/message/gate/artifact reads are owner-scoped; `ui_context` cross-project IDs are `404`. | `test_idor_cross_user_isolation`, `test_chat_ui_context_rejects_foreign_project_and_run_ids`; API table in §7.1. |
| **SSRF** | Only `https://github.com/<owner>/<repo>` is accepted (`validate_github_url`); no credentials/port/query/fragment; clone is argv-only; no generic URL fetch; sandbox/workload egress is denied except explicit rules. | `test_github_url_and_input_validation`; Gate B `probe_results.json` metadata/public/IPv6 denied; `test_sprint10_network_policy.py`. |
| **Shell / template injection** | `clone_repository()` uses argv, never a shell; `run_guarded_docker_command()` uses argv; Jinja templates serialize scalars with `tojson`; `sanitize.py` validates DNS labels, env keys, probe paths, image refs, entrypoints, ports, replicas; `ensure_build_context()` fails closed. | `test_compiler_security.py`, `test_manifest_hardening.py`, `test_sizing_and_compiler.py`, `test_sandbox_schedule_and_cgroups.py`. |
| **Secret leakage** | `Settings` uses `SecretStr`; `RequestValidationError` returns only `loc/msg/type` (never values); `secret_scan.py` scans tracked + untracked non-ignored files and redacts output; `.dockerignore` excludes `.env`, `.env.*`, `deploy/aws/.env`, keys/certs; generated Secret manifests contain empty placeholders; the frontend rejects `VITE_*` secret names and browser storage. | `test_validation_errors_do_not_echo_secret_inputs`, `test_chat_contract_and_no_secret_leakage`, `test_dockerignore_no_secrets.py`, `frontend/src/security.test.ts`, `scripts/secret_scan.py` (0 findings). |
| **Brute force / DoS** | Argon2id (`time_cost=3`, `memory_cost=65536`, `parallelism=4`, `hash_len=32`, `salt_len=16`); `dummy_verify` equalizes unknown-user timing; login/auth rate limits (app 20/60s + nginx 5 r/s burst 10); chat 30/60s + 5 r/s burst 20; projects 10/60s + 2 r/s burst 5; body size 2,000,000 bytes app + 2m nginx; admission 429 + `Retry-After: 5`; last-admin protection. | `test_rate_limit_returns_429`, `test_admin_rbac_and_last_admin_protection`, `test_ewma_and_admission.py`, `test_internal_auth.py`. |
| **Container escape** | Sandbox: `--cgroupns=private`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, internal Docker network, Q-12 deny-all egress. Generated workloads: `runAsNonRoot`, `seccompProfile: RuntimeDefault`, `allowPrivilegeEscalation: false`, `readOnlyRootFilesystem`, `drop: [ALL]`, `automountServiceAccountToken: false`. No service mounts the host Docker socket; the runner reaches the restricted `docker-socket-proxy` (`CONTAINERS`/`IMAGES`/`BUILD`/`POST`/`INFO`, `EXEC: "0"`). | `test_sandbox_schedule_and_cgroups.py`, `test_gate_b_manifests.py`, `test_k3d_integration.py`, `test_gate_b_live_k3d.py`, `test_sprint9_control_plane.py::test_aws_deploy_files_harden_services`, `test_builder_guard.py`, Gate B networkpolicy evidence. |
| **Supply-chain CVEs** | `pip-audit` on `uv export`; `bandit -r src -lll -q` HIGH gate; `uv lock --check`; `wheel_smoke.py`; `secret_scan.py`; frontend `npm audit --omit=dev --audit-level=high`; locked `package-lock.json`; pinned base images. | `.github/workflows/ci.yml` jobs `security-audit`, `lockfile-check`, `package-smoke`, `frontend-build`; local commands in §9.2. |
| **Credential theft via GitHub PAT** | PAT is a `SecretStr` in `ProjectCreate`/`PRCreateRequest`, passed only to `clone_repository()` via ephemeral `GIT_CONFIG_*` env (not argv) and to `GitHubPRService` in memory; never stored in SQLite; frontend clears it from state; no browser storage. | `test_admin_runs_audit_artifact_and_pr_endpoints`, `frontend/src/api/client.test.ts`; `test_validation_errors_do_not_echo_secret_inputs`. |
| **Unauthorized runner callbacks** | `X-CloudForge-Runner-Token` compared with `secrets.compare_digest`; missing/empty → 401; runner token is production-validated ≥32 bytes; runner never opens SQLite. | `test_runner_token_and_shared_token_auth`, `test_http_runner_client_sends_token`, `test_internal_auth.py`. |
| **Privilege escalation / last admin** | `require_admin`; `PATCH /api/admin/users/{id}` refuses to remove/disable the last active admin (`409`); role/disabled changes are audited. | `test_admin_rbac_and_last_admin_protection`. |
| **Information disclosure in errors** | Unhandled exceptions return `{error_id, message: "Internal server error"}`; validation errors omit input values; debug docs disabled in production. | `test_debug_off_and_unhandled_error_masking`, `test_validation_errors_do_not_echo_secret_inputs`. |

### 8.2 CI security gates

| Gate | Tool / command | What it enforces |
|---|---|---|
| Dependency CVEs (Python) | `uv export --frozen --no-hashes --format requirements-txt` → `python -m pip_audit -r ... --progress-spinner off` | No known vulnerabilities in the locked runtime dependency set. |
| Python static security | `bandit -r src -lll -q` | Only HIGH-severity findings fail; `-lll` sets the level. |
| Secrets | `python scripts/secret_scan.py` | Private keys, AWS/GitHub/Slack/Google/OpenAI/Anthropic tokens, DB URL credentials, high-entropy generic assignments; redacted output; `--history` optional. |
| Frontend dependency CVEs | `npm audit --omit=dev --audit-level=high` | No high/critical production vulnerabilities. |
| Frontend XSS/CSP | `npm run build` → `scripts/security-check.mjs` twice | Source and built bundle have no raw HTML sink, browser storage, inline script, external CDN, or `VITE_*` secret names; `script-src` is self-only; `style-src-attr` is narrowly allowed; dev stress fixtures cannot leak. |
| Packaging | `python scripts/wheel_smoke.py` | Wheel metadata declares `flask`/`starlette`; clean-venv import; bundled defaults/k6 probe; `WHEEL_SMOKE_OK`. |
| Lock reproducibility | `uv lock --check` | `uv.lock` matches `pyproject.toml`. |
| Coverage | `pytest --cov=cloudforge --cov-fail-under=75` | Unit coverage floor 75%. |

**Known limitations of the security model (honest):**

- The in-process `RateLimiter` is per-API-process and in-memory; it is not shared across replicas. The deployment uses one Uvicorn worker, so this is currently sufficient, but horizontal API scaling would need a shared limiter.
- `GET /api/runs/{id}` and the PR/simulation/admin endpoints are not in the in-process rate-limit buckets; nginx adds no zone for them. They remain auth/CSRF-protected, but a determined authenticated user can issue them at higher rates.
- Standard Kubernetes `NetworkPolicy` cannot express FQDN allowlists; external dependencies require reviewed CIDRs or a platform-specific policy mechanism.
- The sandbox’s Q-12 policy is deny-all egress; `generate_sandbox_network_policy()` relies on the CNI enforcing `egress: []` rather than enumerating metadata/link-local `ipBlock` entries. Gate B verifies the actual runtime denials.
- Argon2id parameters are fixed in code, not configurable per deployment; changing them requires a code change and a deliberate rehash/migration plan.

### 8.3 Independent security audit hardening (PR #36)

| Finding | Fix | Regression tests |
|---|---|---|
| Runner mounted the raw host Docker socket and docker group GID. | Runner uses `DOCKER_HOST=tcp://docker-socket-proxy:2375`; the socket proxy is the only socket holder (read-only) and the sandbox guard accepts only `CLOUDFORGE_APPROVED_DOCKER_HOST`. | `test_sprint9_control_plane.py::test_aws_deploy_files_harden_services`, `test_builder_guard.py::test_docker_env_*`. |
| Quick-create URL accepted any HTTPS template, including raw GitHub. | `is_s3_cfn_template_url()` accepts only HTTPS virtual-hosted/path-style S3 object URLs; non-S3 returns `None`; production startup fails closed. | `test_sprint9_control_plane.py::test_quick_create_url_is_only_generated_for_s3_object_urls`, `::test_production_rejects_non_s3_cfn_template_url`. |
| Repository Dockerfile silently overrode the hardened generated one. | Generated Dockerfile wins for non-BYOD; repo Dockerfiles require `build_strategy == "byod"` and pass `hard_block_reasons()`; generated file is written to the deployment workspace. | `test_step3_deploy.py::test_non_byod_build_ignores_a_repository_dockerfile`, `::test_explicit_byod_build_uses_the_repository_dockerfile`, `::test_byod_dockerfile_still_passes_the_hard_block_policy`. |
| One-shot ECR login failed on transient errors. | `_ecr_login_password()` retries three times with 1 s/2 s backoff; redacted final error only. | `test_step3_deploy.py::test_ecr_login_retries_and_succeeds_on_second_attempt`, `::test_ecr_login_fails_cleanly_after_three_attempts`. |
| Holt controller state was lost on API restart, causing warmup/flapping. | `deployment_autoscaler_state` persists tick/level/trend/EWMA fields; manager restores on first tick and deletes on destroy. | `test_ecs_autoscaler.py::test_state_survives_a_manager_restart`, `::test_destroyed_deployment_drops_persisted_state`. |

---

## 9. Testing, CI/CD & Local/AWS Operations

### 9.1 GitHub Actions jobs (`.github/workflows/ci.yml`)

| Job | Trigger | Enforces |
|---|---|---|
| `lint-and-unit` | push/PR to `main` | Matrix Python 3.11 + 3.12; `ruff check src tests`; `pytest -m unit -q`. |
| `corpus-report` | push/PR | Fixed 20-route corpus manifest/report. |
| `lockfile-check` | push/PR | `uv sync --locked --extra dev`; `uv lock --check`. |
| `validator-integration` | push/PR | Installs Hadolint + Kubeconform; `pytest -m "integration and not docker and not k3d and not node and not package and not iac" -q`. |
| `sandbox-smoke` | `workflow_dispatch` | Verifies cgroups v2; `pytest -m "docker and not k3d and not node" -q`. |
| `builder-escape` | `workflow_dispatch` | `CLOUDFORGE_BUILDER_ESCAPE=1` builder escape-vector tests. |
| `byod-paketo` | `workflow_dispatch` | `CLOUDFORGE_BYOD_REAL=1` / `CLOUDFORGE_PAKETO_REAL=1` rootless fixture builds. |
| `iac-validator-integration` | `workflow_dispatch` | `CLOUDFORGE_IAC_REAL=1`; Terraform fmt/validate, tflint, checkov, helm lint/template + kubeconform. |
| `gate-b-live-k3d` | `workflow_dispatch` | Installs k3d + kubectl; `CLOUDFORGE_GATE_B=1 pytest -m k3d -q -s`; uploads `artifacts/gate_b`. |
| `package-smoke` | push/PR | `python scripts/wheel_smoke.py`. |
| `coverage` | push/PR | `pytest -m unit --cov=cloudforge --cov-report=term-missing --cov-report=xml --cov-fail-under=75`; uploads `coverage.xml`. |
| `security-audit` | push/PR | `pip-audit` on `uv export`; `bandit -r src -lll -q`; `python scripts/secret_scan.py`. |
| `frontend-build` | push/PR | `npm ci`; `npm run typecheck`; `npm test -- --run`; `npm run build`; `npm audit --omit=dev --audit-level=high`; uploads `frontend/dist`. |

### 9.2 Local developer cheat sheet

```bash
# Python lint / unit / integration
ruff check src tests
python -m pytest -m unit -q
python -m pytest -m "integration and not docker and not k3d and not node and not package and not iac" -q
python -m pytest -m docker -q
python -m pytest -m "k3d" -q -s          # requires CLOUDFORGE_GATE_B=1

# Coverage (CI floor 75)
python -m pytest -m unit -q --cov=cloudforge \
  --cov-report=term-missing --cov-fail-under=75

# Packaging / lock
python scripts/wheel_smoke.py
uv lock --check

# Frontend
cd frontend
npm ci
npm run typecheck
npm test -- --run
npm run build
npm audit --omit=dev --audit-level=high

# Secret scan
python scripts/secret_scan.py
python scripts/secret_scan.py --history

# Production Compose validation (fails closed without required env values)
docker compose -f deploy/aws/docker-compose.aws.yml config --quiet

# Admin bootstrap (inside the api container or with CLOUDFORGE_DB_PATH set)
python -m cloudforge.cli.admin create-admin --username admin
# prompts twice via getpass; password 12–128 chars

# Gate A (WSL2, cgroups v2, Docker)
python -m cloudforge.cli.sprint1
python -m cloudforge.cli.sprint1 --holdout

# Gate C
python -m cloudforge.cli.evaluate calibrate --out artifacts/gate_c/calibration
python -m cloudforge.cli.evaluate pilot \
  --calibration-dir artifacts/gate_c/calibration --out artifacts/gate_c/pilot
CLOUDFORGE_GATE_C_FULL_APPROVED=1 python -m cloudforge.cli.evaluate full \
  --calibration-dir artifacts/gate_c/calibration --out artifacts/gate_c/full_480
```

### 9.3 AWS EC2 production topology

`docs/AWS_DEPLOYMENT.md` describes a single Ubuntu 24.04 EC2 instance:

- A **`t3.medium` (2 vCPU / 4 GiB)** is the documented launch size for Nginx +
  API + the simulation runner; real cgroup v2 profiling needs more memory/CPU.
- **SSM Session Manager**, no public SSH (no TCP 22).
- Security group inbound **TCP 80** (HTTP redirect/ACME) and **TCP 443** (HTTPS) only; no public API/runner ports.
- **Encrypted EBS** volume for Docker images, workspaces, artifacts, SQLite, and Terraform state. Terraform state contains deployment environment values and must be encrypted at rest.
- IAM instance profile (`CloudForgeHostRole`): `sts:AssumeRole` on `arn:aws:iam::*:role/CloudForgeDeployerRole` plus `AmazonSSMManagedInstanceCore`; optional least-privilege Bedrock `InvokeModel`. No long-lived AWS access keys.
- **IMDSv2 required with hop limit 2** so the API container can reach instance metadata for host-account detection and `sts:AssumeRole`; the host `DOCKER-USER` guard still blocks IMDS from untrusted build containers.
- TLS via custom domain + Certbot, an ALB that forwards `X-Forwarded-Proto: https`, or an Elastic IP with a `<eip-dashes>.sslip.io` hostname and Let's Encrypt until a domain is attached. `CLOUDFORGE_COOKIE_SECURE=true` requires HTTPS.
- Compose:
  ```bash
  docker compose --env-file deploy/aws/.env -f deploy/aws/docker-compose.aws.yml up -d --build
  ```
  `init-permissions` prepares named volumes; the API owns SQLite; the runner mounts only workspace, k6, and read-only artifacts, and reaches Docker through `docker-socket-proxy`.
- Smoke tests: HTTPS page, CSP/HSTS headers, login/refresh/CSRF/admin visibility, AWS onboarding link, built-in benchmarks, SSE progress, route/calibration/NetworkPolicy warning, validator badges, Gate A/B/C labels, Holt simulator, one-time PR PAT, live deploy → autoscaler tick → Destroy, 403/404 for admin/foreign objects.

**Required environment variables (from `deploy/aws/.env.example`):**

| Variable | Production requirement / note |
|---|---|
| `CLOUDFORGE_ENV=production` | Enables production validation. |
| `CLOUDFORGE_SERVICE_ROLE=api` | API role; runner overrides to `runner` in Compose. |
| `CLOUDFORGE_DEBUG=false` | Must be false; docs/OpenAPI disabled. |
| `CLOUDFORGE_JWT_SECRET` | ≥32 bytes, not weak/placeholder. |
| `CLOUDFORGE_JWT_ISSUER`, `CLOUDFORGE_JWT_AUDIENCE` | `cloudforge` / `cloudforge-api`. |
| `CLOUDFORGE_ACCESS_TOKEN_MINUTES=15`, `CLOUDFORGE_REFRESH_TOKEN_DAYS=7` | Token lifetimes; logout/suspension bump `token_version`. |
| `CLOUDFORGE_COOKIE_SECURE=true` | Required in production; HTTPS is mandatory. |
| `CLOUDFORGE_CORS_ORIGINS=https://<your-domain>` | Exact origin(s), no wildcard. |
| `CLOUDFORGE_DOMAIN=<your-domain>` | Nginx `server_name` and HTTPS redirect; substituted at container start. |
| `CLOUDFORGE_CERT_DIR=/etc/cloudforge/certs` | Nginx cert mount source. |
| `CLOUDFORGE_CFN_TEMPLATE_URL` | **S3 HTTPS object URL only.** Empty disables the 1-click link; non-S3 fails production startup. |
| `CLOUDFORGE_AWS_VERIFY_MODE=live` | `live` enables STS host-account detection; `mock` is test-only. |
| `CLOUDFORGE_DEPLOY_MODE=live` | Enables live ECS deploys; dry-run remains the code default. |
| `CLOUDFORGE_ECS_AUTOSCALER_ENABLED=true` | Starts the in-process ECS Holt loop. |
| `CLOUDFORGE_ECS_AUTOSCALER_INTERVAL_SEC=60` | Controller τ; also drives the forecast horizon. |
| `CLOUDFORGE_DB_PATH=/var/lib/cloudforge/data/cloudforge.db` | Absolute; SQLite volume. |
| `CLOUDFORGE_ARTIFACT_ROOT=/var/lib/cloudforge/artifacts` | Writable artifacts volume. |
| `CLOUDFORGE_WORKSPACE_ROOT=/var/lib/cloudforge/workspaces` | Absolute; shared build workspace. |
| `CLOUDFORGE_DEPLOY_WORKSPACE_ROOT=/var/lib/cloudforge/deployments` | Terraform state + deployment workspaces. |
| `CLOUDFORGE_EVIDENCE_ROOT=/app/artifacts` | Read-only Gate evidence mount. |
| `CLOUDFORGE_BENCHMARK_ROOT=/opt/cloudforge/benchmarks` | Baked into the API image. |
| `CLOUDFORGE_RUNNER_URL=http://runner:8001` | Internal API→runner. |
| `CLOUDFORGE_API_INTERNAL_URL=http://api:8000` | Runner→API; runner validation requires `http://api:`. |
| `CLOUDFORGE_RUNNER_TOKEN` | ≥32 bytes, not weak/placeholder. |
| `CLOUDFORGE_RUNNER_MODE=simulation` | **Recommended for launch** while the socket proxy enforces `EXEC: "0"`; real profiling needs the caveat in §9.4. |
| `CLOUDFORGE_DOCKER_CONFIG=/tmp/cloudforge-docker-config` | Writable tmpfs for Docker CLI config. |
| `DOCKER_GID=<docker-socket-gid>` | Group for the `docker-socket-proxy` container only. |
| `NGINX_CERT_GID=101` | Nginx unprivileged cert group (verify image UID/GID if the tag changes). |
| `CLOUDFORGE_ENABLE_RESEARCH_UI=true` | Evidence/Route Intelligence UI and research endpoints. |
| `CLOUDFORGE_CHAT_PROVIDER=gemini|bedrock|fallback` | Gemini needs `GEMINI_API_KEY`; Bedrock needs `AWS_REGION`; fallback needs neither. |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Server-side only; never `VITE_*`. |
| `AWS_REGION`, `BEDROCK_MODEL_ID` | Bedrock path; also the default region for boto3. |
| `CF_ADMISSION_TOKEN` | Gate B workload admission shared token. |
| `CLOUDFORGE_AUTH_RATE_LIMIT=20`, `CHAT=30`, `PROJECT=10`, `RATE_WINDOW_SECONDS=60` | App-level limits; nginx adds its own zones. |
| `CLOUDFORGE_MAX_MESSAGE_LENGTH=4000`, `MAX_REQUEST_BYTES=2000000` | Input limits. |

Compose sets `DOCKER_HOST=tcp://docker-socket-proxy:2375` and
`CLOUDFORGE_APPROVED_DOCKER_HOST` to the same value for the runner; do not
override either outside the Compose file.

**Persistent volumes / mounts:**

- `cloudforge-data:/var/lib/cloudforge/data` — SQLite DB (API only).
- `cloudforge-artifacts:/var/lib/cloudforge/artifacts` — generated artifacts.
- `cloudforge-workspaces:/var/lib/cloudforge/workspaces` — cloned/built workspace (API + runner).
- `cloudforge-deployments:/var/lib/cloudforge/deployments` — Terraform state + deployment workspaces (API). Treat as sensitive and keep encrypted at rest.
- `cloudforge-k6:/var/lib/cloudforge/k6` — sibling k6 scripts/summaries (runner).
- `../../artifacts:/app/artifacts:ro` — Gate A/B/C evidence, read-only.
- `/var/run/docker.sock:/var/run/docker.sock:ro` — `docker-socket-proxy` only.
- `${CLOUDFORGE_CERT_DIR}:/etc/nginx/certs:ro` — Nginx only.

**Operational gotchas:**

1. **SQLite single writer / single Uvicorn worker.** `Dockerfile.api` runs `uvicorn ... --workers 1`; WAL helps readers, but the design is single-node. Do not scale the API horizontally without replacing SQLite.
2. **`DOCKER_GID` is for the socket proxy.** It must match the host socket group; the proxy mounts the socket read-only. The runner no longer receives the socket or a supplementary docker group.
3. **`NGINX_CERT_GID` must match the cert file group.** Compose adds `${NGINX_CERT_GID:-101}`; the recommended cert copy is `root:101 0640`. If the image’s unprivileged UID/GID changes, verify and adjust.
4. **`CLOUDFORGE_RUNNER_MODE`: keep `simulation` for launch.** Compose defaults to `real`, but the proxy enforces `EXEC: "0"` and the real profiler still uses `docker exec` plus host-published loopback ports. Until `sandbox/profiler.py` is refactored, `real` can fail; `simulation` is the reliable, honestly labeled `calibrated_simulation` path. See §9.4.
5. **Domain substitution.** Nginx uses `${CLOUDFORGE_DOMAIN}` via the container entrypoint templating. Set `CLOUDFORGE_DOMAIN`, `CLOUDFORGE_CORS_ORIGINS`, and the cert paths together; there is no hard-coded `cloudforge.example` to edit anymore.
6. **Certbot + unprivileged Nginx.** The private key must be readable by group `101` (or the configured `NGINX_CERT_GID`) but not world-readable; `0640` is the documented mode. The Compose Nginx is read-only with tmpfs `/var/cache/nginx`, `/var/run`, `/tmp`.
7. **No published API/runner ports.** Keep it that way; all public traffic goes through Nginx. Recheck the Security Group after changes.
8. **IMDSv2 hop limit 2.** Required so the API container can reach metadata for host-account detection and `sts:AssumeRole`. The host `DOCKER-USER` guard (`scripts/aws/docker-user-guard.sh`) drops IMDS/link-local for Docker-forwarded packets, so untrusted build containers remain blocked; run `check-build-sandbox.sh` after changes.
9. **EBS encryption and backups.** Enable EBS encryption at launch so `cloudforge-deployments` (`terraform.tfstate`) and SQLite are encrypted at rest. Use encrypted EBS snapshots; back up SQLite with its backup API and test restores.
10. **Observability.** The API has `/healthz`, `/health`, and `/readyz`; the runner has `/healthz`; Nginx has `/nginx-health` on loopback. The controller writes JSON decision logs and scaling events; Prometheus/Grafana remain the workload observability path.
11. **No access logs in Uvicorn.** `--no-access-log` is intentional to avoid logging request bodies/secrets; Nginx logs remain the edge access log. Do not add body logging.

### 9.4 Known operational caveats (launch)

1. Keep `CLOUDFORGE_RUNNER_MODE=simulation` in production while
   `docker-socket-proxy` enforces `EXEC: "0"`. Real cgroup v2 profiling requires
   refactoring `sandbox/profiler.py` off `docker exec` (and off host-published
   loopback ports) before it can run behind the proxy.
2. EC2 must use **IMDSv2 with hop limit = 2** so the `api` container can reach
   EC2 metadata for host-account auto-detection and `sts:AssumeRole`.
3. Enable **EBS encryption** on the EC2 volume so `cloudforge-deployments`
   (`terraform.tfstate`) is encrypted at rest.
4. `CLOUDFORGE_COOKIE_SECURE=true` is enforced in production; HTTPS is required
   (custom domain + Certbot/ALB, or Elastic IP + `<eip-dashes>.sslip.io` +
   Let's Encrypt until a domain is attached).

### 9.5 AWS launch checklist

1. Create or choose a public-read S3 bucket in the deployment region and upload
   `deploy/aws/cloudforge-byo-aws-role.yaml`.
2. Set `CLOUDFORGE_CFN_TEMPLATE_URL` to that S3 HTTPS object URL and verify it is
   accepted (a non-S3 value fails production startup).
3. Create `CloudForgeHostRole` with `sts:AssumeRole` on
   `arn:aws:iam::*:role/CloudForgeDeployerRole` plus
   `AmazonSSMManagedInstanceCore`; attach it as the EC2 instance profile.
4. Launch an **encrypted `t3.medium`** Ubuntu 24.04 instance with an Elastic IP,
   SSM access, inbound 80/443 only, and **IMDSv2 + hop limit 2**.
5. Point DNS at the Elastic IP: a custom domain, or `<eip-dashes>.sslip.io` for
   immediate HTTPS before a domain exists.
6. Issue TLS certificates (Certbot standalone or ALB), copy them to
   `CLOUDFORGE_CERT_DIR` as `root:101 0640`, and set `CLOUDFORGE_DOMAIN`,
   `CLOUDFORGE_CORS_ORIGINS`, and `CLOUDFORGE_COOKIE_SECURE=true`.
7. Populate `deploy/aws/.env` from `.env.example`: strong JWT/runner secrets,
   S3 template URL, `CLOUDFORGE_AWS_VERIFY_MODE=live`,
   `CLOUDFORGE_DEPLOY_MODE=live`, `CLOUDFORGE_ECS_AUTOSCALER_ENABLED=true`,
   `CLOUDFORGE_RUNNER_MODE=simulation`, and `CLOUDFORGE_ENABLE_RESEARCH_UI=true`.
8. Validate and start the stack:
   `docker compose -f deploy/aws/docker-compose.aws.yml config --quiet`, then
   `docker compose -f deploy/aws/docker-compose.aws.yml up -d --build`; check
   `ps`, healthchecks, and `/health`.
9. Seed the operator:
   `docker compose -f deploy/aws/docker-compose.aws.yml exec api python -m cloudforge.cli.admin create-admin --username admin --db-path /var/lib/cloudforge/data/cloudforge.db`,
   then sign in at `https://<your-domain>/admin/login`.
10. Onboard a customer AWS account: open `/aws`, use the 1-click S3 Quick-Create
    link (or upload the served template), then verify the role.
11. Run the live smoke: deploy a built-in benchmark in `live` mode, confirm the
    deployment reaches `live`, observe at least one Holt autoscaler tick and
    timeline event, then use **Destroy** and confirm the AWS resources are gone
    (deleting the record is a separate action).
12. Capture final evidence and a backup/restore drill before tagging
    `v1.0.0-rc1`.

---

## 10. Tough Review / Defense Questions & Honest Answers

### Q1. “Why did Gate A fail if ρ = 0.7834, which is above 0.60?”

Because the pre-registered rule is conjunctive: `ρ ≥ 0.60` **and** `p(threshold) < 0.05`. The bootstrap one-sided p is `0.079892`, so the attempt is a valid statistical FAIL. The point estimate clears the threshold, but the evidence is not strong enough at `n=20`; the CI lower bound is `0.4957`, below `0.60`. The honest response is to keep the FAIL and activate the Q-13 uniform fallback, not to move the goalposts. The 20 routes all had 0 HTTP errors and 0.00% throttle, so this is not a measurement-quality excuse.

### Q2. “Isn’t Gate C just a simulation? Why should I trust it?”

It **is** a calibrated simulation, and the repository says so everywhere: `execution_mode="calibrated_simulation"`, `metric_source="simulated_samples"`, in the CSV/JSON/report and in the dashboard. What it is grounded in: four real WSL2 Stage 3a/3b calibration artifacts (`fastapi`, `express`, `fastapi_s3`, `express_s3`) with 0 HTTP errors and 0.00% CPU throttle, real residual-ridge weights and capacities. What it is not: a live 480-run cluster measurement. Gate B is the separate live k3d runtime-loop proof. The correct claim is “controlled cost/performance comparison grounded in real calibration”, not “we ran 480 live cluster trials.”

### Q3. “Why SQLite instead of Postgres?”

The control plane is a single-node internal tool with low write volume and one API writer. SQLite with WAL, `busy_timeout=5000`, `0600`, and a single Uvicorn worker is simpler to operate on one EC2 instance and keeps the state file local. The runner never opens it. The trade-off is explicit: no horizontal API scaling, no multi-writer concurrency, and backups require SQLite’s backup API or a brief API stop. Postgres would remove those limits at the cost of another service, credentials, migrations, and operational surface. The schema is small and parameterized, so a future migration is feasible.

### Q4. “What happens if a user submits a React-only repo or a malicious GitHub URL?”

React-only: `detect_repository()` finds the React marker but no supported FastAPI/Flask/Express app, returns `supported=False` with `reason="pure React/SPA or unsupported framework; FastAPI, Flask, or Express is required"`, and the project is stored as `unsupported`. `POST /api/projects/{id}/runs` returns `409` unless status is `ready`, so no pipeline runs. Malicious URL: `validate_github_url()` accepts only `https://github.com/<owner>/<repo>` with no credentials, port, query, fragment, extra path, or `.`/`..`; tests cover `http://`, `file://`, `ssh://`, userinfo, `:443`, `?x=1`, `github.com.evil`, `169.254.169.254`, and shell metacharacters. Clone uses argv-only `git clone` with `GIT_TERMINAL_PROMPT=0` and an ephemeral `http.extraHeader` for the PAT, never a shell string.

### Q5. “Why didn’t Arm G win p99 on every cell?”

Because Arm G’s design target is the **boot window**, not every steady-state cell. In the 480-run matrix, Arm G improves p99 versus Arm A only in FastAPI S1 (`+4.51%`) and Express S3 (`+4.40%`); it is worse in the other six cells. It ties Arm F exactly (`0.0000`, `p=1`) in all app/scenario cells, because the simulation’s EWMA converges to the same resource profile and admission is boot-window-only. Arm D’s normalized mean weights are cheaper and often lower p99; Arm D dominates G in S1/S2/S4. Arm G is non-dominated only in S3, where its admission/cost behavior matters: FastAPI S3 G cost `11,477,558,637` at p99 `611.1954` versus Arm D `14,185,746,630` at the same p99. The honest conclusion: the 480-run simulation shows a **cost/admission** advantage in the S3 burst, not a universal p99 win. The report does not hide this.

### Q6. “Why residual ridge instead of OLS, a neural net, or a simple average?”

The design matrix `X` can be ill-conditioned and `m` can approach `k`; OLS can be singular or unstable. Ridge shrinks the **residual** toward the AST prior, which is exactly the prior-centered model, and `ε` floors prevent non-positive weights. A neural net would be unidentifiable with 20 routes and 5 repetitions and would destroy per-route interpretability; a simple average would ignore route mix. The trade-off: the model is linear/additive, `λ=1.0` is frozen rather than tuned, and `cpu_r2_diag` is only `0.169` for the FastAPI base calibration while memory `r2` is `0.959`; the Gate A fallback already tells us the static prior is not strong, so the calibration is doing most of the work.

### Q7. “Why Holt + EWMA + admission instead of HPA or KEDA alone?”

HPA is reactive: it sees utilization after the load has arrived and then waits for a pod to boot. KEDA is event/queue-oriented; it does not forecast per-route CPU/memory demand. CloudForge uses Holt to forecast over the measured `Δt_boot`, EWMA to adapt sandbox capacities to the actual node, and admission to shed the unavoidable boot-window spike with `429` instead of crashing pods. The trade-offs: 10-second warmup, a linear model with no queueing, and admission that intentionally sheds load during boot. `/metrics` and health probes are exempt.

### Q8. “Why two-phase compilation and two different NetworkPolicies?”

Phase 1 gives the user a reviewable Dockerfile/CI PR before the expensive calibration; Phase 2 patches the same PR with measured resources. The workload NetworkPolicy and the sandbox Q-12 policy have opposite trust assumptions: the workload needs same-namespace, DNS, and explicitly reviewed external CIDRs/ports; the sandbox must have **no** external egress and must block metadata/link-local. Reusing one policy for both would either break the workload or weaken the sandbox. The trade-off: two commits/waits and a CIDR-based (not FQDN) external allowlist.

### Q9. “Why API-only SQLite plus an unexposed runner instead of mounting Docker in the API?”

The runner executes untrusted build/profiling work; the API holds auth and state. Separating them means a compromised API process cannot touch Docker, and a compromised runner cannot read the SQLite DB. No service mounts the host Docker socket: both API and runner reach the restricted `docker-socket-proxy`, the API is the only SQLite writer, and both are unexposed and communicate over HTTP with a shared runner token. The trade-off: an extra hop, token management, and runner callback complexity.

### Q10. “Why a static Vite bundle and Argon2id/JWT/CSRF instead of SSR and localStorage tokens?”

The control-plane UI has no SEO requirement and benefits from a static, read-only, unprivileged Nginx with a strict CSP and no server-side secrets. Argon2id makes offline password cracking expensive; 15-minute HS256 access tokens + 7-day rotating refresh tokens limit replay; HttpOnly/Secure cookies keep tokens out of JavaScript; double-submit CSRF protects cookie-authenticated mutations. The trade-off: no SSR, CSRF plumbing, refresh rotation, and a single-node refresh-token table. `localStorage` would be simpler but is explicitly rejected because any XSS becomes token exfiltration.

---

## Appendix: Source Map, Commands & Glossary

### A.1 One-screen source map

```text
Pipeline:   ast_intel -> compiler -> sandbox -> calibration -> compiler
Runtime:    telemetry -> autoscaler -> controller -> k8s
AWS:        deploy/terraform_compiler -> deployer -> ECR/ECS + CloudWatch -> autoscaler_manager
State:      control_plane/db.py (SQLite, API-only)
API:        control_plane/app.py (FastAPI)
Runner:     control_plane/runner.py (unexposed; docker-socket-proxy only)
Dashboard:  frontend/src (React/Vite/Tailwind/Recharts)
Deploy:     deploy/aws (Nginx + api + runner + docker-socket-proxy + Compose)
Evidence:   artifacts/{sprint1,sprint1_holdout,gate_b,gate_c,sprint8}
Decisions:  docs/architecture/DECISIONS.md (Revision 4)
```

### A.2 Repro commands used for this document

```bash
git branch --show-current
git status --short
git rev-parse HEAD
git log --oneline -3

python -m pytest -m unit -q
ruff check src tests
python -m pytest -m "integration and not docker and not k3d and not node" -q
python scripts/wheel_smoke.py
uv lock --check
python scripts/secret_scan.py

cd frontend
npm run typecheck
npm test -- --run
npm run build
npm audit --omit=dev --audit-level=high

docker compose -f deploy/aws/docker-compose.aws.yml config --quiet
```

### A.3 Glossary

| Term | Meaning |
|---|---|
| **Gate A / Layer 0** | 20-route CPU Spearman validation gate; valid FAIL with Q-13 fallback active. |
| **Gate B** | Live local k3d runtime-loop smoke; PASS. |
| **Gate C** | 40-run pilot + 480-run calibrated-simulation evaluation. |
| **Gate D** | Security, manifest, config, packaging, CI hardening. |
| **Prior-centered residual ridge** | Ridge regression on `y − X w_prior`; shrinks the residual toward the prior. |
| **`C_max,cpu`** | Sandbox CPU capacity before >5% throttling or >2× baseline p95. |
| **`C_max,mem`** | `ceil(1.15 × (M_peak − M_idle))`, the usable per-pod dynamic memory budget. |
| **`M_idle` / `M_peak`** | Idle working-set baseline / highest observed `memory.peak`. |
| **Holt** | Linear level/trend forecaster with 2-tick warmup and `Δt_boot` horizon. |
| **EWMA** | Exponential weighted moving average; `γ_boot=0.2`, `γ_cap=0.1`. |
| **First binding** | Replica count driven by whichever of CPU/memory requires more replicas. |
| **Admission cap** | In-flight concurrency limit; excess gets `429` + `Retry-After: 5`. |
| **Workload NetworkPolicy** | Default-deny ingress/egress + same-namespace/DNS/explicit CIDRs. |
| **Q-12 NetworkPolicy** | Sandbox deny-all egress policy in a dedicated namespace. |
| **`calibrated_simulation`** | Gate C execution mode; not a live-cluster measurement. |
| **`simulated_samples`** | Gate C metric source. |
| **`stage3a_docker_cgroups`** | Real runner Stage 3a execution mode. |
| **`live_k6_prometheus_cgroup`** | Real runner metric source. |
| **BYO-AWS** | Bring Your Own AWS: the customer creates a cross-account role and CloudForge assumes it; no customer keys are stored. |
| **ExternalId** | Per-connection confused-deputy token in the role trust policy and `sts:AssumeRole` call. |
| **Docker socket proxy** | `tecnativa/docker-socket-proxy` allowlist sidecar; the only container mounting the host socket (read-only). |
| **IMDSv2 hop limit 2** | Metadata token setting that lets one in-Docker hop reach IMDS; `DOCKER-USER` still blocks build containers. |
| **`deployment_autoscaler_state`** | SQLite row carrying Holt tick/level/trend/EWMA fields across API restarts. |
| **IDOR** | Insecure Direct Object Reference; prevented by owner-scoped DB reads + 404. |
| **CSRF double-submit** | `cf_csrf` cookie + `X-CSRF-Token` header compared constant-time. |

---

*End of handover. This tracked document is updated alongside the code and is the source of truth for picking up production deployment.*

