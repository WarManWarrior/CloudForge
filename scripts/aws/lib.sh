# Shared helpers for the host scripts in this folder. Source it; do not run it.
# shellcheck shell=bash

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE_FILE="${CLOUDFORGE_COMPOSE_FILE:-$REPO_ROOT/deploy/aws/docker-compose.aws.yml}"
ENV_FILE="${CLOUDFORGE_ENV_FILE:-$REPO_ROOT/deploy/aws/.env}"
# shellcheck disable=SC2034  # used by backup.sh and restore.sh
BACKUP_DIR="${CLOUDFORGE_BACKUP_DIR:-/var/backups/cloudforge}"

log() { printf '\n==> %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

require_root() { [ "$(id -u)" -eq 0 ] || die "run this with sudo"; }

compose() { docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"; }

# Last value wins, as in Docker Compose. Prints nothing when the key is absent.
env_get() {
    [ -f "$ENV_FILE" ] || return 0
    sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1
}

# env_set KEY VALUE [FILE]. The value travels through the environment, so it never needs escaping and
# never shows up in the process list.
env_set() {
    ENV_KEY="$1" ENV_VALUE="$2" ENV_PATH="${3:-$ENV_FILE}" python3 - <<'PY'
import os
from pathlib import Path

path = Path(os.environ["ENV_PATH"])
key, value = os.environ["ENV_KEY"], os.environ["ENV_VALUE"]
if "\n" in value:
    raise SystemExit(f"{key} must be a single line")
lines = path.read_text(encoding="utf-8").splitlines()
kept = [line for line in lines if not line.startswith(f"{key}=")]
position = next((i for i, line in enumerate(lines) if line.startswith(f"{key}=")), len(kept))
kept.insert(position, f"{key}={value}")
path.write_text("\n".join(kept) + "\n", encoding="utf-8")
path.chmod(0o600)
PY
}

is_placeholder() {
    case "$1" in
        ""|replace-with-*|*your-domain.example*|*your-template-bucket*) return 0 ;;
        *) return 1 ;;
    esac
}

imds() {
    local token
    token="$(curl -fsS -m 3 -X PUT http://169.254.169.254/latest/api/token \
        -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' 2>/dev/null)" || return 1
    curl -fsS -m 3 -H "X-aws-ec2-metadata-token: $token" \
        "http://169.254.169.254/latest/$1" 2>/dev/null
}

host_account_id() {
    imds dynamic/instance-identity/document \
        | sed -n 's/.*"accountId" *: *"\([0-9]*\)".*/\1/p'
}

# Compose prefixes volume names with the project name, so look them up by label.
volume_path() {
    local name
    name="$(docker volume ls -q --filter "label=com.docker.compose.volume=$1" | head -n 1)"
    [ -n "$name" ] || return 1
    docker volume inspect -f '{{.Mountpoint}}' "$name"
}

# Runs and deployments live inside the API process, so a restart kills them.
active_work() {
    [ -n "$(compose ps -q --status running api 2>/dev/null)" ] || { echo 0; return; }
    compose exec -T api python - 2>/dev/null <<'PY' || { warn "could not check for running work"; echo 0; }
import os
import sqlite3

db = sqlite3.connect(f"file:{os.environ['CLOUDFORGE_DB_PATH']}?mode=ro", uri=True)
print(db.execute(
    "SELECT (SELECT COUNT(*) FROM pipeline_runs WHERE status IN ('queued', 'running'))"
    " + (SELECT COUNT(*) FROM deployments WHERE status IN"
    " ('queued', 'compiling', 'validating', 'applying', 'destroying'))"
).fetchone()[0])
PY
}

wait_until_idle() {
    local active
    for _ in $(seq "${CLOUDFORGE_IDLE_CHECKS:-120}"); do
        active="$(active_work)"
        [ "$active" != 0 ] || return 0
        echo "Waiting for $active running pipelines or deployments to finish"
        sleep "${CLOUDFORGE_IDLE_SECONDS:-10}"
    done
    die "work is still running after 20 minutes, so the old version was left in place"
}

wait_until_healthy() {
    local domain
    domain="$(env_get CLOUDFORGE_DOMAIN)"
    for _ in $(seq 60); do
        curl -fsSk -m 5 -o /dev/null --resolve "$domain:443:127.0.0.1" \
            "https://$domain/health" 2>/dev/null && return 0
        sleep 5
    done
    die "the site did not answer; run: docker compose -f $COMPOSE_FILE logs"
}
