#!/usr/bin/env bash
# Update this host: back up, pull, rebuild, restart.
#
#   sudo ./scripts/aws/update.sh              newest code on main
#   sudo ./scripts/aws/update.sh --released   the commit GitHub Actions released
#
# cloudforge-update.service runs the second form after every start of the server
# and whenever .github/workflows/deploy-aws.yml asks. It does nothing when the
# released commit is already running.
set -euo pipefail
# shellcheck source=scripts/aws/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_root

STATE_FILE="${CLOUDFORGE_STATE_DIR:-/var/lib/cloudforge-host}/deployed"
target=""
case "${1:-}" in
    "") ;;
    --released)
        region="$(imds meta-data/placement/region)" || die "could not read this server's region"
        if ! target="$(aws ssm get-parameter --region "$region" --name /cloudforge/release \
            --query Parameter.Value --output text 2>&1)"; then
            [[ "$target" == *ParameterNotFound* ]] || die "could not read the release: $target"
            echo "Nothing has been released to this host yet."
            exit 0
        fi
        [[ "$target" =~ ^[0-9a-f]{40}$ ]] || die "the release is not a commit id"
        ;;
    *) die "usage: $0 [--released]" ;;
esac

# Pull as the checkout's owner, so root does not take over files under .git.
owner="$(stat -c %U "$REPO_ROOT")"
repo_git() { runuser -u "$owner" -- git -C "$REPO_ROOT" "$@"; }

# Older versions of this script pulled as root. Give back what they left behind,
# but only what Git tracks: .env and the certificates stay with root.
reclaim_checkout() {
    chown -R --from=root "$owner" "$REPO_ROOT/.git"
    repo_git ls-tree -r -t -z --name-only HEAD \
        | (cd "$REPO_ROOT" && xargs -0 chown -h --from=root "$owner" -- 2>/dev/null) || true
}

install -d "$(dirname "$STATE_FILE")"
exec 9> "$STATE_FILE.lock"
flock 9
reclaim_checkout

if [ -n "$target" ]; then
    repo_git fetch -q origin main
    repo_git merge-base --is-ancestor "$target" origin/main || die "$target is not on main"
    deployed="$(cat "$STATE_FILE" 2>/dev/null || true)"
    if [ -n "$deployed" ] && repo_git merge-base --is-ancestor "$target" "$deployed" 2>/dev/null; then
        echo "Already running ${target:0:7} or newer."
        exit 0
    fi
fi

"$BASH" "$REPO_ROOT/scripts/aws/backup.sh"
log "Pulling the ${target:+released }code"
if [ -n "$target" ]; then
    repo_git merge --ff-only "$target"
else
    repo_git pull --ff-only
fi

options=()
bucket="$(env_get CLOUDFORGE_CFN_TEMPLATE_URL | sed -n 's#^https://\([^/]*\)\.s3\.[^/]*/.*#\1#p')"
if [ -n "$(env_get CLOUDFORGE_BACKUP_BUCKET)" ] && [ -n "$bucket" ]; then
    # Hosts with a backup bucket may also write to their own template bucket.
    options=(--template-bucket "$bucket")
fi
# Nothing started from here may hold the lock after this script ends.
"$BASH" "$REPO_ROOT/scripts/aws/bootstrap.sh" "${options[@]}" 9>&-
repo_git rev-parse HEAD > "$STATE_FILE"

# Every update leaves old layers behind, and this disk is small.
docker image prune -f > /dev/null || true
docker builder prune -f --max-used-space 3GB > /dev/null 2>&1 \
    || docker builder prune -f --keep-storage 3GB > /dev/null || true
