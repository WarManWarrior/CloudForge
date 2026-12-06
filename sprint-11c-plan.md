# Sprint 11C Plan — Capability Adapters, BYOD, Paketo, and Multi-Language Corpus

**Status:** Approved; implementation in progress.
**Branch:** `feat/sprint-11c-capability-adapters-byod-paketo` from `main` at `f4e27b8` (Sprint 11B merge).
**Goal:** Replace framework branching with capability adapters, enable BYOD Dockerfiles and pinned Paketo Buildpacks inside the 11B sandbox, and move the 12-repo corpus to **11/11 valid repos passing, 1/1 adversarial fixture blocked**.
**Non-goals:** Modular Terraform/Helm (11E), Envoy/cAdvisor/ephemeral DBs (12), Rust. Do not rewrite Gate A–C evidence. Do not break the 11B one-way research import boundary.

> **Confirmed decisions:** ephemeral rootless DinD + pinned `pack`; pinned `paketobuildpacks/builder-jammy-base` by tag + digest; Django settings never mutated; Spring static annotation scan + actuator seed + optional `/actuator/mappings`; Go `tree-sitter-go` + regex fallback; native templates for Django/Spring/Go, Paketo for Next.js/unknown; BYOD health-probe route + uniform prior; contract expansion with defaults; corpus `valid_repos_passing=11/11` + `blocked=1`; artifact-only Paketo never invokes `pack`; NestJS/Fastify detection/partial discovery/uninstrumented only; JVM warmup 45s (30–60s), Node/Python/Go 5–10s.
>
> **Adjustments applied:** Paketo DinD uses an ephemeral named volume for the Docker graph dir (not RAM-backed tmpfs), small tmpfs for `/run/user/1000` and `/tmp`, default memory `4g`; BYOD relaxed context stays strictly opt-in; `uv lock` after adding `tree-sitter-go`; `style_warnings()` parses Hadolint JSON when available and degrades cleanly when absent.

---

## 1. Capability adapter registry

New `src/cloudforge/adapters/` package:

- `base.py` — `Adapter`, `BuildCapability`, `RouteDiscoveryCapability`, `TelemetryCapability`, `WarmupCapability`, `BuildPlan`, `DiscoveryResult`, `TelemetryPlan`, `WarmupPlan`.
- `registry.py` — `get_adapter()`, `resolve_adapter()`, `list_adapters()`.
- `versions.py` — per-adapter semantic versions.
- `uniform.py` — uniform priors from `config/defaults.yaml` (`w_cpu_uniform=0.001`, `w_mem_uniform=1024.0`).
- `python_web.py` — FastAPI, Flask, Django.
- `node_web.py` — Express, NestJS, Fastify, Next.js.
- `spring_boot.py`, `go_http.py`, `byod.py`, `paketo.py`.
- `discovery/` — Django URLconf, Next.js filesystem, Spring annotation scan, Go Tree-sitter, OpenAPI, health probe.

Contracts add defaults to keep frozen artifacts loadable:

- `RouteRecord`: `adapter_id`, `adapter_version`, `discovery_source`, `prior_kind`, `w_cpu_uniform`, `w_mem_uniform`.
- `RepositoryAnalysisResult`: `adapter_versions`, `discovery_sources`, `partial_discovery`.
- `CompilerConfig`: `adapter_id`, `adapter_version`, `build_strategy`, `warmup_seconds`; widened framework literal.
- `Phase1Artifacts`: `build_strategy`, `buildpacks_plan`.
- Widen relevant framework literals (`RouteRecord`, `CompilerConfig`, `RawMeasurementRecord`, `CorpusRouteSpec`, `FrameworkMetricSummary`).

Per-adapter invalidation in `ast_intel/diff_engine.py`: compare `adapter_version` per route; only invalidate routes whose adapter changed. Global analyzer/scorer version changes apply only to legacy AST routes.

---

## 2. BYOD Dockerfiles

- Onboarding marks a Dockerfile repo `byod_buildable` when the four hard blocks pass.
- `execute_pipeline` builds the user Dockerfile with `RootlessBuildkitBuilder` under the 11B quotas, `cloudforge-build`, IMDS controls, `type=docker`, and `max_image_bytes`.
- Route discovery: synthetic health-probe route + uniform prior; optional user k6 script.
- `relaxed_security_context` is strictly opt-in: unacknowledged root/writable images warn and require acknowledgment; acknowledged requests render `runAsNonRoot:false`, `readOnlyRootFilesystem:false`, keep `allowPrivilegeEscalation:false` and `capabilities.drop:[ALL]`, add `emptyDir` writable mounts, and never set `runAsUser:0` or mutate the Dockerfile.
- `style_warnings()` parses Hadolint JSON when available; returns a clean unavailable status when the binary is absent. The four hard blocks remain pure Python.
- Hadolint warnings surface as Artifact Studio badges/notice.

---

## 3. Paketo Buildpacks

- `build_strategy="paketo"` for Next.js and unknown no-Dockerfile stacks.
- `compile_phase1` emits `buildpacks-plan.yaml` and a fallback Dockerfile; artifact-only CI never invokes `pack`.
- `src/cloudforge/sandbox/paketo.py`: ephemeral rootless DinD (`docker:dind-rootless`, pinned digest) + pinned `pack` CLI.
  - Ephemeral named volume `cf-paketo-state-<uuid>` for the Docker graph dir; removed in `finally`.
  - Small tmpfs `/run/user/1000` and `/tmp`.
  - Default `CLOUDFORGE_PAKETO_MEMORY=4g`; CPU/PID/timeout/image-size quotas.
  - `cloudforge-build` network; `docker cp` context in, `pack build`, `docker save` out, size cap, `docker load`.
- Pin the Paketo builder by tag + digest and `pack` by version + SHA-256 in `deploy/aws/Dockerfile.paketo` and `.env.example`.

---

## 4. Selective language support

- **NestJS/Fastify:** detection, Tree-sitter partial discovery, uninstrumented telemetry; not counted in the corpus until verified.
- **Django:** native template + gunicorn; static URLconf discovery; uniform prior; 5s warmup; `ALLOWED_HOSTS`/`SECRET_KEY` never mutated; restrictive settings warn/fall back.
- **Spring Boot:** native Maven template + Temurin runtime; `server.port`/`/actuator/health`; static annotation scan + actuator seed; optional `/actuator/mappings` enrichment; 45s warmup.
- **Go:** native multi-stage template; `go.mod` version; `ListenAndServe` port; `tree-sitter-go` + regex fallback.
- **Next.js:** filesystem discovery + Paketo; `/api/health`; 10s warmup; `n_max=1`.
- Remove hardcoded `:8000`/`/healthz` assumptions; adapter/profile supplies port and probe path.

---

## 5. Corpus upgrade

- `manifest.yaml`: sprint 11C, adapter/build/prior/discovery/relaxed/n_max expectations.
- Outcomes: 01–04 `full_pass`; 05 `phase1_pass`; 06–09 `full_pass`; 10 `phase1_fallback`; 11 `full_pass` (BYOD relaxed); 12 `inert_blocked`.
- `cli/corpus.py`: `valid_repos=11`, `valid_repos_passing=11`, `blocked=1`, `fixture_12_executed=false`; keep `passed_full_or_phase1` and granular counts; output `artifacts/sprint11c/corpus_report.json`.
- `tests/integration/test_repo_corpus.py`: assert 11/11 valid, 1/1 blocked, fixture 12 never executed, no subprocesses.
- Fixture updates: Django `wsgi.py`/`__init__.py`/gunicorn; Spring Maven plugin; Next.js health path.

---

## 6. Verification

```bash
ruff check src tests
python -m pytest -m unit -q
python -m pytest -m unit -q --cov=cloudforge --cov-report=term-missing --cov-fail-under=75
python -m pytest -m "integration and not docker and not k3d and not node" -q
python -m cloudforge.cli.corpus --manifest tests/fixtures/repo_corpus/manifest.yaml \
  --out artifacts/sprint11c/corpus_report.json
python -m pytest -q tests/unit/test_research_boundary.py
python scripts/wheel_smoke.py
uv lock --check
python -m pip_audit -r <requirements> --progress-spinner off
bandit -r src -lll -q
python scripts/secret_scan.py
docker compose -f deploy/aws/docker-compose.aws.yml --env-file <temp-env> config -q
cd frontend && npm run typecheck && npm test -- --run && npm run build && npm audit --omit=dev --audit-level=high
```

Opt-in:

```bash
CLOUDFORGE_BUILDER_ESCAPE=1 python -m pytest -m "docker and integration" tests/integration/test_builder_escape.py -q -s
CLOUDFORGE_BYOD_REAL=1 python -m pytest -m "docker and integration" tests/integration/test_byod_real_build.py -q -s
CLOUDFORGE_PAKETO_REAL=1 python -m pytest -m "docker and integration" tests/integration/test_paketo_real_build.py -q -s
```

Default CI remains artifact-only and never executes Docker, `pack`, Node, Java, Go, or Fixture #12.

---

## 7. Risks and rollback

| Risk | Mitigation |
|---|---|
| Contract expansion breaks frozen artifacts | Defaults on new fields; Gate A JSON load test. |
| Paketo DinD resource/privilege constraints | Named ephemeral state volume; 4g default; preflight; `CLOUDFORGE_PAKETO_ENABLED=false` fallback. |
| BYOD attack surface | 11B rootless builder, hard blocks, network/IMDS controls, size cap, opt-in tests. |
| Django host/secret issues | No mutation; fixture `ALLOWED_HOSTS=["*"]`; warn/fallback real repos. |
| JVM warmup mis-sized | 45s default (30–60s), startup probe threshold from `delta_t_boot_seconds`. |
| Uniform priors presented as calibrated | `prior_kind="uniform_prior"` on routes and calibration. |
| Research boundary regression | `test_research_boundary.py`; adapters are production modules. |

Rollback is a branch revert; Gate A–C evidence is untouched. Paketo can be disabled operationally without relabeling evidence.
