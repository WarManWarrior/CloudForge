# CloudForge — Approved Decisions

> **Status:** Finalized and approved by the Lead Engineer.
> **Recorded:** 2026-11-16. **Revision 2:** 2026-11-16 (final technical decisions).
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
| `ε` (weight floor) | `0.01` | Unit consistency issue tracked as `Q-32` |
| `θ_safety` | `0.75` | Used in CPU request formula and replica rule |
| `N_min` | `1` | |
| `N_max` | `20` | |
| `γ` (EWMA) | `0.1` | Conflicts with the report's `γ = 0.2` for `Δt_boot`; tracked as `Q-28` |
| `τ` | `5 s` | Report default |
| Warmup | `2τ = 10 s` | Trend initialized at `t = 2`, updates begin `t = 3` |
| CPU capacity threshold | `5%` throttled periods or `2×` baseline p95 | Report |
| Memory request headroom | `1.15 ×` peak increment | Report |
| Memory limit headroom | `1.30 ×` peak | Report |
| Scale-down cooldown | `60 s` | Decision |
| Telemetry retention | `7 days` | Decision |

---

## 3. Follow-up questions created by these decisions

`Q-30` is **approved** (separate 20-route Sprint 1 validation corpus; benchmark apps remain 4 routes each) and `Q-29` is **retired** (480-run matrix). The remaining follow-ups are still open. They are **not** blockers to recording the decisions, but each blocks the layer noted.

### Q-28 — Does `γ = 0.1` replace the report's `γ = 0.2` for `Δt_boot`?

**Conflict:** Report §10 Phase 4 specifies `Δt_boot ← (1 − γ) × Δt_boot + γ × Δt_boot_obs` with `γ = 0.2`. The decision sets a single `γ = 0.1` under Q-04 without distinguishing boot-latency adaptation from capacity adaptation.

**Options:**

1. Use `γ_boot = 0.2` (report) and `γ_cap = 0.1` (new) — preserves the report's boot-latency behavior.
2. Use `γ = 0.1` for both — a deliberate report deviation.
3. Use `γ = 0.1` for both only after sensitivity analysis.

**Recommendation (for approval):** Option 1. It preserves the report's explicit value for `Δt_boot` while adopting the new rate for capacity adaptation.

**Blocking:** Sprint 6–7.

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

### Q-31 — Can CloudForge assume every target application exposes `/healthz`?

**Conflict:** Q-10 mandates a standardized `/healthz` readiness probe, but CloudForge generates artifacts for arbitrary user repositories and does not modify application source. A repository without `/healthz` would never become ready.

**Options:**

1. Detect an existing health route and use it; fall back to `/healthz` only when present.
2. Require the application to expose `/healthz` and fail the PR otherwise.
3. Inject a probe sidecar or a generated health endpoint (changes the application surface).

**Recommendation (for approval):** Option 1, with the selected probe path recorded in the manifest and a clear PR warning when no health route is found.

**Blocking:** Sprint 3 (compiler).

---

### Q-32 — Is a single `ε = 0.01` valid for both CPU and memory weights?

**Issue:** `w_cpu` is in CPU-seconds/request and `w_mem` is in byte-seconds/request. A floor of `0.01` means 10 ms per request for CPU but 0.01 byte-seconds per request for memory, which is effectively zero. The same floor cannot be meaningful in both units.

**Options:**

1. Define separate floors `ε_cpu` and `ε_mem`, each unit-appropriate.
2. Keep one dimensionless floor and apply it after normalization.
3. Keep `0.01` for both and document that memory is effectively unfloored.

**Recommendation (for approval):** Option 1. Choose `ε_mem` from the smallest meaningful working-set contribution per request.

**Blocking:** Sprint 5 (calibration).

---

### Q-33 — The admission cap multiplies "concurrency" by CPU capacity; units do not match

**Issue:** Q-20 defines the cap as "calibrated pod capacity × active replicas." `C_max,cpu` is in cores, while concurrency is in in-flight requests. Multiplying a core capacity by replica count yields cores, not requests.

**Options:**

1. Convert capacity to concurrency using measured service time: `cap = replicas × C_max,cpu / cpu_seconds_per_request`.
2. Define the cap directly as a calibrated in-flight request count per pod.
3. Cap request rate instead of concurrency.

**Recommendation (for approval):** Option 1, using the calibrated per-route CPU cost and measured latency. This reuses the existing calibration data.

**Blocking:** Sprint 7 (admission control).

---

### Q-34 — Sandbox runtime: Docker, or a K3s namespace using containerd?

**Conflict:** The report's stack names **Docker** for sandbox profiling. Q-12 places the sandbox inside a dedicated **K3s namespace**, where pods run on containerd by default. K3s also uses its own cgroup/namespace layout, so host cgroup files may require privileged mounts.

**Options:**

1. Sandbox as a K3s pod (containerd); Docker/BuildKit is used only to build images. Mount the required cgroup files read-only or use the Kubernetes metrics API.
2. Keep the sandbox outside the cluster in Docker, and enforce isolation with a dedicated Docker network plus host firewall rules (does not satisfy the Q-12 namespace wording).
3. Use k3d with Docker-in-Docker for the sandbox (heavier, less faithful to production nodes).

**Recommendation (for approval):** Option 1, with an explicit cgroup access mechanism. Confirm whether "Docker" in the report refers to image building only.

**Blocking:** Sprint 4 (sandbox runner).

---

### Q-35 — Which node runs calibration and which runs deployment in Scenario 4?

**Issue:** Q-19 defines Node A (2 vCPU) and Node B (1 vCPU, throttled disk) but not the direction of transfer. The report says calibration happens on a constrained profile and deployment on a differently throttled profile.

**Options:**

1. Calibrate on Node B (constrained), deploy on Node A (standard).
2. Calibrate on Node A, deploy on Node B.
3. Run both directions.

**Recommendation (for approval):** Option 1, matching the report's "constrained calibration → different target" framing. If time permits, add the reverse direction as a robustness check.

**Blocking:** Sprint 7–8.

---

### Q-36 — The EWMA equation for `C_max,cpu` and `C_max,mem` is still missing

**Issue:** Q-04 supplies `γ = 0.1`, but the report only describes scaling capacities from observed per-pod utilization ratios. It does not give an equation, define the observed capacity, or state how observations aggregate across replicas.

**Options:**

1. `C_new = (1 − γ_cap) × C_old + γ_cap × C_obs`, with `C_obs` derived from observed per-pod usage divided by utilization.
2. Scale multiplicatively: `C_new = C_old × (observed_usage / expected_usage)` smoothed by EWMA.
3. Recompute capacity from the latest calibration and ignore live feedback.

**Recommendation (for approval):** Option 1, with `C_obs` defined explicitly and per-pod observations averaged before the EWMA update.

**Blocking:** Sprint 7.

---

### Q-37 — Convergence error and significance tests are still undefined

**Issue:** Q-15 fixes bootstrap CIs, paired seeds, and MAPE zero handling, but does not define:

- the EWMA convergence-error formula,
- a significance test for arm comparisons,
- a multiple-comparison policy,
- whether cost uses allocated or actual memory,
- warmup/cooldown/reset rules for runs.

**Recommendation (for approval):** Define convergence error as relative absolute error between adapted and observed capacity/boot latency, use paired bootstrap differences for arm comparisons, and apply Holm correction if multiple tests are reported.

**Blocking:** Sprint 8 analysis; instrumentation earlier.

---

### Q-38 — Exact estimator for memory weights from integrated samples

**Issue:** Q-02 approves `w_mem` in byte-seconds/request and says memory samples are integrated over arrival counts, but the estimator is not written down.

**Proposed definition (for confirmation):**

```text
w_i,mem = ( ∫ ( M_i(t) − M_idle ) dt over the probe window )
          / ( total requests to route i in that window )
```

This yields byte-seconds/request. The ridge regression then uses request **counts** (or rate × window length) consistently for memory, not raw rates.

**Recommendation (for approval):** Confirm this estimator and use request counts for the memory fit while keeping rates for the CPU fit if that is how `X` is constructed. Document the choice in the calibration contract.

**Blocking:** Sprint 5.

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
- [ ] Resolve Q-28 and Q-31 through Q-38 before their layers are implemented.
