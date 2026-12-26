#!/usr/bin/env bash
# Update this host to the newest code: back up, pull, rebuild, restart.
#
#   sudo ./scripts/aws/update.sh
set -euo pipefail
# shellcheck source=scripts/aws/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_root

"$BASH" "$REPO_ROOT/scripts/aws/backup.sh"
log "Pulling the newest code"
# Pull as the checkout's owner, so root does not take over files under .git.
runuser -u "$(stat -c %U "$REPO_ROOT")" -- git -C "$REPO_ROOT" pull --ff-only
bucket="$(env_get CLOUDFORGE_CFN_TEMPLATE_URL | sed -n 's#^https://\([^/]*\)\.s3\.[^/]*/.*#\1#p')"
if [ -n "$(env_get CLOUDFORGE_BACKUP_BUCKET)" ] && [ -n "$bucket" ]; then
    # Hosts made from deploy/aws/host.yaml may write to their own template bucket.
    exec "$BASH" "$REPO_ROOT/scripts/aws/bootstrap.sh" --template-bucket "$bucket"
fi
exec "$BASH" "$REPO_ROOT/scripts/aws/bootstrap.sh"
