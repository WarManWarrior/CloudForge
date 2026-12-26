# CloudForge

CloudForge is a multi-tenant, self-hosted **BYO-AWS** platform that turns
supported GitHub repositories into hardened Docker, CI/CD, Kubernetes, and
Terraform artifacts, calibrates container capacity in a real sandbox, and
forecasts per-route demand so live ECS services scale ahead of container
cold-start latency.

**Status:** Layers 0–4, the FastAPI control plane, the React dashboard, BYO-AWS
onboarding, live ECS Fargate deployment, predictive autoscaling, and the
production EC2 Compose stack are implemented and merged on `main` at `a6fe096`.
Gate A, the benchmark study of AST estimates, remains a valid statistical
**FAIL**, so the study keeps its Q-13 fallback. A project's own run decides for
itself: CPU and memory each start from the AST estimates unless that app's
sandbox measurements fit equal weights better; Gate B passed the live k3d runtime smoke; Gate C is a
calibrated simulation, not a live 480-run cluster claim; Gate D hardening is
complete.

## Core capabilities

- **Repository intelligence.** Static AST analysis extracts routes, handlers,
  environment keys, and static CPU/memory priors for FastAPI, Flask, and
  Express/TypeScript. Route reports, calibration provenance, and evidence are
  exposed through the Route Intelligence and Evidence views
  (`CLOUDFORGE_ENABLE_RESEARCH_UI=true` by default).
- **Hardened artifact generation.** Two-phase Jinja2 compilation emits a
  non-root Dockerfile, `.dockerignore`, CI workflow, Kubernetes manifests, and
  modular Terraform/Helm IaC. Repository Dockerfiles are built only with an
  explicit BYOD opt-in (`build_strategy == "byod"`) and must pass the hard-block
  policy; otherwise CloudForge's generated Dockerfile is preferred.
- **1-click BYO-AWS onboarding.** A per-connection `ExternalId` and an
  S3-hosted CloudFormation Quick-Create template create the cross-account
  `CloudForgeDeployerRole`. CloudForge stores **no customer AWS keys** and
  assumes the role with `sts:AssumeRole`. In `live` mode the host account is
  auto-detected through `sts:GetCallerIdentity`; local development falls back to
  a manual 12-digit account ID. `CLOUDFORGE_CFN_TEMPLATE_URL` must be an HTTPS
  Amazon S3 object URL.
- **Live AWS deployment.** A deployment compiles deterministic Terraform and
  runs `terraform init/plan/apply` against ECS Fargate + ALB + ECR, then builds
  and pushes the image with `docker` and authenticates with the `aws` CLI
  (three-attempt ECR login retry). Container ports are detected per project,
  generated Dockerfiles win by default, and **Destroy** (tear down AWS
  resources) is separate from **delete record**.
- **Predictive autoscaling.** The same two-tick-warmup **Holt's linear trend +
  EWMA boot-latency** controller runs for Kubernetes workloads (Gate B) and live
  AWS ECS services. The ECS loop reads built-in CloudWatch `AWS/ECS` and
  `AWS/ApplicationELB` metrics, clamps to per-deployment min/max task bounds,
  persists controller state in SQLite across restarts, and records a live
  scaling timeline in the UI.
- **Operator console and dashboard.** Regular users and platform operators are
  separated at `/admin/login` and `/admin`. The React/Vite SPA (see `DESIGN.md`)
  is served by unprivileged Nginx with a strict, zero-violation CSP.
- **Hardened build sandboxes.** BYOD builds run in an ephemeral rootless
  BuildKit container; supported universal stacks can use the pinned rootless
  Paketo builder. CPU, memory, PID, tmpfs, wall-clock, and image-size quotas
  apply, and untrusted Dockerfiles never use the host Docker builder.

## Architecture

| Layer | Implementation |
|---|---|
| Stage 1 — repository intelligence | `src/cloudforge/ast_intel/`: Python/JS/TS route extraction, env keys, static priors, SHA-256 route hashes, AST diffs. |
| Stage 2 — artifact compiler | `src/cloudforge/compiler/`: two-phase Jinja2 Dockerfile/CI/Kubernetes synthesis, modular Terraform/Helm, OIDC CD workflow, static validators. |
| Stage 3a — sandbox profiler | `src/cloudforge/sandbox/`: isolated cgroup-v2 runner, k6 probing, boot timing, capacity probes, network-policy specification. |
| Stage 3b — calibration | `src/cloudforge/calibration/`: prior-centered residual ridge, per-app choice of AST or equal starting weights, capacities, Sprint 1 gate. |
| Stage 4 — autoscaling | `src/cloudforge/autoscaler/`, `controller/`, `telemetry/`, `k8s/`: per-route telemetry, admission, Holt forecast, first-binding replicas, online EWMA. |
| AWS deployment | `src/cloudforge/deploy/`: Terraform compilation/validation, `DeploymentRunner`, ECR image build/push, CloudWatch metrics, ECS replica scaling. |
| Control plane and dashboard | `src/cloudforge/control_plane/` and `frontend/`: FastAPI, SQLite, auth, projects/runs, evidence, BYO-AWS accounts, deployments, PR delivery, React SPA. |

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

**Metadata isolation:** EC2 uses **IMDSv2 with hop limit 2** so the API inside
Docker can reach instance metadata for host-account detection and
`sts:AssumeRole`. Host `DOCKER-USER` rules drop IMDS and IPv6 link-local traffic
from every container network except the API's own bridge, so untrusted build
containers cannot reach metadata. See
[`deploy/aws/README.md`](deploy/aws/README.md).

## Security and verification

Verified posture on `main`:

- Argon2id password hashing, 15-minute HS256 access tokens, and 7-day rotating
  refresh tokens in `HttpOnly` + `Secure` + `SameSite` cookies.
- Session revocation through `token_version` on logout and admin suspension, plus
  refresh-token revocation.
- CSRF double-submit (`cf_csrf` cookie + `X-CSRF-Token`) on every mutation.
- Cross-account IAM with a per-connection `ExternalId`; no stored customer AWS
  credentials; S3-only CloudFormation template validation.
- `docker-socket-proxy` isolates Docker API access on an internal network; no
  container mounts the host `/var/run/docker.sock`.
- Non-root containers, `cap_drop: ALL`, `no-new-privileges`, read-only root
  filesystems, internal/egress/build network separation, and strict CSP.

```powershell
ruff check src tests
python -m pytest -m unit -q
python -m pytest -m "integration and not docker and not k3d and not node and not package and not iac" -q
python scripts/secret_scan.py

cd frontend
npm run typecheck
npm test -- --run
npm run build
npm audit --omit=dev --audit-level=high
```

The unit suite currently passes **450+ tests**. CI runs 13 jobs on
Ubuntu 24.04, including the Python 3.11/3.12 matrix, corpus, validator and IaC
integration, sandbox/escape checks, packaging, coverage, security audit, and the
CSP-checked frontend build.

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

## Quick start

**Prerequisites:** Python 3.11+, Node.js LTS, and (for real sandbox profiling)
Docker with cgroup v2. The control plane does not need AWS credentials for local
development; AWS onboarding falls back to manual account entry.

Backend:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m uvicorn cloudforge.control_plane.app:create_app --factory --host 127.0.0.1 --port 8000
```

Frontend (second terminal):

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`; Vite proxies `/api` to the backend on port 8000.
Production serves the SPA and API from the same Nginx origin.

## AWS EC2 deployment

To run CloudForge in any AWS account, open CloudShell there and run:

```bash
git clone https://github.com/WarManWarrior/CloudForge.git && cd CloudForge
./scripts/aws/launch-host.sh
```

[`deploy/aws/README.md`](deploy/aws/README.md) covers updating a host, backups,
and moving to another account or server.


- Host stack: [`deploy/aws/host.yaml`](deploy/aws/host.yaml)
- Compose stack: [`deploy/aws/docker-compose.aws.yml`](deploy/aws/docker-compose.aws.yml)
- Deployment runbook: [`deploy/aws/README.md`](deploy/aws/README.md)
- Host metadata guard: [`scripts/aws/docker-user-guard.sh`](scripts/aws/docker-user-guard.sh)

The production stack is Nginx + API + runner + `docker-socket-proxy`, with
`cloudforge-data`, `cloudforge-deployments`, `cloudforge-workspaces`,
`cloudforge-artifacts`, and `cloudforge-k6` volumes. Only Nginx publishes
ports; the API and runner stay on internal networks. The runner defaults to
`CLOUDFORGE_RUNNER_MODE=real`: Stage 2 runs Hadolint, Kubeconform, Terraform,
TFLint, Checkov, and Helm with pinned binaries, and Stage 3a profiles the
built workload over the internal `cloudforge-sandbox-isolated` network using
Docker Engine stats (`/containers/{id}/stats`) and in-process k6. The socket
proxy keeps `EXEC: "0"`; `NETWORKS: "1"` is required only to verify/create the
isolated profiling network.

## Documentation

- [`deploy/aws/README.md`](deploy/aws/README.md) — production EC2 deployment runbook
