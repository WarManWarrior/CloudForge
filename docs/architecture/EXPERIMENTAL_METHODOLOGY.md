# CloudForge — Experimental Methodology

> **Status:** Evaluation plan derived from the project report. No experiments have been run.
> **Authoritative source:** [`docs/specifications/CloudForge_Project_Report.docx`](../specifications/CloudForge_Project_Report.docx), report §18–§19.
> **Approved decisions:** [`DECISIONS.md`](DECISIONS.md) (2026-11-16) resolves `Q-01`–`Q-27`; follow-ups are in [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md) §9.
> **Rule:** The report defines the arms, scenarios, sample size, and metrics. Where it does not define a procedure, this document says so instead of inventing one.

---

## 1. Purpose and research questions

The evaluation tests whether code-aware calibration and boot-time-shifted forecasting improve the cost/latency/safety trade-off over reactive autoscalers and ablated variants. The questions below restate the report's stated purposes; they are not additional claims.

| ID | Question | Report basis |
|---|---|---|
| RQ1 | Does the static AST prior rank route CPU costs correctly enough to build on? | §8 O1, §10 Phase 1 |
| RQ2 | Does full CloudForge reduce p95/p99 latency at equivalent Pod-Seconds, or use fewer Pod-Seconds at equivalent latency, compared with tuned HPA and KEDA? | §19.2 |
| RQ3 | Does per-route weighting matter under a route-mix shift at constant total RPS? | §18.2 Arm C/D, Scenario 2 |
| RQ4 | Does sandbox right-sizing prevent OOMKills and memory under-allocation? | §19.3, Arm E |
| RQ5 | Does boot-time-shifted forecasting reduce cold-start request drops during ramps? | §14, §19.2 |
| RQ6 | Does online EWMA improve cross-node capacity and boot-latency convergence? | §19.4, Scenario 4, Arm F/G |

RQ1 is evaluated in the Sprint 1 validation spike, separately from the seven-arm benchmark.

---

## 2. Systems under test

### 2.1 Seven arms

| Arm | Configuration | Scientific purpose (report) |
|---|---|---|
| A — Default K8s HPA | Reactive CPU scaling at the default 70% threshold, 15 s sync, uncalibrated developer resource guesses | Standard reactive baseline: polling lag, cold-start drops, sizing errors |
| B — Tuned HPA threshold sweep | HPA across CPU thresholds `{40%, 50%, 60%}` and `minReplicas {1, 2}` | Multi-point reactive Pareto curve (Pod-Seconds vs p99) instead of one threshold |
| C — KEDA request-rate scaler | Scaling on aggregate HTTP requests/second, all routes weighted equally | Tests failure under Scenario 2 route-mix shift at constant total RPS |
| D — Unweighted predictive Holt | Boot-time-shifted Holt on raw request counts, all route weights `= 1.0` | Isolates per-route vectors from time-series lookahead |
| E — Sandbox-only static right-sizing | Calibrated CPU/memory requests and limits, runtime scaling delegated to Default HPA | Isolates sizing/OOMKill benefit from proactive scaling |
| F — CloudForge without EWMA | Full AST + Residual Ridge + first-binding Holt, online EWMA disabled | Isolates sandbox-to-node mismatch in Scenario 4 |
| G — Full CloudForge | AST vectors + Residual Ridge CPU/memory + Holt + online EWMA | Full system: accuracy, latency, memory safety, cross-node adaptability |

Arm B is a **sweep**, not a single configuration: `3 thresholds × 2 minReplicas = 6` variants. The approved **480-run** matrix executes all six within the main matrix (Q-14), so the multi-point reactive Pareto curve comes from the matrix itself.

### 2.2 Ablation logic

| Comparison | Isolates |
|---|---|
| G vs B | Full system versus best reactive Pareto point |
| G vs C | Route awareness versus aggregate request-rate scaling |
| G vs D | Per-route weights versus unweighted lookahead |
| E vs A | Sandbox sizing alone |
| G vs F | Online EWMA contribution |
| F vs E | Proactive control versus sizing alone |
| D vs C | Predictive horizon versus reactive rate scaling |

---

## 3. Benchmark applications

Two multi-route applications are required (report §18.1). Q-24 fixes the route spec at **4 routes per application**:

| Application | Framework | Routes |
|---|---|---|
| App 1 | FastAPI | Health/Static JSON; PBKDF2/bcrypt CPU-heavy; Matrix/JSON serializer; memory-heavy buffer aggregation |
| App 2 | Express.js | Health/Static JSON; PBKDF2/bcrypt CPU-heavy; Matrix/JSON serializer; memory-heavy buffer aggregation |

Route classes named by the report:

- **Health/Static JSON:** readiness, liveness, and a static JSON payload.
- **PBKDF2/bcrypt CPU-heavy:** PBKDF2/bcrypt-style work plus JSON/matrix serialization.
- **Matrix/JSON serializer:** serialization of a numeric matrix to JSON.
- **Memory-heavy buffer aggregation:** in-memory buffer aggregation (Pandas is Python-only, so Express uses the Buffer equivalent).

Still to be fixed at implementation time:

- Exact route paths, payload sizes, and response sizes.
- Whether the two applications share a data store or are fully self-contained.

These are benchmark design details, not report-level ambiguities. The 20-route Sprint 1 validation sample is a **separate corpus** (Q-30), so the benchmark applications stay at 4 routes each.

---

## 4. Workload scenarios

| Scenario | Definition (report §18.1) | What it stresses |
|---|---|---|
| S1 — Gradual heavy-route ramp | Linear 60-second ramp from **10 to 400 req/s** targeting CPU- and memory-intensive endpoints on a newly deployed service | Cold start during a sustained ramp; forecast lead time |
| S2 — Mixed diurnal / bimodal mix shift | Constant **200 req/s** total; composition shifts from **90% light routes to 80% heavy routes** without changing total RPS | Route-weighted demand versus aggregate request-rate scaling (Arm C) |
| S3 — Post-commit route mutation | A commit introduces an **O(n²) memory/CPU regression on a single route** | Commit-aware AST diffing, selective re-profiling, recalibration |
| S4 — Cross-node hardware transfer | Calibrate on **Node B** (1 vCPU, throttled disk); deploy on **Node A** (2 vCPU standard worker) | EWMA convergence of `C_max` and `Δt_boot` |

Still to be fixed at execution time:

- Ramp shape confirmation (linear), request distribution within route classes, and think time.
- Whether S2 is a single step or a gradual composition shift.
- The exact code delta for S3 and whether it is applied through a real Git commit.
- Scenario duration, steady-state tail, and cooldown.
- Whether scenarios are run against a freshly deployed service each time.

Node profiles are approved (Q-19). The calibration→deployment direction above is the recommendation; it is still open as `Q-35`. The run plan below uses the approved matrix (Q-14).

---

## 5. Experimental factors

| Factor | Levels |
|---|---|
| System | A, B, C, D, E, F, G (B expands to its six sweep points inside the main matrix, Q-14) |
| Application | FastAPI, Express |
| Scenario | S1, S2, S3, S4 |
| Repetition | 5 runs per arm/application/scenario, with paired seeds across arms |

Approved by Q-14 and Q-15. Remaining procedure details fixed before execution:

- run order randomization,
- warmup and cooldown duration,
- reset procedure between runs,
- treatment of failed or invalid runs.

---

## 6. Metrics

| Metric | Definition | Source | Unit |
|---|---|---|---|
| p95 latency | 95th percentile end-to-end HTTP response latency | k6 | ms |
| p99 latency | 99th percentile end-to-end HTTP response latency | k6 | ms |
| 5xx rate | Percentage of failed requests (502/503/504) during scaling windows | k6 | % |
| 429 rate | Percentage of admission-shed requests | k6 / gateway | % |
| Pod-Seconds | Integral of active replica count over experiment duration | Kubernetes / Prometheus | pod·s |
| Memory-GB-Seconds | Integral of allocated memory over experiment duration | Kubernetes / Prometheus | GB·s |
| OOMKills | Count of Exit Code 137 terminations | Kubernetes / kernel | count |
| Peak memory | Highest `memory.peak` observed | cgroup v2 | bytes |
| CPU throttle ratio | `nr_throttled / nr_periods` | cgroup v2 | ratio |
| Spearman ρ | Rank correlation of static scores vs measured CPU cost | Sprint 1 analysis | scalar |
| MAPE | Mean absolute percentage error of `L_hat_d(t + Δt_boot)` | Controller telemetry | % |
| EWMA convergence error | Error between adapted and observed capacity/boot latency | Scenario 4 analysis | scalar (formula per `Q-37`) |

The report names the metrics but not their exact PromQL, sampling, or aggregation. Those must be defined in the harness.

### 6.1 MAPE caveat

MAPE is undefined when actual demand is zero or near zero, which occurs at the start of S1 and during idle periods. Q-15 resolves this by **excluding zero-demand windows** from MAPE. The threshold for "zero" is recorded in the analysis configuration.

### 6.2 Cost metrics

- **Pod-Seconds** and **Memory-GB-Seconds** are the report's cost proxies for the Pareto comparison.
- Q-15 fixes memory cost as **allocated memory** (requests/limits), not working set, which is why the metric is named Memory-GB-Seconds rather than usage.
- The Pareto comparison is against Arm B, the tuned HPA sweep.

---

## 7. Procedure

The report does not define a runbook. The following is the minimum procedure implied by the metrics and scenarios; steps marked **TBD** require a decision.

1. **Provision the environment.**
   - K3s/k3d cluster with the required node profiles.
   - Prometheus and Grafana.
   - Sandbox host with cgroup v2.
   - Image registry or local image availability.
2. **Prepare the benchmark application and scenario script.**
   - Confirm route classes and payloads.
   - Freeze the commit used for each scenario.
   - For S3, prepare the regression commit.
3. **Configure the arm.**
   - Deploy the application with the arm's resource settings and scaling policy.
   - Ensure only the intended autoscaler is active (HPA disabled for Arms F/G, HPA used for Arm E — Q-22).
4. **Warm up and initialize.**
   - CloudForge requires `2τ = 10 s` to initialize level and trend.
   - Experiment-level warmup/cooldown is **TBD**.
5. **Run the scenario.**
   - Start k6 with the scenario definition.
   - Collect k6 results, Prometheus metrics, cgroup counters, and controller decisions.
6. **Reset between runs.**
   - Namespace recreation, image-cache state, and node state reset are **TBD**.
7. **Repeat five times.**
8. **Validate the run.**
   - Reject runs with harness failures, missing metrics, or unintended scaling by another controller. Rejection rules are **TBD**.
9. **Analyze and report.**

---

## 8. Run matrix and budget

The approved matrix (Q-14) is **480 runs**:

```text
12 configurations × 2 apps × 4 scenarios × 5 runs = 480 runs
```

The 12 configurations are the seven arms with **Arm B expanded into its six sweep points**:

```text
Arms A, C, D, E, F, G:  6 configurations × 2 × 4 × 5 = 240 runs
Arm B:                  6 configurations × 2 × 4 × 5 = 240 runs
Total:                  480 runs
```

The six Arm B configurations supply the multi-point reactive Pareto curve directly from the main matrix; there is no separate sweep.

Additional costs not counted above:

- Sprint 1's 20-route validation spike.
- Calibration runs for each commit/profile.
- S3 recalibration runs after the regression commit.
- S4 calibration on Node B plus deployment on Node A.
- Repeated runs for EWMA convergence, which may require several scaling cycles.

Two weeks for the evaluation sprint is a schedule risk (`R-03`); the harness must be automated from Sprint 3.

---

## 9. Statistical analysis

### 9.1 Required reporting

For each arm × application × scenario:

- mean,
- standard deviation,
- **bootstrap 95% confidence interval** (Q-15),
- number of valid runs.

Runs are paired across arms by seed, so comparisons use paired differences rather than independent samples.

### 9.2 Planned comparisons

| Comparison | Outcome |
|---|---|
| G vs B | Pareto front: Pod-Seconds and Memory-GB-Seconds versus p99 |
| G vs C | Latency/error behavior under route-mix shift at constant RPS |
| G vs D | Effect of per-route weighting |
| E vs A | OOMKills, peak memory, and sizing error |
| G vs F | EWMA convergence and cross-node capacity error |
| F vs E | Proactive control versus sizing alone |

Q-15 approves paired seeds, but the report does not specify the significance test or a multiple-comparison policy. The recommendation is paired bootstrap differences with Holm correction; both are open as `Q-37`.

### 9.3 Pareto analysis

Plot cost (Pod-Seconds, Memory-GB-Seconds) against p99 latency. Arm B supplies multiple reactive operating points; Arms A/C/D/E/F/G supply one point each (or scenario-specific points). The report's expected result is that CloudForge achieves lower p99 at equivalent cost or lower cost at equivalent p99 (§19.2).

### 9.4 Forecast and convergence metrics

- **MAPE** for `L_hat_d(t + Δt_boot)` per dimension, excluding zero-demand windows (Q-15).
- **EWMA convergence error** for `C_max,cpu`, `C_max,mem`, and `Δt_boot` under S4.
- The convergence-error formula and stopping criterion remain open (`Q-37`); the recommended definition is relative absolute error between adapted and observed capacity/boot latency.

### 9.5 Sprint 1 statistical test

- `n = 20` routes from the separate validation corpus (Q-30).
- Spearman ρ between static CPU scores and measured CPU cost.
- Pass: `ρ ≥ 0.60` with `p < 0.05`.
- The gate is **CPU-only** (Q-13); memory correlation is reported for analysis but does not block deployment.

---

## 10. Threats to validity

| Type | Threat | Notes |
|---|---|---|
| Internal | Node hardware and background load vary between runs | K3s on a single host or shared VM may not represent heterogeneous nodes |
| Internal | Image-cache state changes `Δt_boot` (image pull can dominate startup) | Must be controlled or recorded per run |
| Internal | Prometheus scrape interval and cgroup sampling alias short spikes | Metrics are sampled, not continuous |
| Internal | Calibration and evaluation reuse the same synthetic routes | Static priors may overfit the benchmark |
| Construct | p99 latency is a proxy for user experience | Report uses it as the primary latency metric |
| Construct | Pod-Seconds and Memory-GB-Seconds are coarse cost proxies | They ignore node bin-packing and spot pricing |
| Construct | MAPE is unstable near zero demand | Start of ramps and idle periods |
| External | Only two applications and one cluster | Limited generalizability |
| External | Synthetic traffic patterns | Real diurnal and multi-route correlations differ |
| Conclusion | `N = 5` gives limited power | Confidence intervals will be wide |
| Conclusion | Multiple arms/scenarios invite false positives | Holm correction recommended, but not yet approved (`Q-37`) |
| Security | Sandbox profiling could affect cluster measurements | Keep profiling host isolated from the target cluster |

The report itself acknowledges static-analysis approximations, the two-tick limitation, and instant-spike impossibility (report §16); those are design limitations, not evaluation threats, but they should be reflected in interpretation.

---

## 11. Reporting and reproducibility

Required outputs:

- Per-scenario tables with mean, SD, and 95% CI for every metric.
- Cost-vs-p99 Pareto plot against Arm B.
- OOMKill counts and peak-memory records.
- Spearman gate result for Sprint 1.
- MAPE and EWMA convergence results for S4.
- Raw k6 output, Prometheus snapshots, and controller decision logs.
- Exact arm configuration, application commit, node profile, and sandbox profile for every run.

The report does not specify a data-retention format or repository layout. These are implementation decisions; retaining raw data is necessary for an academic claim.

---

## 12. Decision status and remaining method work

All 27 original questions are approved; the binding text is in [`DECISIONS.md`](DECISIONS.md). Evaluation is now constrained by these follow-ups:

| ID | Follow-up | Effect on this plan |
|---|---|---|
| Q-29 | Arm B sweep vs experiment matrix | **Retired**: all six Arm B configurations are in the 480-run matrix |
| Q-30 | 20-route Sprint 1 corpus | **Approved**: separate validation corpus (no further action) |
| Q-35 | Calibration→deployment node direction | S4 definition |
| Q-37 | Convergence-error and significance definitions | §9.1, §9.2, §9.4, §10 |

Approved inputs already fixed here: four identical semantic routes (Q-24), the 480-run matrix (Q-14), bootstrap CIs and paired seeds (Q-15), CPU-only Spearman gate (Q-13), Node A/B profiles (Q-19), and the 60-second scale-down cooldown (Q-16).
