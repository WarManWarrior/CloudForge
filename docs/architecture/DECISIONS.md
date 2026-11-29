# CloudForge — Approved Decisions

> **Status:** Finalized and approved by the Lead Engineer.
> **Recorded:** 2026-11-16. **Revision 2:** 2026-11-16 (final technical decisions). **Revision 3:** 2026-11-29 (Sprint 1–8 reconciliation: `Q-28` and `Q-31`–`Q-38` approved; Sprint 1 Layer 0 holdout gate recorded).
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

### Sprint 1 Layer 0 Validation Gate — **PASSED (Cycle 2 Holdout)**

- **Cycle 1 (`corpus/`, 20 routes):** `ρ_cpu = 0.5488` (`p = 0.012224`, FAIL), revealing cross-runtime V8 vs. Uvicorn baseline shift and synchronous `Buffer.alloc` zero-fill CPU cost.
- **Cycle 2 One-Shot Holdout (`corpus_holdout/`, 20 unseen routes):** Pre-registered Express normalization + `Buffer.alloc` zero-fill weighting with Python `F_cpu`/`F_mem` frozen (`5761136`), yielding **`ρ_cpu = 0.6888` (`p = 0.000784`)** with **0 HTTP errors** (`PASS`).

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

## 4. Documentation reconciliation checklist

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
