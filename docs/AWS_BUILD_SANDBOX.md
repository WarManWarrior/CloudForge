# CloudForge AWS Build Sandbox

This runbook covers the hardened build sandbox introduced in Sprint 11B. It is a
Gate D prerequisite for untrusted repository builds and for Sprint 11C's BYOD and
Paketo work. It does not change the Gate A-C evidence.

## 1. Trust boundary

- The host Docker daemon is used only to launch the pinned rootless BuildKit
  container and the existing isolated profiling container.
- An untrusted Dockerfile is executed only inside the ephemeral
  `moby/buildkit:<pinned>-rootless` container. The host Docker builder is never
  asked to execute it.
- The builder has no host capabilities, no Docker socket, and no attachment to the
  `cloudforge` application network. The rootless bootstrap receives only
  container-local `SETUID`/`SETGID` so `newuidmap`/`newgidmap` can write the nested
  user-namespace map; those capabilities map to the unprivileged host UID.
- Build output is a local OCI/docker tar produced by BuildKit, size-capped, then
  imported with `docker load`. The tar is never executed during import.
- The profiling container runs with `--cap-drop=ALL`,
  `--security-opt=no-new-privileges:true`, `--cgroupns=private`, and only the
  internal `cloudforge-sandbox-isolated` network.

## 2. Per-build quotas

`RootlessBuildkitBuilder` creates one container per build and enforces:

| Limit | Default | Notes |
|---|---|---|
| CPU | `2` | `--cpus` |
| Memory | `2g` | `--memory` |
| PIDs | `512` | `--pids-limit` |
| BuildKit state | `1536m` tmpfs | bounded by memory cap |
| `/home/user/.local/tmp` | `64m` tmpfs | rootlesskit state directory |
| `/tmp` | `256m` tmpfs | bounded by memory cap |
| `/run` | `64m` tmpfs | rootless runtime dir |
| Wall clock | `900s` | `subprocess.run(timeout=...)` |
| Image tar | `2,000,000,000` bytes | rejected after build |

No `--storage-opt size=` is used: standard Ubuntu 24.04 ext4 and WSL2 overlay2
reject it without XFS + `pquota`. `--read-only` plus bounded tmpfs sizes provide
the disk bound instead. The disk-fill escape test lowers `state_size` to `64m` so
`dd` hits `ENOSPC` rather than the host disk.

## 3. Networking

The builder is attached to the dedicated `cloudforge-build` bridge so registry
and base-image egress works. It is not attached to `cloudforge` and cannot reach
the API, runner, SQLite, or dashboard.

- Inside Compose, the runner addresses the builder as
  `tcp://cf-buildkit-<uuid>:1234`.
- From a host process (for example the opt-in escape test on WSL2/EC2), the
  builder publishes `-p 127.0.0.1:0:1234` and the runner discovers the port with
  `docker port`.
- The builder gRPC port is never published on `0.0.0.0`.

To bump BuildKit, change the pinned image in `deploy/aws/.env.example`, the
`ARG BUILDKIT_VERSION`/`ARG BUILDKIT_SHA256` values in
`deploy/aws/Dockerfile.runner`, and rebuild the runner. The `buildctl` release
tarball is verified against the published SHA-256 before extraction, so the
client and daemon stay in lockstep. The default SHA-256 is for `linux/amd64`;
ARM hosts must supply the matching `BUILDKIT_ARCH` and `BUILDKIT_SHA256`.

## 4. Metadata isolation

Two independent controls are required:

1. **EC2 IMDSv2 with hop limit 2.** Console: EC2 -> Actions -> Modify instance
   metadata options: `IMDSv2=Required`, `HTTP PUT response hop limit=2`,
   `Metadata endpoint=Enabled`. Verify with
   `aws ec2 describe-instance-metadata-options`. Hop limit 2 lets the API
   container reach metadata for host-account detection and `sts:AssumeRole`;
   the `DOCKER-USER` guard below still blocks build containers.
2. **Host `DOCKER-USER` guard.** `scripts/aws/docker-user-guard.sh` inserts, at
   position 1 before Docker's `RETURN`, drops for:
   - `169.254.169.254/32`
   - `169.254.0.0/16`
   - `fe80::/10` (IPv6 link-local)

   If `/proc/sys/net/ipv6` exists, a missing `ip6tables` fails closed. If IPv6 is
   disabled in the kernel, the script warns and continues. Persist with
   `netfilter-persistent save` or a systemd unit.

Verify from a build container:

```bash
docker run --rm --network cloudforge-build alpine \
  wget -T 2 -qO- http://169.254.169.254/latest/meta-data/ || echo "metadata denied"
```

## 5. Pre-build guard

Before any builder container or `buildctl` command, the runner:

1. rejects any `# syntax=` directive,
2. rejects `ADD http://` / `ADD https://`,
3. rejects secret-like `ENV`/`ARG` names and values,
4. requires `.dockerignore` coverage for `.env`, `.env.*`, `.envrc`, and `.git`.

The same guard is applied to the trusted generated-Dockerfile path so a compiler
change cannot silently bypass the policy. Generated templates no longer emit a
`# syntax=` directive; the pinned BuildKit frontend is selected by the builder.

## 6. Verification

```bash
sudo sh ./scripts/aws/check-build-sandbox.sh
sudo sh ./scripts/aws/docker-user-guard.sh check

CLOUDFORGE_BUILDER_ESCAPE=1 \
python -m pytest -m "docker and integration" tests/integration/test_builder_escape.py -q -s

CLOUDFORGE_RUNNER_REAL=1 \
python -m pytest -m "docker and integration" tests/integration/test_runner_real_mode.py -q -s
```

The default corpus remains artifact-only: fixture
`12_malicious_escape` is never executed and the report keeps
`fixture_12_executed=false`.

## 6.1 Paketo Buildpacks sandbox

Paketo builds run in an ephemeral rootless DinD container built from
`deploy/aws/Dockerfile.paketo`, which pins:

- `docker:dind-rootless` by digest;
- `pack` by version and SHA-256;
- `paketobuildpacks/builder-jammy-base` by tag + digest in `.env.example`.

The DinD Docker graph directory is an ephemeral named volume
(`cf-paketo-state-<uuid>`) that is always removed. `/run/user/1000`, `/workspace`,
and `/tmp` are small bounded tmpfs mounts. Default memory is `4g` (the Paketo
builder is ~1.5 GB and must not be squeezed into a 2 GiB RAM-backed state mount).

Build steps: stream the build context into `/workspace` with
`docker exec -i ... tar -xf -`, run `pack build` inside DinD with the inner Docker
socket, stream `docker save` back to the host tar while enforcing
`CLOUDFORGE_PAKETO_MAX_IMAGE_BYTES`, then `docker load` the image. No `docker cp`
is used against the read-only consumer container. The runner never invokes `pack`
in artifact-only mode. See `docs/AWS_PAKETO_SANDBOX.md` for the full launch flags,
`SETUID`/`SETGID` rationale, and startup diagnostics.

```bash
docker build -t cloudforge-paketo:local -f deploy/aws/Dockerfile.paketo deploy/aws
CLOUDFORGE_PAKETO_REAL=1 python -m pytest -m "docker and integration" \
  tests/integration/test_paketo_real_build.py -q -s
```



- `seccomp=unconfined`, `apparmor=unconfined`, and
  `systempaths=unconfined` are required by rootless BuildKit's user-namespace
  syscalls and nested `/proc` mounts. They are scoped to the ephemeral builder,
  which has no host capabilities, no Docker socket, and no application-network
  attachment. A custom seccomp/AppArmor profile is future hardening.
- `no-new-privileges` is deliberately not set on the rootless builders: it blocks
  `newuidmap`/`newgidmap` from acquiring the `SETUID`/`SETGID` capabilities needed
  to create the nested user namespace. The builders still drop all other
  capabilities, run read-only, and have no host mounts or Docker socket. The
  profiler sandbox keeps `no-new-privileges:true`.
- `docker load` is a trust boundary, but the image is not executed during import,
  the tar is size-capped, and the profiler keeps cap-drop/no-new-privileges and
  the internal network.
- Rootless BuildKit requires unprivileged user namespaces. On Ubuntu 24.04, the
  opt-in CI escape job logs and clears the AppArmor
  `kernel.apparmor_restrict_unprivileged_userns` restriction before running;
  operators must apply the equivalent sysctl on their own host.
- Rollback is a branch revert; Gate A-C evidence is untouched. For a controlled
  development rollback, `CLOUDFORGE_SANDBOX_BUILDER=legacy_docker` is permitted
  only outside production.
