# CloudForge — Approved Decisions

> **Status:** Finalized and approved by the Lead Engineer.
> **Recorded:** 2026-11-16. **Revision 2:** 2026-11-16 (final technical decisions). **Revision 3:** 2026-11-29 (Sprint 1–8 reconciliation: `Q-28` and `Q-31`–`Q-38` approved; Sprint 1 Layer 0 holdout gate recorded). **Revision 4:** 2026-12-04 (post-audit Gate A–D reconciliation: valid Gate A statistical FAIL with Q-13 fallback active, Gate B live k3d PASS, Gate C calibrated-simulation evidence, Gate D hardening invariants). **Revision 5:** 2026-12-06 (Sprint 11A tiered onboarding, BYOD Hadolint policy, relaxed security context, Tier 2 `n_max`, and the Sprint 11E high-scale Modular IaC track).
> **Source:** Lead Engineer documents *"CloudForge — Decisions and Technical Resolutions"* and *"CloudForge — Final Approved Technical Decisions (Q-01 to Q-27)"*. Where the two differ, **Revision 2 is authoritative**.
> **Authority:** This file resolves `Q-01`–`Q-27` in [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md). It also records the approval of follow-up `Q-30` and the retirement of `Q-29`. The project report remains authoritative except where a deliberate deviation is recorded here. Any remaining ambiguity is tracked as a **follow-up** (`Q-28` onward) and is not silently assumed.

> **Revision 2 deltas (apply everywhere):**
>
> - `Q-07`: telemetry is **ASGI for FastAPI, WSGI for Flask, native Express middleware** (Flask is WSGI, not ASGI).
> - `Q-10`/`Q-21`: `/healthz` probe retained; `Δt_boot = t(PodReady condition) − t(PodCreated)`.
> - `Q-11`: re-profiling covers modified routes **and their dependent downstream call graph**.
> - `Q-14`: the matrix is **480 runs** — 12 configurations (7 arms, with Arm B's six sweep points) × 2 apps × 4 scenarios × 5 repetitions.
> - `Q-16`/`Q-20`: admission is an in-flight concurrency limit at the gateway; **fallback priors must be dimensionally valid**.
> - `Q-24`: route names fixed to Health/Static JSON, PBKDF2/bcrypt, matrix/JSON serializer, memory-heavy buffer aggregation.
> - `Q-27`: all legacy-name references are purged.

---

## 1. Resolved decisions

| ID | Decision | Recorded resolution |

|---|---|---|
| Q-01 | Stage 2/3 ordering | **Two-phase compiler.** Sprint 3 emits the Dockerfile and CI/CD workflow and opens the initial PR. After Sprint 5 calibration, a second automated commit patches the Kubernetes manifests with calibrated requests/limits before merge approval. |
| Q-02 | Memory demand units | Preserve the report's linear form. Define `w_i,mem` in **byte-seconds per request**. Sandbox calibration integrates memory working-set samples over request arrival counts so `L_mem` is dimensionally consistent with `C_max,mem` in bytes. |
| Q-03 | Holt initialization | Set `b_d,2 = L_d(2) − L_d(1)` explicitly at the end of the two-tick warmup. Apply standard level/trend updates starting at **`t = 3`**. |
| Q-04 | Numeric parameters | Freeze provisional defaults in `config.yaml`: `α = 0.4`, `β = 0.2`, `λ_d = 1.0`, `ε = 0.01`, `θ_safety = 0.75`, `N_min = 1`, `N_max = 20`, `γ = 0.1`. |
| Q-05 | CPU capacity measurement | Sandbox applies a temporary strict CFS quota and observes `nr_throttled / nr_periods > 5%`. Production pods keep unconstrained CPU limits and inherit calibrated CPU requests. |
| Q-06 | Flask scope | Include Flask route extraction in Sprint 2 alongside FastAPI and Express. The formal benchmark remains FastAPI + Express. |
| Q-07 | Express telemetry | Per-framework middleware: **ASGI for FastAPI**, **WSGI for Flask**, and native middleware for **Express.js**. All emit identical structured telemetry. No proxy hop. |
| Q-08 | GitOps | **Argo CD** on the K3s cluster for pull-based GitOps deployment. |
| Q-09 | CPU request formula | `requests.cpu = C_max,cpu × θ_safety` (with `θ_safety = 0.75`). Memory requests explicitly include the `M_idle` baseline margin. |
| Q-10 | Readiness probes | Generate a standardized `/healthz` readiness probe. `Δt_boot` runs from pod creation to the `PodReady` condition. |
| Q-11 | AST normalization and scope | Canonicalize by stripping variable names and docstrings before hashing. Re-profile changed routes **and their dependent downstream call graph**. |
| Q-12 | Sandbox isolation | Run the sandbox (cgroup v2) inside a dedicated K3s namespace with a deny-all-egress `NetworkPolicy`; explicitly verify drops for `169.254.169.254` and IPv6 link-local ranges. |
| Q-13 | Memory correlation gate | Formal `ρ ≥ 0.60` gate remains CPU-only and blocking for Sprint 1. Track memory correlation for diagnostics without blocking deployment. |
| Q-14 | Experiment matrix | **480-run matrix**: 12 configurations (7 arms, with Arm B's six sweep points) × 2 applications × 4 scenarios × 5 repetitions. |
| Q-15 | Statistical plan | Bootstrap 95% confidence intervals; paired run seeds across arms; exclude zero-demand windows from MAPE; document the limited power of `N = 5`. |
| Q-16 | Scale-down stabilization | 60-second cooldown before executing scale-down. Fallback priors must remain dimensionally valid if AST parsing fails. |
| Q-17 | Route lifecycle | New routes use a conservative uniform prior until the next asynchronous sandbox calibration cycle. |
| Q-18 | Minimum UI | API + GitHub PR automation only. Status is visible through Prometheus/Grafana dashboards. |
| Q-19 | Scenario 4 node profiles | Node A: standard K3s worker. Node B: constrained 1 vCPU worker with throttled disk I/O. |
| Q-20 | Admission cap | Enforce a calibrated **in-flight concurrency** admission limit at the gateway; return HTTP `429` with `Retry-After: 5` when load exceeds active pod capacity. Formula units per `Q-33`. |
| Q-21 | Boot timestamps | `Δt_boot = t(PodReady condition) − t(PodCreated)`. Scrape cgroup `memory.current` every 1 second; `memory.peak` is the per-run ceiling. |
| Q-22 | HPA coexistence | Arms F and G use only the CloudForge Holt controller; native HPA disabled. Arm E uses the default Kubernetes HPA. |
| Q-23 | GitHub integration | GitHub App webhooks with least-privilege permissions and short-lived installation tokens: `contents: write`, `pull-requests: write`. |
| Q-24 | Benchmark applications | 4 identical semantic routes per application: (1) Health/Static JSON, (2) PBKDF2/bcrypt CPU-heavy, (3) Matrix/JSON serializer, (4) memory-heavy buffer aggregation. Applied to FastAPI and Express. |
| Q-25 | Development environment | Ubuntu WSL2 with cgroup v2 validation is the mandatory local environment for sandbox profiling. |
| Q-26 | Security and retention | SQLite state stored locally; telemetry purged after 7 days; GitHub App private keys via environment secrets. |
| Q-27 | Product naming | Standardize exclusively on **CloudForge** in documentation, code, and thesis; purge all legacy-name references. |

---

## 2. Frozen parameter defaults

These values are approved as Day-One defaults and must live in configuration, not in scattered literals.

| Parameter | Value | Notes |
|---|---|---|
| `α` (Holt level) | `0.4` | Provisional |
| `β` (Holt trend) | `0.2` | Provisional |
| `λ_d` (ridge) | `1.0` | Same value for CPU and memory unless later sensitivity analysis says otherwise |
| `ε_cpu` (weight floor) | `1.0e-5` | Unit-corrected (`0.01 ms/req`) from `0.01` after Sprint 1 empirical range (`0.23–9.25 ms/req`); `Q-32` |
| `ε_mem` (weight floor) | `64.0` | Byte-seconds/request (`Q-32`) |
| `θ_safety` | `0.75` | Used in CPU request formula and replica rule |
| `N_min` | `1` | |
| `N_max` | `20` | |
| `γ_boot` (EWMA) | `0.2` | Boot-latency adaptation (`Q-28` Option 1) |
| `γ_cap` (EWMA) | `0.1` | Capacity adaptation (`Q-28` Option 1, `Q-04`) |
| `τ` | `5 s` | Report default |
| Warmup | `2τ = 10 s` | Trend initialized at `t = 2`, updates begin `t = 3` |
| CPU capacity threshold | `5%` throttled periods or `2×` baseline p95 | Report |
| Memory request headroom | `1.15 ×` peak increment | Report |
| Memory limit headroom | `1.30 ×` peak | Report |
| Scale-down cooldown | `60 s` | Decision |
| Telemetry retention | `7 days` | Decision |

---

## 3. Follow-up questions and Sprint 1–8 resolutions

`Q-30` was **approved** prior to Sprint 1, `Q-29` was **retired**, and **`Q-28` and `Q-31`–`Q-38` are now all approved** as of Revision 3 (2026-11-29). No open questions remain.

### Sprint 1 Layer 0 Validation Gate — **VALID STATISTICAL FAIL; Q-13 FALLBACK ACTIVE**

- **Active attempt:** `20261204T072257Z-cycle1-7cf2d8c`.
- **Status:** `valid=true`, `passed=false`, `status=valid_fail`.
- **CPU result:** `ρ_cpu = 0.7834`, `p(threshold) = 0.079892`; per-framework `ρ = [0.7632, 0.8924]`.
- **Gate rule:** the pre-registered rule requires `ρ ≥ 0.60` **and** `p < 0.05`; the attempt therefore FAILS.
- **Q-13 fallback:** `fallback.cpu = true` and `fallback.memory = true`. Memory diagnostic: `ρ_mem = 0.4912`, `p(threshold) = 0.682332`.
- **Cycle 2:** skipped by Lead Engineer decision (Path 1). The earlier “one-shot holdout PASS” wording is superseded by this transparent attempt-log record; no PASS is claimed.
- **Evidence:** `artifacts/sprint1/LATEST.json` and the active attempt artifacts.

### Q-28 — Does `γ = 0.1` replace the report's `γ = 0.2` for `Δt_boot`? — **APPROVED (Option 1)**

Split into `γ_boot = 0.2` (Report §10 Phase 4) and `γ_cap = 0.1` (`Q-04`), stored in `config/defaults.yaml` and `AutoscalerConfig`.

---

### Q-29 — How does Arm B's six-point sweep fit the experiment matrix? — **RETIRED**

**Resolution (Revision 2):** Option 1 is adopted. Q-14 now specifies **480 runs**: 12 configurations (the seven arms, with Arm B expanded into its six sweep points) × 2 applications × 4 scenarios × 5 repetitions.

Arm B is therefore executed *inside* the main matrix, not as a separate sweep. The 480-run total includes all six `3 thresholds × 2 minReplicas` configurations across both applications and all four scenarios.

**Blocking:** none.

---

### Q-30 — How are 20 routes obtained if each benchmark app has only 4 routes? — **APPROVED**

**Conflict:** Sprint 1 requires scoring **20 routes** across FastAPI/Express (§8 O1, §10 Phase 1). The approved benchmark spec defines **4 routes per application**, i.e. 8 routes across the two apps.

**Approved resolution (2026-11-16): Option 2.**
Keep the 4-route benchmark applications unchanged and build a **separate 20-route validation corpus** for the Sprint 1 Spearman gate. The validation corpus is a distinct fixture set and must not alter the benchmark applications used by the seven-arm evaluation.

**Consequences:**

- The 4-route spec remains the benchmark design (Q-24).
- Sprint 1 scores 20 routes drawn from the validation corpus, spanning FastAPI and Express.
- The corpus composition and route-class mix are recorded before the gate runs, so the result is reproducible.

**Blocking:** none. Sprint 1 is unblocked.

---

### Q-31 — Can CloudForge assume every target application exposes `/healthz`? — **APPROVED (Option 1)**

Auto-detect GET health routes from `RepositoryAnalysisResult.routes` in priority order `/healthz` → `/health` → `/readyz` → `/ping`; fall back to `/healthz` with a clear PR warning when absent.

---

### Q-32 — Unit-appropriate weight floors (`ε_cpu` and `ε_mem`) — **APPROVED (Option 1, unit-corrected)**

Set `ε_cpu = 1e-5` CPU-seconds/request (`0.01 ms/req`, reconciling §2's `0.01` against Sprint 1's empirical `0.23–9.25 ms/req` range) and `ε_mem = 64.0` byte-seconds/request in `config/defaults.yaml`.

---

### Q-33 — Admission cap units — **APPROVED (Option 1)**

Convert CPU capacity to in-flight concurrency via `cap = max(1, floor(active_replicas × C_max,cpu / w_cpu_eff))` with `τ_svc` floored away from zero; exempt `/metrics` and health probe paths (`/health`, `/healthz`, `/readyz`, `/ping`) from `429` shedding.

---

### Q-34 — Sandbox runtime: Docker or K3s/containerd? — **APPROVED (Option 1 Hybrid)**

Execute Stage 3a in an unprivileged, egress-locked Docker `--internal` container (`--cgroupns=private`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`) for direct `/sys/fs/cgroup` v2 telemetry, and generate + `kubeconform`-validate the `Q-12` K3s `NetworkPolicy` YAML for cluster enforcement.

---

### Q-35 — Scenario 4 calibration-to-deployment direction — **APPROVED (Option 1)**

**Node B → Node A**: calibrate on constrained Node B (1 vCPU, throttled disk) and deploy on standard Node A (2 vCPU).

---

### Q-36 — EWMA capacity update equation — **APPROVED (Option 1)**

`C_new = (1 − γ_cap) × C_old + γ_cap × C_obs` (`γ_cap = 0.1`), where `C_obs` is averaged across active pods (`usage / utilization`), skipping near-idle windows (`utilization < 0.15`) and rejecting non-positive `C_obs`.

---

### Q-37 — Convergence error, significance tests, and memory cost — **APPROVED (Option 1)**

- **Memory cost:** Allocated memory (`replica_seconds × requests.memory`) as primary billing cost, with actual `memory.current` efficiency reported as secondary.
- **EWMA convergence:** Relative absolute error (`≤ 5%` convergence cycle).
- **Significance & multiple comparisons:** Paired bootstrap 95% CIs + effect sizes (mean/median delta, `%` improvement) + Holm-Bonferroni adjusted p-values.
- **Warmup/cooldown/reset:** Exclude `2τ = 10 s` warmup and zero-demand windows from MAPE; `60 s` scale-down cooldown; full state/pod reset per run.

---

### Q-38 — Exact estimator for memory weights from integrated samples — **APPROVED (Option 1)**

Confirmed: `y_mem[t] = ∫ (M(t) − M_idle)+ dt` (byte-seconds) with request-count `X_mem`, yielding `w_i,mem` in byte-seconds/request.

---

## 4. Gate A–D reconciliation (Revision 4, 2026-12-04)

Revision 4 records the post-audit execution outcomes. It does not reopen `Q-01`–`Q-38`; where it differs from earlier prose, this section and the corrected Sprint 1 record above are authoritative.

### Gate A — Layer 0 validation outcome

- The active attempt is `20261204T072257Z-cycle1-7cf2d8c`, a **valid statistical FAIL** (`valid=true`, `passed=false`, `status=valid_fail`).
- The CPU gate requires `ρ ≥ 0.60` and `p < 0.05`; the attempt reports `ρ_cpu = 0.7834` and `p(threshold) = 0.079892`.
- `fallback.cpu = true` and `fallback.memory = true` are active. Downstream calibration and evaluation consume this fallback plan rather than inventing priors.
- Cycle 2 was skipped by Lead Engineer decision (Path 1). This is an attempt-log record, not a PASS.

### Gate B — live k3d runtime-loop verification

- Local `cloudforge-gateb` k3d cluster with `k3s v1.35.5-k3s1`; evidence under `artifacts/gate_b/`.
- Verified health/metrics endpoints, controller scale-up, boot-window admission fan-out with HTTP `429` and `Retry-After: 5`, boot-latency EWMA, capacity EWMA, per-pod route counters, and egress denial for cloud metadata, public internet, and IPv6 link-local.
- This is a **live runtime-loop PASS**, separate from the calibrated-simulation evaluation in Gate C.

### Gate C — corrected Q-14 Revision 2 evaluation

The approved 12 configurations are:

| Label | Configuration |
|---|---|
| Arm A | Default Kubernetes HPA at 70%, `minReplicas=1`, uncalibrated developer resource guesses (`requests.cpu=250m`, `requests.memory=128Mi`, `limits.cpu=1`, `limits.memory=256Mi`). |
| Arm B | Six sweep points: CPU thresholds `{40%, 50%, 60%}` × `minReplicas {1, 2}`. |
| Arm C | Clearly labeled rate-controller stand-in; no KEDA CRD is deployed. |
| Arm D | Predictive Holt with **normalized uniform weights**: every route receives `mean(w_cpu_cal)` and `mean(w_mem_cal)` from the calibration artifact, not a literal `1.0`. |
| Arm E | Calibrated resources with default Kubernetes HPA. |
| Arm F | CloudForge with calibrated resources and first-binding Holt, online EWMA disabled. |
| Arm G | Full CloudForge with calibrated resources, first-binding Holt, online EWMA, and admission control. |

Evidence and disclosure:

- **Calibration inputs:** four real Stage 3a/3b artifacts generated in WSL2 for `fastapi`, `express`, `fastapi_s3`, and `express_s3` under `artifacts/gate_c/calibration/`; 0 HTTP errors, 0.00% CPU throttle, Gate A fallback active, `route_weights_source="stage3b_residual_ridge"`.
- **Pilot:** `Arm G + Arm A × fastapi/express × S2/S3 × seeds 101, 202, 303, 404, 505 = 40 runs` under `artifacts/gate_c/pilot/`.
- **Full matrix:** `12 configurations × 2 apps × 4 scenarios × 5 seeds = 480 runs` under `artifacts/gate_c/full_480/`.
- **Execution mode:** every run is explicitly labeled `execution_mode="calibrated_simulation"` and `metric_source="simulated_samples"`. This is not a live-cluster 480-run claim.
- **S3:** base calibration weights are used through tick 4; the S3-mutated calibration weights are applied from tick 5.
- **Statistics:** per-`(baseline, metric, app, scenario)` cells, paired bootstrap intervals, `p = (1 + k) / (B + 1)` floor, and Holm-Bonferroni correction within each metric/app/scenario family.

### Gate D — security, packaging, config, and CI invariants

- **Input trust boundary:** `app_name`, `namespace`, `secret_name`, env keys, probe paths, image repository/tags, entrypoints, ports, and replica counts are validated; rendered YAML/Dockerfile/CI scalars use JSON-safe serialization.
- **Build context:** a generated `.dockerignore` is part of Phase 1, and `ensure_build_context()` fails closed unless `.env`, `.env.*`, `.envrc`, and `.git` are excluded.
- **Admission auth:** `/internal/admission` and `/internal/status` require `X-CloudForge-Token`, compared with `secrets.compare_digest`; missing or empty tokens return `401`.
- **Manifest hardening:** generated Deployments include a `startupProbe`, `automountServiceAccountToken: false`, ConfigMap/Secret env separation with empty Secret placeholders plus a warning, and calibration provenance annotations.
- **Config:** `src/cloudforge/config/` is the typed loader and bundled defaults source; root `config/defaults.yaml` is kept byte-identical by test.
- **Packaging:** Jinja templates, Express middleware, and YAML defaults are package data; `flask` and `starlette` are declared runtime dependencies; wheel build/import smoke passes.
- **CI:** `uv.lock` is checked in; marker-based unit/integration/docker/k3d/node/package selection replaces brittle `-k` filters; the coverage floor is 75% against a measured 77% unit baseline.

---

## 5. Documentation reconciliation checklist

When these decisions are applied to the architecture documents:

- [x] Replace the Stage 2/3 "unresolved" tension with the two-phase flow.
- [x] Replace "GitOps controller unspecified" with Argo CD.
- [x] Replace "ASGI cannot instrument Express" with per-framework middleware.
- [x] Record frozen parameters and defaults.
- [x] Record the K3s namespace sandbox and deny-all egress policy.
- [x] Update the experiment matrix to 480 runs (Q-14 Revision 2; Q-29 retired).
- [x] Update the 4-route benchmark spec and flag the 20-route Sprint 1 gap.
- [x] Resolve the Sprint 1 gap as a separate 20-route validation corpus (Q-30 approved).
- [x] Update the product name to CloudForge.
- [x] Resolve Q-28 and Q-31 through Q-38 before their layers are implemented (completed in Revision 3, 2026-11-29).
- [x] Record Gate A as a valid statistical FAIL with Q-13 CPU/memory fallback (Revision 4).
- [x] Record Gate B live k3d runtime-loop PASS (Revision 4).
- [x] Record Gate C Q-14 Revision 2 arms, Arm D normalized uniform weights, and calibrated-simulation disclosure (Revision 4).
- [x] Record Gate D security, manifest, config, packaging, and CI invariants (Revision 4).

---

## 6. Revision 5 — Sprint 11A tiered onboarding and high-scale track (2026-12-06)

Revision 5 records the Sprint 11A policy decisions and the approved high-scale Modular IaC direction. It does not reopen `Q-01`–`Q-38` or change the Gate A–D evidence.

### 6.1 Sprint 11A binding policies

1. **Sprint 11C auto-builder — Paketo Buildpacks.** The approved auto-builder is **Paketo Buildpacks**, with a pinned builder image and version policy. It is **not executed in Sprint 11A**; 11A only records the decision and prepares the tier/diagnostic boundary.
2. **BYOD Hadolint policy.** CloudForge **hard-blocks** only:
   - any `# syntax=` directive,
   - `ADD http://` or `ADD https://`,
   - secret-like `ENV`/`ARG` patterns,
   - missing `.dockerignore` coverage for `.env`, `.env.*`, `.envrc`, and `.git`.
   Standard style findings (`DL3008`, `DL3018`, and similar) are **warnings displayed as Artifact Studio badges**, not silent hard failures. CloudForge does not mutate user Dockerfiles to make them pass.
3. **Relaxed security context.** A project may explicitly request `relaxed_security_context` after acknowledging the trade-off. The rendered Deployment sets `runAsNonRoot: false` and `readOnlyRootFilesystem: false`, keeps `allowPrivilegeEscalation: false` and `capabilities.drop: [ALL]`, and adds `emptyDir` mounts for declared writable paths. It does **not** set `runAsUser: 0`; the image's own `USER` directive is preserved. Artifact Studio displays a visible relaxed-context badge and warning.
4. **Tier 2 `n_max`.** Tier 2 (universal/BYOD) workloads default to `n_max = 1` unless the user explicitly sets `stateless_confirmed=true`. The value is propagated through both the `cloudforge.io/n-max` Deployment annotation and a generated `controller-config.env` artifact so the controller can enforce it.

### 6.2 Sprint 11E — high-scale Modular IaC track

Sprint 11E is the approved architectural track for million-user-scale user deployments. It covers:

- multi-AZ VPC networking;
- CloudFront with WAFv2;
- EKS with Karpenter;
- PodDisruptionBudget and TopologySpreadConstraints;
- opt-in ElastiCache Valkey/Redis and Multi-AZ RDS;
- External Secrets Operator;
- static validation with `terraform validate`, `tflint`, `checkov`, `helm lint`, and `kubeconform`.

Sprint 11E is **static IaC validation**, not a claim of live 1M-RPS local load testing. No live million-user scale claim may be made from 11E artifacts.

### 6.3 Sprint 12 future work

Envoy sidecar integration, cAdvisor metrics, and ephemeral databases remain future work until a dedicated **Gate B2** run validates them. Ephemeral sandbox backing services (Redis/Postgres/MongoDB inside the sandbox) belong to **Sprint 12B**; Sprint 11A only detects backing-service requirements statically and reports them as badges.

### 6.4 Sprint 11A scope guardrails

- Sprint 11A does **not** execute untrusted user Dockerfiles, `docker-compose.yml` files, or external auto-builders. Those are gated behind Sprint 11B (rootless BuildKit, IMDSv2 hop limit = 1, `DOCKER-USER` drop, `# syntax=` ban, escape test).
- The malicious corpus fixture (#12) is inert and never executed in 11A.
- Phase 1-only and `phase1_fallback` artifacts are never presented as calibrated; the UI and API keep `execution_mode`, `metric_source`, `support_tier`, and `phase1_fallback` explicit.

### 6.5 Dual-track product and detachable research boundary (Revision 5 addendum)

CloudForge is a production DevOps platform with a B.Tech academic evaluation layer. The research layer is isolated behind a one-way dependency boundary:

- Research-owned paths/endpoints/UI: `src/cloudforge/evaluation/`, `src/cloudforge/cli/sprint1.py`, `src/cloudforge/cli/evaluate.py`, `src/cloudforge/validation/sprint1_report.py`, `src/cloudforge/control_plane/simulations.py`, `artifacts/gate_*`, `GET /api/gates/summary`, `GET /api/projects/{id}/gates/{gate}`, `POST /api/simulations/holt`, and `frontend/src/pages/EvidencePage.tsx`.
- Production core modules must not import research modules. Research modules may import production contracts. The only permitted composition point is a conditional import in `control_plane/app.py` (or a dedicated research router) when research UI is enabled.
- Toggle: `CLOUDFORGE_ENABLE_RESEARCH_UI`. Default `false` in `production`, `true` in `development`/`test`. When false, research endpoints return `404`, the dashboard hides the Evidence route/navigation, and the Guide does not emit `/evidence` deep links.
- `GET /api/capabilities` exposes the `research_ui` flag to the authenticated SPA.
- The Gate A fallback loader (`src/cloudforge/calibration/benchmark.py`) is a documented read-only exception: the production runner needs the frozen Gate A fallback plan, while its scenario helper lives under `evaluation/`.
- A unit test enforces the import boundary with an explicit allowlist for the composition root, the documented fallback loader, and research modules.

### 6.6 Capability-based adapters and per-adapter versioning (Sprint 11C)

Sprint 11C replaces hardcoded framework conditional branches with capability adapters under `src/cloudforge/adapters/`:

- `build` — image/template strategy;
- `route_discovery` — framework AST extraction;
- `telemetry` — ASGI/WSGI/Express/native middleware;
- `warmup_profile` — framework-specific boot/probe behavior.

Each adapter carries its own semantic version. Adding Django, Spring Boot, or Go must bump only that adapter’s version; it must not bump global `SCORER_VERSION` or force Python/Express reprofiling. Analysis artifacts record `adapter_id` and `adapter_version`, and changed adapter versions invalidate only routes owned by that adapter. Sprint 11B records this contract; implementation remains Sprint 11C.

## 7. Revision 6 — Sprint 11C capability adapters, BYOD, and Paketo (2026-12-06)

Sprint 11C replaces framework `if/elif` branching with a capability registry under `src/cloudforge/adapters/`:

- `build` — native template, BYOD, or Paketo;
- `route_discovery` — AST, framework introspection/filesystem, Tree-sitter partial, OpenAPI, health probe, or user k6;
- `telemetry` — native middleware or uninstrumented;
- `warmup_profile` — runtime-specific warmup (JVM 45 s default, 30–60 s configurable; Node/Python/Go 5–10 s).

Each adapter carries `adapter_id` and `adapter_version`. New language adapters use uniform priors (`w_cpu_uniform=0.001`, `w_mem_uniform=1024.0`) tagged `prior_kind="uniform_prior"`; they never bump global `SCORER_VERSION` or force Python/Express reprofiling. Per-adapter version changes invalidate only routes owned by that adapter.

BYOD Dockerfiles build inside the Sprint 11B rootless sandbox after the locked hard blocks. Style findings are warnings/badges; the user Dockerfile is never rewritten. `relaxed_security_context` is strictly opt-in, requires explicit acknowledgment for root/writable images, keeps `allowPrivilegeEscalation:false` and `capabilities.drop:[ALL]`, adds `emptyDir` writable mounts, and never sets `runAsUser: 0`.

Paketo Buildpacks are pinned by builder tag + digest and `pack` version + SHA-256, and execute inside an ephemeral rootless DinD sandbox with per-build CPU/memory/PID/timeout/image-size quotas. DinD state uses an ephemeral named volume (not RAM-backed tmpfs); small tmpfs mounts cover `/run/user/1000` and `/tmp`. Artifact-only CI emits the build plan/fallback Dockerfile and never invokes `pack`.

The 12-repo corpus success metric is `valid_repos_passing=11/11` for fixtures #1–#11 (`full_pass`, `phase1_pass`, `phase1_validation_only`, or `phase1_fallback`), with fixture #12 `inert_blocked` and `fixture_12_executed=false`. The 11A report is not modified; 11C writes `artifacts/sprint11c/corpus_report.json`.

Gate A–C evidence and the 11B research import boundary are unchanged.

## 8. Revision 7 — Sprint 11E modular Terraform, Helm, and OIDC CD (2026-12-07)

Sprint 11E adds an additive Stage 2 bundle: modular Terraform under `infra/`, a Helm chart under `deploy/helm/<app>/`, and a generated GitHub Actions OIDC CD workflow. The existing flat Kubernetes manifests remain the compatibility contract and are not replaced.

- **Static-only validation.** 11E is `terraform fmt/validate`, `tflint`, `checkov`, `helm lint`, and `helm template | kubeconform`. It does not provision AWS resources and does not claim a live 1M-RPS cluster test.
- **Terraform modules:** `network`, `edge`, `compute`, `data`, `observability`; environment roots for `dev`, `staging`, `prod`. Data toggles default off and are enabled from `OnboardingProfile.backing_services`; Valkey is selected when detected, otherwise Redis. Ports are 6379/6380, 5432, and 27017.
- **Security defaults:** private/isolated data subnets, encrypted storage, no public RDS/ElastiCache, WAFv2 attached to CloudFront and ALB, TLS 1.3 ALB policy, EKS control-plane logging, VPC Flow Logs, and scoped IAM. Checkov skips are narrow inline annotations only when a check requires pre-existing external resources.
- **Karpenter:** EKS, IRSA, and Karpenter IAM/Helm live in `infra/modules/compute/`; `NodePool` and `EC2NodeClass` are standalone YAML so offline `terraform validate` works (no `kubernetes_manifest`).
- **Helm:** hardened or explicitly relaxed context, `emptyDir` writable paths, dynamic probes, topology spread, calibration provenance, network-policy data ports, External Secrets Operator (AWS Secrets Manager), controller ConfigMap, and HPA/PDB only when `n_max > 1`.
- **CD:** generated `.github/workflows/cd.yml` uses GitHub OIDC (`id-token: write`, zero static keys), `AWS_ROLE_ARN`, `AWS_REGION`, `TF_STATE_BUCKET`, and `TF_STATE_LOCK_TABLE`; PRs run plan/static checks, merges run `terraform apply` + `helm upgrade --install --atomic`.
- **Kubeconform:** generated Helm output is validated with `-strict -summary -skip ExternalSecret,ClusterSecretStore`; core Kubernetes resources remain strictly validated.
- **PR/UI:** PR creation includes a structured bundle manifest, validation summary, and calibration provenance; it does not push git commits in 11E. Artifact Studio groups Infrastructure, Helm chart, Kubernetes (flat), CI/CD, and Validation, while retaining flat tabs.
- **Compatibility:** `iac_enabled` defaults on for `full_pass`/`phase1_pass`/`phase1_fallback`, can be disabled per project, and the corpus remains 11/11 valid with Fixture #12 inert.
