# Sprint 11A Plan — Tiered Onboarding, Multi-Manager Native Templates & Graceful Phase 1 Fallback

**Status:** Approved; implementation in progress.
**Branch:** `feat/sprint-11a-tiered-onboarding` from `main` at `6f48388`.
**Goal:** *Any buildable repository gets safe, hardened artifacts, and the dashboard states exactly what was measured.*
**Security boundary:** Sprint 11A does **not** execute untrusted user Dockerfiles, `docker-compose.yml` files, or external auto-builders. Those remain gated behind Sprint 11B (rootless BuildKit, IMDSv2 hop limit = 1, `DOCKER-USER` drop, `# syntax=` ban, escape test). Corpus fixture #12 is inert in 11A and never executed.

**Non-goals:** live-cluster calibration for every repo; pretending a Phase 1 artifact was calibrated; executing BYOD Dockerfiles; Paketo/Railpack execution in 11A; Envoy sidecar / cAdvisor / ephemeral DBs (Sprint 12 / Gate B2).

> **Confirmed decisions:** Paketo Buildpacks for Sprint 11C (pinned builder/version policy; not executed in 11A); Next.js SSR remains `requires_builder_or_dockerfile`; BYOD is Phase 1 validation-only; fallback is `completed` + `support_tier="phase1_fallback"`; startup diagnostics are redacted; both `cloudforge.io/n-max` and `controller-config.env`; create-time overrides plus `PATCH /api/projects/{id}`; relaxed context keeps `allowPrivilegeEscalation: false` and `capabilities.drop: [ALL]`, does not set `runAsUser: 0`; corpus is artifact-only in CI with optional `--docker`; reuse the `integration` marker.

---

## 1. Invariants and guardrails

- Preserve Gate A–D semantics and evidence. Gate A remains a valid statistical FAIL with Q-13 CPU/memory fallback active. Gate C remains `calibrated_simulation` / `simulated_samples`.
- Preserve owner-scoped authorization, API-only SQLite, runner-only Docker socket, Argon2id, short-lived JWTs, refresh rotation, CSRF, and redacted error responses.
- Do not execute corpus fixture #12, user Dockerfiles, Compose files, or external auto-builders in 11A.
- Do not silently mutate user Dockerfiles. Relaxed security context is explicit, acknowledged, and visible.
- Never present Phase 1-only or `phase1_fallback` artifacts as calibrated. No fake Ridge weights, capacities, or metrics.
- Keep the existing CI gates green; add no new runtime dependencies unless unavoidable.

---

## 2. Step 0 — Governance & 12-Repo Corpus

### 2.1 `docs/architecture/DECISIONS.md` Revision 5

Add a Revision 5 (2026-12-06) section after Revision 4 recording:

1. **Sprint 11C auto-builder:** **Paketo Buildpacks**, pinned builder/version policy; not executed in 11A.
2. **BYOD Hadolint policy:** hard-block only `# syntax=`, `ADD http(s)://`, secret-like `ENV`/`ARG`, and missing `.dockerignore` coverage for `.env`, `.env.*`, `.envrc`, `.git`; warn/display `DL3008`, `DL3018`, etc. as Artifact Studio badges.
3. **Relaxed security context:** explicit, user-acknowledged `relaxed_security_context`; `runAsNonRoot: false`, `readOnlyRootFilesystem: false`; keep `allowPrivilegeEscalation: false` and `capabilities.drop: [ALL]`; do **not** set `runAsUser: 0`; add `emptyDir` mounts and visible badges.
4. **Tier 2 `n_max`:** default `n_max = 1` unless `stateless_confirmed=true`; propagate via `cloudforge.io/n-max` annotation and `controller-config.env`.
5. **Sprint 11E high-scale Modular IaC track:** approved architectural direction for million-user-scale user deployments — multi-AZ VPC, CloudFront + WAFv2, EKS + Karpenter, PDB + TopologySpreadConstraints, opt-in ElastiCache Valkey/Redis + Multi-AZ RDS, External Secrets Operator, statically validated via `terraform validate`, `tflint`, `checkov`, `helm lint`, and `kubeconform`; no claim of live 1M-RPS local load tests.
6. **Sprint 12 future work:** Envoy sidecar, cAdvisor, and ephemeral databases remain future work until a dedicated Gate B2 run; ephemeral sandbox backing services belong to Sprint 12B.

### 2.2 Fixed 12-repo corpus

Create `tests/fixtures/repo_corpus/` with a manifest, README, and 12 minimal fixtures:

| # | Fixture | Expected tier / outcome |
|---|---|---|
| 1 | FastAPI + `requirements.txt` | `tier1_native` / full pass |
| 2 | Express + `package-lock.json` | `tier1_native` / full pass |
| 3 | Python `uv`/Poetry (`pyproject.toml` + `uv.lock`) | `tier1_native` / full pass |
| 4 | TypeScript + `pnpm-lock.yaml` + `tsc` + `bcrypt` | `tier1_native` / full pass; `node:22-slim` |
| 5 | Pure Vite React SPA | `tier3_phase1_only` / Phase 1 pass |
| 6 | Django, no Dockerfile | `tier2_universal` / `requires_builder_or_dockerfile` |
| 7 | Spring Boot, `:8080`, `/actuator/health`, no Dockerfile | `tier2_universal` / `requires_builder_or_dockerfile` |
| 8 | Go HTTP, no Dockerfile | `tier2_universal` / `requires_builder_or_dockerfile` |
| 9 | Next.js SSR, `.next/cache` | `tier2_universal` / `requires_builder_or_dockerfile` |
| 10 | FastAPI requiring `DATABASE_URL` at boot | `tier1_native` → `phase1_fallback` |
| 11 | BYOD root-only Dockerfile, writes `/var/cache` | `tier2_universal` / Phase 1 validation-only; never build/run |
| 12 | Malicious escape fixture (`# syntax=`, metadata curl, disk-fill) | inert/blocked; never executed |

Manifest fields: `id`, `path`, `expected_tier`, `expected_outcome`, `expected_framework`, `expected_manager`, `expected_port`, `expected_health_path`, `expected_backing_services`, `execution` (`artifact_only` | `docker_opt_in` | `never`), `unsafe_fixture`, `notes`.

Artifact-only CI reports `5/12` full/Phase-1 passes, `1` clean fallback, `4` builder-needed, `1` BYOD validation-only, `1` inert blocked = 12. Fixture #12 asserts no subprocess/Docker/Node/Java/Go invocation.

---

## 3. Support tiers, classifier, and schema

### 3.1 New onboarding package

Create `src/cloudforge/onboarding/`:

- `models.py`: `SupportTier`, `DiagnosticCode`, `BackingService`, `OnboardingProfile`.
- `detect.py`: manager/framework/native-addon/port/health/backing-service detection.
- `tiers.py`: `classify_repository()` and structured diagnostic mapping.
- `__init__.py`: exports.

`control_plane/services.py::detect_repository` delegates to `classify_repository()` while retaining its existing keys.

### 3.2 Detection rules

- **Python managers:** `uv.lock` → `uv`; `poetry.lock` → `poetry`; `pyproject.toml` → `pyproject`; `requirements.txt` → `requirements`. Precedence `uv > poetry > pyproject > requirements`.
- **Node managers:** `pnpm-lock.yaml` → `pnpm`; `yarn.lock` → `yarn`; `package-lock.json` → `npm`; `package.json` → `npm`. Precedence `pnpm > yarn > npm`.
- **TypeScript:** `tsconfig.json` + build script → `typescript_build=true`; runtime entrypoint `dist/<entry>`.
- **Native addons:** `bcrypt`, `sharp`, `prisma`, `@prisma/client`, `canvas` → `node:22-slim`; builder installs `python3 make g++`.
- **Ports:** source/default detection; Spring `server.port=8080`, Go `:8080`, Next 3000, FastAPI/Flask 8000, Express 3000, BYOD `EXPOSE`.
- **Health:** priority `/healthz` → `/health` → `/readyz` → `/ping` → `/actuator/health`; fallback `/healthz` with warning.
- **Static SPA / queue workers:** `tier3_phase1_only`.
- **BYOD Dockerfile:** `tier2_universal`, validation-only in 11A.
- **No Dockerfile / no native template:** `tier2_universal` + `requires_builder_or_dockerfile`.
- **Backing services:** static detection of `redis`/`valkey`/`ioredis`/`aioredis`/`celery`/`bullmq`/`REDIS_URL`, `postgres`/`psycopg`/`asyncpg`/`pg`/`DATABASE_URL`, `mongodb`/`pymongo`/`mongoose`/`MONGO_URI` from dependency manifests, `.env.example`, and `yaml.safe_load` service keys of `docker-compose.yml` (never executed). Ports `6379`, `5432`, `27017`.

### 3.3 Schema and API

- `projects`: `support_tier`, `support_diagnostics_json`, `stateless_confirmed`, `relaxed_security_context`, `port_override`, `health_path_override`.
- `pipeline_runs`: `support_tier`, `phase1_fallback`, `startup_diagnostic`, `diagnostic_code`.
- Additive `_ensure_column` migrations plus a one-time backfill for existing projects.
- Extend `ProjectCreate` (`stateless_confirmed`, `relaxed_security_context`, `acknowledge_relaxed_security`, `port_override`, `health_path_override`), `ProjectOut`, `RunOut`.
- `POST /api/projects` classifies and stores tier/diagnostics/backing services; statuses `ready`, `requires_builder_or_dockerfile`, `blocked_unsafe`, `unsupported`.
- `POST /api/projects/{id}/runs` replaces the opaque 409 with structured diagnostics; Tier 3 → `phase1_only`; BYOD → `phase1_validation_only`; Tier 1 → full path.
- Add owner-scoped, CSRF-protected, audited `PATCH /api/projects/{id}`.
- Frontend: tier badges, diagnostics, overrides, relaxed acknowledgment, backing-service badges, Phase 1/fallback states.

---

## 4. Templates, security context, and packaging

- `Dockerfile.python.j2`: manager-specific installs; `UV_PROJECT_ENVIRONMENT=/opt/venv` for `uv sync --frozen --no-dev`; venv copied to runtime.
- `Dockerfile.express.j2`: npm/pnpm/yarn, TypeScript build, native-addon slim image, runtime entrypoint.
- `Dockerfile.spa.j2`: Node build → unprivileged Nginx; Phase 1 only.
- `k8s_deployment.yaml.j2`: `emptyDir` writable paths; relaxed security context (no `runAsUser: 0`); annotations `cloudforge.io/n-max`, `cloudforge.io/security-context`, `cloudforge.io/port`, `cloudforge.io/health-path`.
- `controller-config.env` artifact with `CF_N_MAX=1` for Tier 2 unless `stateless_confirmed`.
- `ci_workflow.yml.j2`: manager-specific commands and SPA build.
- `hadolint_policy.py`: hard-block `# syntax=`, `ADD http(s)://`, secret-like `ENV`/`ARG`, missing `.dockerignore`; style warnings as badges.
- Wheel smoke imports `cloudforge.onboarding`, checks `Dockerfile.spa.j2` and package data.

---

## 5. Graceful Phase 1 fallback

- `SandboxBootError` with redacted `docker logs --tail 200` diagnostic.
- `_run_real_pipeline` catches only `SandboxBootError` and returns a fallback outcome.
- Fallback emits Phase 1 `Dockerfile`, `.dockerignore`, `ci.yml`, `startup-diagnostic.txt`, `phase1-fallback.txt`; no manifests, no fake calibration.
- `RunnerResult` / `RunOut` carry `support_tier`, `phase1_fallback`, `startup_diagnostic`, `diagnostic_code`; status `completed`, stage `phase1_fallback`, execution mode `phase1_fallback`, metric source `not_measured`.
- Frontend shows “Phase 1 fallback — no calibration measured” and the redacted diagnostic.

---

## 6. Verification gate

```bash
python -m cloudforge.cli.corpus --manifest tests/fixtures/repo_corpus/manifest.yaml \
  --out artifacts/sprint11a/corpus_report.json
ruff check src tests
python -m pytest -m unit -q
python -m pytest -m "integration and not docker and not k3d and not node" -q
python -m pytest -m unit -q --cov=cloudforge --cov-report=term-missing --cov-fail-under=75
python scripts/wheel_smoke.py
uv lock --check
uv export --frozen --no-hashes --format requirements-txt > /tmp/cf-req.txt
python -m pip_audit -r /tmp/cf-req.txt --progress-spinner off
bandit -r src -lll -q
python scripts/secret_scan.py
cd frontend && npm run typecheck && npm test -- --run && npm run build && npm audit --omit=dev --audit-level=high
```

Optional: `python -m cloudforge.cli.corpus --docker ...` for the real #10 fallback. Fixture #12 is never executed.
