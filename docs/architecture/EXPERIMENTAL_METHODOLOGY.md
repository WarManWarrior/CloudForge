# CloudForge — Experimental Methodology

> **Status:** Evaluation plan updated after Gate C. A 40-run pilot and a 480-run calibrated-simulation bundle have been produced under `artifacts/gate_c/`; they are explicitly **not** a live-cluster 480-run claim. Gate B provides the separate live k3d runtime-loop evidence.
> **Authoritative source:** [`docs/specifications/CloudForge_Project_Report.docx`](../specifications/CloudForge_Project_Report.docx), report §18–§19.
> **Approved decisions:** [`DECISIONS.md`](DECISIONS.md) Revision 4 resolves `Q-01`–`Q-28` and `Q-30`–`Q-38` and records the Gate A–D outcomes; `Q-29` is retired.
> **Rule:** The report defines the arms, scenarios, sample size, and metrics. Where it does not define a procedure, this document records the approved implementation choice instead of inventing one.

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
| A — Default K8s HPA | Reactive CPU scaling at the default 70% threshold, 15 s sync, uncalibrated developer resource guesses (`requests.cpu=250m`, `requests.memory=128Mi`, `limits.cpu=1`, `limits.memory=256Mi`) | Standard reactive baseline: polling lag, cold-start drops, sizing errors |
| B — Tuned HPA threshold sweep | HPA across CPU thresholds `{40%, 50%, 60%}` and `minReplicas {1, 2}` | Multi-point reactive Pareto curve (Pod-Seconds vs p99) instead of one threshold |
| C — Rate-controller stand-in | Scaling on aggregate HTTP requests/second with equal route treatment; explicitly labeled stand-in, no KEDA CRD deployed | Tests failure under Scenario 2 route-mix shift at constant total RPS |
| D — Unweighted predictive Holt | Boot-time-shifted Holt with **normalized uniform weights**: every route receives `mean(w_cpu_cal)` and `mean(w_mem_cal)` from the calibration artifact, not a literal `1.0` | Isolates per-route vectors from time-series lookahead |
| E — Sandbox-only static right-sizing | Calibrated CPU/memory requests and limits, runtime scaling delegated to Default HPA | Isolates sizing/OOMKill benefit from proactive scaling |
| F — CloudForge without EWMA | Full AST + Residual Ridge + first-binding Holt, online EWMA disabled | Isolates sandbox-to-node mismatch in Scenario 4 |
| G — Full CloudForge | AST vectors + Residual Ridge CPU/memory + Holt + online EWMA + admission control | Full system: accuracy, latency, memory safety, cross-node adaptability |

Arm B is a **sweep**, not a single configuration: `3 thresholds × 2 minReplicas = 6` variants. The approved **480-run** matrix executes all six within the main matrix (Q-14), so the multi-point reactive Pareto curve comes from the matrix itself.

### 2.2 Gate C execution disclosure

- **Pilot:** `Arm G + Arm A × fastapi/express × S2/S3 × seeds 101, 202, 303, 404, 505 = 40 runs` (`artifacts/gate_c/pilot/`).
- **Full matrix:** `12 configurations × 2 apps × 4 scenarios × 5 seeds = 480 runs` (`artifacts/gate_c/full_480/`).
- **Mode:** every run is labeled `execution_mode="calibrated_simulation"` and `metric_source="simulated_samples"`.
- **Calibration grounding:** four real WSL2 Stage 3a/3b artifacts for `fastapi`, `express`, `fastapi_s3`, and `express_s3`; 0 HTTP errors, 0.00% CPU throttle, and the active Gate A fallback plan.
- **Not claimed:** this is not a live-cluster 480-run measurement. Gate B is the separate live k3d runtime-loop verification.

### 2.3 Ablation logic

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

Implemented benchmark details:

- **Route paths:** `/health`, `/pbkdf2`, `/matrix`, `/buffer`.
- **Self-contained apps:** both benchmark applications are standalone; there is no shared data store between them.
- **Validation corpus:** the 20-route Sprint 1 validation sample is a **separate corpus** (Q-30), so the benchmark applications stay at 4 routes each.
- **S3 mutation:** Gate C uses a pre-generated S3-mutated calibration artifact and switches to its route weights at tick 5.

---

## 4. Workload scenarios

| Scenario | Definition (report §18.1) | What it stresses |
|---|---|---|
| S1 — Gradual heavy-route ramp | Linear 60-second ramp from **10 to 400 req/s** targeting CPU- and memory-intensive endpoints on a newly deployed service | Cold start during a sustained ramp; forecast lead time |
| S2 — Mixed diurnal / bimodal mix shift | Constant **200 req/s** total; composition shifts from **90% light routes to 80% heavy routes** without changing total RPS | Route-weighted demand versus aggregate request-rate scaling (Arm C) |
| S3 — Post-commit route mutation | A commit introduces an **O(n²) memory/CPU regression on a single route** | Commit-aware AST diffing, selective re-profiling, recalibration |
| S4 — Cross-node hardware transfer | Calibrate on **Node B** (1 vCPU, throttled disk); deploy on **Node A** (2 vCPU standard worker) | EWMA convergence of `C_max` and `Δt_boot` |

Implemented scenario windows (seeded, 16 × 5 s windows):

- **S1:** linear `10 → 400 req/s` ramp over 12 ticks (60 s), then hold; route mix `20/50/20/10` for health/PBKDF2/matrix/buffer.
- **S2:** constant `200 req/s`; composition shifts at tick 6 from `90/5/3/2` (light-heavy) to `20/50/15/15` (heavy).
- **S3:** `120 req/s` before tick 5 and `260 req/s` after; the `/matrix` regression and S3-mutated calibration weights apply from tick 5.
- **S4:** `100 → 280 req/s` ramp over 10 ticks.

Node profiles are approved (Q-19). The calibration→deployment direction is **Node B → Node A**, approved as `Q-35`. The run plan below uses the approved matrix (Q-14).

---

## 5. Experimental factors

| Factor | Levels |
|---|---|
| System | A, B, C, D, E, F, G (B expands to its six sweep points inside the main matrix, Q-14) |
| Application | FastAPI, Express |
| Scenario | S1, S2, S3, S4 |
| Repetition | 5 runs per arm/application/scenario, with paired seeds across arms |

Approved by Q-14 and Q-15. Gate C fixed the remaining execution details:

- paired seeds `101, 202, 303, 404, 505` across arms;
- deterministic seeded scenario windows with per-run state reset;
- `2τ = 10 s` warmup and zero-demand exclusion from MAPE (Q-37);
- fail-closed calibration guardrails: `0` HTTP errors and CPU throttle `≤ 5%` per artifact;
- the full 480-run matrix remains gated behind explicit `CLOUDFORGE_GATE_C_FULL_APPROVED=1`.

---

## 6. Metrics

| Metric | Definition | Gate C source | Unit |
|---|---|---|---|
| p50 latency | 50th percentile of per-request sampled latency | `simulated_samples` | ms |
| p95 latency | 95th percentile of per-request sampled latency | `simulated_samples` | ms |
| p99 latency | 99th percentile of per-request sampled latency | `simulated_samples` | ms |
| SLA violation rate | Fraction of sampled requests above the 50 ms SLA | `simulated_samples` | ratio |
| 5xx rate | Fraction of admitted requests returning 5xx | `simulated_samples` | ratio |
| 429 rate | Fraction of admission-shed requests | `simulated_samples` | ratio |
| Pod-Seconds | Integral of active replica count over the run | `replica_seconds` | pod·s |
| Allocated memory byte-seconds | `replica_seconds × requests.memory`; primary billing cost (Q-37) | `simulated_samples` | byte·s |
| Actual memory byte-seconds | Integral of observed working-set memory; secondary efficiency signal | `simulated_samples` | byte·s |
| Memory utilization efficiency | `actual_memory_byte_seconds / allocated_memory_byte_seconds` | `simulated_samples` | ratio |
| OOMKills | Count of memory-limit terminations | `simulated_samples` | count |
| Peak memory | Highest `memory.peak` observed | `simulated_samples` | bytes |
| CPU throttle ratio | `nr_throttled / nr_periods` | `simulated_samples` | ratio |
| Spearman ρ | Rank correlation of static scores vs measured CPU cost | Sprint 1 analysis | scalar |
| MAPE | Mean absolute percentage error of `L_hat_d(t + Δt_boot)` | Controller telemetry | % |
| EWMA convergence error | Relative absolute error between adapted and observed capacity/boot latency | Scenario 4 analysis | scalar |

Gate C uses sampled simulation values and labels every record `metric_source="simulated_samples"`. The live k6/Prometheus/cgroup path is exercised separately by Gate B and the Docker integration tests; it is not used to relabel the 480-run bundle.

### 6.1 MAPE caveat

MAPE is undefined when actual demand is zero or near zero, which occurs at the start of S1 and during idle periods. Q-15 resolves this by **excluding zero-demand windows** from MAPE. The threshold for "zero" is recorded in the analysis configuration.

### 6.2 Cost metrics

- The Pareto comparison uses **allocated memory byte-seconds** against **p99 latency**; replica-seconds (Pod-Seconds) is reported alongside it.
- Q-37 confirms allocated memory (`replica_seconds × requests.memory`) as the primary billing cost, with actual working-set memory reported as a secondary efficiency signal.
- Arm B supplies multiple reactive operating points; Arms A/C/D/E/F/G supply their scenario-specific points. The full 480-run bundle contains the resulting Pareto frontier under `artifacts/gate_c/full_480/`.

---

## 7. Procedure

The report does not define a runbook. The following is the minimum procedure implied by the metrics and scenarios; steps marked **TBD** require a decision before a future live campaign. Gate C did not execute this live runbook; it used the calibrated-simulation harness described in §2.2.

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

**Gate C status:** the approved 40-run pilot and the full 480-run matrix have been generated in `calibrated_simulation` / `simulated_samples` mode under `artifacts/gate_c/pilot/` and `artifacts/gate_c/full_480/`. The 480-run bundle is grounded in four real WSL2 Stage 3a/3b calibration artifacts; it is not a live-cluster measurement.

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

For each `(baseline, metric, app, scenario)` cell:

- number of paired runs (`n`),
- mean and median paired delta,
- percent improvement,
- **bootstrap 95% confidence interval** (10,000 resamples),
- raw bootstrap p-value with the `(1 + k) / (B + 1)` floor,
- Holm-Bonferroni adjusted p-value within the metric/app/scenario family.

Runs are paired across arms by seed, so comparisons use paired differences rather than independent samples. Gate C reports per-cell results rather than a single pooled verdict; the full table is in `artifacts/gate_c/full_480/per_cell_statistics.csv`.

### 9.2 Planned comparisons

| Comparison | Outcome |
|---|---|
| G vs B | Pareto front: allocated memory byte-seconds and replica-seconds versus p99 |
| G vs C | Latency/error behavior under route-mix shift at constant RPS |
| G vs D | Effect of per-route weighting |
| E vs A | OOMKills, peak memory, and sizing error |
| G vs F | EWMA convergence and cross-node capacity error |
| F vs E | Proactive control versus sizing alone |

Q-37 is approved and implemented: paired bootstrap differences with Holm correction, per-cell reporting, and effect sizes. The limited power of `N = 5` remains a reporting caveat rather than a reason to pool cells into a single winner.

### 9.3 Pareto analysis

Plot allocated memory byte-seconds against p99 latency, with replica-seconds reported alongside. Arm B supplies multiple reactive operating points; Arms A/C/D/E/F/G supply their scenario-specific points. The report's expected result is that CloudForge achieves lower p99 at equivalent cost or lower cost at equivalent p99 (§19.2); Gate C's Pareto table is evidence for review, not a predetermined winner.

### 9.4 Forecast and convergence metrics

- **MAPE** for `L_hat_d(t + Δt_boot)` per dimension, excluding zero-demand windows (Q-15).
- **EWMA convergence error** for `C_max,cpu`, `C_max,mem`, and `Δt_boot` under S4.
- Q-37 fixes the convergence definition as relative absolute error between adapted and observed capacity/boot latency, with the convergence cycle recorded when the error first falls to `≤ 5%`.

### 9.5 Sprint 1 statistical test

- `n = 20` routes from the separate validation corpus (Q-30).
- Spearman ρ between static CPU scores and measured CPU cost.
- Pass rule: `ρ ≥ 0.60` with `p < 0.05`.
- The gate is **CPU-only** (Q-13); memory correlation is reported for analysis but does not block deployment.
- **Gate A outcome:** the active attempt `20261204T072257Z-cycle1-7cf2d8c` is a valid statistical FAIL (`ρ = 0.7834`, `p = 0.079892`), so the Q-13 CPU and memory fallback are active. This is recorded transparently and is not converted into a PASS.

---

## 10. Threats to validity

| Type | Threat | Notes |
|---|---|---|
| Internal | Node hardware and background load vary between runs | K3s on a single host or shared VM may not represent heterogeneous nodes |
| Internal | Image-cache state changes `Δt_boot` (image pull can dominate startup) | Must be controlled or recorded per run |
| Internal | Prometheus scrape interval and cgroup sampling alias short spikes | Metrics are sampled, not continuous |
| Internal | Calibration and evaluation reuse the same synthetic routes | Static priors may overfit the benchmark |
| Construct | p99 latency is a proxy for user experience | Report uses it as the primary latency metric |
| Construct | Pod-Seconds and allocated memory byte-seconds are coarse cost proxies | They ignore node bin-packing and spot pricing |
| Construct | MAPE is unstable near zero demand | Start of ramps and idle periods |
| External | Only two applications and one cluster | Limited generalizability |
| External | Synthetic traffic patterns | Real diurnal and multi-route correlations differ |
| Conclusion | `N = 5` gives limited power | Confidence intervals will be wide |
| Conclusion | Multiple arms/scenarios invite false positives | Holm correction is approved and implemented within each metric/app/scenario family (`Q-37`) |
| Security | Sandbox profiling could affect cluster measurements | Keep profiling host isolated from the target cluster |

The report itself acknowledges static-analysis approximations, the two-tick limitation, and instant-spike impossibility (report §16); those are design limitations, not evaluation threats, but they should be reflected in interpretation.

---

## 11. Reporting and reproducibility

Required outputs:

- Per-scenario tables with paired mean/median deltas and 95% CI for every metric.
- Cost-vs-p99 Pareto frontier.
- OOMKill counts and peak-memory records.
- Spearman gate result for Sprint 1.
- MAPE and EWMA convergence results for S4.
- Gate C evidence bundle: `evidence_480_runs.csv`, `per_cell_statistics.csv`, `pareto_frontier.csv`, `statistical_summary.json`, and `evaluation_report.md`.
- Live-run raw k6 output, Prometheus snapshots, and controller decision logs when a live campaign is executed.
- Exact arm configuration, calibration artifact hash, application commit, node profile, and sandbox profile for every run.

The report does not specify a data-retention format or repository layout. These are implementation decisions; retaining raw data is necessary for an academic claim.

---

## 12. Decision status and evidence state

All original and follow-up questions are resolved; the binding text is in [`DECISIONS.md`](DECISIONS.md) Revision 4. Methodology is no longer blocked by an open question:

| ID | Status | Effect on this plan |
|---|---|---|
| Q-29 | **Retired** | All six Arm B configurations are in the 480-run matrix |
| Q-30 | **Approved** | Separate 20-route validation corpus |
| Q-35 | **Approved** | S4 calibrates on Node B and deploys on Node A |
| Q-37 | **Approved and implemented** | Per-cell bootstrap, p-value floor, Holm correction, allocated-memory cost, and EWMA convergence definition |

Gate C produced the 40-run pilot and 480-run calibrated-simulation bundle described above. The remaining scope distinction is explicit: those runs are simulation-backed evidence, while Gate B is the live k3d runtime-loop evidence and a live 480-run campaign has not been performed.
