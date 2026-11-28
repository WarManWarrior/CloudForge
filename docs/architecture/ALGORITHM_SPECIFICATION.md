# CloudForge — Algorithm Specification

> **Status:** Specification of the algorithms named in the project report. No implementation.
> **Authoritative source:** [`docs/specifications/CloudForge_Project_Report.docx`](../specifications/CloudForge_Project_Report.docx), principally report §10.
> **Approved decisions:** [`DECISIONS.md`](DECISIONS.md) (2026-11-16) resolves `Q-01`–`Q-27`; follow-ups are in [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md) §9.
> **Rule:** Equations marked **[REPORT]** are stated by the report. Equations marked **[DERIVED]** follow mathematically from report equations but are not printed there. Anything marked **TBD** is absent from the report and either has an approved decision (cited) or must still be decided by the Lead Engineer (follow-up ID cited).

---

## 1. Notation and units

| Symbol | Meaning | Unit (as needed by the model) | Report status |
|---|---|---|---|
| `R = {r_1 … r_k}` | Discovered routes | count | Stated |
| `λ_i(t)` | Arrival rate of route `i` in window `t` | requests/second | Implied by "request rates" |
| `w_i,cpu^static` | Static CPU weight of route `i` | CPU-seconds/request (required for `L_cpu` in cores) | Symbol stated; unit implied |
| `w_i,mem^static` | Static memory weight of route `i` | **byte-seconds/request** (approved, Q-02) | Unit resolved |
| `v_i^static` | `[w_i,cpu^static, w_i,mem^static]` | vector | Stated |
| `X` | `m × k` matrix of route load across observation windows | requests/second for CPU; request **counts** for memory (Q-02, Q-38) | Resolved |
| `y_cpu` | Observed cgroup CPU usage rate | CPU cores (CPU-seconds/second) | Stated source, unit implied |
| `y_mem` | Active working-set memory increment above `M_idle` | **byte-seconds** over a window (Q-02) | Resolved |
| `Δw_d` | Residual correction to static weights | same unit as `w_d` | Stated |
| `λ_d` | Ridge regularization strength per dimension | scalar, default `1.0` (Q-04) | Value resolved |
| `ε_d` | Positive floor for calibrated weights, per dimension | same unit as `w_d`; `ε_cpu = 0.01`, `ε_mem` per `Q-32` | Unit issue open (`Q-32`) |
| `C_max,cpu` | CPU saturation capacity | cores | Stated |
| `C_max,mem` | Usable per-pod dynamic memory budget | bytes | Stated |
| `M_idle` | Idle working-set memory baseline | bytes | Stated |
| `M_peak` | Highest observed `memory.peak` under safe concurrency | bytes | Stated |
| `τ` | Telemetry window length | seconds (default 5) | Stated |
| `Δt_boot` | Container cold-start readiness latency | seconds | Stated |
| `l_d,t`, `b_d,t` | Holt level and trend for dimension `d` | demand units, demand units per window | Stated |
| `α`, `β` | Holt smoothing constants | scalar; `α = 0.4`, `β = 0.2` (Q-04) | Values resolved |
| `γ_boot` | EWMA rate for `Δt_boot` | scalar; report `0.2`, conflict with Q-04 tracked as `Q-28` | Open (`Q-28`) |
| `γ_cap` | EWMA rate for capacity adaptation | scalar, `0.1` (Q-04) | Value resolved; equation open (`Q-36`) |
| `θ_safety` | Replica/request safety factor | scalar, `0.75` (Q-04) | Value resolved |
| `N_min`, `N_max` | Replica bounds | integer, `1` and `20` (Q-04) | Values resolved |
| `ρ` | Spearman rank correlation | scalar | Stated |

### 1.1 Memory dimension (resolved)

The report computes both dimensions with the same linear form:

```text
L_d(t) = Σ_i w_i,d^cal × λ_i(t)          [REPORT]
```

For CPU, `λ` in requests/second and `w_cpu` in CPU-seconds/request yields `L_cpu` in cores, matching `C_max,cpu`. For memory, `C_max,mem` is in bytes, so `w_mem` is defined as **byte-seconds per request** and the memory fit uses request counts rather than rates (`Q-02`). The estimator that produces `w_mem` from integrated samples is still open as `Q-38`.

---

## 2. A1 — Static resource-vector formulation

### 2.1 Input and output

**Input:** repository source at a commit, handler subtree, local call graph.
**Output per route:** `v_i^static = [w_i,cpu^static, w_i,mem^static]`.

### 2.2 Feature set **[REPORT]**

| Dimension | Features explicitly named by the report |
|---|---|
| CPU | Loop nesting depth; cryptographic calls; synchronous serialization |
| Memory | In-memory collection allocations; file/buffer reads; ORM result-set materializations |

Body §10 Phase 1 also describes the walker as inspecting the handler subtree and local call graph; routes are additionally described in terms of payload allocations and DB queries in §7. The exact mapping from these observations to scalar weights is **not specified**.

### 2.3 Aggregation function — Sprint 1 deliverable

The report defines the output vector but never defines how features combine into `w_cpu` and `w_mem`. There is no stated formula for:

- loop-depth weighting,
- per-call-site weights for cryptographic or ORM calls,
- normalization by handler size,
- handling of recursion or dynamic dispatch,
- how call-graph depth contributes.

Do **not** invent a weighting scheme and present it as the specification. The Sprint 1 validation spike exists precisely to test whether a chosen static scoring function correlates with measured cost. Q-11 approves the normalization and re-profiling scope, but not a specific aggregation formula; the formula is written during Sprint 1 and validated by the gate.

```text
w_i,cpu^static = F_cpu(features_cpu(handler_i, call_graph))     [F_cpu chosen in Sprint 1]
w_i,mem^static = F_mem(features_mem(handler_i, call_graph))     [F_mem chosen in Sprint 1]
```

The 20-route Sprint 1 sample comes from a **separate validation corpus** (Q-30); the benchmark applications stay at 4 routes each.

### 2.4 Fallback prior **[REPORT, dimensional rule approved]**

If the Sprint 1 gate is missed, every route falls back to a **unit-appropriate uniform prior**:

```text
w_i,cpu^static = w_cpu^uniform      (CPU-seconds/request)
w_i,mem^static = w_mem^uniform      (byte-seconds/request)
```

The two constants need not share the numeric value `1.0`; each must carry the unit of its dimension so that `L_cpu` is in cores and `L_mem` is in bytes (Q-16 Revision 2). The value of `w_mem^uniform` is tied to `ε_mem` and remains open as `Q-32`.

All routes must then be probed in the sandbox. The AST parser is retained only for route discovery and commit-aware hashing.

---

## 3. A2 — Normalized AST subtree hashing

### 3.1 Procedure **[REPORT, normalization approved]**

1. Isolate the route handler's AST subtree.
2. Normalize it (strip variable names and docstrings — Q-11).
3. Compute SHA-256 over the normalized representation.
4. Compare with the hash stored for the previous analyzed commit.

Routes whose hash changed plus their dependent downstream call graph are queued for re-profiling; routes whose hash is unchanged reuse prior calibration.

### 3.2 Normalization — resolved

The report says "normalized AST subtree" without defining normalization. Q-11 approves stripping **variable names** and **docstrings** before hashing, which makes renaming and documentation edits hash-stable. The remaining dimensions (literal canonicalization, import aliasing, dead-code inclusion, decorator handling) are implementation details to be fixed in Sprint 1 and covered by hash-stability fixtures; they must not change once the Sprint 1 gate is recorded.

### 3.3 Re-profiling scope — resolved

- §10 Phase 2: only routes whose AST hash changed are queued.
- §12 novelty table: modified routes **and bound downstream callers**.

Q-11 resolves this as **changed routes plus their dependent downstream call graph**. Unchanged routes outside that closure keep prior calibration.

---

## 4. A3 — Orthogonal sandbox probing

### 4.1 Schedule **[REPORT]**

For each route `r_i`, k6 drives that route across independent concurrency steps while **other routes are held at baseline**. This is intended to make route costs non-collinear so that `X` can separate per-route weights.

### 4.2 Observation model **[REPORT]**

Across `m` observation windows:

```text
X      ∈ R^(m × k)     route load matrix
                       - request rates for the CPU fit
                       - request counts for the memory fit (Q-02)
y_cpu  ∈ R^m           cgroup CPU usage rate, from cpu.stat usage_usec
y_mem  ∈ R^m           integrated active working-set increment above M_idle,
                       from memory.current and memory.peak, in byte-seconds
```

The memory-weight estimator that turns the integrated samples into `w_mem` is written as:

```text
w_i,mem = ( ∫ ( M_i(t) − M_idle ) dt over the probe window )
          / ( total requests to route i in that window )        [proposed, Q-38]
```

and yields byte-seconds/request.

### 4.3 Unspecified design parameters

- Number of windows `m`.
- Concurrency step levels per route.
- Baseline load for non-target routes (zero or a fixed floor).
- Window duration and sampling cadence (memory is sampled at 1 s per Q-21).
- Whether the design is a full one-factor-at-a-time sweep or a fractional design.
- Replicates per level.
- How saturation/queueing during a step is excluded from steady-state observations.

These are required to make `X` identifiable; the numeric smoothing parameters are already frozen (Q-04), but the probing-design parameters are not, so they are set during Sprint 4–5 and recorded in configuration.

### 4.4 Identifiability condition

For the ridge system to estimate `k` residual weights, `X` should have rank `k`; in practice `m ≥ k` and a well-conditioned `X` are needed. The report motivates orthogonality but does not state the rank requirement. If `m < k`, the system is underdetermined and the ridge penalty selects a minimum-norm solution rather than an empirically identified one. See `R-06`.

---

## 5. A4 — Boot latency measurement

**[REPORT, timestamps approved]**

```text
Δt_boot = t(PodReady) − t(PodCreated)
```

- `t(PodCreated)`: pod creation timestamp.
- `t(PodReady)`: the timestamp at which the pod's `Ready` condition becomes true.

Q-10 and Q-21 approve these timestamps and the `/healthz` probe. Whether an arbitrary user repository can be assumed to expose `/healthz` is still open (`Q-31`), and the manifest must record the selected probe path.

---

## 6. A5 — Prior-Centered Residual Ridge Regression

### 6.1 Objective **[REPORT]**

For each dimension `d ∈ {cpu, mem}`:

```text
Δw_d* = argmin_{Δw_d} ( || X (w_d^static + Δw_d) − y_d ||₂²
                        + λ_d || Δw_d ||₂² )
```

### 6.2 Calibrated weights **[REPORT, floor per dimension]**

```text
w_d^cal = max(ε_d, w_d^static + Δw_d*)
```

The `max` is element-wise: every route's calibrated weight is floored at `ε_d`. Q-04 sets `ε_cpu = 0.01`; whether the same numeric floor is meaningful in byte-seconds is `Q-32`.

### 6.3 Normal equation **[DERIVED]**

Let `z_d = y_d − X w_d^static`. The objective is minimized by:

```text
(Xᵀ X + λ_d I) Δw_d* = Xᵀ z_d
```

This is a standard derivation, not a new design decision. It makes explicit that the method shrinks the **residual** toward zero (i.e., toward the AST prior), rather than shrinking weights themselves toward zero.

### 6.4 Properties and resolved parameters

- `λ_d = 0` with singular `XᵀX` is not solvable uniquely; the report's orthogonal probing is intended to reduce this risk.
- `λ_d = 1.0` is the approved default (Q-04). Whether it is cross-validated per resource is deferred to sensitivity analysis; the default must remain the fixed value until then.
- `ε_cpu = 0.01` is approved; `ε_mem` is unit-dependent and open (`Q-32`).
- The report does not state whether features are standardized or whether an intercept is included. Both change the fit; do not add silently.
- CPU and memory fits are independent regressions sharing the same `X` but different `y` and `λ`. The memory fit uses request counts rather than rates (Q-02, Q-38).

---

## 7. A6 — CPU capacity `C_max,cpu`

### 7.1 Definition **[REPORT]**

`C_max,cpu` is the maximum sustained CPU consumption rate before either condition holds:

```text
nr_throttled / nr_periods > 5%
OR
sandbox p95 latency > 2 × baseline latency
```

### 7.2 Measurement algorithm — sandbox quota approved

The report defines the stopping criteria but not how load is increased, how baseline p95 is established, or how many samples are required. Q-05 approves a **temporary strict CFS quota inside the sandbox** so the throttling criterion can actually fire. The load-search procedure itself (monotonic ramp versus binary search) and sample counts are set in Sprint 4 and recorded in configuration.

### 7.3 Interaction with production CPU limits — resolved

The compiler deliberately leaves CPU limits unconstrained on latency-sensitive pods (§10 Phase 2). With no CFS quota, `nr_throttled / nr_periods` may remain zero in production, so capacity is identified **in the sandbox** under a temporary quota (Q-05). Production pods inherit the calibrated CPU **request**, computed as `C_max,cpu × θ_safety` (Q-09).

---

## 8. A7 — Memory capacity and Kubernetes sizing

### 8.1 Inputs **[REPORT]**

- `M_idle`: idle working-set baseline.
- `M_peak`: highest `memory.peak` observed under safe concurrency `C_max,cpu`.

### 8.2 Sizing formulas **[REPORT]**

```text
memory.requests = ceil( M_idle + 1.15 × (M_peak − M_idle) )
memory.limits   = ceil( 1.30 × M_peak )
C_max,mem       = memory.requests − M_idle
```

### 8.3 Consequences **[DERIVED]**

Substituting the request formula:

```text
C_max,mem = ceil( 1.15 × (M_peak − M_idle) )
```

rounded up to an integer byte value. Thus `C_max,mem` is the peak memory **increment** plus 15% headroom, not the full peak and not the limit. The limit provides a further 30% headroom over peak.

### 8.4 Open issues

- "Safe concurrency `C_max,cpu`" conflates a CPU capacity (cores) with a concurrency level (in-flight requests). The report uses the same symbol for both; a separate concurrency parameter is needed. Q-02 fixes the weight units but does not define this concurrency level.
- `M_idle` measurement duration and stability criteria are not stated; sampling is fixed at 1 s for `memory.current` (Q-21).
- `memory.current` versus `memory.peak` sampling semantics (instantaneous versus high-water mark) are only partly specified.
- Whether requests/limits are per container or per pod is not stated; the formulas say "per-pod dynamic memory budget".

---

## 9. A8 — Effective demand

**[REPORT]**

```text
L_d(t) = Σ_{i=1..k} w_i,d^cal × λ_i(t)      for d ∈ {cpu, mem}
```

This is the route-weighted aggregate demand used by the forecaster. Both dimensions are updated every `τ` seconds.

Implications:

- A route with no calibrated weight uses a **conservative uniform prior** until the next asynchronous sandbox calibration cycle (Q-17).
- Deleted routes leave the demand sum immediately; the report does not describe lifecycle handling, so removal follows the same Q-17 policy.
- The linearity assumption treats route costs as independent and additive; the report relies on orthogonal probing to calibrate them, but production concurrency effects (queueing, shared caches, DB contention) are outside the model (`R-05`).

---

## 10. A9 — Holt's Linear Method

### 10.1 Initialization **[REPORT]**

```text
l_d,1 = L_d(1)
b_d,1 = 0
b_d,2 = L_d(2) − L_d(1)          (after 2τ = 10 s by default)
```

### 10.2 Update **[REPORT, start tick approved]**

For all `t ≥ 3`, with `α = 0.4`, `β = 0.2` (Q-04):

```text
l_d,t = α × L_d(t) + (1 − α) × (l_d,t−1 + b_d,t−1)
b_d,t = β × (l_d,t − l_d,t−1) + (1 − β) × b_d,t−1
```

### 10.3 Forecast **[REPORT]**

```text
L_hat_d(t + Δt_boot) = max( 0, l_d,t + (Δt_boot / τ) × b_d,t )
```

`Δt_boot / τ` is a fractional horizon in windows; with the default `τ = 5 s` and the report's 15–45 s boot range, the horizon is 3–9 windows.

### 10.4 Initialization resolved

The literal text sets `b_d,2 = L_d(2) − L_d(1)` and also applies the update equations for all `t ≥ 2`. At `t = 2`, the level update is:

```text
l_d,2 = α L_d(2) + (1 − α)(l_d,1 + b_d,1)
      = l_d,1 + α (L_d(2) − L_d(1))
```

so a trend update at `t = 2` would produce:

```text
b_d,2 = β (l_d,2 − l_d,1) + (1 − β) b_d,1
      = α β (L_d(2) − L_d(1))
```

which is not equal to `L_d(2) − L_d(1)` unless `α β = 1`, impossible for `α, β ∈ (0,1)`.

Q-03 approves the explicit-initialization reading:

| Reading | Status |
|---|---|
| Initialize `b_d,2 = ΔL` explicitly, then apply updates from `t = 3` | **Approved** |
| Apply updates from `t = 2` and drop the explicit `b_d,2` initialization | Rejected |

With `τ = 5 s`, warmup is `2τ = 10 s`, and the first Holt update is at `t = 3`.

---

## 11. A10 — First-binding replica rule

**[REPORT]**

```text
N_desired(t) = clip(
    max(
        ceil( L_hat_cpu(t + Δt_boot) / (C_max,cpu × θ_safety) ),
        ceil( L_hat_mem(t + Δt_boot) / (C_max,mem × θ_safety) )
    ),
    N_min,
    N_max
)
```

- The `max` implements "whichever resource binds first".
- `clip` bounds the result to `[N_min, N_max]`.
- Replica counts are integers.

### 11.1 Resolved and remaining behavior

- `θ_safety = 0.75`, `N_min = 1`, `N_max = 20` are approved (Q-04).
- Scale-down waits for a **60-second cooldown** (Q-16). Other stabilization-window semantics remain implementation-defined.
- `N_desired` is total replicas, implied by the division form.
- `C_max,mem × θ_safety` in the denominator means a smaller safety factor yields more replicas; with `θ_safety < 1` this is intentional safety headroom.

---

## 12. A11 — Online EWMA node portability

### 12.1 Boot latency update **[REPORT, rate conflict open]**

Whenever a pod scales up, measure `Δt_boot_obs` and update:

```text
Δt_boot ← (1 − γ_boot) × Δt_boot + γ_boot × Δt_boot_obs,     γ_boot = 0.2
```

Q-04 introduced a single `γ = 0.1` without separating boot-latency adaptation from capacity adaptation. Whether the report's `0.2` is retained for `Δt_boot` is `Q-28`; the recommended split is `γ_boot = 0.2`, `γ_cap = 0.1`.

### 12.2 Capacity adaptation — rate approved, equation open

Q-04 approves `γ_cap = 0.1`. The report says observed per-pod cgroup CPU/memory **utilization ratios** scale `C_max,cpu` and `C_max,mem` via EWMA so sandbox priors adapt to the target node class within a few scaling cycles, but it does not define:

- the observed quantity (usage / request, usage / limit, or usage / capacity),
- the EWMA equation for capacity,
- whether capacity is scaled multiplicatively by the ratio or additively,
- how per-pod observations are aggregated across replicas,
- convergence criteria or a stopping rule.

The proposed form is:

```text
C_new = (1 − γ_cap) × C_old + γ_cap × C_obs
```

with `C_obs` defined explicitly and per-pod observations averaged first. This is still open as `Q-36`; convergence-error definition is `Q-37`.

### 12.3 Interaction with the forecast

`Δt_boot` appears both in the EWMA update and in the Holt forecast horizon. A change in `Δt_boot` immediately changes `L_hat_d`; the report does not specify whether the update is applied before or after the current forecast, or how to avoid oscillation. See `R-07`.

---

## 13. A12 — Boot-window admission control

### 13.1 Behavior **[REPORT]**

- The telemetry gateway enforces **boot-window concurrency admission caps**.
- During an instantaneous spike that cannot be served before new pods become ready, excess load is shed with **HTTP 429** rather than allowing pods to crash.
- The report frames this as the fallback for a 0-to-10,000 req/s step within 1 ms, which cannot bypass physical boot time.

### 13.2 Formula — partially resolved

Q-20 approves the behavior and the response:

- The cap is `calibrated pod capacity × active replicas`.
- Excess requests receive **HTTP 429** with `Retry-After: 5`.

Still open (`Q-33`):

- unit conversion from cores to in-flight requests,
- the concurrency accounting method (in-flight requests per route or per pod),
- whether caps differ per route,
- fairness policy,
- how the cap is lifted when new replicas become ready.

Do not invent a queueing model. The recommended conversion is `cap = replicas × C_max,cpu / cpu_seconds_per_request`.

---

## 14. A13 — Sprint 1 validation gate

### 14.1 Test **[REPORT, corpus approved]**

- Sample: **20 benchmark routes** drawn from a separate validation corpus, across FastAPI and Express (Q-30).
- Compare static CPU scores against empirical k6/cgroup CPU costs.
- Statistic: **Spearman rank correlation `ρ`**.
- Pass: **`ρ ≥ 0.60` at `p < 0.05`**.

The approved benchmark applications remain at 4 routes each (Q-24); the validation corpus is distinct and does not alter them.

### 14.2 Standard Spearman definition **[DERIVED / standard]**

For no tied ranks:

```text
ρ = 1 − ( 6 Σ d_i² ) / ( n (n² − 1) )
```

where `d_i` is the rank difference for route `i` and `n = 20`. The report names the statistic and threshold but not the tie-handling or one-sided/two-sided test.

### 14.3 Gate scope — resolved

The gate applies to **CPU cost only** (Q-13). Memory correlation is reported for analysis but does not block deployment.

### 14.4 Fallback **[REPORT]**

If `ρ < 0.60`:

1. Drop heuristic AST feature weights.
2. Set **unit-appropriate uniform priors** (`w_cpu^uniform` in CPU-seconds/request, `w_mem^uniform` in byte-seconds/request).
3. Probe all routes in the sandbox.
4. Keep the AST parser for route discovery and AST hash diffing.

The fallback preserves the pipeline but removes the zero-history advantage of per-route static priors.

---

## 15. Parameter register

| Parameter | Value | Status |
|---|---|---|
| `τ` telemetry window | 5 s | Fixed |
| Warmup | `2τ = 10 s`; trend initialized at `t = 2`, updates begin `t = 3` | Fixed (Q-03) |
| `α` | 0.4 | Approved (Q-04) |
| `β` | 0.2 | Approved (Q-04) |
| `γ_boot` (EWMA on `Δt_boot`) | 0.2 | Report value; split open (`Q-28`) |
| `γ_cap` (EWMA on capacities) | 0.1 | Approved (Q-04); equation open (`Q-36`) |
| `λ_d` ridge strength | 1.0 | Approved (Q-04) |
| `ε_cpu` weight floor | 0.01 | Approved (Q-04) |
| `ε_mem` weight floor | TBD | Open (`Q-32`) |
| `θ_safety` | 0.75 | Approved (Q-04) |
| `N_min`, `N_max` | 1, 20 | Approved (Q-04) |
| CPU request | `C_max,cpu × θ_safety` | Approved (Q-09) |
| Memory request | `ceil(M_idle + 1.15 × (M_peak − M_idle))` | Fixed |
| Memory limit | `ceil(1.30 × M_peak)` | Fixed |
| Scale-down cooldown | 60 s | Approved (Q-16) |
| `m` observation windows | TBD | Set in Sprint 4–5 |
| Concurrency step levels | TBD | Set in Sprint 4–5 |
| CPU throttle threshold | 5% (`nr_throttled / nr_periods`) | Fixed (sandbox CFS quota, Q-05) |
| CPU latency threshold | 2× baseline p95 | Fixed |
| Admission cap | `capacity × replicas`, units open | Q-33 |
| Admission shed response | HTTP 429 + `Retry-After: 5` | Approved (Q-20) |
| Spearman threshold | `ρ ≥ 0.60`, `p < 0.05`, CPU only | Fixed (Q-13) |
| Validation sample | 20 routes from a separate validation corpus | Approved (Q-30) |
| Experiment repetitions | `N = 5` per arm/scenario/app | Approved (Q-14) |
| Experiment matrix | 480 runs (12 configurations × 4 × 2 × 5) | Approved (Q-14) |
| Gradual ramp | 10 → 400 req/s over 60 s | Fixed |
| Mixed scenario | 200 req/s, 90% light → 80% heavy | Fixed |
| Forecast horizon | `Δt_boot` | Measured |
| Boot latency baseline | 15–45 s | Observed context, not a configured parameter |

---

## 16. Edge cases and required behavior

The report gives formulas but not these operational cases. Each is either an open decision or a required defensive behavior; none may be resolved by silent assumption.

| Case | Status |
|---|---|
| `t = 1` (no trend) | Level initialized; trend 0; admission caps apply; uniform prior for uncalibrated routes (Q-17). |
| `t = 2` | Trend initialized explicitly as `L(2) − L(1)`; no update at `t = 2` (Q-03). |
| Forecast negative | Clamp to 0 **[REPORT]**. |
| Zero demand | `L_d = 0`, forecast 0; replica floor `N_min` applies. Zero-demand windows are excluded from MAPE (Q-15). |
| New route after deployment | Uniform prior until the next async calibration cycle (Q-17). |
| Removed route | Leaves the demand sum and telemetry (Q-17). |
| `C_max = 0` or negative | Division by zero; `ε_d` only floors weights, not capacities; the controller must reject non-positive capacity before the division. |
| `X` singular / `k > m` | Ridge returns a minimum-norm residual, not an identified calibration (`R-06`). |
| Collinear route load | Orthogonal schedule is intended to prevent it; no validation criterion is specified. |
| Idle baseline drift | `M_idle` is measured once; drift handling is not stated. |
| Missing cgroup counters | No fallback behavior specified. |
| Pod scales up during a forecast | `Δt_boot` EWMA update and forecast ordering is not stated (`R-07`). |
| Code commit during a run | Hash-diff invalidation at runtime is not stated (Q-17). |
| Instantaneous spike below `Δt_boot` | Shed with 429 + `Retry-After: 5` (Q-20); cap-unit conversion open (`Q-33`). |
| Scale-down | 60-second cooldown (Q-16). |

---

## 17. Computational complexity

| Algorithm | Complexity | Notes |
|---|---|---|
| AST parse and feature walk | `O(N)` in AST nodes per repository | Tree-sitter for JS/TS |
| Subtree SHA-256 | `O(S)` in subtree size | Per route |
| Residual ridge | `O(m k² + k³)` per dimension | Dense normal equations; `k` routes, `m` windows |
| Demand update | `O(k)` per window per dimension | One pass over routes |
| Holt update and forecast | `O(1)` per dimension per window after demand | Two dimensions |
| First-binding rule | `O(1)` | Two divisions plus clip |
| EWMA updates | `O(1)` per scale event | Aggregation across pods unspecified |

---

## 18. Report-stated versus derived content

**[REPORT]**

- Static vector definition and feature categories.
- SHA-256 normalized subtree hashing and selective re-profiling intent.
- Orthogonal k6 probing and observation sources.
- Residual ridge objective and weight floor.
- `C_max,cpu` stopping criteria.
- Memory request, limit, and `C_max,mem` formulas.
- Demand equation.
- Holt initialization, update, and forecast equations.
- EWMA boot-latency formula and `γ = 0.2`.
- First-binding replica rule.
- Spearman gate and fallback.
- Admission shedding with 429.

**[DERIVED]**

- Ridge normal equation.
- `C_max,mem = ceil(1.15 × (M_peak − M_idle))` as a simplification of the request formula.
- Dimensional consequences of using the same linear demand form for CPU and memory.
- Spearman formula (standard statistical definition, not printed in the report).

**TBD**

- Static feature-aggregation functions (Sprint 1 deliverable; 20-route validation corpus approved, Q-30).
- Ridge solver details and feature standardization/intercept.
- Capacity search procedure and the safe-concurrency definition.
- EWMA capacity update equation (`Q-36`).
- Admission cap unit conversion (`Q-33`).
- Memory-weight integration estimator (`Q-38`).

Resolved by [`DECISIONS.md`](DECISIONS.md) and no longer TBD: AST normalization (Q-11), re-profiling scope (Q-11), boot timestamps (Q-21), memory units (Q-02), Holt start tick (Q-03), numeric smoothing/ridge/floor/safety/replica parameters (Q-04), sandbox capacity quota (Q-05), CPU request formula (Q-09), scale-down cooldown (Q-16), new-route prior (Q-17), admission response (Q-20), CPU-only gate (Q-13).

---

## 19. Decision status

All 27 original questions are approved; the binding text is in [`DECISIONS.md`](DECISIONS.md). The algorithm layer still depends on these follow-ups:

| ID | Follow-up | Blocks |
|---|---|---|
| Q-28 | `γ_boot = 0.2` versus `0.1` | Sprint 6–7 |
| Q-29 | Arm B sweep versus experiment matrix | **Retired**: 480-run matrix includes the sweep |
| Q-30 | 20-route Sprint 1 corpus | **Approved**: separate validation corpus; no blocker |
| Q-31 | `/healthz` assumption | Sprint 3 |
| Q-32 | `ε_mem` value and units | Sprint 5 |
| Q-33 | Admission cap unit conversion | Sprint 7 |
| Q-34 | Sandbox cgroup access mechanism | Sprint 4 |
| Q-35 | Node A/B calibration direction | Sprint 7–8 |
| Q-36 | EWMA capacity equation and `C_obs` | Sprint 7 |
| Q-37 | Convergence-error and significance definitions | Sprint 8 |
| Q-38 | Memory-weight estimator confirmation | Sprint 5 |
