# CloudForge — System Architecture

> **Status:** Design synthesis only. No application code has been implemented.
> **Authoritative source:** [`docs/specifications/CloudForge_Project_Report.docx`](../specifications/CloudForge_Project_Report.docx) — *B.Tech CSE Major Project: Comprehensive Idea Phase Specification & Feasibility Report*.
> **Approved decisions:** [`DECISIONS.md`](DECISIONS.md) (2026-11-16) resolves `Q-01`–`Q-27`; remaining follow-ups are in [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md) §9.
> **Rule:** Where this document and the report disagree, the report wins except where `DECISIONS.md` records a deliberate, approved deviation. Unresolved points are tracked, not silently resolved here.

---

## 1. System purpose

CloudForge is an Internal Developer Platform (IDP) and code-aware Kubernetes autoscaling engine. It converts a source repository into a deployable, resource-calibrated cloud workload and then scales that workload proactively, ahead of the container cold-start delay.

The report defines a **four-stage pipeline** (report §3):

| Stage | Name | Outcome |
|---|---|---|
| 1 | Static Code Intelligence | Per-route 2D static resource-vector priors, route inventory, AST hashes |
| 2 | Artifact Synthesis | Hardened non-root Dockerfile, CI/CD workflow, production Kubernetes manifests, delivered through a PR review gate |
| 3 | Sandbox CPU & Memory Calibration | Boot latency, calibrated per-route CPU/memory costs, CPU/memory capacity bounds, Kubernetes memory requests/limits |
| 4 | Proactive Autoscaling & Node Portability | Boot-time-shifted Holt forecasts, first-binding replica rule, online EWMA node adaptation, admission control |

CloudForge is **not** a Node.js application. It is a Python 3.11+ platform that *analyzes* external Python and JavaScript/TypeScript repositories and *instruments* their workloads.

---

## 2. Architectural principles

These are stated or directly implied by the report:

1. **Strictly layered, end-to-end pipeline.** Each stage produces a concrete artifact consumed by the next; the platform is not a collection of independent tools (report §3, §9).
2. **Zero-history bootstrap.** Resource knowledge comes from static analysis plus pre-deployment sandbox measurement, not from historical production telemetry (report §4.4, §7, §12).
3. **Consent-based delivery.** Generated Dockerfiles, CI workflows, and Kubernetes manifests are submitted as reviewable GitHub Pull Requests, never applied to the user repository silently (report §3, §11.1).
4. **Two-resource, first-binding scaling.** CPU and memory are forecast and evaluated independently; the replica count is driven by whichever resource binds first (report §10 Phase 4, §11.6).
5. **Control plane / workload plane separation.** Analysis, compilation, calibration, and governance run in the control plane; telemetry and scaling decisions run alongside the workload (report §9).
6. **Calibration must transfer across hardware.** Sandbox measurements are corrected online with EWMA because target nodes differ in IPC and image-cache speed (report §10 Phase 4, §18.1 Scenario 4).
7. **Static analysis is a prior, not a verdict.** If the static prior fails the Sprint 1 correlation gate, the pipeline falls back to uniform priors with mandatory full-route probing (report §10 Phase 1).

---

## 3. Context diagram

```mermaid
flowchart LR
  subgraph External
    Dev[Developer / GitHub repository]
    GH[GitHub App + Pull Requests]
    GitOps[Argo CD<br/>pull-based GitOps]
  end

  subgraph ControlPlane[Control Plane]
    API[API Orchestrator<br/>FastAPI + SQLite]
    AST[AST Intelligence<br/>Python ast + Tree-sitter]
    CMP[Artifact Compiler<br/>Jinja2 + Hadolint + Kubeconform]
    SBX[Sandbox Profiler<br/>Docker + cgroups v2 + k6 + scikit-learn]
  end

  subgraph WorkloadPlane[Workload Plane — K3s / k3d]
    TG[Telemetry Gateway<br/>ASGI/WSGI/Express middleware + Prometheus]
    HOLT[Holt Autoscaler<br/>Holt + EWMA + K8s API]
    APP[Instrumented workload pods]
    PROM[Prometheus]
    GRAF[Grafana]
  end

  Dev --> API
  API <--> GH
  API --> AST
  AST --> CMP
  CMP --> GH
  CMP --> SBX
  SBX --> CMP
  CMP --> GitOps
  GitOps --> APP
  APP --> TG
  TG --> PROM
  PROM --> GRAF
  TG --> HOLT
  HOLT -->|replica decisions| APP
  HOLT -->|EWMA updates| HOLT
```

The GitOps node is **Argo CD** on the K3s cluster, approved in `DECISIONS.md` (Q-08). Argo CD pulls the merged manifests; it does not replace the PR review gate.

---

## 4. Planes and components

### 4.1 Control Plane — API Orchestrator

| Attribute | Specification |
|---|---|
| Technology | FastAPI, SQLite, GitHub App OAuth |
| Responsibilities | Least-privilege repository access; AST diff checks; PR governance; orchestration and persistence of pipeline state |
| Inputs | GitHub App installation events, repository/commit metadata, PR state |
| Outputs | Authorized repository reads, pipeline jobs, PR records, stored calibration/telemetry state |
| Report refs | §9, §11.1, §13 |

The report does not define the SQLite schema or the HTTP API surface. Those are design artifacts, not requirements, and must be derived after approval.

### 4.2 Control Plane — AST Intelligence

| Attribute | Specification |
|---|---|
| Technology | Python `ast`, Tree-sitter (JS/TS parsers), SHA-256 subtree differ |
| Responsibilities | Extract API routes, environment keys, 2D static resource vectors; hash normalized route AST subtrees; inspect handler subtree and local call graph |
| Inputs | Repository source at a specific commit |
| Outputs | Route inventory; `v_i_static = [w_cpu, w_mem]`; per-route SHA-256 hashes; changed-route set |
| Report refs | §3 Stage 1, §9, §10 Phase 1–2, §11.2–11.3 |

Supported source frameworks per report §17: Python (FastAPI, Flask) and JS/TS (Express). Objective O2 names only FastAPI and Express; Q-06 resolves the inconsistency by including Flask extraction while keeping the formal benchmark to FastAPI + Express.

### 4.3 Control Plane — Artifact Compiler

| Attribute | Specification |
|---|---|
| Technology | Jinja2 templates, Docker BuildKit, Hadolint, Kubeconform |
| Responsibilities | Synthesize multi-stage non-root Dockerfiles, CI/CD workflows, and production Kubernetes manifests with calibrated memory requests/limits and CPU requests; validate artifacts; submit PR |
| Inputs | Route inventory, static vectors, repository metadata, calibration outputs (memory requests/limits, CPU requests) |
| Outputs | Validated Dockerfile, CI workflow, Kubernetes YAML, PR payload |
| Report refs | §9, §10 Phase 2, §11.1, §13 |

Report-specified rules:

- Dockerfile is **multi-stage** and **non-root**; it must pass Hadolint (report §10 Phase 2, O3).
- Kubernetes manifests must pass Kubeconform (report §10 Phase 2, O3).
- **CPU requests** are set from calibrated baselines; **CPU limits are left unconstrained on latency-sensitive web pods** to avoid Linux CFS throttling (report §10 Phase 2, citing Shetty et al. [3]).
- **Memory requests and limits** are populated from Phase 3 calibration (report §10 Phase 2, Phase 3).

Two-phase flow (approved, Q-01):

1. Sprint 3 emits the Dockerfile and CI/CD workflow and opens the initial PR.
2. Sprint 5 calibration produces the resource values.
3. A second automated commit patches the Kubernetes manifests with calibrated requests/limits before merge approval.

This preserves the report's stage names while making the feedback edge explicit.

### 4.4 Control Plane — Sandbox Profiler

| Attribute | Specification |
|---|---|
| Technology | Kubernetes namespace, deny-all-egress NetworkPolicy, Linux cgroups v2, Grafana k6, scikit-learn, Docker BuildKit (image build) |
| Responsibilities | Run the container under orthogonal route load; measure boot latency; calibrate CPU/memory vectors; measure capacity bounds; derive memory requests/limits |
| Inputs | Built container image, route inventory, static priors, probing schedule |
| Outputs | `Δt_boot`; observation matrices `X`, `y_cpu`, `y_mem`; `w_d_cal`; `C_max,cpu`; `C_max,mem`; Kubernetes memory requests/limits |
| Report refs | §3 Stage 3, §9, §10 Phase 3, §11.4–11.5 |

Approved isolation (Q-12): the sandbox runs in a **dedicated K3s namespace** with a deny-all-egress `NetworkPolicy`, explicit blocking of `169.254.169.254` and IPv6 link-local ranges, strict cgroup quotas, and an allow-list of user-owned repositories. The report's "unprivileged" and "SSRF-locked" requirements are satisfied by this combination.

Open implementation detail: the report names **Docker** for profiling, but a K3s pod runs on containerd. Whether the sandbox mounts host cgroup files or uses the Kubernetes metrics API is tracked as `Q-34`.

### 4.5 Workload Plane — Telemetry Gateway

| Attribute | Specification |
|---|---|
| Technology | Per-framework middleware: ASGI for FastAPI, WSGI for Flask, and native Express middleware; Prometheus |
| Responsibilities | Track per-route arrival rates `λ_i(t)` every `τ` seconds; enforce boot-window concurrency admission caps |
| Inputs | Live HTTP traffic on instrumented pods |
| Outputs | Per-route rate time series; admission decisions (HTTP 429 with `Retry-After: 5` when shedding) |
| Report refs | §9, §10 Phase 4, §11.7 |

Approved instrumentation (Q-07): native middleware in each runtime rather than a proxy hop, so the p99 comparison is not skewed by an extra network hop. Both implementations must emit the same structured metric schema.

### 4.6 Workload Plane — Holt Autoscaler

| Attribute | Specification |
|---|---|
| Technology | Holt's Linear Method, online EWMA, Kubernetes Python client |
| Responsibilities | Compute vector load `L_d(t)`; forecast `L_hat_d(t + Δt_boot)`; apply the first-binding replica rule; update `Δt_boot` and capacity estimates from observed node telemetry |
| Inputs | Per-route rates from telemetry, calibrated weights, capacity bounds, observed readiness delays, per-pod cgroup utilization |
| Outputs | Desired replica count; updated EWMA parameters; scaling actions via the Kubernetes API |
| Report refs | §3 Stage 4, §9, §10 Phase 4, §11.6–11.7 |

Approved runtime policy (Q-16, Q-22): a **60-second scale-down cooldown** prevents oscillation, and native HPA is disabled for Arms F/G (Arm E retains HPA). The EWMA capacity update equation remains open as `Q-36`; the `γ` value conflict is `Q-28`.

---

## 5. End-to-end flow

```mermaid
sequenceDiagram
  participant GH as GitHub
  participant API as API Orchestrator
  participant AST as AST Intelligence
  participant CMP as Artifact Compiler
  participant SBX as Sandbox Profiler
  participant K8s as K3s / k3d
  participant TG as Telemetry Gateway
  participant H as Holt Autoscaler

  GH->>API: App installation / commit event
  API->>GH: Least-privilege repository read
  API->>AST: Analyze commit
  AST-->>API: Routes, vectors, AST hashes
  API->>CMP: Generate artifacts
  CMP-->>GH: Pull Request (Dockerfile, CI, manifests)
  CMP->>SBX: Build image and profile changed routes
  SBX-->>CMP: Calibration and resource bounds
  CMP-->>GH: Updated manifests / PR
  GH->>K8s: Merge and pull-based GitOps deploy
  K8s->>TG: Live traffic
  TG->>H: Per-route rates every τ
  H->>K8s: Replica decisions
  K8s-->>H: Readiness delay and pod utilization
  H->>H: EWMA update of Δt_boot and capacities
```

Numbered responsibilities:

1. **Onboard** the repository through a GitHub App with least-privilege access.
2. **Analyze** the commit; produce routes, static vectors, environment keys, and AST hashes.
3. **Diff** hashes against the previous analyzed commit; queue changed routes plus their dependent downstream call graph for re-profiling (Q-11).
4. **Compile** the Dockerfile and CI workflow and open an initial PR; Kubernetes manifests are finalized after calibration (Q-01).
5. **Build and run** the image in the dedicated K3s sandbox namespace; measure `Δt_boot` and orthogonal route costs.
6. **Calibrate** CPU and memory vectors with Prior-Centered Residual Ridge Regression; measure `C_max,cpu` and `C_max,mem`; derive memory requests/limits.
7. **Finalize** manifests with calibrated resources in a second automated commit to the PR (Q-01).
8. **Deploy** after human merge through Argo CD pull-based GitOps (Q-08).
9. **Observe** per-route traffic and compute vector demand.
10. **Forecast** `Δt_boot` ahead with Holt's Linear Method after the 2τ warmup.
11. **Scale** with the first-binding rule.
12. **Adapt** `Δt_boot` and capacity estimates with EWMA when pods scale up.

---

## 6. Runtime and deployment topology

| Plane | Runtime | Notes |
|---|---|---|
| Control plane | Python 3.11+ service, SQLite, Docker BuildKit | Hosts API, AST analysis, compilation, and orchestration; no longer hosts the sandbox |
| Sandbox | Dedicated K3s namespace, deny-all egress, cgroups v2 | Executes untrusted repository code; blocks metadata and link-local ranges (Q-12) |
| Target cluster | K3s / k3d, Node A (2 vCPU) and Node B (1 vCPU, throttled disk) | Hosts instrumented workloads, Prometheus, Grafana, and Argo CD |
| Delivery | GitHub Pull Requests + Argo CD | Argo CD pulls merged manifests; PR review remains the consent gate |
| Load generation | Grafana k6 | Used both in the sandbox and in the seven-arm evaluation |
| Observability | Prometheus + Grafana | Scrapes per-route telemetry and cgroup/kernel counters |

Cross-node experiment: Node A is the standard 2 vCPU worker; Node B is the constrained 1 vCPU worker with throttled disk I/O (Q-19). Which node calibrates and which receives the deployment is still open as `Q-35`; the report's intended direction is constrained calibration → different target.

**Environment constraint:** cgroups v2, `cpu.stat`, `memory.current`, and `memory.peak` require Linux. Approved development environment is **Ubuntu WSL2 with cgroup v2 enabled** (Q-25). Docker Desktop/WSL2 cgroup visibility remains an operational risk (`R-14`).

---

## 7. State and data ownership

The report names SQLite as control-plane state storage but does not define a schema. The following entities are the minimum implied by the pipeline; field lists are **not** report-mandated contracts:

| Entity | Owner | Minimum implied content |
|---|---|---|
| Repository / installation | API Orchestrator | GitHub App installation, allow-list status, analyzed commits |
| Route | AST Intelligence | Framework, route identity, handler location, environment keys, static vector, AST hash |
| Artifact set | Artifact Compiler | Dockerfile, CI workflow, Kubernetes manifests, validation results, PR reference |
| Calibration run | Sandbox Profiler | Commit, route set, `X`/`y` observations, `Δt_boot`, calibrated vectors, capacities, memory requests/limits |
| Telemetry window | Telemetry Gateway | Window timestamp, per-route arrival rates |
| Scaling decision | Holt Autoscaler | Demand, forecast, binding resource, desired replicas, EWMA state |

State ownership is intentionally centralized in the control plane for analysis/calibration data; live scaling state is necessarily in the workload plane.

---

## 8. Interfaces

| Interface | Direction | Contract status |
|---|---|---|
| GitHub App API | Control plane ↔ GitHub | Least-privilege App access, webhooks, PR delivery; permissions `contents: write`, `pull-requests: write` (Q-23) |
| Docker Engine / BuildKit | Compiler → image build | BuildKit builds images; the sandbox itself runs as a K3s pod (Q-12, Q-34) |
| k6 | Profiler/evaluation → workload | Orthogonal per-route probing and four benchmark scenarios; script contracts to be designed |
| cgroup v2 filesystem | Profiler/controller → kernel | `cpu.stat`, `memory.current`, `memory.peak`, throttle counters |
| Hadolint | Compiler → validator | Must validate generated Dockerfiles |
| Kubeconform | Compiler → validator | Must validate generated manifests |
| Prometheus | Workload → telemetry/autoscaler | Per-route rates and kernel counters; metric names/labels to be designed |
| Kubernetes API | Autoscaler → cluster | Replica scaling and pod readiness/utilization observation |
| Argo CD | Delivery → cluster | Pull-based GitOps, approved Q-08 |
| SQLite | Control plane internal | Schema to be designed |

---

## 9. Subsystem dependencies

```mermaid
flowchart TD
  GOV[API Orchestrator] --> AST[AST Intelligence]
  AST --> CMP[Artifact Compiler]
  AST --> SBX[Sandbox Profiler]
  CMP --> SBX
  SBX --> CMP
  CMP --> DEPLOY[GitOps / cluster]
  DEPLOY --> TG[Telemetry Gateway]
  TG --> HOLT[Holt Autoscaler]
  SBX --> HOLT
  HOLT --> K8SAPI[Kubernetes API]
  K8SAPI --> HOLT
```

| Dependency | Why it exists | Failure impact |
|---|---|---|
| API Orchestrator → AST Intelligence | Provides authorized source and commit context | No analysis, no pipeline |
| AST Intelligence → Artifact Compiler | Routes, vectors, environment keys drive templates | Cannot generate correct artifacts |
| AST Intelligence → Sandbox Profiler | Static priors center the ridge regression; route list defines probes | Uniform-prior fallback or no probing plan |
| Artifact Compiler → Sandbox Profiler | Sandbox runs the compiled image | Calibration cannot start |
| Sandbox Profiler → Artifact Compiler | Calibrated memory/CPU values populate manifests | Manifests remain uncalibrated |
| Sandbox Profiler → Holt Autoscaler | `w_cal`, `C_max`, `Δt_boot` seed runtime control | Controller lacks per-route weights and horizon |
| Telemetry Gateway → Holt Autoscaler | `λ_i(t)` drives demand and forecasts | Controller cannot compute load |
| Kubernetes API → Holt Autoscaler | Observed readiness and utilization feed EWMA | No node portability adaptation |
| GitHub → API Orchestrator | Commit/PR events and repository access | No onboarding or re-analysis |

The compiler/calibration feedback edge is approved as the two-phase flow (Q-01): the image and CI are emitted first, and the manifests are patched after calibration. The dependency is intentional, not accidental.

The **critical path** is: validation gate → AST extraction → image compilation → sandbox execution → calibration → controller → seven-arm evaluation.

---

## 10. Security architecture

Trust boundaries:

1. **Repository source is untrusted.** It is parsed and executed.
2. **Sandbox is hostile-code territory.** The control plane, cluster network, cloud metadata, and other tenants must be unreachable.
3. **Control plane holds GitHub credentials.** Least-privilege App installation tokens are required.
4. **Generated artifacts influence production.** They pass validators and a human PR review before merge.
5. **Telemetry is workload-originated.** Metric labels must not become an unbounded-cardinality or injection vector.

Approved controls (Q-12, Q-26):

- Least-privilege GitHub App access with webhooks and narrow permissions (report §9; Q-23).
- Consent-based PR review gate for all generated artifacts (report §11.1).
- Sandbox restricted to allow-listed, user-owned repositories (report §16.3).
- Sandbox runs in a dedicated K3s namespace with **deny-all egress**, plus explicit blocking of `169.254.169.254` and IPv6 link-local ranges.
- Strict cgroup quotas and non-root container images (report §10 Phase 2–3).
- Secrets (`GitHub App` private key, registry credentials) held in environment secrets, not SQLite (Q-26).

Residual risks to manage during implementation:

- Container escape and kernel attack surface remain possible; "unprivileged + quotas" is not a sandbox guarantee (`R-01`).
- Deny-all NetworkPolicy depends on the CNI enforcing it; verify K3s policy behavior before trusting it.
- The sandbox still needs ingress from k6 and a controlled route to the application under test; define the allowed path explicitly.
- Telemetry retention is 7 days (Q-26), but repository source and calibration data still need a deletion policy.

---

## 11. Observability

| Signal | Source | Consumer |
|---|---|---|
| Per-route arrival rate `λ_i(t)` | Per-framework telemetry middleware | Holt Autoscaler, experiment analysis |
| CPU usage rate | cgroup v2 `cpu.stat` (`usage_usec`) | Calibration, controller |
| Memory working set | cgroup v2 `memory.current`, `memory.peak` | Calibration, OOM analysis |
| CPU throttling | cgroup v2 `nr_throttled` / `nr_periods` | Capacity measurement, evaluation |
| Boot latency `Δt_boot` | Timer from container create to readiness | Controller, EWMA |
| HTTP latency / errors | k6 | Experiment analysis |
| Replica count and allocated memory | Kubernetes API / Prometheus | Cost metrics |
| OOMKills (exit 137) | Kubernetes / kernel counters | Safety evaluation |
| Forecast error (MAPE) and convergence | Controller telemetry | Experiment analysis |

Prometheus and Grafana are named in the report (report §13, §18.3). Metric names, label schema, scrape interval, and retention are design decisions.

---

## 12. Boundaries

| Dimension | In scope (16 weeks) | Out of scope |
|---|---|---|
| Frameworks | Python (FastAPI, Flask), JS/TS (Express) | Legacy C++/Java monoliths |
| Workload state | Stateless web/API tiers | Horizontal consensus replication of stateful relational databases |
| Delivery | Layers 0–4 plus the 7-arm benchmark | Phase II: spatio-temporal GNNs, full React UI polish |
| Deployment target | K3s/k3d, heterogeneous node profiles | Multi-cluster federation, managed cloud control planes |
| Analysis | Static AST + sandbox measurement + online EWMA | Historical production-trace learning, deep-learned autoscalers |

Additional Phase II exclusions from report §21: PyTorch Geometric ST-GNNs on 5–8 service topologies, automated rollout undo on Prometheus 5xx breaches, full React dashboards, eBPF socket tracing.

---

## 13. Traceability

| Report section | Architecture doc | Requirements doc |
|---|---|---|
| §3 Executive summary / pipeline | §1, §5 | FR-AST, FR-CMP, FR-SBX, FR-CTL |
| §9 System architecture | §4, §9 | FR-GOV, FR-* interfaces |
| §10 Methodology | §4–§6 | FR-AST, FR-CMP, FR-SBX, FR-CTL |
| §11 Core features | §4 | FR-* |
| §13 Technology stack | §4, §6 | NFR-COMPAT |
| §15 16-week scope | §5 | `IMPLEMENTATION_ROADMAP.md` |
| §17 Scope and boundaries | §12 | Out-of-scope section |
| §18 Experimental plan | §6, §11 | FR-EVAL |
| §21 Future scope | §12 | Out of scope |

---

## 14. Approved resolutions and remaining follow-ups

Resolved by [`DECISIONS.md`](DECISIONS.md):

| Decision | Approved resolution |
|---|---|
| Q-01 | Two-phase compiler: image/CI first, calibrated manifests patched before merge |
| Q-02 | `w_mem` in byte-seconds/request; memory samples integrated over request counts |
| Q-03 | Explicit `b_2 = ΔL`; Holt updates begin at `t = 3` |
| Q-05 | Sandbox applies a temporary CFS quota; production keeps no CPU limit |
| Q-06 | Flask extraction included; benchmark stays FastAPI + Express |
| Q-07 | Per-framework middleware: ASGI (FastAPI), WSGI (Flask), Express; no proxy hop |
| Q-08 | Argo CD |
| Q-11 | Strip names/docstrings for hashing; re-profile changed routes plus their dependent downstream call graph |

Still open after the decisions:

| Follow-up | Impact | ID |
|---|---|---|
| `γ = 0.1` versus the report's `γ = 0.2` for `Δt_boot` | Controller adaptation behavior | Q-28 |
| Arm B's six-point sweep | **Retired**: included in the 480-run matrix | Q-29 |
| 20 Sprint 1 routes versus the 4-route benchmark spec | **Approved**: separate validation corpus; benchmark unchanged | Q-30 |
| `/healthz` assumption for arbitrary repositories | Probe generation | Q-31 |
| One `ε` across CPU and memory units | Calibration floor | Q-32 |
| Admission cap units (cores versus in-flight requests) | Admission control | Q-33 |
| Sandbox runtime: Docker versus K3s/containerd | Sprint 4 implementation | Q-34 |
| Node A/B calibration-to-deployment direction | Scenario 4 design | Q-35 |
| EWMA capacity update equation | Node portability | Q-36 |
| Convergence-error and significance definitions | Evaluation analysis | Q-37 |
| Memory-weight integration estimator | Calibration | Q-38 |
