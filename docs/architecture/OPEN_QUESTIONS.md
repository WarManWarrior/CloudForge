# CloudForge — Open Questions, Contradictions, and Risks

> **Status:** The original analysis is retained below. **Q-01 through Q-28 and Q-30 through Q-38 are all approved** (`Q-29` retired) as of 2026-11-29 — see [`DECISIONS.md`](DECISIONS.md) Revision 3 for the binding resolutions. Zero open questions remain.
> **Authoritative source:** [`docs/specifications/CloudForge_Project_Report.docx`](../specifications/CloudForge_Project_Report.docx).
> **Purpose:** Preserve every ambiguity, contradiction, and technical risk found while deriving the architecture documents, instead of silently resolving them in code.

---

## 1. How to use this register

- **Blocking** means implementation of the affected layer cannot start safely without a decision.
- **Recommendation** is a proposal. The report remains authoritative until the Lead Engineer approves a change.
- Status values: `Open`, `Approved`, `Rejected`, `Deferred`. `Approved` resolutions are recorded in [`DECISIONS.md`](DECISIONS.md).
- The code must not encode an answer to an `Open` question as if it were settled.

> **Note:** Sections 2–4 preserve the original analysis and options for traceability. Their resolutions are in [`DECISIONS.md`](DECISIONS.md); the text below was not rewritten to avoid losing the rationale.

---

## 2. Blocking questions

### Q-01 — Stage 2 compiles manifests before Stage 3 produces their values

**Report text:** Stage 2 "Compiles ... production Kubernetes manifests" (§3); Phase 2 says "Memory requests and limits are explicitly populated from Phase 3 calibration" (§10).

**Why it matters:** The pipeline cannot be strictly linear. The compiler needs the calibrated memory values and CPU baseline, but calibration needs an image built by the compiler.

**Options:**

1. Two-phase compiler: build Dockerfile and CI in Sprint 3; run sandbox; emit/finalize Kubernetes manifests after calibration.
2. Reorder: calibration before any manifest generation (but the sandbox still needs an image).
3. Emit placeholder manifests and patch them after calibration.

**Recommendation (for approval):** Option 1. It preserves the report's stage names while acknowledging the feedback edge. The PR can be opened with the Dockerfile/CI and updated with calibrated manifests before merge.

**Blocking:** Sprint 3 (artifact compiler), Sprint 5 (calibration).

---

### Q-02 — Memory demand is modeled with arrival rate, but capacity is in bytes

**Report text:** `L_d(t) = Σ w_i,d^cal × λ_i(t)` for both CPU and memory (§10 Phase 4); `C_max,mem = memory.requests − M_idle` in bytes (§10 Phase 3); `M_peak` is measured "under safe concurrency `C_max,cpu`".

**Why it matters:** With `λ` in requests/second, `L_mem` is only in bytes if `w_mem` has units of byte-seconds/request. Memory working set is normally a function of in-flight concurrency and object lifetime, not arrival rate alone. The phrase "safe concurrency `C_max,cpu`" also conflates a CPU capacity in cores with a concurrency level in requests. A literal implementation may produce dimensionally inconsistent replica counts.

**Options:**

1. Define `w_mem` as bytes per request and reinterpret `L_mem` as a demand rate; then the capacity divisor is dimensionally wrong.
2. Keep the report equation and define `w_mem` in byte-seconds/request (unusual, but internally consistent).
3. Change the memory model to concurrency-based: `L_mem(t) = Σ w_i,mem × q_i(t)`, where `q_i` is in-flight requests or Little's-law concurrency. This is a spec change.
4. Treat `C_max,mem` as a rate rather than a byte quantity (contradicts sizing formulas).

**Recommendation (for approval):** Do not choose silently. If the report's linear model is to be preserved, explicitly define units and accept the approximation; if accuracy matters more, option 3 needs a specification amendment and changes the telemetry requirements (concurrency, not just arrival rate).

**Blocking:** Sprint 5 (calibration), Sprint 6 (controller), experiment interpretation.

---

### Q-03 — Holt trend is initialized at `t=2` and updated at `t=2`

**Report text:** `b_d,2 = L_d(2) − L_d(1)`; "For all `t ≥ 2`, Holt's Linear Method updates level and slope" (§10 Phase 4).

**Why it matters:** The update equation at `t=2` computes `b_d,2 = αβ × (L_d(2) − L_d(1))`, which contradicts the explicit initialization unless `αβ = 1`. Early forecasts differ substantially, and Sprint 1/Scenario 1 results depend on the first ramp.

**Options:**

1. Set `b_d,2 = ΔL` explicitly, then apply Holt updates from `t=3`.
2. Apply updates from `t=2` and drop the explicit `b_d,2` line; trend becomes `αβΔL`.
3. Apply the update at `t=2` but overwrite `b_d,2` afterward (inconsistent state).

**Recommendation (for approval):** Option 1, because it matches the report's explicit trend initialization and gives the two-tick warmup a clear meaning.

**Blocking:** Sprint 6 (controller).

---

### Q-04 — Many numeric parameters and two update equations are unspecified

**Missing values:**

- Holt `α`, `β`
- Ridge `λ_d` and solver details (intercept, standardization)
- Weight floor `ε`
- Safety factor `θ_safety` (including whether `< 1` is intended)
- Replica bounds `N_min`, `N_max`
- Number of observation windows `m` and concurrency levels
- Capacity search procedure for `C_max,cpu`
- EWMA equation and rate for `C_max,cpu` / `C_max,mem`
- Scale-up observation aggregation across pods
- Admission cap (also Q-20)
- `M_idle` measurement window (also Q-21)

**Why it matters:** These values determine whether the system is stable, whether the experiment is reproducible, and whether Arm G differs from Arm F for the intended reason.

**Options:**

1. Set provisional defaults in a configuration file, run sensitivity analysis, and freeze before Sprint 8.
2. Derive values during calibration from the benchmark data.
3. Defer each value to its sprint, with a written decision record.

**Recommendation (for approval):** Option 1, with every value recorded as a decision. Use sensitivity analysis for `α`, `β`, and `λ_d`; do not tune them on the final evaluation scenarios.

**Blocking:** Sprints 4–7.

---

### Q-05 — `C_max,cpu` uses throttling, but production pods have no CPU limits

**Report text:** CPU capacity is the maximum sustained rate before `nr_throttled / nr_periods > 5%` or p95 latency exceeds 2× baseline (§10 Phase 3). The compiler leaves CPU limits unconstrained on latency-sensitive pods (§10 Phase 2).

**Why it matters:** Without a CFS quota, throttling may never occur, so the primary capacity criterion is unobservable in production. The sandbox can impose a quota, but the report does not say it does.

**Options:**

1. Sandbox applies a temporary CPU quota to observe throttling; production keeps no CPU limit. Derive capacity from the sandbox.
2. Define capacity using the latency criterion only.
3. Add CPU limits to production pods (contradicts the cited CFS finding and the report).

**Recommendation (for approval):** Option 1 for sandbox measurement, with the latency criterion as a cross-check. Document that production capacity is inferred, not directly throttled.

**Blocking:** Sprint 5 (calibration).

---

### Q-06 — Flask is in scope but absent from objective O2

**Report text:** Scope includes "Python (FastAPI, Flask)" (§17) and the feature list says "Supports Python (FastAPI, Flask)" (§11.2). Objective O2 says "an AST analyzer for FastAPI and Express.js" (§8).

**Why it matters:** It changes the extractor work in Sprint 2 and the public claim of framework support. The benchmark applications are FastAPI and Express only (§18.1), so Flask may be untested.

**Options:**

1. Include Flask in the 16-week AST extractor; leave it out of the benchmark with a stated limitation.
2. Defer Flask to Phase II and narrow the scope claim.
3. Include Flask route discovery only, without full static-vector quality guarantees.

**Recommendation (for approval):** Option 1 if Sprint 2 has capacity; otherwise option 2 with an explicit scope correction. Do not claim untested support.

**Blocking:** Sprint 2 (AST intelligence).

---

### Q-07 — "ASGI/proxy middleware" cannot instrument Express

**Report text:** Telemetry Gateway uses "ASGI/Proxy Middleware" (§9); the platform must support Express (§11.2, §17).

**Why it matters:** ASGI is a Python protocol. Express runs on Node.js. A single ASGI middleware cannot collect per-route `λ_i(t)` for Express.

**Options:**

1. Language-agnostic reverse proxy/sidecar in front of every workload; the proxy observes routes and enforces admission.
2. Per-framework middleware: ASGI middleware for Python, Express middleware for Node.
3. OpenTelemetry or another instrumentation layer (new dependency; needs approval).

**Recommendation (for approval):** Option 1 for consistency, but measure the proxy's latency overhead in every arm so the comparison remains fair. Option 2 is acceptable if the proxy hop is considered unacceptable for p99.

**Blocking:** Sprint 6 (controller); prototype in Sprint 4.

---

### Q-08 — Pull-based GitOps is required but no controller is named

**Report text:** Stage 4 deploys "via pull-based GitOps" (§3); the technology stack names K3s/k3d, Prometheus, and Grafana, but no Argo CD, Flux, or equivalent (§13).

**Why it matters:** The deployment path is a required part of the end-to-end system, and the full evaluation depends on repeatable rollouts.

**Options:**

1. Argo CD.
2. Flux.
3. Direct Kubernetes API apply (not pull-based GitOps; contradicts the report).
4. A custom minimal pull agent (high effort, low value).

**Recommendation (for approval):** Choose Argo CD or Flux. Either adds a framework/dependency and therefore needs explicit approval under the "no new frameworks" constraint.

**Blocking:** Sprint 6–7 (deployment), Sprint 8 (evaluation).

---

### Q-09 — "CPU requests from calibrated baselines" has no formula

**Report text:** "Kubernetes CPU requests are set from calibrated baselines while CPU limits are left unconstrained" (§10 Phase 2).

**Why it matters:** `C_max,cpu` is a capacity, while a CPU request is a scheduling reservation. The report never says how per-route weights become a pod request.

**Options:**

1. Set `requests.cpu = C_max,cpu`.
2. Set `requests.cpu = C_max,cpu × target_utilization`, with a new parameter.
3. Derive the request from expected demand at a reference arrival rate.
4. Set a fixed request per framework.

**Recommendation (for approval):** Option 2, with the target utilization and formula recorded as a decision. Option 1 risks over-provisioning, which undermines the cost argument.

**Blocking:** Sprint 3 (manifest generation), Sprint 5 (calibration output contract).

---

### Q-12 — Sandbox egress blocking is underspecified and RFC1918 is insufficient

**Report text:** The container runs in an "SSRF-locked" sandbox with "private subnet egress blocked" (§3, §10 Phase 3); the stack names Kubernetes NetworkPolicies (§13); the sandbox is "unprivileged" with "strict cgroup quotas" (§16.3).

**Why it matters:** Blocking only RFC1918 addresses still permits:

- link-local metadata (`169.254.169.254`) and IPv6 equivalents,
- public internet egress and data exfiltration,
- DNS rebinding and host-network access,
- container escape to the Docker host.

Docker network isolation and Kubernetes NetworkPolicy are different mechanisms, and the report does not say whether the sandbox runs inside the cluster.

**Options:**

1. Run the sandbox in a dedicated Kubernetes namespace with deny-all egress, no metadata route, and an explicit allowlist.
2. Run it in a dedicated Docker network with deny-all egress and no host networking.
3. Add a stronger isolation runtime (gVisor, Firecracker); this is a new dependency requiring approval.

**Recommendation (for approval):** Combine a deny-all egress policy (including link-local, IPv6, and metadata) with a dedicated network/namespace; do not rely on RFC1918 alone. Decide whether the sandbox lives inside or outside the K3s cluster.

**Blocking:** Sprint 4 (sandbox runner), security review before first external repository.

---

## 3. Design clarifications

### Q-10 — Are health/readiness probes part of the generated manifests?

**Report text:** §4.1 identifies missing "health probes" as a manual-DevOps problem; §3 and §9 list "production Kubernetes manifests" without explicitly requiring probes.

**Why it matters:** `Δt_boot = t_ready − t_create` depends on a readiness definition; a generated Deployment without a readiness probe cannot produce a meaningful `t_ready`.

**Options:** Generate readiness and liveness probes; generate only readiness; do not generate probes.

**Recommendation (for approval):** Generate at least a readiness probe, because the boot-latency and autoscaling model depends on readiness. Treat this as an implied requirement pending confirmation.

**Blocking:** Sprint 3 (compiler).

---

### Q-11 — AST feature aggregation, normalization, and re-profile scope

Three separate gaps:

1. **Feature aggregation:** the report lists features but no formula mapping them to scalar weights.
2. **Normalization:** "normalized AST subtree" is undefined, which determines whether formatting-only changes trigger re-profiling.
3. **Re-profile scope:** §10 Phase 2 says only changed routes; the novelty table (§12) says changed routes **and bound downstream callers**.

**Why it matters:** Without a frozen scoring function, the Sprint 1 gate is not reproducible. Tuning the function on the same 20 routes used for the gate inflates `ρ` (data leakage). Hash normalization determines false positives/negatives. Caller re-profiling affects correctness after shared-helper changes.

**Options:**

- Freeze a documented scoring function before the gate, or hold out routes for validation.
- Canonicalize identifiers/literals or hash exact subtrees.
- Re-profile changed routes plus a statically derived caller closure, or changed routes only.

**Recommendation (for approval):** Pre-register the scoring function and use a hold-out subset for the gate if feasible; document normalization; include downstream callers for safety, at higher sandbox cost.

**Blocking:** Sprint 1 and Sprint 2.

---

### Q-13 — Is the Spearman gate applied to memory as well as CPU?

**Report text:** O1 and Phase 1 state the `ρ ≥ 0.60` criterion for **CPU cost** only.

**Why it matters:** Memory is half of the first-binding rule. A CPU-only gate can pass while memory priors are uninformative.

**Options:** CPU-only gate (literal); gate both dimensions; report memory correlation without gating.

**Recommendation (for approval):** Keep the report's CPU gate as the formal gate, and report memory correlation for information. If memory correlation is poor, consider extending the fallback to memory only.

**Blocking:** Sprint 1.

---

### Q-14 — Experiment matrix: 280 or 480 runs, and which cells are required? — **APPROVED (480)**

> **Final resolution (Revision 2):** the **480-run** matrix is mandatory — 12 configurations × 2 applications × 4 scenarios × 5 repetitions. Option 1 below is adopted. The original analysis is retained for context.

**Report text:** Two applications, four scenarios, seven arms, `N = 5` runs per arm (§18.1). Arm B is itself a sweep across three thresholds and two `minReplicas` values (§18.2). The report also says "each configuration will be evaluated across four workload scenarios" but does not state whether both applications are used for every arm/scenario.

**Why it matters:** The literal full matrix is 280 runs if Arm B is one configuration, or 480 if its six sweep points are each run five times. With setup, calibration, and resets, that can exceed the two-week evaluation sprint. A reduced matrix changes the scientific claims.

**Options:**

1. Execute the full 480-run matrix.
2. Run 280 with one representative Arm B point in the main matrix and a separate five-run sweep for the Pareto curve.
3. Run a pre-registered reduced matrix (for example, all arms on S1/S2/S4, and only G/F/E on S3), with the limitation stated.

**Recommendation (for approval):** Resolve the budget before writing the harness. Option 3 is the realistic fallback if 480 runs do not fit, but it must be declared in the thesis rather than silently reduced.

**Blocking:** Sprint 8; harness design from Sprint 3.

---

### Q-15 — Statistical analysis and metric definitions are underspecified

**Missing decisions:**

- Confidence-interval method (t-distribution or bootstrap).
- Whether runs are paired (same seed/order) or independent.
- Significance test for arm comparisons and any multiple-comparison correction.
- MAPE handling when actual demand is zero or near zero.
- Definition of "EWMA convergence error."
- Whether cost uses allocated memory (requests/limits) or actual working set.
- Experiment warmup, cooldown, reset, and invalid-run rejection rules.
- Whether to aggregate per-run percentiles before computing CIs.

**Why it matters:** With `N = 5`, these choices materially change the reported intervals and significance claims. Different definitions can reverse a conclusion.

**Options:**

1. Bootstrap 95% CIs, paired comparisons by run seed, Holm correction, MAPE excluding zero-demand windows.
2. t-distribution CIs, independent comparisons, no correction, MAPE with a small epsilon denominator.
3. A pre-registered custom analysis plan.

**Recommendation (for approval):** Pre-register one analysis plan before Sprint 8. Option 1 is the most defensible for a small sample; it does not change the report's `N = 5` requirement.

**Blocking:** Sprint 8 analysis; metric instrumentation earlier.

---

### Q-16 — No scale-down or stabilization policy

**Report text:** The replica rule computes `N_desired` from forecasts; no scale-down behavior, cooldown, or stabilization window is described.

**Why it matters:** Holt forecasts with noise can oscillate; repeated scale-up/down cycles cause churn, latency spikes, and invalidate the cost comparison.

**Options:** Add a configurable scale-down stabilization window; add a simple cooldown; leave scale-down to the Kubernetes API default behavior.

**Recommendation (for approval):** Add an explicit stabilization policy and document it as a design extension. Without it, the controller is not production-safe and Arm G may lose on cost from churn.

**Blocking:** Sprint 6–7.

---

### Q-17 — Route lifecycle and the first 10 seconds are undefined

**Report text:** Holt initializes level at `t=1` and trend at `t=2` (`2τ = 10 s`); new routes, deleted routes, and code changes during runtime are not discussed.

**Why it matters:** A brand-new route has no static prior, hash, or calibration. A removed route leaves stale telemetry. A commit during a run invalidates weights. Scaling before `t=2` has no trend.

**Options:** Probe new routes on first sight and use a uniform prior meanwhile; keep `N_min` until warmup completes; freeze weights per commit and require redeploy for changes.

**Recommendation (for approval):** Define explicit lifecycle rules and expose them as configuration. Do not let the controller silently use stale weights.

**Blocking:** Sprint 6.

---

### Q-18 — What is the minimum user interface?

**Report text:** Full React UI polish is out of scope (§17, §21); no minimum UI is defined.

**Why it matters:** "Full polish" is not a scope boundary. The deliverable could be API/PR-only or include a minimal dashboard.

**Options:** API + GitHub PR only; minimal read-only dashboard; a functional React UI without polish.

**Recommendation (for approval):** API + PR only for the 16-week deliverable, with a minimal read-only status page if time permits. Confirm before Sprint 8.

**Blocking:** Final deliverable scope, not core pipeline.

---

### Q-19 — Scenario 4 node profiles are unspecified

**Report text:** Calibration uses a constrained profile "1 vCPU throttle / slower disk throttling"; deployment targets a "differently throttled K3s worker node profile (or cloud instance)" (§18.1).

**Why it matters:** Cross-node convergence is the central EWMA claim. Without fixed profiles, results are not reproducible.

**Options:** Two k3d node configurations with `--cpus`/disk limits; two cloud instances; one local node plus one remote node.

**Recommendation (for approval):** Define and document two concrete profiles (CPU quota, memory, disk I/O, image-cache state) before Sprint 7.

**Blocking:** Sprint 7–8.

---

### Q-20 — Admission cap and 429 semantics

**Report text:** The gateway enforces "boot-window concurrency admission caps" and sheds with HTTP 429 (§9, §16.2). No cap formula or response semantics are given.

**Why it matters:** The cap determines whether the system protects pods or drops too much traffic; 429 rate is an evaluation metric.

**Options:** Cap = calibrated capacity per pod × replicas; token bucket; static per-route concurrency limit.

**Recommendation (for approval):** Derive the cap from calibrated capacity and latency, and define `Retry-After` behavior. Record dropped-request accounting so it is not confused with 5xx errors.

**Blocking:** Sprint 7.

---

### Q-21 — Boot-latency timestamps and memory sampling are underspecified

**Report text:** `Δt_boot = t_ready − t_create`; `y_mem` uses `memory.current` and `memory.peak`; `M_idle` is an idle baseline.

**Why it matters:** Pod-level versus container-level creation, readiness-probe success versus first successful request, and sampling cadence all change `Δt_boot` and `M_peak`.

**Options:** Pod creation timestamp + readiness condition; container start + first successful response; fixed 1 s sampling versus scrape cadence.

**Recommendation (for approval):** Use pod creation timestamp and readiness condition, sample cgroup counters at a fixed interval, and define `M_idle` over a documented idle window.

**Blocking:** Sprint 4–5.

---

### Q-22 — Does CloudForge replace HPA or run alongside it?

**Report text:** Arm E uses calibrated resources but "runtime scaling delegated to Default HPA" (§18.2); Arms F/G use the Holt controller. HPA coexistence is not discussed.

**Why it matters:** Two autoscalers scaling the same Deployment will fight, invalidating results and risking instability.

**Options:** Disable HPA in F/G; keep HPA as a fallback with non-overlapping ownership; use a separate scaling subresource.

**Recommendation (for approval):** Disable HPA for F/G and document the per-arm configuration. Arm E intentionally uses HPA.

**Blocking:** Sprint 6 and evaluation setup.

---

### Q-23 — GitHub event and permission model

**Report text:** GitHub App OAuth with least-privilege access (§9), PR governance (§11.1), commit-aware diffing (§10 Phase 2).

**Why it matters:** The implementation needs to know whether to use webhooks or polling, which repository permissions are required, and how PR branches are managed.

**Options:** Webhooks + installation tokens; scheduled polling; manual trigger.

**Recommendation (for approval):** Webhooks for commit/PR events, installation tokens with the minimum read/write scopes, and one branch per generated artifact set.

**Blocking:** Sprint 2–3.

---

### Q-24 — Benchmark application route design is unspecified

**Report text:** Two applications with light, CPU-heavy, and memory-heavy routes; examples are health/static JSON, PBKDF2/bcrypt, matrix/JSON serialization, and in-memory Pandas/buffer aggregation (§18.1).

**Why it matters:** Route count, payload sizes, and per-framework memory implementations determine whether the arms are comparable and whether S2's 90%→80% mix shift is meaningful.

**Options:** Mirror an identical route set across frameworks; framework-idiomatic implementations; a fixed synthetic workload.

**Recommendation (for approval):** Freeze a benchmark specification before Sprint 1: route count, payloads, DB involvement, and the JS memory-heavy equivalent. Keep FastAPI and Express workloads functionally comparable.

**Blocking:** Sprint 1 and Sprint 8.

---

## 4. Environment and operations

### Q-25 — Windows development host versus Linux cgroup v2

**Report text:** Profiling depends on Linux cgroups v2 and kernel counters (§10 Phase 3, §13).

**Why it matters:** The current dev machine is Windows. Docker Desktop/WSL2 may expose cgroup v2 differently, and nested container cgroup access can be restricted. Sandbox profiling cannot be validated on a host without cgroup v2 visibility.

**Options:** WSL2 with cgroup v2; a Linux VM; a remote Linux host; bare-metal Linux.

**Recommendation (for approval):** Provision a Linux environment before Sprint 1 and verify read access to `cpu.stat`, `memory.current`, `memory.peak`, and throttling counters from inside the sandbox container.

**Blocking:** Sprint 1 and Sprint 4.

---

### Q-26 — Data retention, secrets, and telemetry privacy

**Report text:** SQLite stores control-plane state; the sandbox executes user repositories; telemetry is collected per route. No retention or secret-handling policy is given.

**Why it matters:** Repository source, credentials, telemetry, and calibration data may be sensitive. The platform also needs GitHub App private keys and possibly registry credentials.

**Options:** Minimal retention with local-only storage; encrypted storage; explicit deletion on repository removal.

**Recommendation (for approval):** Define a minimal retention policy, store secrets outside SQLite, and document deletion behavior before onboarding any non-test repository.

**Blocking:** Security review; not a Sprint 1 blocker for local benchmark apps.

---

### Q-27 — Product naming inconsistency between the README and the specification

**Report text:** The report title and body use **CloudForge** throughout. The repository `README.md` previously used a different product name.

**Why it matters:** Generated artifacts, API names, documentation, and the thesis should use one product name. A future agent could follow the README and introduce inconsistent branding.

**Options:** Rename the README to CloudForge; treat the legacy name as an internal name; keep both with an explicit product/subtitle distinction.

**Approved resolution:** Use **CloudForge** exclusively, and purge all references to the legacy name from documentation. The README has been updated.

**Blocking:** None; resolved.

---

## 5. Contradiction summary

| # | Report statements | Conflict |
|---|---|---|
| 1 | Stage 2 compiles manifests; Phase 2 populates them from Phase 3 | Circular stage ordering (Q-01) |
| 2 | Memory demand linear in arrival rate; memory capacity in bytes | Dimensional/model mismatch (Q-02) |
| 3 | `b_2 = ΔL`; updates for all `t ≥ 2` | Two trend values at `t=2` (Q-03) |
| 4 | Production CPU limits unconstrained; capacity defined by throttling | Capacity criterion may be unobservable (Q-05) |
| 5 | O2: FastAPI + Express; scope: FastAPI + Flask + Express | Flask ownership undefined (Q-06) |
| 6 | ASGI middleware; Express support | Instrumentation mismatch (Q-07) |
| 7 | Pull-based GitOps; no controller in stack | Deployment mechanism missing (Q-08) |
| 8 | Only changed routes re-profiled; novelty says changed routes + callers | Re-profile scope (Q-11) |
| 9 | "Layers 1 through 4" in §15; table includes Layer 0 | Naming inconsistency, not a functional conflict |
| 10 | Report title uses CloudForge; README previously used a legacy name | Product naming inconsistency (Q-27) |

---

## 6. Technical risk register

| ID | Risk | Severity | Notes / mitigation |
|---|---|---|---|
| R-01 | Container escape from untrusted repository code | Critical | Unprivileged + quotas + isolated network are stated but not sufficient alone; security review required (Q-12) |
| R-02 | SSRF to cloud metadata or internal services | Critical | RFC1918-only blocking is insufficient; deny link-local/IPv6/metadata (Q-12) |
| R-03 | Evaluation matrix exceeds the two-week sprint | High | 480 runs plus calibration; automate the harness from Sprint 3 |
| R-04 | `N = 5` gives low statistical power | Medium | Wide CIs; pre-register comparisons and avoid overclaiming |
| R-05 | Memory model does not match memory behavior | High | Arrival-rate linearity may mispredict working set (Q-02) |
| R-06 | Ridge `X` is singular or ill-conditioned | High | `m < k`, collinear probing, or missing baselines; validate rank/condition number |
| R-07 | EWMA/forecast feedback oscillates | Medium | `Δt_boot` changes the forecast horizon; define update ordering and damping |
| R-08 | No scale-down stabilization causes churn | Medium | Add policy or document instability (Q-16) |
| R-09 | Image-pull dominates `Δt_boot` and varies by cache | Medium | Up to 76% of startup per report [4]; control image-cache state per run |
| R-10 | AST hash misses semantic changes | Medium | Normalization and call-graph scope affect false negatives (Q-11) |
| R-11 | Per-route Prometheus labels explode cardinality | Medium | Bound route label set; aggregate unknown routes |
| R-12 | Express telemetry differs from Python path | High | Fairness and consistency of λ measurements (Q-07) |
| R-13 | SQLite contention or lost state under concurrent jobs | Medium | Single-writer model; define job isolation |
| R-14 | cgroup v2 unavailable on the dev host | High | Blocks Sprint 1/4; provision Linux early (Q-25) |
| R-15 | New dependencies violate the "no new frameworks" constraint | Medium | Argo/Flux, gVisor, OpenTelemetry all need approval |
| R-16 | Sprint 1 scoring tuned on the gate routes inflates ρ | High | Pre-register scoring or hold out routes (Q-11) |
| R-17 | Generated manifests lack readiness probes, breaking `Δt_boot` | Medium | Confirm Q-10 |

---

## 7. Decision log

| ID | Topic | Affected layer | Status |
|---|---|---|---|
| Q-01 | Stage 2/3 ordering | Compiler, calibration | Approved |
| Q-02 | Memory demand units/model | Calibration, controller | Approved |
| Q-03 | Holt `t=2` initialization | Controller | Approved |
| Q-04 | Numeric parameters and EWMA capacity formula | Calibration, controller | Approved |
| Q-05 | CPU capacity measurement without CPU limits | Calibration | Approved |
| Q-06 | Flask scope | AST | Approved |
| Q-07 | Per-framework telemetry middleware (ASGI/WSGI/Express) | Telemetry/controller | Approved |
| Q-08 | GitOps controller | Deployment | Approved |
| Q-09 | CPU request formula | Compiler | Approved |
| Q-10 | Readiness probe generation | Compiler | Approved |
| Q-11 | AST normalization and downstream call-graph re-profile scope | AST | Approved |
| Q-12 | Sandbox egress/isolation | Sandbox | Approved |
| Q-13 | Memory correlation gate | Validation | Approved |
| Q-14 | Experiment matrix size (480 runs) | Evaluation | Approved |
| Q-15 | Statistical analysis details | Evaluation | Approved |
| Q-16 | Scale-down/stabilization | Controller | Approved |
| Q-17 | Route lifecycle and first 10 s | Controller | Approved |
| Q-18 | Minimum UI | Deliverable | Approved |
| Q-19 | Node profiles for S4 | Evaluation | Approved |
| Q-20 | Admission cap/429 semantics | Controller | Approved |
| Q-21 | Boot timestamps and memory sampling | Sandbox/controller | Approved |
| Q-22 | HPA coexistence | Controller/evaluation | Approved |
| Q-23 | GitHub event/permission model | Orchestrator | Approved |
| Q-24 | Benchmark route design | Evaluation | Approved |
| Q-25 | Linux/cgroup environment | All profiling | Approved |
| Q-26 | Retention, secrets, privacy | Platform | Approved |
| Q-27 | Product naming (CloudForge) | Documentation/deliverable | Approved |

---

## 8. Decision status summary

All 27 original questions are **approved**; the binding text is in [`DECISIONS.md`](DECISIONS.md). No original question remains open.

Sprint 1 dependencies are now resolved:

| Item | Status |
|---|---|
| Q-25 — Ubuntu WSL2 with cgroup v2 | Approved; environment prerequisite |
| Q-11 — AST normalization and re-profile scope | Approved; scoring function written during Sprint 1 |
| Q-30 — 20-route Sprint 1 corpus | **Approved**; separate validation corpus, benchmark apps unchanged |

No open question blocks Sprint 1.

---

## 9. Post-decision follow-ups

All follow-ups have been resolved and approved across Sprints 1–8. Full binding resolutions are recorded in [`DECISIONS.md`](DECISIONS.md) §3.

| ID | Follow-up | Target Layer | Status |
|---|---|---|---|
| Q-28 | Does `γ = 0.1` replace the report's `γ = 0.2` for `Δt_boot`? | Sprint 6–7 | **Approved** — Option 1 (`γ_boot = 0.2`, `γ_cap = 0.1`) |
| Q-29 | How Arm B's six-point sweep fits the experiment matrix | Sprint 8 | **Retired** — 480-run matrix includes the sweep |
| Q-30 | How to obtain 20 Sprint 1 routes from 4-route benchmark apps | Sprint 1 | **Approved** — separate validation corpus |
| Q-31 | `/healthz` assumption for arbitrary repositories | Sprint 3 | **Approved** — Option 1 (auto-detect + `/healthz` fallback) |
| Q-32 | Single `ε = 0.01` across CPU and memory units | Sprint 5 | **Approved** — Option 1 (`ε_cpu = 1e-5`, `ε_mem = 64.0`) |
| Q-33 | Admission cap multiplies concurrency by CPU capacity | Sprint 7 | **Approved** — Option 1 (rate-converted concurrency cap) |
| Q-34 | Sandbox runtime: Docker vs K3s/containerd | Sprint 4 | **Approved** — Option 1 Hybrid (Docker + `NetworkPolicy`) |
| Q-35 | Which node calibrates and which receives deployment in S4 | Sprint 7–8 | **Approved** — Option 1 (Node B → Node A) |
| Q-36 | EWMA capacity update equation still missing | Sprint 7 | **Approved** — Option 1 (additive EWMA, idle filter) |
| Q-37 | Convergence-error and significance-test definitions | Sprint 8 | **Approved** — Option 1 (allocated mem, bootstrap + Holm) |
| Q-38 | Memory-weight estimator for integrated samples | Sprint 5 | **Approved** — Option 1 (integrated `y_mem`, count `X_mem`) |

All follow-up questions are resolved; the full Layer 0–5 platform is implemented and verified.
