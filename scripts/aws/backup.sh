#!/usr/bin/env bash
# Save everything needed to rebuild this CloudForge host somewhere else:
# the database, Terraform state, generated artifacts and deploy/aws/.env.
#
#   sudo ./scripts/aws/backup.sh
#
# Writes to /var/backups/cloudforge and, when CLOUDFORGE_BACKUP_BUCKET is set in
# .env, to that S3 bucket. The archive contains secrets: keep it private.
set -euo pipefail
# shellcheck source=scripts/aws/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_root
[ -f "$ENV_FILE" ] || die "$ENV_FILE is missing"

data="$(volume_path cloudforge-data)" || die "the cloudforge-data volume does not exist"
deployments="$(volume_path cloudforge-deployments)" || die "the cloudforge-deployments volume does not exist"
artifacts="$(volume_path cloudforge-artifacts)" || die "the cloudforge-artifacts volume does not exist"
[ -f "$data/cloudforge.db" ] || die "no database in $data"

umask 077
install -d -m 0700 "$BACKUP_DIR"
work="$(mktemp -d "$BACKUP_DIR/.work.XXXXXX")"
trap 'rm -rf "${work:?}"' EXIT

# SQLite's own backup call gives a consistent copy while the API keeps running.
python3 - "$data/cloudforge.db" "$work/cloudforge.db" <<'PY'
import sqlite3
import sys

source, target = (sqlite3.connect(path) for path in sys.argv[1:])
source.backup(target)
if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
    raise SystemExit("the database copy failed its integrity check")
target.close()
source.close()
PY
# Reading as root can create these two; the API must still be able to write them.
for side in "$data/cloudforge.db-wal" "$data/cloudforge.db-shm"; do
    [ ! -e "$side" ] || chown --reference="$data/cloudforge.db" "$side"
done
# Provider plugins are large and `terraform init` downloads them again.
tar -C "$deployments" --exclude=.terraform -cf "$work/deployments.tar" .
tar -C "$artifacts" -cf "$work/artifacts.tar" .
install -m 0600 "$ENV_FILE" "$work/env"
{
    echo "format=1"
    echo "created=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "account=$(host_account_id || true)"
    echo "commit=$(git -c safe.directory="$REPO_ROOT" -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || true)"
} > "$work/manifest"

archive="$BACKUP_DIR/cloudforge-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"
tar -C "$work" -czf "$archive.partial" manifest env cloudforge.db deployments.tar artifacts.tar
mv "$archive.partial" "$archive"
echo "Saved $archive"

bucket="$(env_get CLOUDFORGE_BACKUP_BUCKET)"
if [ -n "$bucket" ]; then
    aws s3 cp --only-show-errors "$archive" "s3://$bucket/$(basename "$archive")"
    echo "Uploaded to s3://$bucket/$(basename "$archive")"
fi

# Keep the newest seven on this disk.
find "$BACKUP_DIR" -maxdepth 1 -name 'cloudforge-*.tar.gz' -printf '%f\n' \
    | sort -r | tail -n +8 \
    | while read -r old; do rm -f "${BACKUP_DIR:?}/${old:?}"; done
