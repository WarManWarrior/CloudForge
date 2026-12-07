# CloudForge Paketo Sandbox

This runbook covers the ephemeral rootless Docker-in-Docker sandbox used for
Paketo Buildpacks builds. It does not change the Gate A-C evidence.

## Image

Build the pinned sandbox image from the repository root:

```bash
docker build -t cloudforge-paketo:local \
  -f deploy/aws/Dockerfile.paketo deploy/aws
```

The image is based on `docker:dind-rootless` pinned by digest and installs the
pinned `pack` release after switching to `USER root` for `apk`; the final image
runs as `rootless` (UID 1000).

## Container launch

`RootlessPaketoBuilder` runs one named container and one ephemeral named volume
per build. The Docker graph lives on the volume
(`cf-paketo-state-<uuid>:/home/rootless/.local/share/docker`) so the ~1.5 GB
Paketo builder does not consume RAM-backed tmpfs.

Required launch shape:

```text
docker run -d --name cf-paketo-<id> \
  --network <build-network> \
  --cap-drop=ALL --cap-add=SETUID --cap-add=SETGID \
  --security-opt=seccomp=unconfined --security-opt=apparmor=unconfined \
  --security-opt=systempaths=unconfined \
  --read-only \
  --device /dev/net/tun --device /dev/fuse \
  --tmpfs=/run:rw,size=64m,uid=1000,gid=1000 \
  --tmpfs=/run/user/1000:rw,size=64m,uid=1000,gid=1000 \
  --tmpfs=/tmp:rw,size=256m,mode=1777 \
  --tmpfs=/certs:rw,size=1m,uid=1000,gid=1000 \
  --tmpfs=/workspace:rw,size=256m,uid=1000,gid=1000 \
  -v cf-paketo-state-<id>:/home/rootless/.local/share/docker \
  --cpus=2 --memory=4g --pids-limit=1024 \
  cloudforge-paketo:local
```

Notes:

- `SETUID`/`SETGID` are required only for rootlesskit's
  `newuidmap`/`newgidmap` user-namespace bootstrap. They are container-local and
  map to the unprivileged host UID; every other capability is dropped.
- `no-new-privileges` is deliberately not set on this container because it
  prevents `newuidmap`/`newgidmap` from acquiring the capabilities they need.
  The build sandbox is still rootless, read-only, and has no host Docker socket.
- `systempaths=unconfined` is required so rootless `runc` can mount a fresh
  `/proc` for nested build containers; Docker's default masked `/proc` paths
  otherwise fail with `error mounting "proc" ... operation not permitted`.
- `/dev/net/tun` is required by rootlesskit's `slirp4netns` network driver and
  `/dev/fuse` by the inner overlay snapshotter.
- `/certs` is a small writable tmpfs so the entrypoint can generate its TLS
  certificates on a read-only root filesystem. TLS remains enabled; the inner
  Docker API is consumed through `/run/user/1000/docker.sock`.
- `/workspace` is a bounded writable tmpfs used for the streamed build context
  and transient image export staging.
- `--rm` is intentionally omitted from `docker run -d`. Cleanup is guaranteed in
  the builder's `finally` block with `docker rm -f` and
  `docker volume rm -f`.

## Context and image I/O

The consumer container runs with a read-only root filesystem, so `docker cp` is
not used. Instead:

1. the context is streamed as a tar archive into
   `docker exec -i <container> tar -xf - -C /workspace`;
2. `pack build` runs against `/workspace` through the inner Docker socket;
3. `docker save <image>` is streamed from `docker exec` directly into the host
   output tar, with `max_image_bytes` enforced while writing. The transfer fails
   closed, removes the partial tar, and aborts if the cap is exceeded.

`pack build` runs with `PACK_HOME=/tmp/.pack` and
`XDG_CONFIG_HOME=/tmp/.config` because the container `$HOME` is read-only. The
pinned Paketo builder is passed with `--trust-builder` and
`--docker-host inherit` (both supported by `pack` 0.40.11): inheritance forwards
the rootless DinD `DOCKER_HOST=unix:///run/user/1000/docker.sock` into the
lifecycle container instead of falling back to `/var/run/docker.sock`. A non-zero
`pack` exit raises a `RuntimeError` containing the tail of both `stdout` and
`stderr`.

## Startup diagnostics

If container creation, port/readiness discovery, or the inner Docker daemon
fails, the builder runs `docker logs` and appends the captured output to the
raised `RuntimeError`. This avoids the opaque `No such container` failure that
occurs when `--rm` removes a container before its logs can be read.

## Verification

```bash
docker build -t cloudforge-paketo:local -f deploy/aws/Dockerfile.paketo deploy/aws
CLOUDFORGE_PAKETO_REAL=1 python -m pytest -m "docker and integration" \
  tests/integration/test_paketo_real_build.py -v -s
```

On Ubuntu 24.04, clear the AppArmor unprivileged user-namespace restriction
before the real-build test (the opt-in CI job does this automatically):

```bash
sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
```
