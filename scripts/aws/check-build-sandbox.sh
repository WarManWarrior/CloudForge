#!/usr/bin/env sh
# Preflight for the CloudForge rootless build sandbox on an EC2 host.
# Read-only checks; it does not mutate the host.
set -eu

BUILDKIT_IMAGE="${CLOUDFORGE_BUILDKIT_IMAGE:-moby/buildkit:v0.24.0-rootless}"

fail() {
    echo "FAIL: $*" >&2
    exit 1
}

echo "1/6 Docker CLI and default local context"
docker context show | grep -qx default || fail "Docker context must be 'default'"
endpoint="$(docker context inspect default --format '{{.Endpoints.docker.Host}}')"
case "$endpoint" in
    unix:///var/run/docker.sock|unix:///run/docker.sock) ;;
    *) fail "Docker endpoint must be a local Unix socket (got $endpoint)" ;;
esac

echo "2/6 cgroups v2"
[ -r /sys/fs/cgroup/cgroup.controllers ] || fail "cgroups v2 is required"

echo "3/6 unprivileged user namespaces"
if [ -e /proc/sys/kernel/unprivileged_userns_clone ]; then
    [ "$(cat /proc/sys/kernel/unprivileged_userns_clone)" = "1" ] \
        || fail "kernel.unprivileged_userns_clone must be 1"
fi
if [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]; then
    [ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns)" = "0" ] \
        || fail "kernel.apparmor_restrict_unprivileged_userns must be 0 for rootless BuildKit"
fi

echo "4/6 DOCKER-USER metadata/link-local guard"
sh ./scripts/aws/docker-user-guard.sh check

echo "5/6 Pinned rootless BuildKit image"
docker image inspect "$BUILDKIT_IMAGE" >/dev/null 2>&1 \
    || fail "BuildKit image $BUILDKIT_IMAGE is not present (docker pull it first)"

echo "6/6 buildctl in the runner image"
docker run --rm --entrypoint buildctl "$BUILDKIT_IMAGE" --version >/dev/null 2>&1 \
    || fail "buildctl is unavailable in $BUILDKIT_IMAGE"

echo "build sandbox preflight OK"
