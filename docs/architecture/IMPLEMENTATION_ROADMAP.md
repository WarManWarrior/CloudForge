# CloudForge — Implementation Roadmap

> **Status:** Planning baseline derived from the project report. No implementation has started.
> **Authoritative source:** [`docs/specifications/CloudForge_Project_Report.docx`](../specifications/CloudForge_Project_Report.docx), report §15 and §18.
> **Approved decisions:** [`DECISIONS.md`](DECISIONS.md) (2026-11-16) resolves `Q-01`–`Q-27`; follow-ups are in [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md) §9.
> **Constraint:** Two-person team, 16-week academic calendar. The report does not assign work between the two team members; this document does not invent ownership.

---

## 1. Planning basis

- The 16-week deliverable covers **Layer 0 validation**, **Layers 1–4**, and the **7-arm empirical evaluation** (report §15).
- The report divides the calendar into **eight two-week sprints**.
- Only **one hard gate** is defined by the report: the Sprint 1 Spearman gate.
- All other completion checks below are marked **PROPOSED** and are quality controls, not report-mandated requirements.
- Phase II work (ST-GNN, full React UI, automated rollback, eBPF) is out of scope (report §17, §21).

---

## 2. Roadmap at a glance

| Sprint | Weeks | Layer | Primary deliverables (report §15) |
|---|---|---|---|
| S1 | 1–2 | L0 — Validation Spike | Score 20 routes across FastAPI/Express; measure k6/cgroup CPU and memory costs; evaluate `ρ ≥ 0.60` gate |
| S2 | 3–4 | L1 — AST Intelligence | Python/JS/TS/Flask AST route extractors; 2D static vector formulation; commit-aware AST subtree hashing |
| S3 | 5–6 | L2 — Artifact Compiler | First PR: Jinja2 non-root Dockerfile + CI workflow; Hadolint/Kubeconform verification; manifests staged for calibration |
| S4 | 7–8 | L3a — Sandbox Runner | K3s namespace runner with deny-all egress; `Δt_boot` timer; orthogonal per-route k6 scripts |
| S5 | 9–10 | L3b — Calibration | Prior-Centered Residual Ridge for CPU and memory vectors; `C_max,cpu`; `C_max,mem`; K8s memory requests/limits; second commit patches manifests |
| S6 | 11–12 | L4a — Holt Controller | Per-framework telemetry middleware; two-tick warmup Holt forecaster; first-binding CPU/memory replica rule |
| S7 | 13–14 | L4b — EWMA and Caps | Online EWMA node-transfer correction; boot-window admission control; Argo CD deployment |
| S8 | 15–16 | Evaluation | 480-run (12 configurations) benchmark with cross-node EWMA tests; Pareto analysis; final thesis |

```mermaid
flowchart LR
  S1[Sprint 1<br/>Wk 1-2<br/>L0 validation] --> S2[Sprint 2<br/>Wk 3-4<br/>L1 AST]
  S2 --> S3[Sprint 3<br/>Wk 5-6<br/>L2 compiler]
  S3 --> S4[Sprint 4<br/>Wk 7-8<br/>L3a sandbox]
  S4 --> S5[Sprint 5<br/>Wk 9-10<br/>L3b calibration]
  S5 --> S6[Sprint 6<br/>Wk 11-12<br/>L4a Holt]
  S6 --> S7[Sprint 7<br/>Wk 13-14<br/>L4b EWMA]
  S7 --> S8[Sprint 8<br/>Wk 15-16<br/>Evaluation]
```

The diagram is sequential because the report presents the layers sequentially. It does not forbid parallel work; see §5.

---

## 3. Sprint detail

### Sprint 1 — Weeks 1–2: Layer 0 validation spike

**Goal:** Decide whether static AST priors are predictive enough to build the rest of the pipeline on.

| Item | Detail |
|---|---|
| Deliverables | Score 20 routes across FastAPI/Express applications; measure empirical k6/cgroup CPU and memory costs; compute Spearman correlation |
| Pass criterion | `ρ ≥ 0.60` at `p < 0.05` for **CPU cost** (report §8 O1, §10 Phase 1) |
| Fallback if failed | Uniform priors `w = 1.0`; mandatory full-route orthogonal probing; AST retained for route discovery and hash diffing (report §10 Phase 1) |
| Dependencies | Separate 20-route validation corpus (Q-30); Ubuntu WSL2 with cgroup v2 (`Q-25`); k6; a way to keep route costs separable |
| Report-defined exit | The gate result itself |
| Main risk | Environment setup for cgroups v2 under WSL2 (`R-14`) |

**Corpus:** the 20-route validation set is separate from the 4-route benchmark applications (Q-30 approved), so the benchmark design is unchanged.

This sprint is the **decision gate for the entire architecture**. It must not be treated as a formality.

### Sprint 2 — Weeks 3–4: Layer 1 AST intelligence

| Item | Detail |
|---|---|
| Deliverables | Python AST route extractor (FastAPI, **Flask**); Tree-sitter extractor (Express JS/TS); 2D static vector formulation; commit-aware AST subtree hashing |
| Dependencies | Sprint 1 result; feature-aggregation function chosen in Sprint 1; approved normalization (strip names/docstrings, Q-11) |
| PROPOSED exit evidence | Known-route fixture repositories produce correct inventories; formatting/rename-only commit produces no changed hashes; a changed handler or one of its dependent downstream callers produces exactly the expected hash change |
| Main risk | Static feature aggregation is not specified by the report; implementation requires the Sprint 1 function |

Flask extraction is approved for this sprint (Q-06); the formal benchmark remains FastAPI + Express.

### Sprint 3 — Weeks 5–6: Layer 2 artifact compiler

| Item | Detail |
|---|---|
| Deliverables | Jinja2 templates for multi-stage non-root Dockerfiles, CI workflows, Kubernetes manifests; Hadolint and Kubeconform verification; **initial PR** |
| Dependencies | Route inventory and vectors from L1; probe-path decision (`Q-31`) |
| PROPOSED exit evidence | Generated Dockerfile passes Hadolint; generated manifests pass Kubeconform; identical inputs yield identical artifacts; no root user in image; PR contains Dockerfile and CI |
| Main risk | Probe generation for arbitrary repositories: the approved `/healthz` rule may not match the repository (`Q-31`) |

Approved sequencing (Q-01): the initial PR carries the Dockerfile and CI workflow. Calibrated CPU/memory values are patched into the manifests by a second automated commit in Sprint 5, before merge.

### Sprint 4 — Weeks 7–8: Layer 3a sandbox runner

| Item | Detail |
|---|---|
| Deliverables | Dedicated K3s sandbox namespace with deny-all-egress NetworkPolicy; cgroup v2 access; `Δt_boot` timer; orthogonal per-route k6 load scripts |
| Dependencies | Built image from L2; Ubuntu WSL2/K3s with cgroup v2; k6; sandbox egress policy; cgroup access mechanism (`Q-34`) |
| PROPOSED exit evidence | Egress denial to private, public, metadata, and IPv6 targets passes; cgroup quota enforced; `Δt_boot` recorded per run; probe schedule keeps non-target routes at baseline |
| Main risks | Docker-named sandbox versus K3s/containerd runtime (`Q-34`); cgroup v2 access from a pod (`R-14`); untrusted-code execution (`R-01`) |

### Sprint 5 — Weeks 9–10: Layer 3b calibration

| Item | Detail |
|---|---|
| Deliverables | Prior-Centered Residual Ridge Regression for CPU and memory vectors; `C_max,cpu`; `C_max,mem`; Kubernetes memory requests/limits; **second commit patches manifests** |
| Dependencies | L3a observation matrices and `M_idle`/`M_peak`; static priors from L1; frozen ridge/floor parameters (Q-04) |
| PROPOSED exit evidence | Ridge recovers known synthetic weights; memory request/limit arithmetic matches the formulas; capacity measurement respects the 5% throttle and 2× latency criteria under a temporary CFS quota; `w_mem` is dimensionally byte-seconds/request |
| Main risks | `ε_mem` floor (`Q-32`); memory-weight estimator (`Q-38`); identifiability of `X` (`R-06`) |

### Sprint 6 — Weeks 11–12: Layer 4a Holt controller

| Item | Detail |
|---|---|
| Deliverables | Per-framework telemetry middleware (ASGI for FastAPI, WSGI for Flask, Express); two-tick warmup Holt forecaster; first-binding CPU/memory replica rule |
| Dependencies | Calibrated weights and capacities from L3b; per-route telemetry for Python and Express (Q-07); K3s deployment; `α`, `β`, `θ_safety`, `N_min`, `N_max` (Q-04) |
| PROPOSED exit evidence | Holt unit tests match the approved equations (explicit `b_2`, updates from `t = 3`); first-binding selects the correct resource on synthetic data; controller scales a real K3s deployment |
| Main risks | `γ_boot` value (`Q-28`); Express instrumentation; new-route behavior (Q-17) |

### Sprint 7 — Weeks 13–14: Layer 4b EWMA and admission caps

| Item | Detail |
|---|---|
| Deliverables | Online EWMA node-transfer correction; boot-window admission control; Argo CD GitOps deployment |
| Dependencies | L4a controller; Node A/Node B profiles; capacity EWMA equation (`Q-36`); admission cap units (`Q-33`); calibration direction (`Q-35`) |
| PROPOSED exit evidence | `Δt_boot` EWMA converges on synthetic observations; admission control returns 429 with `Retry-After: 5` during a cold-start window without pod crashes; capacity estimates adapt between node profiles; Argo CD reconciles the merged manifests |
| Main risks | Report does not define the capacity EWMA equation; overshoot/oscillation (`R-07`) |

### Sprint 8 — Weeks 15–16: Empirical evaluation

| Item | Detail |
|---|---|
| Deliverables | 480-run matrix (12 configurations × 4 scenarios × 2 apps × 5 runs), including the Arm B sweep and cross-node EWMA tests; final thesis |
| Dependencies | All layers integrated; experiment harness; Node A/B; metrics pipeline; statistical analysis plan (`Q-15`, `Q-37`) |
| PROPOSED exit evidence | All 480 runs executed; raw metrics retained; bootstrap 95% CIs with paired seeds; Pareto curve produced; OOMKill and EWMA convergence results summarized |
| Main risks | Run-matrix size (`R-03`); statistical power with `N = 5` (`R-04`); environment stability across repeated runs |

The approved matrix is 480 runs: 12 configurations (the seven arms with Arm B expanded to its six sweep points) × 2 apps × 4 scenarios × 5 repetitions. Two weeks is tight; automate the harness early. See `EXPERIMENTAL_METHODOLOGY.md` §8.

---

## 4. Critical path and dependency chain

```mermaid
flowchart LR
  G0[G0 Sprint 1 gate] --> AST[L1 AST]
  AST --> IMG[L2 Docker image]
  IMG --> SBX[L3a sandbox]
  SBX --> CAL[L3b calibration]
  CAL --> CMP[L2 final manifests]
  CAL --> CTL[L4a Holt]
  CTL --> EWMA[L4b EWMA/caps]
  EWMA --> EVAL[7-arm / 12-configuration evaluation]
  CMP --> DEPLOY[Deployable workload]
  DEPLOY --> EVAL
```

Critical path: **gate → AST → image → sandbox → calibration → controller → EWMA → evaluation**.

The compiler has a split path:

- **Dockerfile and CI workflow** can be completed before calibration, because the sandbox needs an image.
- **Final Kubernetes resource values** require calibration, creating the L2/L3 loop in the report.

This loop is resolved as the approved **two-phase compiler** (Q-01): the roadmap commits to the split path rather than a reordering.

- **Dockerfile and CI workflow** are completed in Sprint 3, because the sandbox needs an image.
- **Final Kubernetes resource values** are patched in Sprint 5 by a second automated commit before merge.

---

## 5. Parallel work options

The report is sequential, but the two-person team can overlap independent work without changing the deliverable order:

| Track | Can start after | Work |
|---|---|---|
| Control-plane track | Sprint 1 | AST extractors, templates, GitHub App/PR flow, SQLite state |
| Profiling track | Sprint 1 environment ready | Sandbox isolation, cgroup metrics, k6 harness, calibration math |
| Evaluation track | Sprint 3 | Benchmark applications, k6 scenarios, metrics export, analysis scripts |

These are suggestions, not report requirements. The report does not assign roles.

---

## 6. Gates and milestones

| Gate | End of | Criterion | Source |
|---|---|---|---|
| G0 — Static-prior validity | Sprint 1 | `ρ ≥ 0.60`, `p < 0.05`, 20 routes; otherwise fallback branch | **Report** |
| G1 — Artifact validity | Sprint 3 | Hadolint and Kubeconform pass; non-root; deterministic output; initial PR opened | PROPOSED |
| G2 — Sandbox validity | Sprint 4 | Deny-all egress and cgroup measurement demonstrated; `Δt_boot` recorded | PROPOSED |
| G3 — Calibration validity | Sprint 5 | Synthetic recovery and formula checks pass; manifests patched in second commit | PROPOSED |
| G4 — Controller integration | Sprint 6 | First-binding scaling works on K3s | PROPOSED |
| G5 — Portability | Sprint 7 | EWMA convergence and admission shedding demonstrated; Argo CD reconciliation works | PROPOSED |
| G6 — Evaluation complete | Sprint 8 | 480 runs (12 configurations × 4 scenarios × 2 apps × 5 repetitions), metrics and thesis | **Report** (deliverable, no numeric gate beyond `N = 5`) |

### G0 branch

```text
Sprint 1 result
├── ρ ≥ 0.60, p < 0.05
│   └── Continue with heuristic AST priors
│       └── Build L1–L4 as planned
└── ρ < 0.60
    └── Uniform priors w = 1.0
        ├── Mandatory full-route orthogonal probing
        ├── AST retained for route discovery + hash diffing
        └── Continue L1–L4; adjust Sprint 5 workload upward
```

The fallback increases sandbox probing cost because every route must be measured, not just changed routes on later commits.

---

## 7. Definition of done for the 16-week deliverable

Per report §15 and §19, the deliverable is:

1. A functional AST analyzer for the supported frameworks.
2. A working artifact compiler producing Hadolint-compliant, non-root Dockerfiles and Kubeconform-valid manifests.
3. A cgroup v2 sandbox calibrator producing CPU/memory vectors, capacities, and memory requests/limits.
4. A K3s first-binding Holt controller with EWMA node adaptation and admission control.
5. A completed 7-arm (12-configuration) empirical evaluation with the report's metrics.
6. The final thesis/report.

Phase II items are explicitly excluded.

---

## 8. Schedule risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Sprint 1 gate fails or is inconclusive | Medium | Medium | Pre-plan the uniform-prior branch; keep AST work usable for discovery/hashing |
| Sprint 1 validation corpus composition | Medium | Medium | Build the separate 20-route corpus before Week 1 (Q-30); freeze its route mix |
| Linux cgroup v2 environment unavailable or unreliable under WSL2 | High | High | Provision Ubuntu WSL2 with cgroup v2 before Sprint 1; validate `cpu.stat`/`memory.peak` access |
| Sandbox cgroup access from a K3s pod | Medium | High | Resolve `Q-34` before Sprint 4; prototype in Sprint 3 |
| Experiment matrix exceeds two weeks | High | High | Automate the harness from Sprint 3; the 480-run matrix includes the Arm B sweep; prioritize required configurations |
| Express telemetry blocks L4a | Low | Medium | Approved per-framework middleware (Q-07); prototype in Sprint 4 |
| Cross-node hardware profiles unavailable | Medium | High | Reserve Node A/Node B early (Q-19); confirm calibration direction (`Q-35`) |
| Untrusted-code sandbox incident | Low | Critical | Enforce allow-list, deny-all egress, quotas; security review before first external repo (`R-01`, `R-02`) |
| GitHub App permissions/review flow underestimated | Medium | Medium | Build the App and PR flow during Sprint 2–3, not Sprint 8 |
| Statistical analysis underspecified | Medium | Medium | Resolve convergence/significance definitions (`Q-37`); pre-register analysis before Sprint 8 |

---

## 9. Phase II (post-16-week, out of scope)

From report §21:

1. Spatio-temporal GNN integration with PyTorch Geometric on 5–8 service topologies.
2. Automated rollout undo on Prometheus 5xx breaches and full React dashboard polish.
3. eBPF kernel telemetry replacing user-space middleware counters.

---

## 10. Sprint readiness and open follow-ups

The 27 original decisions are approved in [`DECISIONS.md`](DECISIONS.md). Implementation readiness is now governed by the follow-ups:

| Sprint | Open follow-up that constrains it |
|---|---|
| Sprint 1 | None; separate 20-route corpus approved (Q-30) |
| Sprint 2 | None; normalization/scope approved (Q-11), Flask approved (Q-06) |
| Sprint 3 | `Q-31` — probe path for arbitrary repositories |
| Sprint 4 | `Q-34` — sandbox cgroup access mechanism |
| Sprint 5 | `Q-32` — `ε_mem`; `Q-38` — memory-weight estimator |
| Sprint 6 | `Q-28` — `γ_boot` value |
| Sprint 7 | `Q-33` — admission cap units; `Q-35` — node direction; `Q-36` — capacity EWMA equation |
| Sprint 8 | `Q-37` — convergence/significance |

Only `Q-30` used to block the start; it is now approved. Everything else can be resolved just before its sprint, but must be resolved before that sprint's code is written.

All follow-ups are tracked in [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md) §9.
