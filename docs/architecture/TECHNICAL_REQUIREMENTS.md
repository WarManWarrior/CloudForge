# CloudForge — Technical Requirements

> **Status:** Requirements baseline derived from the project report. No application code exists yet.
> **Authoritative source:** [`docs/specifications/CloudForge_Project_Report.docx`](../specifications/CloudForge_Project_Report.docx).
> **Approved decisions:** [`DECISIONS.md`](DECISIONS.md) (2026-11-16) resolves `Q-01`–`Q-27`; remaining follow-ups are listed in [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md) §9.
> **Reading rule:** This report does not use RFC 2119 keywords. In this document, **MUST** means "explicitly required by the report"; **IMPLIED** means "directly necessary to satisfy a report statement but not stated verbatim". Requirements changed by an approved decision are marked with the decision ID.

---

## 1. Requirement identifiers

| Prefix | Area |
|---|---|
| `FR-GOV` | Onboarding, GitHub access, PR governance |
| `FR-AST` | Static code intelligence |
| `FR-CMP` | Artifact compilation |
| `FR-SBX` | Sandbox profiling and calibration |
| `FR-CTL` | Runtime telemetry and autoscaling |
| `FR-EVAL` | Experimental evaluation |
| `NFR-*` | Non-functional requirements |

Acceptance thresholds are quoted only where the report gives one. "No threshold specified" is a real status, not an omission by this document.

---

## 2. Functional requirements

### 2.1 Governance and onboarding

| ID | Requirement | Source | Verification |
|---|---|---|---|
| FR-GOV-01 | Onboard repositories through a **GitHub App OAuth** integration with **least-privilege** repository access and webhooks. | §9, §13; Q-23 | Installation-token scope review; webhook delivery test |
| FR-GOV-02 | Deliver every generated artifact through a **reviewable GitHub Pull Request**; do not mutate the user repository directly. | §3, §11.1 | PR created for each artifact set; no direct commits |
| FR-GOV-03 | The PR MUST contain the generated Dockerfile, CI/CD workflow, and Kubernetes manifests. | §3, §11.1; Q-01 | PR contents inspection |
| FR-GOV-04 | Perform **AST diff checks** as part of PR governance. | §9 | Changed-route report attached to PR/pipeline |
| FR-GOV-05 | Restrict sandbox execution to **allow-listed, user-owned repositories**. | §16.3 | Rejection test for non-allow-listed repository |
| FR-GOV-06 | Re-analyze repositories on subsequent commits and determine which routes changed. | §10 Phase 2, §11.3; Q-11 | Commit-to-commit diff test |

### 2.2 Static code intelligence

| ID | Requirement | Source | Verification |
|---|---|---|---|
| FR-AST-01 | Discover API routes in **Python (FastAPI, Flask)** using Python `ast` and in **JavaScript/TypeScript (Express)** using Tree-sitter. | §9, §10 Phase 1, §11.2, §17 | Fixture repositories with known route inventories |
| FR-AST-02 | Extract routes, route metadata, and **environment keys**. | O2, §11.2 | Route/environment-key inventory comparison |
| FR-AST-03 | Inspect each handler's **subtree and local call graph** when deriving features. | §10 Phase 1 | Feature extraction on nested-helper fixtures |
| FR-AST-04 | Produce a **2D static resource-vector prior** `v_i_static = [w_cpu, w_mem]` per route. | §3 Stage 1, §10 Phase 1 | Vector present for every discovered route |
| FR-AST-05 | CPU features MUST include **loop nesting depth, cryptographic calls, and synchronous serialization**. | §10 Phase 1 | Feature trace per route |
| FR-AST-06 | Memory features MUST include **in-memory collection allocations, file/buffer reads, and ORM result-set materializations**. | §10 Phase 1 | Feature trace per route |
| FR-AST-07 | Compute a **SHA-256 hash of each route handler's normalized AST subtree**. | §10 Phase 2, §11.3 | Stable hash across formatting-only commits |
| FR-AST-08 | Compare hashes between commits and queue changed routes **plus their dependent downstream call graph** for sandbox re-benchmarking. | §10 Phase 2; Q-11 | Unchanged routes are not re-profiled; downstream changes trigger re-profile |
| FR-AST-09 | Evaluate the static prior against empirical k6/cgroup costs on **20 routes from a separate validation corpus**; require **Spearman ρ ≥ 0.60 at p < 0.05 for CPU cost**. | §8 O1, §10 Phase 1; Q-30 | Sprint 1 statistical report |
| FR-AST-10 | If the gate fails, fall back to **uniform priors `w_i_static = 1.0`** plus **mandatory full-route orthogonal sandbox probing**. | §10 Phase 1 | Fallback-mode integration test |
| FR-AST-11 | In fallback mode, retain the AST parser for **route discovery and commit-aware AST hash diffing**. | §10 Phase 1 | Fallback-mode route/hash tests |
| FR-AST-12 | Provide route inventory, vectors, and hashes to the compiler and sandbox profiler. | §9 | Contract test on shared route record |
| FR-AST-13 | Normalize route ASTs by stripping variable names and docstrings before hashing. | Q-11 | Hash-stability and hash-change fixtures |

Report conflict resolved by Q-06: **O2** names only FastAPI and Express, while the scope table (§17) and feature list (§11.2) include Flask. The approved decision includes Flask extraction in Sprint 2.

### 2.3 Artifact compilation

| ID | Requirement | Source | Verification |
|---|---|---|---|
| FR-CMP-01 | Generate a **multi-stage, non-root** Dockerfile. | §10 Phase 2, O3 | Dockerfile inspection; build test |
| FR-CMP-02 | Generated Dockerfiles MUST pass **Hadolint**. | §9, O3, §13 | Hadolint exit status |
| FR-CMP-03 | Generate **CI/CD workflow** files for the target repository. | §3 Stage 2, §11.1 | Workflow exists and is syntactically valid for its platform |
| FR-CMP-04 | Generate production **Kubernetes manifests**. | §3 Stage 2, §9 | Manifests exist and deploy |
| FR-CMP-05 | Generated Kubernetes manifests MUST pass **Kubeconform**. | §9, O3, §13 | Kubeconform exit status |
| FR-CMP-06 | Set **CPU requests** to `C_max,cpu × θ_safety` (`θ_safety = 0.75`). | §10 Phase 2; Q-09 | Requests populated from calibration record |
| FR-CMP-07 | Leave **CPU limits unconstrained on latency-sensitive web pods** to avoid CFS bandwidth throttling. | §10 Phase 2 (Shetty et al. [3]) | Manifest inspection |
| FR-CMP-08 | Set **memory requests** to `ceil(M_idle + 1.15 × (M_peak − M_idle))`. | §10 Phase 3 | Arithmetic test against calibration record |
| FR-CMP-09 | Set **memory limits** to `ceil(1.30 × M_peak)`. | §10 Phase 3 | Arithmetic test against calibration record |
| FR-CMP-10 | Populate memory requests/limits from **Phase 3 calibration**, not static guesses. | §10 Phase 2 | No uncalibrated defaults in generated manifests |
| FR-CMP-11 | Compilation MUST be **deterministic** for identical inputs. | O3 | Same inputs produce byte-identical artifacts |
| FR-CMP-12 | Use **Jinja2** templates for artifact synthesis. | §9, §13 | Template inventory |
| FR-CMP-13 | Build images with **Docker BuildKit**. | §13, §10 Phase 2 | Build invocation/configuration |
| FR-CMP-14 | Submit generated artifacts through the PR review gate (see FR-GOV-02). | §11.1 | PR contents |
| FR-CMP-15 | Update manifests when calibration changes or a route is re-profiled. | §10 Phase 2 | Changed calibration propagates to PR |
| FR-CMP-16 | Use the **two-phase flow**: emit Dockerfile/CI first, then patch Kubernetes manifests with calibrated values in a second automated commit. | Q-01 | PR shows two commits; manifests contain calibrated values |
| FR-CMP-17 | Generate a **`/healthz` readiness probe** in the manifests. | Q-10 | Probe present; readiness observed; path validity per `Q-31` |

**Approved probe rule:** `Δt_boot` is measured from pod creation to the `PodReady` condition (Q-10, Q-21). For arbitrary repositories, whether `/healthz` can be assumed is tracked as `Q-31`.

**Approved sequencing (Q-01):** FR-CMP-04/06/08/09 are finalized after Stage 3 calibration; the initial PR carries the Dockerfile and CI workflow, and a second commit patches the manifests.

### 2.4 Sandbox profiling and calibration

| ID | Requirement | Source | Verification |
|---|---|---|---|
| FR-SBX-01 | Execute the workload in an **unprivileged sandbox** container inside a dedicated K3s namespace. | §10 Phase 3; Q-12 | Container security-option inspection; namespace isolation |
| FR-SBX-02 | Enforce **deny-all egress** in the sandbox namespace; explicitly block `169.254.169.254` and IPv6 link-local ranges. | §3 Stage 3, §10 Phase 3; Q-12 | Egress-denial tests to private, public, metadata, and IPv6 targets |
| FR-SBX-03 | Enforce **strict cgroup quotas**. | §16.3 | cgroup limit inspection |
| FR-SBX-04 | Run only repositories that pass the allow-list (FR-GOV-05). | §16.3 | Negative test |
| FR-SBX-05 | Measure cold-start readiness latency as `Δt_boot = t(PodReady condition) − t(PodCreated)`. | §3 Stage 3, §10 Phase 3; Q-21 | Timer output per calibration run |
| FR-SBX-06 | Generate load with **Grafana k6** using an **orthogonal schedule**: each route driven across independent concurrency steps while other routes stay at baseline. | §10 Phase 3, §11.4 | Probe schedule inspection; collinearity check |
| FR-SBX-07 | Collect observations across `m` windows: `X` (route request rates/counts), `y_cpu`, and `y_mem`. | §10 Phase 3 | Observation matrices present |
| FR-SBX-08 | Derive `y_cpu` from cgroup v2 `cpu.stat` **`usage_usec`**. | §10 Phase 3 | Metric-source test |
| FR-SBX-09 | Derive `y_mem` as active working-set memory increments above **idle baseline `M_idle`**, using `memory.current` and `memory.peak`; integrate over request counts so `w_mem` is byte-seconds/request. | §10 Phase 3; Q-02, Q-38 | Metric-source and dimensional test |
| FR-SBX-10 | Calibrate CPU route weights with **Prior-Centered Residual Ridge Regression**. | §3 Stage 3, §10 Phase 3, §11.5 | Regression unit tests |
| FR-SBX-11 | Calibrate memory route weights with the same residual-ridge procedure. | §10 Phase 3, O4 | Regression unit tests |
| FR-SBX-12 | Apply the floor `w_d_cal = max(ε_d, w_d_static + Δw_d*)`, with unit-appropriate `ε_cpu`/`ε_mem`. | §10 Phase 3; Q-32 | Edge-case test |
| FR-SBX-13 | Determine `C_max,cpu` as the maximum sustained CPU rate before **`nr_throttled / nr_periods > 5%`** or **sandbox p95 latency > 2× baseline**, using a temporary sandbox CFS quota. | §10 Phase 3; Q-05 | Capacity measurement report |
| FR-SBX-14 | Determine `M_peak` as the highest `memory.peak` under safe concurrency (separate concurrency definition per `Q-02`). | §10 Phase 3; Q-02 | Calibration record inspection |
| FR-SBX-15 | Derive `C_max,mem = memory.requests − M_idle`. | §10 Phase 3 | Arithmetic test |
| FR-SBX-16 | Persist calibration outputs: `Δt_boot`, `w_cal`, `C_max,cpu`, `C_max,mem`, `M_idle`, `M_peak`, memory requests/limits. | §9, §10 Phases 3–4 | Calibration record available to compiler and controller |
| FR-SBX-17 | Re-benchmark changed routes and their dependent downstream call graph (FR-AST-08). | §10 Phase 2; Q-11 | Unchanged routes reuse prior calibration |
| FR-SBX-18 | Provide a repeatable probe harness suitable for the four experimental scenarios. | §18.1 | Scenario runs reproducible |
| FR-SBX-19 | Isolate sandbox networking with a Kubernetes `NetworkPolicy`; verify the K3s CNI enforces it. | §13; Q-12 | Policy inspection; enforcement test |
| FR-SBX-20 | Read cgroup counters from inside the K3s sandbox; define the mount/metrics mechanism. | Q-34 | `cpu.stat`/`memory.peak` available during a probe run |

### 2.5 Runtime telemetry and autoscaling

| ID | Requirement | Source | Verification |
|---|---|---|---|
| FR-CTL-01 | Record **per-route arrival rates `λ_i(t)`** over each telemetry window. | §10 Phase 4, §11.7 | Telemetry output per route |
| FR-CTL-02 | Default telemetry window `τ = 5 s`. | §10 Phase 4 | Configuration default |
| FR-CTL-03 | Compute effective demand `L_d(t) = Σ_i w_{i,d}_cal × λ_i(t)` for `d ∈ {cpu, mem}`. | §10 Phase 4 | Unit test against known rates/weights |
| FR-CTL-04 | Initialize level `l_d,1 = L_d(1)` and trend `b_d,1 = 0`; after two intervals set `b_d,2 = L_d(2) − L_d(1)`; begin updates at `t = 3`. | §10 Phase 4; Q-03 | Warmup trace |
| FR-CTL-05 | Apply Holt updates with `α = 0.4`, `β = 0.2`: `l_d,t = αL_d(t) + (1−α)(l_d,t−1 + b_d,t−1)` and `b_d,t = β(l_d,t − l_d,t−1) + (1−β)b_d,t−1`. | §10 Phase 4; Q-03, Q-04 | Time-series unit tests |
| FR-CTL-06 | Forecast `L_hat_d(t + Δt_boot) = max(0, l_d,t + (Δt_boot/τ) × b_d,t)`. | §10 Phase 4 | Forecast unit tests |
| FR-CTL-07 | Apply the **first-binding replica rule**, taking the maximum of the CPU and memory replica estimates. | §10 Phase 4, §11.6 | Decision unit tests |
| FR-CTL-08 | Clip replicas to `[N_min, N_max] = [1, 20]` and use `θ_safety = 0.75`. | §10 Phase 4; Q-04 | Boundary tests |
| FR-CTL-09 | Scale the workload through the **Kubernetes Python client**. | §9, §13 | Integration test against K3s |
| FR-CTL-10 | Enforce **boot-window concurrency admission caps** and shed excess requests with **HTTP 429** and `Retry-After: 5`. | §9, §11.7, §16.2; Q-20 | Load test during a cold-start window |
| FR-CTL-11 | Update `Δt_boot` on observed scale-up with the report's `γ = 0.2` unless `Q-28` approves `0.1` for boot latency as well. | §10 Phase 4; Q-28 | EWMA unit test |
| FR-CTL-12 | Adapt `C_max,cpu` and `C_max,mem` from observed per-pod cgroup utilization ratios using EWMA with `γ_cap = 0.1`; define the observation and update equation per `Q-36`. | §10 Phase 4; Q-04, Q-36 | Convergence test on Scenario 4 |
| FR-CTL-13 | Observe actual pod readiness delay whenever a pod scales up. | §10 Phase 4 | Event trace |
| FR-CTL-14 | Use sandbox-calibrated weights and capacities, not static-only weights, in the controller. | §3 Stage 4, §10 Phase 4 | Controller config trace |
| FR-CTL-15 | Deploy the workload through **Argo CD** pull-based GitOps. | §3 Stage 4; Q-08 | Deployment trace |
| FR-CTL-16 | Sustain control operation after the two-tick warmup (`2τ = 10 s`) with a non-zero trend estimate. | §10 Phase 4 | Warmup trace |
| FR-CTL-17 | Apply a **60-second scale-down cooldown**. | Q-16 | Timing test |
| FR-CTL-18 | Disable native HPA for Arms F/G; Arm E uses default HPA. | Q-22 | Per-arm deployment inspection |

### 2.6 Experimental evaluation

| ID | Requirement | Source | Verification |
|---|---|---|---|
| FR-EVAL-01 | Evaluate **two multi-route applications**: one FastAPI, one Express.js, each with the approved 4-route spec. | §18.1; Q-24 | Application fixtures |
| FR-EVAL-02 | Each application contains the four identical semantic routes: **Health/Static JSON, PBKDF2/bcrypt CPU-heavy, Matrix/JSON serializer, memory-heavy buffer aggregation**. | §18.1; Q-24 | Route inventory |
| FR-EVAL-03 | Run four scenarios: gradual heavy-route ramp, mixed bimodal shift, post-commit mutation, cross-node transfer. | §18.1 | Scenario definitions and run logs |
| FR-EVAL-04 | Compare **seven arms A–G**. | §18.2 | Arm configuration matrix |
| FR-EVAL-05 | Run the approved **480-run matrix**: 12 configurations (7 arms, with Arm B's six sweep points) × 4 scenarios × 2 apps × 5 repetitions. | §18.1; Q-14 | Run count; Arm B sweep included |
| FR-EVAL-06 | Report **mean, standard deviation, and bootstrap 95% confidence intervals**; use paired run seeds. | §18.1; Q-15 | Results tables |
| FR-EVAL-07 | Record p95/p99 latency, 5xx/429 rates, pod-seconds, memory-GB-seconds, OOMKills, `memory.peak`, throttle ratio, Spearman ρ, MAPE, and EWMA convergence error. | §18.3 | Metrics export |
| FR-EVAL-08 | Plot the **cost vs p99 latency Pareto curve** against Arm B. | §18.3, §19; Q-14 | Pareto plot |
| FR-EVAL-09 | Demonstrate **zero Exit Code 137 / OOMKilled** events within calibrated concurrency limits. | §19.3 | Kernel counter report |
| FR-EVAL-10 | Demonstrate measurable EWMA convergence improvement between Arm F and Arm G under Scenario 4. | §19.4; Q-35, Q-37 | Cross-node results |

---

## 3. Non-functional requirements

### 3.1 Performance and timeliness

| ID | Requirement | Source |
|---|---|---|
| NFR-PERF-01 | Telemetry/control window defaults to `τ = 5 s`; scaling decisions are evaluated per window. | §10 Phase 4 |
| NFR-PERF-02 | Forecast horizon MUST equal the measured `Δt_boot`; the report's observed baseline for container boot is **15–45 s**. | §4.5, §10 Phase 4 |
| NFR-PERF-03 | The controller MUST produce a decision within each telemetry window after warmup; no other latency budget is specified. | IMPLIED |
| NFR-PERF-04 | The system MUST handle the route counts of the benchmark applications and the separate 20-route validation corpus; no explicit maximum route count is specified. | §8 O1, §18.1; Q-30 |

### 3.2 Reliability and safety

| ID | Requirement | Source |
|---|---|---|
| NFR-REL-01 | No OOMKills within calibrated concurrency limits. | §19.3 |
| NFR-REL-02 | During an instantaneous spike that cannot be served within `Δt_boot`, shed load with HTTP 429 and `Retry-After: 5` rather than crash pods. | §16.2; Q-20 |
| NFR-REL-03 | Forecasts are clamped to non-negative demand (`max(0, ...)`). | §10 Phase 4 |
| NFR-REL-04 | Calibrated weights are floored at unit-appropriate `ε_cpu`/`ε_mem`. | §10 Phase 3; Q-32 |
| NFR-REL-05 | Artifact generation is deterministic for identical inputs. | O3 |
| NFR-REL-06 | Scale-down waits for a 60-second cooldown. | Q-16 |

### 3.3 Security

| ID | Requirement | Source |
|---|---|---|
| NFR-SEC-01 | Least-privilege GitHub App access with webhooks, short-lived installation tokens, `contents: write`, and `pull-requests: write`. | §9; Q-23 |
| NFR-SEC-02 | Generated images run as **non-root**. | §10 Phase 2, O3 |
| NFR-SEC-03 | Untrusted code executes only inside an unprivileged, cgroup-quota-limited sandbox in a dedicated K3s namespace. | §10 Phase 3, §16.3; Q-12 |
| NFR-SEC-04 | Sandbox egress is deny-all; `169.254.169.254` and IPv6 link-local ranges are explicitly blocked. | §3 Stage 3, §10 Phase 3; Q-12 |
| NFR-SEC-05 | Sandbox execution is restricted to allow-listed, user-owned repositories. | §16.3 |
| NFR-SEC-06 | All artifacts pass a human PR review gate before merge/deploy. | §11.1 |
| NFR-SEC-07 | Secrets are read from environment secrets; telemetry is retained for 7 days. | Q-26 |

Residual risks (metadata access, CNI enforcement, container escape) remain tracked in `R-01`/`R-02`; the approved policy reduces but does not eliminate them.

### 3.4 Portability and environment

| ID | Requirement | Source |
|---|---|---|
| NFR-PORT-01 | Correct sandbox parameters for target-node differences using online EWMA. | §10 Phase 4, §19.4 |
| NFR-PORT-02 | Run on **Linux with cgroups v2**; profiling depends on `cpu.stat`, `memory.current`, `memory.peak`, and throttle counters. Development baseline is Ubuntu WSL2 with cgroup v2. | §10 Phase 3, §13; Q-25 |
| NFR-PORT-03 | Target **K3s / k3d**, with Node A as a standard worker (2 vCPU reference) and Node B constrained (1 vCPU, throttled disk). | §13, §18.1; Q-19 |
| NFR-PORT-04 | Build with Docker BuildKit; sandbox runtime mechanism per `Q-34`. | §13 |
| NFR-PORT-05 | Support Python 3.11+ runtime. | §13 |

### 3.5 Maintainability and modularity

| ID | Requirement | Source |
|---|---|---|
| NFR-MAINT-01 | Keep the architecture **modular** and aligned with the project specification. | Lead Engineer constraint |
| NFR-MAINT-02 | Do not introduce additional frameworks or major dependencies without approval. | Lead Engineer constraint |
| NFR-MAINT-03 | Keep control-plane analysis, compilation, profiling, and runtime control separable. | §9 |

### 3.6 Observability

| ID | Requirement | Source |
|---|---|---|
| NFR-OBS-01 | Export per-route arrival rates for the controller and experiment analysis. | §9, §18.3 |
| NFR-OBS-02 | Collect cgroup v2 CPU, memory, and throttling counters. | §10 Phase 3, §18.3 |
| NFR-OBS-03 | Use Prometheus for metrics and Grafana for visualization. | §13, §18.3 |
| NFR-OBS-04 | Measure boot latency and forecast error for each deployment. | §18.3 |

Metric names, label schemas, and scrape cadence must be designed; cgroup `memory.current` is scraped every 1 second (Q-21) and telemetry is retained for 7 days (Q-26).

### 3.7 Statistical validity and reproducibility

| ID | Requirement | Source |
|---|---|---|
| NFR-STAT-01 | Sprint 1 gate uses Spearman ρ ≥ 0.60 at p < 0.05 over 20 routes. | §8 O1, §10 Phase 1 |
| NFR-STAT-02 | Each arm/scenario uses N = 5 runs with **bootstrap 95% confidence intervals** and **paired run seeds** across arms. | §18.1; Q-14, Q-15 |
| NFR-STAT-03 | Report MAPE for demand forecasts (zero-demand windows excluded) and EWMA convergence error for Scenario 4; convergence/significance definitions per `Q-37`. | §18.3; Q-15, Q-37 |
| NFR-STAT-04 | Preserve experiment configuration, run seeds, and raw metrics for reproducibility. | IMPLIED (academic evaluation); Q-15 |

The report does not define the convergence-error formula, the arm-comparison significance test, or a multiple-comparison policy; see `Q-37`.

### 3.8 Usability and governance

| ID | Requirement | Source |
|---|---|---|
| NFR-USA-01 | The primary developer interaction is a GitHub Pull Request, not a proprietary dashboard. | §3, §11.1 |
| NFR-USA-02 | Full React UI polish is **not** required for the 16-week deliverable; the approved minimum is API + GitHub PR automation with Prometheus/Grafana status. | §17, §21; Q-18 |

---

## 4. Data contracts (minimum implied)

These are not schemas mandated by the report; they are the minimum information flow the pipeline requires.

### 4.1 Route record

- Framework and repository/commit identity
- HTTP method and route path
- Handler subtree reference and normalized AST SHA-256
- Environment keys referenced by the handler
- Static CPU and memory weights
- Calibration status (probed / reused / pending)

### 4.2 Calibration record

- Repository, commit, and set of route hashes
- `Δt_boot`
- Observation matrices `X`, `y_cpu`, `y_mem` (or sufficient statistics)
- `w_cpu_cal`, `w_mem_cal`
- `C_max,cpu`, `C_max,mem`
- `M_idle`, `M_peak`
- Memory request and limit values
- Timestamp and sandbox/node profile

### 4.3 Telemetry window

- Window start/end and `τ`
- Per-route `λ_i(t)`
- Optional per-pod cgroup utilization samples used for EWMA

### 4.4 Scaling decision

- Demand `L_cpu(t)`, `L_mem(t)`
- Forecasts `L_hat_cpu`, `L_hat_mem`
- Binding resource
- `N_desired`
- Updated `Δt_boot`, `C_max,cpu`, `C_max,mem`

---

## 5. Constraints and assumptions

1. **Language/runtime:** Python 3.11+, FastAPI, Pydantic v2, SQLite. CloudForge is not a Node.js application.
2. **Analyzed workloads:** stateless Python and JS/TS web/API tiers only.
3. **Host OS:** Linux with cgroups v2 is required for sandbox profiling. Approved baseline is **Ubuntu WSL2 with cgroup v2 enabled** (`Q-25`); the host desktop remains Windows.
4. **Orchestration:** K3s/k3d; Kubernetes Python client for scaling. Node A (2 vCPU) and Node B (1 vCPU with throttled disk) define Scenario 4 (`Q-19`).
5. **Build:** Docker BuildKit for images; the sandbox runs as a K3s pod (mechanism per `Q-34`).
6. **Validation tools:** Hadolint and Kubeconform are mandatory gates.
7. **External access:** GitHub App with least privilege; webhooks; sandbox restricted to allow-listed repositories.
8. **No new frameworks** without Lead Engineer approval.
9. **Parameters are provisional but frozen:** the values in `DECISIONS.md` §2 are Day-One defaults held in configuration, not scattered literals.

---

## 6. Verification strategy

| Layer | Verification | Report anchor |
|---|---|---|
| L0 validation spike | 20-route Spearman correlation from the separate validation corpus; ρ ≥ 0.60 at p < 0.05 | §8 O1, §10 Phase 1; Q-30 |
| L1 AST | Fixture repositories with known routes, features, hashes; formatting-only commit produces no re-profile; caller-closure change does trigger re-profile | §10 Phase 2, O2; Q-11 |
| L2 compiler | Hadolint and Kubeconform pass; deterministic artifact comparison; non-root inspection; two-commit PR shape | §10 Phase 2, O3; Q-01 |
| L3a sandbox | Egress-denial test (private, public, metadata, IPv6); cgroup quota test; `Δt_boot` timer; orthogonal schedule validation | §10 Phase 3; Q-12, Q-21 |
| L3b calibration | Regression unit tests; arithmetic checks for requests/limits/capacities; capacity threshold tests; dimensional check on `w_mem` | §10 Phase 3, O4; Q-02, Q-38 |
| L4 controller | Holt unit tests (warmup at `t = 2`, updates from `t = 3`); first-binding boundary tests; admission 429 test with `Retry-After`; EWMA unit/convergence tests; cooldown test | §10 Phase 4, O5; Q-03, Q-16, Q-36 |
| End-to-end | 480-run matrix: 12 configurations × 4 scenarios × 2 apps × 5 repetitions | §18; Q-14 |
| Security | Allow-list rejection; deny-all egress; non-root image; secret handling | §16.3; Q-12, Q-26 |
| Reproducibility | Experiment config, paired seeds, and raw metrics retained | NFR-STAT-04; Q-15 |
| Portability | Node A/B cross-node convergence comparison | §18.1, §19.4; Q-19, Q-35 |

Test framework, directory layout, and exact commands do not exist yet and must be established with the implementation scaffold.

---

## 7. Traceability to objectives

| Objective | Requirements |
|---|---|
| O1 — AST-to-cost validation spike with pass/fail gate | FR-AST-09, FR-AST-10, FR-AST-11, FR-EVAL-07, NFR-STAT-01 |
| O2 — Static code intelligence | FR-AST-01…FR-AST-08, FR-AST-12, FR-AST-13 |
| O3 — Deterministic compilation and commit-aware diffing | FR-AST-07, FR-AST-08, FR-CMP-01…FR-CMP-17 |
| O4 — Empirical CPU and memory sandbox right-sizing | FR-SBX-01…FR-SBX-20 |
| O5 — Boot-time-shifted scaling and multi-arm evaluation | FR-CTL-01…FR-CTL-18, FR-EVAL-01…FR-EVAL-10 |

---

## 8. Explicitly out of scope

From report §17 and §21:

- C++/Java legacy monoliths.
- Horizontal consensus replication of stateful relational databases.
- Spatio-temporal GNN (ST-GNN) integration and PyTorch Geometric experiments.
- Full React visualization dashboard polish.
- Automated rollout undo on Prometheus 5xx breaches.
- eBPF socket tracing.
- Historical production-trace learning, VPA-style right-sizing, and deep-learned autoscalers.

---

## 9. Decision impact summary

All 27 original questions are **approved**; the binding text is in [`DECISIONS.md`](DECISIONS.md). This section records how the approvals changed the requirements above, then lists the follow-ups that still constrain later layers.

### 9.1 Approved changes that alter requirements

| Topic | Approved effect on this document | ID |
|---|---|---|
| Stage 2 / Stage 3 ordering | FR-CMP-16 added; FR-CMP-04/06/08/09 finalized after calibration | Q-01 |
| Memory demand units | `w_mem` in byte-seconds/request; FR-SBX-07/09/15 reworded | Q-02 |
| Holt `t = 2` initialization | FR-CTL-04/05 fixed to explicit `b_2 = L(2) − L(1)`, updates from `t = 3` | Q-03 |
| Numeric parameters | FR-CTL-05/08 and §3.2 contain the frozen defaults | Q-04 |
| CPU capacity measurement | FR-SBX-13 uses a temporary sandbox CFS quota; FR-CMP-07 keeps production limits unset | Q-05 |
| Flask scope | FR-AST-* now cover Flask extraction in Sprint 2 | Q-06 |
| Express telemetry | FR-CTL-* assume per-framework middleware: ASGI (FastAPI), WSGI (Flask), Express | Q-07 |
| GitOps controller | FR-CTL-15 names Argo CD | Q-08 |
| CPU request derivation | FR-CMP-06 defines `C_max,cpu × θ_safety`; FR-CMP-08 includes `M_idle` | Q-09 |
| Probe generation | FR-CMP-17 mandates `/healthz` readiness; `Δt_boot` is `PodReady − PodCreated` | Q-10 |
| AST normalization | FR-AST-13 added; FR-AST-08 covers the dependent downstream call graph | Q-11 |
| Sandbox egress mechanism | FR-SBX-02/19 and NFR-SEC-04 use a deny-all K3s `NetworkPolicy` plus explicit metadata/link-local blocks | Q-12 |
| Memory correlation gate | FR-AST-09 is CPU-only and blocking; memory ρ tracked in FR-EVAL-07 | Q-13 |
| Experiment matrix | FR-EVAL-05 fixed at 480 runs; FR-EVAL-06 adds bootstrap CIs and paired seeds | Q-14, Q-15 |
| Scale-down and stabilization | FR-CTL-17 and NFR-REL-06 add the 60-second cooldown; fallback priors stay dimensionally valid | Q-16 |
| Route lifecycle | New routes use a uniform prior until async calibration | Q-17 |
| Minimal UI | FR-GOV-02 plus Prometheus/Grafana dashboards are the deliverable; no separate UI requirement | Q-18 |
| Scenario 4 node profiles | NFR-PORT-03 names Node A (standard worker) and Node B (constrained) | Q-19 |
| Admission cap | FR-CTL-10 and NFR-REL-02 enforce in-flight concurrency with `429` + `Retry-After: 5`; units per `Q-33` | Q-20 |
| Timestamps | FR-SBX-05 uses PodCreated/PodReady; memory scraped at 1 s, peak per run | Q-21 |
| HPA coexistence | FR-CTL-18 records per-arm controller ownership | Q-22 |
| GitHub permissions | NFR-SEC-01 records least privilege, webhooks, short-lived installation tokens | Q-23 |
| Benchmark applications | FR-EVAL-01/02 use the four identical semantic routes | Q-24 |
| Development environment | NFR-PORT-02 requires Ubuntu WSL2 with cgroup v2 validation | Q-25 |
| Security and retention | NFR-SEC-07 adds 7-day telemetry retention and environment secrets | Q-26 |
| Product naming | Document set standardized on CloudForge; legacy references purged | Q-27 |

### 9.2 Follow-ups that still change requirements when answered

Q-30 is approved (separate 20-route validation corpus). The remaining follow-ups are listed below.

| Topic | Why it is still unresolved | Blocks | ID |
|---|---|---|---|
| `γ = 0.1` versus `γ = 0.2` for `Δt_boot` | Decision did not distinguish boot from capacity adaptation | Sprint 6–7 | Q-28 |
| Arm B six-point sweep | **Retired**: the 480-run matrix includes all six configurations | — | Q-29 |
| 20-route Sprint 1 corpus | **Approved**: separate validation corpus; benchmark apps stay at 4 routes | — | Q-30 |
| `/healthz` for arbitrary repositories | Probe mandates a path the repository may not expose | Sprint 3 | Q-31 |
| One `ε` across CPU and memory units | Floor units differ; fallback priors must stay dimensionally valid | Sprint 5 | Q-32 |
| Admission cap formula | Cap is in-flight concurrency; the cores→requests conversion is unstated | Sprint 7 | Q-33 |
| Sandbox runtime | Report names Docker; Q-12 places the sandbox in K3s | Sprint 4 | Q-34 |
| Node A/B calibration direction | Not stated | Sprint 7–8 | Q-35 |
| EWMA capacity update equation | `γ` alone does not define `C_obs` | Sprint 7 | Q-36 |
| Convergence error and significance tests | Definitions absent | Sprint 8 | Q-37 |
| Memory-weight estimator | Integration formula not written down | Sprint 5 | Q-38 |

**Sprint 1 gate:** no follow-up now blocks the start of Sprint 1; Q-30 is approved. Every remaining follow-up blocks a later sprint.
