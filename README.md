# CloudForge

CloudForge turns supported GitHub repositories into hardened Docker, CI/CD, and
Kubernetes artifacts, calibrates container resources in a real sandbox, and
forecasts per-route demand to scale ahead of container cold-start latency.

**Status:** Layers 0–4, the FastAPI control plane, and the React dashboard are
implemented. The 14/14 CI matrix is green on Ubuntu 24.04. Gate A is a valid
statistical FAIL with the approved Q-13 CPU/memory fallback active; Gate B passed
the live k3d runtime smoke; Gate C is a calibrated simulation, not a live
480-run claim; Gate D hardening is complete.

## Verified state

- **CI:** 14/14 jobs on Ubuntu 24.04 — reference run
  [`47771899413`](https://github.com/WarManWarrior/CloudForge/actions/runs/47771899413).
  After the Node 24 Actions upgrade, the same matrix passed in run
  [`47800772222`](https://github.com/WarManWarrior/CloudForge/actions/runs/47800772222)
  at `main` `8b61bbd`.
- **Tests:** 266 unit tests across Python 3.11 and 3.12, with a 75% coverage
  floor; non-Docker integration, corpus, real IaC, Docker escape, and live k3d
  jobs also pass.
- **Quality and security:** Ruff, Bandit, `pip-audit`, tracked-secret scan,
  `uv lock --check`, clean-venv wheel smoke, and a CSP-checked
  React/Vite/Tailwind production build.
- **Corpus:** `11/11` valid multi-language repositories, `blocked=1`,
  `fixture_12_executed=false`.
- **Escape vectors:** `3/3` — `# syntax=` rejection, `DOCKER-USER` IMDS block,
  and the `64m` disk-fill quota.
- **IaC:** real static validation with `terraform fmt/validate`, `tflint`,
  `checkov`, `helm lint`, and `helm template | kubeconform`.
- **Runtime:** live `gate-b-live-k3d` smoke with health, metrics, autoscaling,
  admission, and deny-all egress checks.

## Architecture

| Layer | Implementation |
|---|---|
| Stage 1 — repository intelligence | `src/cloudforge/ast_intel/`: Python/JS/TS route extraction, env keys, static priors, SHA-256 route hashes, AST diffs. |
| Stage 2 — artifact compiler | `src/cloudforge/compiler/`: two-phase Jinja2 Dockerfile/CI/Kubernetes synthesis, modular Terraform/Helm, OIDC CD workflow, static validators. |
| Stage 3a — sandbox profiler | `src/cloudforge/sandbox/`: isolated cgroup-v2 runner, k6 probing, boot timing, capacity probes, network-policy specification. |
| Stage 3b — calibration | `src/cloudforge/calibration/`: prior-centered residual ridge, capacities, fallback handling, Sprint 1 gate. |
| Stage 4 — autoscaling | `src/cloudforge/autoscaler/`, `controller/`, `telemetry/`, `k8s/`: per-route telemetry, admission, Holt forecast, first-binding replicas, online EWMA. |
| Control plane and dashboard | `src/cloudforge/control_plane/` and `frontend/`: FastAPI, SQLite, auth, projects/runs, evidence, PR delivery, React SPA. |

**Supported workloads:**

- **Tier 1 native:** FastAPI, Flask, Express with a native template and supported
  package manager.
- **Tier 2 universal:** Django, Spring Boot, Go, and Next.js through native
  templates or the pinned Paketo Buildpacks builder; BYOD Dockerfiles are
  validated and built in the rootless sandbox.
- **Tier 3:** static SPAs receive Phase 1 artifacts only.
- **`phase1_fallback`:** boot failure emits Phase 1 artifacts plus a redacted
  diagnostic and is never presented as calibrated.
- Backing services (`redis`/`valkey`, `postgres`, `mongodb`) are detected
  statically and surfaced as read-only metadata.

## Hardened build sandboxes

**Rootless BuildKit (BYOD)** runs one ephemeral
`moby/buildkit:v0.24.0-rootless` container per build with CPU, memory, PID,
tmpfs, wall-clock, and image-size quotas. Nested `/proc` mounts require
`--security-opt=systempaths=unconfined`; the Docker exporter is tagged so
`docker image inspect <image_tag>` works after import. The host Docker builder is
never used for untrusted Dockerfiles.

**Paketo DinD** uses a digest-pinned `docker:dind-rootless` image plus
`pack 0.40.11`. The container is read-only with `systempaths=unconfined`,
`/certs`, `/workspace`, `/run/user/1000`, and `/tmp` tmpfs mounts,
`/dev/net/tun` and `/dev/fuse`, and `--docker-host inherit`. Build context and
image export are streamed as tar streams rather than `docker cp`.

**Ubuntu 24.04:** rootless user namespaces require clearing
`kernel.apparmor_restrict_unprivileged_userns` in the opt-in CI jobs.

**Metadata isolation:** host `DOCKER-USER` rules block IMDS and IPv6 link-local
ranges, and EC2 uses IMDSv2 with hop limit 1. See
[`docs/AWS_BUILD_SANDBOX.md`](docs/AWS_BUILD_SANDBOX.md) and
[`docs/AWS_PAKETO_SANDBOX.md`](docs/AWS_PAKETO_SANDBOX.md).

## Verification

```powershell
ruff check src tests
python -m pytest -m unit -q
python -m pytest -m "integration and not docker and not k3d and not node and not package and not iac" -q
python -m pytest -q tests/integration/test_repo_corpus.py
python scripts/wheel_smoke.py
uv lock --check

cd frontend
npm run typecheck
npm test -- --run
npm run build
npm audit --omit=dev --audit-level=high
```

Opt-in live checks:

```powershell
$env:CLOUDFORGE_IAC_REAL = "1"
python -m pytest -m "integration and iac" -q -s

$env:CLOUDFORGE_BUILDER_ESCAPE = "1"
python -m pytest -m "docker and integration" tests/integration/test_builder_escape.py -v -s

$env:CLOUDFORGE_GATE_B = "1"
python -m pytest -m k3d -q -s
```

The fixed corpus report remains:

```text
valid_repos=11, valid_repos_passing=11, blocked=1, fixture_12_executed=false
```

## AWS EC2 deployment

- Compose stack: [`deploy/aws/docker-compose.aws.yml`](deploy/aws/docker-compose.aws.yml)
- Host metadata guard: [`scripts/aws/docker-user-guard.sh`](scripts/aws/docker-user-guard.sh)
- Deployment runbook: [`docs/AWS_DEPLOYMENT.md`](docs/AWS_DEPLOYMENT.md)
- Build sandbox: [`docs/AWS_BUILD_SANDBOX.md`](docs/AWS_BUILD_SANDBOX.md)
- Paketo sandbox: [`docs/AWS_PAKETO_SANDBOX.md`](docs/AWS_PAKETO_SANDBOX.md)

## Local development

Backend:

```powershell
python -m uvicorn cloudforge.control_plane.app:create_app --factory --host 127.0.0.1 --port 8000
```

Frontend:

```powershell
cd frontend
npm install
npm run dev
```

Vite proxies `/api` to `http://127.0.0.1:8000` during development. Production
serves the SPA and API from the same Nginx origin.

## Documentation

- [`docs/architecture/SYSTEM_ARCHITECTURE.md`](docs/architecture/SYSTEM_ARCHITECTURE.md)
- [`docs/architecture/TECHNICAL_REQUIREMENTS.md`](docs/architecture/TECHNICAL_REQUIREMENTS.md)
- [`docs/architecture/ALGORITHM_SPECIFICATION.md`](docs/architecture/ALGORITHM_SPECIFICATION.md)
- [`docs/architecture/EXPERIMENTAL_METHODOLOGY.md`](docs/architecture/EXPERIMENTAL_METHODOLOGY.md)
- [`docs/architecture/DECISIONS.md`](docs/architecture/DECISIONS.md) — binding decision record
- [`docs/MODULAR_IAC_AND_HELM.md`](docs/MODULAR_IAC_AND_HELM.md)
