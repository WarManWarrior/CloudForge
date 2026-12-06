# CloudForge

CloudForge automates the transformation of GitHub repositories into cloud-native deployments by generating Docker, CI/CD, and Kubernetes configurations. It benchmarks resource usage, analyzes API complexity, and enables predictive autoscaling to improve performance, reliability, and resource efficiency.

> **Status:** Layers 0–4 are implemented. Gate A is a **valid statistical FAIL** with the approved Q-13 CPU and memory fallback active. Gate B passed a **live k3d runtime-loop smoke**. Gate C produced a **40-run pilot** and a **480-run calibrated-simulation bundle** grounded in real WSL2 Stage 3a/3b calibration. Gate D completed the security, manifest, configuration, packaging, and CI hardening pass. See [`docs/architecture/DECISIONS.md`](docs/architecture/DECISIONS.md) Revision 4 for the binding record.

## Implemented architecture

| Layer | Implementation |
|---|---|
| Stage 1 — repository intelligence | `src/cloudforge/ast_intel/`: Python/JS/TS route extraction, environment keys, static scores and priors, normalized SHA-256 route hashes, commit-aware AST diffs. |
| Stage 2 — artifact compiler | `src/cloudforge/compiler/`: two-phase Jinja2 Dockerfile/CI/Kubernetes synthesis, input validation and safe scalar serialization, `.dockerignore` generation, Hadolint and Kubeconform hooks. |
| Stage 3a — sandbox profiler | `src/cloudforge/sandbox/`: isolated Docker/cgroup-v2 runner, k6 probing, boot timing, capacity probes, network-policy specification. |
| Stage 3b — calibration | `src/cloudforge/calibration/`: prior-centered residual ridge, capacity derivation, fallback handling, Sprint 1 gate producer. |
| Stage 4 — autoscaling | `src/cloudforge/autoscaler/`, `src/cloudforge/controller/`, `src/cloudforge/telemetry/`: per-framework telemetry, admission control, Holt forecasting, first-binding replicas, online EWMA, live controller loop. |
| Evaluation | `src/cloudforge/evaluation/`: approved arms, calibration artifacts, scenarios, calibrated simulation harness, per-cell statistics, Holm correction, Pareto analysis. |
| Contracts and CLI | `src/cloudforge/contracts/`, `src/cloudforge/cli/`: Pydantic v2 contracts and the Sprint 1, controller, and evaluation command-line entry points. |
| Configuration | `src/cloudforge/config/`: typed loader backed by bundled `defaults.yaml`; root `config/defaults.yaml` is kept byte-identical by test. |

## Tiered onboarding (Sprint 11A)

- **Tier 1 (`tier1_native`)**: FastAPI, Flask, or Express with a native template and a supported package manager (requirements, uv, poetry, pyproject, npm, pnpm, yarn). Full pipeline.
- **Tier 2 (`tier2_universal`)**: BYOD Dockerfile validation-only in 11A; stacks without a native template (Django, Spring Boot, Go, Next.js) return a structured `requires_builder_or_dockerfile` diagnostic until the Sprint 11C Paketo Buildpacks builder lands. Tier 2 defaults to `n_max=1` unless `stateless_confirmed=true`.
- **Tier 3 (`tier3_phase1_only`)**: static SPAs and queue workers receive hardened Phase 1 artifacts only (Node build → unprivileged Nginx for SPAs); no sandbox calibration is claimed.
- **`phase1_fallback`**: a Tier 1 run whose sandbox boot fails emits Phase 1 artifacts, a redacted `startup-diagnostic.txt`, and a visible fallback badge. It is never presented as calibrated.
- **Backing services** (`redis`, `postgres`, `mongodb`) are detected statically from manifests, `.env.example`, and `docker-compose.yml` service keys (never executed) and surfaced as read-only badges. Ephemeral sandbox backing services belong to Sprint 12B.
- **Honest Gate A note:** while the Q-13 uniform fallback is active, Tier 1’s edge over Tier 2 is static route discovery and zero-hop telemetry, **not** AST weight accuracy.

Run the fixed 12-repo corpus:

```bash
python -m cloudforge.cli.corpus \
  --manifest tests/fixtures/repo_corpus/manifest.yaml \
  --out artifacts/sprint11a/corpus_report.json
```

Default CI is artifact-only (no Docker/Node/Java/Go execution); the Postgres fallback fixture can be exercised with `--docker`.

## Hardened build sandbox (Sprint 11B)

- Untrusted builds run in an ephemeral rootless BuildKit container with per-build
  CPU, memory, PID, tmpfs, wall-clock, and image-size quotas. The host Docker
  builder is never used for untrusted Dockerfiles.
- Metadata/link-local access is blocked by host `DOCKER-USER` rules plus EC2
  IMDSv2 hop limit `1`; `cloudforge-build` remains separate from the application
  network.
- A pre-build guard hard-blocks `# syntax=`, remote `ADD`, secret-like `ENV`/`ARG`,
  and missing `.dockerignore` coverage before any Docker command.
- Compose uses a shared `cloudforge-k6` named volume so real-mode k6 can read its
  script and export its summary; the runner never bind-mounts its container
  `/tmp`.
- Research evidence and Holt endpoints are detached behind
  `CLOUDFORGE_ENABLE_RESEARCH_UI` (false in production). See
  [`docs/AWS_BUILD_SANDBOX.md`](docs/AWS_BUILD_SANDBOX.md).

## Capability adapters, BYOD, and Paketo (Sprint 11C)

- Framework behavior lives in `src/cloudforge/adapters/` with per-adapter versions and uniform priors for new languages.
- BYOD Dockerfiles build inside the Sprint 11B rootless sandbox after the hard-block preflight; style findings are advisory badges.
- Native Django, Spring Boot, and Go templates plus pinned Paketo Buildpacks for Next.js/unknown no-Dockerfile stacks.
- The 12-repo corpus reports `valid_repos_passing=11/11`, `blocked=1`, and `fixture_12_executed=false` in artifact-only CI.

## Modular Terraform, Helm, and OIDC CD (Sprint 11E)

- Additive Stage 2 bundle: modular Terraform under `infra/`, Helm chart under
  `deploy/helm/<app>/`, and a generated GitHub Actions OIDC CD workflow.
- Data toggles follow detected backing services (`valkey`/`redis`, `postgres`,
  `mongodb`) and default off.
- Static validation only: `terraform fmt/validate`, `tflint`, `checkov`,
  `helm lint`, and `helm template | kubeconform`. No live AWS provisioning and
  no live 1M-RPS claim. See
  [`docs/MODULAR_IAC_AND_HELM.md`](docs/MODULAR_IAC_AND_HELM.md).

## Gate status

### Gate A — Layer 0 validation: valid statistical FAIL, fallback active

- Active attempt: `20261204T072257Z-cycle1-7cf2d8c`.
- The attempt is `valid=true`, `passed=false`, `status=valid_fail`.
- CPU: `ρ = 0.7834`, `p(threshold) = 0.079892`; the pre-registered rule requires `ρ ≥ 0.60` **and** `p < 0.05`, so the gate FAILS.
- Q-13 fallback is active: `fallback.cpu=true` and `fallback.memory=true`.
- Cycle 2 was skipped by Lead Engineer decision (Path 1). This is recorded as an attempt log, not a PASS and not a “one-shot holdout” claim.
- Evidence: `artifacts/sprint1/LATEST.json` and the active Sprint 1 attempt artifacts.

### Gate B — live k3d runtime loop: PASS

- Live smoke on the local `cloudforge-gateb` k3d cluster (`k3s v1.35.5-k3s1`).
- Verified health and metrics endpoints, controller scale-up, boot-window admission fan-out with `429` + `Retry-After: 5`, boot-latency EWMA, capacity EWMA, per-pod route counters, and deny-all egress to cloud metadata, public internet, and IPv6 link-local.
- Evidence: `artifacts/gate_b/` (`run.json`, `probe_results.json`, `controller_decisions.jsonl`, metrics snapshots, and network policy).

### Gate C — evaluation rebuild: 40-run pilot and 480-run calibrated simulation

- Four real Stage 3a/3b calibration artifacts were generated in WSL2 for `fastapi`, `express`, `fastapi_s3`, and `express_s3`.
- Calibration hygiene: 0 HTTP errors, 0.00% CPU throttle, Gate A fallback active, and route weights sourced from `stage3b_residual_ridge`.
- Pilot: `Arm G + Arm A × fastapi/express × S2/S3 × seeds 101, 202, 303, 404, 505 = 40 runs`.
- Full matrix: `12 configurations × 2 apps × 4 scenarios × 5 seeds = 480 runs`.
- Every run is explicitly labeled `execution_mode="calibrated_simulation"` and `metric_source="simulated_samples"`. This is **not** a live-cluster 480-run claim.
- Statistics use per-`(baseline, metric, app, scenario)` cells, paired bootstrap intervals, the `(1 + k) / (B + 1)` p-value floor, Holm-Bonferroni correction within each metric/app/scenario family, and a cost-versus-p99 Pareto frontier.
- Evidence: `artifacts/gate_c/calibration/`, `artifacts/gate_c/pilot/`, and `artifacts/gate_c/full_480/`.

### Gate D — security, packaging, config, and CI hardening: complete

- Validated and safely serialized `app_name`, environment keys, probe paths, image repository/tags, entrypoints, ports, and replica counts.
- Generated `.dockerignore` files and added a fail-closed build-context guard for `.env`, `.env.*`, `.envrc`, and `.git`.
- Added shared-token authentication to `/internal/admission` and `/internal/status`; missing or invalid `X-CloudForge-Token` returns `401`.
- Added `startupProbe`, ConfigMap/Secret env separation, empty Secret placeholders with a warning, `automountServiceAccountToken: false`, and calibration provenance annotations.
- Introduced the typed `cloudforge.config` package, bundled defaults, package data for Jinja templates and Express middleware, and declared `flask` and `starlette` as runtime dependencies.
- Added `uv.lock`, marker-based CI jobs (`unit`, `integration`, `docker`, `k3d`, `node`, `package`), a wheel build/import smoke, and a coverage floor of 75% against a measured 77% unit baseline.

## Repository layout

```text
src/cloudforge/          Python package (AST, compiler, sandbox, calibration, autoscaler, evaluation, CLI)
benchmarks/              FastAPI/Express benchmark apps and Gate B/C build contexts
corpus/                  Sprint 1 validation corpus
corpus_holdout/          Frozen holdout corpus
config/                  Reviewed defaults and Gate B manifests
tests/unit/              Binary-free unit tests
tests/integration/       Integration, Docker, k3d, Node, and package tests
artifacts/               Gate A/B/C evidence bundles
scripts/                 Wheel build/import smoke
docs/                    Specifications, architecture, and governance records
```

## Local setup

PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Or with the locked toolchain:

```powershell
uv sync --locked --extra dev
```

Gate A and Gate C calibration require Ubuntu WSL2 with validated cgroups v2 and Docker (Q-25).

## Verification

```powershell
ruff check src tests
python -m pytest -m unit -q
python -m pytest -m "integration and not docker and not k3d and not node" -q
python -m pytest -m docker -q
python scripts/wheel_smoke.py
uv lock --check
```

Live Gate B smoke (requires k3d, kubectl, and Docker):

```powershell
$env:CLOUDFORGE_GATE_B = "1"
python -m pytest -m k3d -q -s
```

## Gate C evaluation CLI

```bash
# Stage 3a/3b calibration in WSL2
python -m cloudforge.cli.evaluate calibrate --out artifacts/gate_c/calibration

# Approved 40-run pilot
python -m cloudforge.cli.evaluate pilot \
  --calibration-dir artifacts/gate_c/calibration \
  --out artifacts/gate_c/pilot

# Gated 480-run calibrated simulation
CLOUDFORGE_GATE_C_FULL_APPROVED=1 python -m cloudforge.cli.evaluate full \
  --calibration-dir artifacts/gate_c/calibration \
  --out artifacts/gate_c/full_480
```

The gated full-matrix test is skipped unless `CLOUDFORGE_GATE_C_FULL_APPROVED=1` is set.

## Documentation

- [`AGENTS.md`](AGENTS.md) — repository guidance for coding agents.
- [`docs/specifications/CloudForge_Project_Report.docx`](docs/specifications/CloudForge_Project_Report.docx) — authoritative project specification.
- [`docs/architecture/SYSTEM_ARCHITECTURE.md`](docs/architecture/SYSTEM_ARCHITECTURE.md) — system architecture.
- [`docs/architecture/TECHNICAL_REQUIREMENTS.md`](docs/architecture/TECHNICAL_REQUIREMENTS.md) — functional and non-functional requirements.
- [`docs/architecture/ALGORITHM_SPECIFICATION.md`](docs/architecture/ALGORITHM_SPECIFICATION.md) — algorithms, equations, and parameters.
- [`docs/architecture/IMPLEMENTATION_ROADMAP.md`](docs/architecture/IMPLEMENTATION_ROADMAP.md) — 16-week sprint plan.
- [`docs/architecture/EXPERIMENTAL_METHODOLOGY.md`](docs/architecture/EXPERIMENTAL_METHODOLOGY.md) — evaluation plan and Gate C disclosure.
- [`docs/architecture/DECISIONS.md`](docs/architecture/DECISIONS.md) — approved decisions, Revision 4 gate record.
- [`docs/architecture/OPEN_QUESTIONS.md`](docs/architecture/OPEN_QUESTIONS.md) — original analysis and follow-up register.
