#!/usr/bin/env bash
# Load a backup.sh archive onto this host. Run bootstrap.sh first.
#
#   sudo ./scripts/aws/restore.sh /path/to/cloudforge-<time>.tar.gz
#   sudo ./scripts/aws/restore.sh s3://bucket/cloudforge-<time>.tar.gz
#
# Accounts, projects, runs, deployments, Terraform state and secrets come from
# the archive. The domain, certificate, template URL, region and backup bucket
# stay as they are on this host.
set -euo pipefail
# shellcheck source=scripts/aws/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
[ "$#" -eq 1 ] || die "usage: $0 <archive or s3:// address>"
require_root
[ -f "$ENV_FILE" ] || die "run bootstrap.sh on this host first"

umask 077
install -d -m 0700 "$BACKUP_DIR"
work="$(mktemp -d "$BACKUP_DIR/.restore.XXXXXX")"
trap 'rm -rf "${work:?}"' EXIT
archive="$1"
case "$archive" in
    s3://*) aws s3 cp --only-show-errors "$archive" "$work/archive.tar.gz"; archive="$work/archive.tar.gz" ;;
esac
tar -C "$work" --no-same-owner -xzf "$archive" manifest env cloudforge.db deployments.tar artifacts.tar \
    || die "this is not a CloudForge backup"
grep -qx 'format=1' "$work/manifest" || die "this backup uses a format this version cannot read"

data="$(volume_path cloudforge-data)" || die "run bootstrap.sh on this host first"
deployments="$(volume_path cloudforge-deployments)" || die "run bootstrap.sh on this host first"
artifacts="$(volume_path cloudforge-artifacts)" || die "run bootstrap.sh on this host first"

if [ -f "$data/cloudforge.db" ]; then
    log "Saving this host's current data first"
    "$BASH" "$REPO_ROOT/scripts/aws/backup.sh"
fi
log "Stopping CloudForge"
compose stop

log "Restoring data"
for pair in "$deployments:deployments.tar" "$artifacts:artifacts.tar"; do
    target="${pair%:*}"
    find "${target:?}" -mindepth 1 -delete
    tar -C "$target" -xf "$work/${pair##*:}"
done
rm -f "${data:?}/cloudforge.db" "${data:?}/cloudforge.db-wal" "${data:?}/cloudforge.db-shm"
install -m 0600 "$work/cloudforge.db" "$data/cloudforge.db"
chown -R 10001:999 "$data" "$deployments" "$artifacts"

# Everything carries over except what describes the old host.
log "Restoring settings"
for key in CLOUDFORGE_DOMAIN CLOUDFORGE_CORS_ORIGINS CLOUDFORGE_CERT_DIR \
    CLOUDFORGE_CFN_TEMPLATE_URL CLOUDFORGE_BACKUP_BUCKET DOCKER_GID NGINX_CERT_GID AWS_REGION; do
    value="$(env_get "$key")"
    # An unset value must not let the old host's bucket leak through.
    env_set "$key" "$value" "$work/env"
done
install -m 0600 "$work/env" "$ENV_FILE"

log "Starting CloudForge"
compose up -d
wait_until_healthy

old_account="$(sed -n 's/^account=//p' "$work/manifest")"
new_account="$(host_account_id || true)"
echo
echo "Restored the backup from $(sed -n 's/^created=//p' "$work/manifest")."
if [ -n "$new_account" ] && [ "$old_account" != "$new_account" ]; then
    echo
    echo "CloudForge now runs in AWS account $new_account${old_account:+, not $old_account}."
    echo "Every connected AWS account still trusts the old one. In each account below, open"
    echo "CloudFormation, choose the CloudForge stack, then Update, keep the current template,"
    echo "and change CloudForgeAccountId to $new_account. Keep the ExternalId."
    python3 - "$work/cloudforge.db" <<'PY'
import sqlite3
import sys

rows = sqlite3.connect(sys.argv[1]).execute(
    "SELECT DISTINCT aws_account_id, region FROM aws_accounts"
    " WHERE aws_account_id IS NOT NULL ORDER BY 1, 2"
).fetchall()
for account, region in rows:
    print(f"  {account} ({region})")
if not rows:
    print("  none are connected")
PY
fi
echo
echo "Keep the old host stopped: two hosts would both scale the same services."
