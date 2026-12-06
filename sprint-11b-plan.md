# Sprint 11B Plan — Hardened Isolated Build Sandbox & Real-Runner Fix

**Status:** Approved; implementation in progress.
**Branch:** `feat/sprint-11b-build-sandbox` from `main` at `85704c5` (Sprint 11A merge).
**Goal:** Establish a hardened, isolated build sandbox for untrusted repository builds (Gate D prerequisite for Sprint 11C BYOD/Paketo) and make `CLOUDFORGE_RUNNER_MODE=real` work inside Docker Compose.
**Non-goals:** Do not enable BYOD execution or Paketo Buildpacks (Sprint 11C). Do not rewrite Gate A–C evidence.

**Security boundary:** untrusted builds run inside ephemeral rootless BuildKit with per-build quotas. The host Docker daemon is used only to launch the pinned rootless builder and the existing isolated profiling container; it never executes an untrusted Dockerfile build. Fixture #12 remains inert in default CI.

> **Confirmed decisions:** ephemeral per-build `moby/buildkit:rootless`; `cloudforge-k6` named volume; host `DOCKER-USER` + IMDSv2 hop limit 1; pinned latest stable BuildKit image and matching `buildctl` with SHA256; accept `seccomp=unconfined`/`apparmor=unconfined` locally; research UI false in production / true in development/test with 404 when disabled; `type=docker` + `docker load` with `max_image_bytes`; `workflow_dispatch`-only `builder-escape` CI.
>
> **Corrections applied:** no `--storage-opt size=`; tmpfs defaults fit within `memory=2g` (`state_size=1536m`, `/tmp=256m`) and the disk-fill test uses `state_size=64m`; Compose uses `tcp://cf-buildkit-<uuid>:1234` on `cloudforge-build`, host runs use `-p 127.0.0.1:0:1234` discovered via `docker port`; `DOCKER-USER` inserts at position 1 and fails closed on missing `ip6tables` when `/proc/sys/net/ipv6` exists.

---

## 1. Governance — `DECISIONS.md` Revision 5 Addendum

Append two sections to `docs/architecture/DECISIONS.md`:

1. **Dual-track product + detachable research boundary.** Research-owned paths: `evaluation/`, `cli/sprint1.py`, `cli/evaluate.py`, `validation/sprint1_report.py`, `control_plane/simulations.py`, `artifacts/gate_*`, `/api/gates/summary`, `/api/projects/{id}/gates/{gate}`, `/api/simulations/holt`, `EvidencePage.tsx`. Production core must not import research modules; research may import production. The only composition point is a conditional import in `control_plane/app.py`/`research_routes.py`. Toggle `CLOUDFORGE_ENABLE_RESEARCH_UI`: `false` in production, `true` in development/test; disabled endpoints return `404`; the SPA hides the Evidence route via `GET /api/capabilities`.
2. **Capability-based adapters & per-adapter versioning (Sprint 11C).** Replace hardcoded framework branches with `src/cloudforge/adapters/` (`build`, `route_discovery`, `telemetry`, `warmup_profile`), versioned per adapter. Adding Django/Spring Boot/Go bumps only that adapter’s version; it must not bump global `SCORER_VERSION` or force Python/Express reprofiling. 11B records the contract; implementation is 11C.

---

## 2. Control A — Rootless BuildKit Builder

Create `src/cloudforge/sandbox/docker_cli.py` with shared guarded local-socket helpers, and `src/cloudforge/sandbox/builder.py`:

- `BuildLimits(cpus=2.0, memory="2g", pids=512, state_size="1536m", tmp_size="256m", timeout_seconds=900, max_image_bytes=2_000_000_000)`.
- `BuildResult(image_tag, image_digest, duration_seconds, builder_name, buildkit_version)`.
- `BuildPolicyError(ValueError)`.
- `RootlessBuildkitBuilder.preflight()` calls `hard_block_reasons()` + `ensure_build_context()` before any Docker/build command.
- `build()`:
  1. validate default local Docker context;
  2. start ephemeral rootless builder (no `--storage-opt`):
     ```text
     docker run -d --rm --name cf-buildkit-<uuid>
       --network cloudforge-build
       --cap-drop=ALL --security-opt=no-new-privileges:true
       --security-opt=seccomp=unconfined --security-opt=apparmor=unconfined
       --read-only --tmpfs /tmp:size=256m
       --tmpfs /home/user/.local/share/buildkit:size=1536m
       --cpus=2 --memory=2g --pids-limit=512
       moby/buildkit:<pinned>-rootless --addr tcp://0.0.0.0:1234
     ```
     Inside Compose use `tcp://cf-buildkit-<uuid>:1234`; from a host process publish `-p 127.0.0.1:0:1234` and discover the port with `docker port`. Never bind `0.0.0.0`.
  3. `buildctl build --frontend dockerfile.v0 --local context=... --local dockerfile=... --opt filename=... --output type=docker,dest=<workspace>/build-output/<run>.tar`;
  4. enforce wall-clock timeout and `max_image_bytes`;
  5. `docker load` the BuildKit tar and inspect the digest;
  6. always remove the builder and tar.
- Only `runner` and ephemeral builders attach to `cloudforge-build`; the builder never joins `cloudforge`.

`deploy/aws/Dockerfile.runner` installs pinned `buildctl` with `ARG BUILDKIT_VERSION`/`BUILDKIT_SHA256`, verifies the archive checksum, and asserts `buildctl --version`. The image and binary use the same pinned version.

---

## 3. Control B — Network & IMDS Isolation

- `docs/AWS_DEPLOYMENT.md` / `docs/AWS_BUILD_SANDBOX.md`: EC2 metadata options `HttpTokens=required`, `HttpPutResponseHopLimit=1`, `HttpEndpoint=enabled`; Console and `aws ec2 describe-instance-metadata-options` verification.
- `scripts/aws/docker-user-guard.sh` (`apply|check|remove`):
  - `iptables -I DOCKER-USER 1 -d 169.254.169.254/32 -j DROP`
  - `iptables -I DOCKER-USER 1 -d 169.254.0.0/16 -j DROP`
  - `ip6tables -I DOCKER-USER 1 -d fe80::/10 -j DROP`
  - idempotent `-C` checks; position `1` before any `RETURN`.
  - If `/proc/sys/net/ipv6` exists and `ip6tables` is missing, fail closed; if IPv6 is disabled in the kernel, warn and continue.
  - Persist via `netfilter-persistent save` or a documented systemd unit.
- `cloudforge-build` is a bridge network (registry egress allowed); metadata/link-local blocked by the host rules + IMDSv2 hop limit. `cloudforge-sandbox-isolated` remains internal.

---

## 4. Control C — Pre-Build Guard

- `RootlessBuildkitBuilder.preflight()` and `build_image_in_context()` call `hard_block_reasons()` + `ensure_build_context()` before any build command.
- Remove `# syntax=` from `Dockerfile.python.j2`, `Dockerfile.express.j2`, and `Dockerfile.spa.j2` so the uniform hard-block does not reject CloudForge-generated artifacts.
- `tests/unit/test_builder_guard.py` covers `# syntax=`, `ADD http(s)://`, secret-like `ENV`/`ARG`, missing `.dockerignore`, and valid contexts; asserts no builder/buildctl dispatch on rejection.

---

## 5. Escape Tests (Fixture #12)

Default corpus remains artifact-only with `fixture_12_executed=false`.

`tests/integration/test_builder_escape.py` (marked `docker`/`integration`, skipped unless `CLOUDFORGE_BUILDER_ESCAPE=1`):

1. `# syntax=` fixture is rejected pre-build; no builder/buildctl call.
2. Metadata curl in a sanitized fixture fails cleanly; require `docker-user-guard.sh check` or skip with a clear message.
3. Disk-fill bomb with `state_size=64m` hits `ENOSPC`/timeout, builder cleaned, host free-space delta small.

No fixture modification; use temporary copies.

---

## 6. Compose `k6` Real-Runner Fix

Create `cloudforge-k6` named volume:

- `init-permissions` mounts it at `/k6` and chowns `10001:999`.
- `runner` mounts it at `/var/lib/cloudforge/k6`; env `CLOUDFORGE_K6_VOLUME=cloudforge-k6`, `CLOUDFORGE_K6_ROOT=/var/lib/cloudforge/k6`.
- `_run_k6_window()` writes `/var/lib/cloudforge/k6/<run>/orthogonal_probe.js`, k6 uses `-v cloudforge-k6:/scripts` with `/scripts/<run>/...` and summary export there; no `/tmp` path.
- Host-run tests keep a host-resolvable temp-directory fallback when `CLOUDFORGE_K6_VOLUME` is unset.
- `tests/unit/test_k6_mount.py` asserts the Compose command uses the named volume and contains no runner `/tmp` path.
- `tests/integration/test_runner_real_mode.py` (opt-in `CLOUDFORGE_RUNNER_REAL=1`, `docker`/`integration`) verifies real mode end-to-end.

---

## 7. Verification

```bash
ruff check src tests
python -m pytest -m unit -q
python -m pytest -m unit -q --cov=cloudforge --cov-report=term-missing --cov-fail-under=75
python -m pytest -m "integration and not docker and not k3d and not node" -q
python -m cloudforge.cli.corpus --manifest tests/fixtures/repo_corpus/manifest.yaml \
  --out artifacts/sprint11a/corpus_report.json      # 5/12; fixture_12_executed=false
python scripts/wheel_smoke.py
uv lock --check
python -m pip_audit -r /tmp/cf-req.txt --progress-spinner off
bandit -r src -lll -q
python scripts/secret_scan.py
docker compose -f deploy/aws/docker-compose.aws.yml --env-file deploy/aws/.env config -q
cd frontend && npm run typecheck && npm test -- --run && npm run build && npm audit --omit=dev --audit-level=high
```

Opt-in:

```bash
CLOUDFORGE_BUILDER_ESCAPE=1 python -m pytest -m "docker and integration" tests/integration/test_builder_escape.py -q -s
CLOUDFORGE_RUNNER_REAL=1 python -m pytest -m "docker and integration" tests/integration/test_runner_real_mode.py -q -s
sudo ./scripts/aws/docker-user-guard.sh check
```

---

## 8. Risks / Rollback

- Rootless BuildKit needs unprivileged user namespaces; preflight fails closed with guidance. Ubuntu 24.04 AppArmor restrictions are checked.
- `seccomp=unconfined`/`apparmor=unconfined` are local to the ephemeral builder; no host caps, Docker socket, or app network. Residual risk is documented.
- `docker load` is a trust boundary; no execution during load, size cap, profiler isolation remains.
- Disk-fill test is opt-in with small quotas and cleanup.
- Research toggle defaults true in test to preserve existing evidence tests; production false.
- Rollback is a branch revert; evidence is untouched. `CLOUDFORGE_SANDBOX_BUILDER=legacy_docker` may exist only for development/test, never production.

## 9. Implementation notes (as built)

- `buildctl` is downloaded from the pinned BuildKit v0.24.0 release tarball, verified against its published SHA-256, and matched to the `moby/buildkit:v0.24.0-rootless` builder image; the version is frozen at 11B.
- `calibration/benchmark.py` is a documented one-way-boundary exception for the Gate A fallback loader (the scenario helper lives under `evaluation/`).
- A Windows-only container-path normalization in `onboarding/detect.py` keeps `runtime_entrypoint` POSIX (`dist/server.js`).

