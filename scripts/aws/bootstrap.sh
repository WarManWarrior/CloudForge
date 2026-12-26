#!/usr/bin/env bash
# Turn a fresh Ubuntu 24.04 (x86_64) server into a running CloudForge host.
# Safe to run again: existing secrets, certificates and data are kept.
#
#   sudo ./scripts/aws/bootstrap.sh [--domain NAME] [--email ADDRESS]
#        [--template-bucket BUCKET] [--backup-bucket BUCKET] [--expect-ip IP]
#
# Without --domain the server uses <public-ip-with-dashes>.sslip.io.
set -euo pipefail
# shellcheck source=scripts/aws/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

DOMAIN="" EMAIL="" TEMPLATE_BUCKET="" BACKUP_BUCKET="" EXPECT_IP=""
while [ "$#" -gt 0 ]; do
    [ "$#" -ge 2 ] || die "$1 needs a value"
    case "$1" in
        --domain) DOMAIN="$2" ;;
        --email) EMAIL="$2" ;;
        --template-bucket) TEMPLATE_BUCKET="$2" ;;
        --backup-bucket) BACKUP_BUCKET="$2" ;;
        --expect-ip) EXPECT_IP="$2" ;;
        *) die "unknown option: $1" ;;
    esac
    shift 2
done

require_root
[ "$(uname -m)" = "x86_64" ] || die "CloudForge images are built for x86_64"

log "Installing system packages"
export DEBIAN_FRONTEND=noninteractive
packages=(ca-certificates curl git iptables python3 certbot openssl)
command -v docker >/dev/null || packages+=(docker.io)
docker compose version >/dev/null 2>&1 || packages+=(docker-compose-v2 docker-buildx)
missing=()
for package in "${packages[@]}"; do
    dpkg -s "$package" >/dev/null 2>&1 || missing+=("$package")
done
# Updates run at startup too, when Ubuntu's own updater may hold the apt lock.
if [ "${#missing[@]}" -gt 0 ]; then
    apt-get -o DPkg::Lock::Timeout=300 update -q
    apt-get -o DPkg::Lock::Timeout=300 install -y -q "${missing[@]}"
fi
systemctl enable --now docker
command -v aws >/dev/null || snap install aws-cli --classic

log "Preparing the kernel and network for untrusted builds"
if [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]; then
    echo 'kernel.apparmor_restrict_unprivileged_userns=0' > /etc/sysctl.d/60-cloudforge.conf
    sysctl -q -p /etc/sysctl.d/60-cloudforge.conf
fi
cat > /etc/systemd/system/cloudforge-docker-guard.service <<UNIT
[Unit]
Description=Block instance metadata from CloudForge build containers
After=docker.service
Requires=docker.service
PartOf=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh $REPO_ROOT/scripts/aws/docker-user-guard.sh apply

[Install]
WantedBy=docker.service
UNIT
systemctl daemon-reload
systemctl enable cloudforge-docker-guard.service
systemctl restart cloudforge-docker-guard.service

if [ -n "$EXPECT_IP" ]; then
    log "Waiting for the Elastic IP $EXPECT_IP"
    for _ in $(seq 60); do
        [ "$(imds meta-data/public-ipv4 || true)" = "$EXPECT_IP" ] && break
        sleep 5
    done
    [ "$(imds meta-data/public-ipv4 || true)" = "$EXPECT_IP" ] \
        || die "the Elastic IP was not attached within 5 minutes"
fi

log "Writing deploy/aws/.env"
if [ ! -f "$ENV_FILE" ]; then
    install -m 0600 "$REPO_ROOT/deploy/aws/.env.example" "$ENV_FILE"
fi
for key in CLOUDFORGE_JWT_SECRET CLOUDFORGE_RUNNER_TOKEN CF_ADMISSION_TOKEN; do
    if is_placeholder "$(env_get "$key")"; then
        env_set "$key" "$(openssl rand -hex 32)"
    fi
done
if [ -z "$DOMAIN" ] && is_placeholder "$(env_get CLOUDFORGE_DOMAIN)"; then
    public_ip="$(imds meta-data/public-ipv4)" || die "no public IP found; pass --domain"
    DOMAIN="$(printf '%s' "$public_ip" | tr . -).sslip.io"
fi
if [ -n "$DOMAIN" ]; then
    env_set CLOUDFORGE_DOMAIN "$DOMAIN"
    env_set CLOUDFORGE_CORS_ORIGINS "https://$DOMAIN"
fi
DOMAIN="$(env_get CLOUDFORGE_DOMAIN)"
CERT_DIR="$(env_get CLOUDFORGE_CERT_DIR)"
CERT_DIR="${CERT_DIR:-/etc/cloudforge/certs}"
env_set CLOUDFORGE_CERT_DIR "$CERT_DIR"
env_set DOCKER_GID "$(getent group docker | cut -d: -f3)"
if [ "$(env_get CLOUDFORGE_CHAT_PROVIDER)" = gemini ] && is_placeholder "$(env_get GEMINI_API_KEY)"; then
    warn "no GEMINI_API_KEY, so the help chat uses its built-in answers"
    env_set CLOUDFORGE_CHAT_PROVIDER fallback
fi
[ -z "$BACKUP_BUCKET" ] || env_set CLOUDFORGE_BACKUP_BUCKET "$BACKUP_BUCKET"

if [ -n "$TEMPLATE_BUCKET" ]; then
    log "Publishing the customer role template"
    region="$(imds meta-data/placement/region)" || die "could not read this server's region"
    key=cloudforge-byo-aws-role.yaml
    aws s3 cp "$REPO_ROOT/deploy/aws/$key" "s3://$TEMPLATE_BUCKET/$key" --region "$region"
    env_set CLOUDFORGE_CFN_TEMPLATE_URL "https://$TEMPLATE_BUCKET.s3.$region.amazonaws.com/$key"
fi
template_url="$(env_get CLOUDFORGE_CFN_TEMPLATE_URL)"
if is_placeholder "$template_url"; then
    die "set CLOUDFORGE_CFN_TEMPLATE_URL in $ENV_FILE or pass --template-bucket"
fi
curl -fsS -o /dev/null "$template_url" \
    || warn "$template_url is not public, so 'Connect AWS' will fail. Check S3 Block Public Access for the bucket and the account."

log "Checking the TLS certificate for $DOMAIN"
install -d -o root -g 101 -m 0750 "$CERT_DIR"
install -d /etc/letsencrypt/renewal-hooks/{pre,post,deploy}
cat > /etc/letsencrypt/renewal-hooks/pre/cloudforge.sh <<HOOK
#!/bin/sh
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" stop nginx
HOOK
cat > /etc/letsencrypt/renewal-hooks/post/cloudforge.sh <<HOOK
#!/bin/sh
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --no-deps nginx
HOOK
cat > /etc/letsencrypt/renewal-hooks/deploy/cloudforge.sh <<HOOK
#!/bin/sh
set -eu
# certbot sets RENEWED_LINEAGE. Hosts set up by hand use another certificate name.
live="\${RENEWED_LINEAGE:-/etc/letsencrypt/live/cloudforge}"
for name in fullchain privkey; do
    install -o root -g 101 -m 0640 "\$live/\$name.pem" "$CERT_DIR/\$name.pem"
done
HOOK
chmod 0755 /etc/letsencrypt/renewal-hooks/{pre,post,deploy}/cloudforge.sh

cert_is_good() {
    local cert="$CERT_DIR/fullchain.pem" match subject
    [ -s "$cert" ] && [ -s "$CERT_DIR/privkey.pem" ] || return 1
    openssl x509 -in "$cert" -noout -checkend 86400 >/dev/null || return 1
    match="$(openssl x509 -in "$cert" -noout -checkhost "$DOMAIN")"
    subject="$(openssl x509 -in "$cert" -noout -subject)"
    [[ "$match" == *"does match"* && "$subject" != *"CloudForge temporary"* ]]
}
if ! cert_is_good; then
    compose stop nginx >/dev/null 2>&1 || true
    account=(--register-unsafely-without-email)
    [ -z "$EMAIL" ] || account=(--email "$EMAIL")
    if certbot certonly --standalone --non-interactive --agree-tos \
        "${account[@]}" --cert-name cloudforge -d "$DOMAIN"; then
        /etc/letsencrypt/renewal-hooks/deploy/cloudforge.sh
    else
        warn "Let's Encrypt refused a certificate for $DOMAIN. Using a temporary self-signed one; fix DNS or port 80 and run this script again."
        openssl req -x509 -newkey rsa:2048 -nodes -days 30 \
            -subj "/O=CloudForge temporary/CN=$DOMAIN" -addext "subjectAltName=DNS:$DOMAIN" \
            -keyout "$CERT_DIR/privkey.pem" -out "$CERT_DIR/fullchain.pem" 2>/dev/null
        chown root:101 "$CERT_DIR"/{fullchain,privkey}.pem
        chmod 0640 "$CERT_DIR"/{fullchain,privkey}.pem
    fi
fi

log "Building and starting CloudForge (about 10 minutes the first time)"
buildkit="$(env_get CLOUDFORGE_BUILDKIT_IMAGE)"
docker pull -q "${buildkit:-moby/buildkit:v0.24.0-rootless}"
if [ "$(env_get CLOUDFORGE_PAKETO_ENABLED)" = true ]; then
    docker build -q -t cloudforge-paketo:local \
        -f "$REPO_ROOT/deploy/aws/Dockerfile.paketo" "$REPO_ROOT/deploy/aws"
fi
compose build
wait_until_idle
compose up -d

log "Scheduling a nightly backup"
cat > /etc/systemd/system/cloudforge-backup.service <<UNIT
[Unit]
Description=Back up CloudForge
After=docker.service

[Service]
Type=oneshot
ExecStart=/bin/bash $REPO_ROOT/scripts/aws/backup.sh
UNIT
cat > /etc/systemd/system/cloudforge-backup.timer <<'UNIT'
[Unit]
Description=Back up CloudForge every night

[Timer]
OnCalendar=*-*-* 02:20:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now cloudforge-backup.timer

log "Setting up automatic updates"
cat > /etc/systemd/system/cloudforge-update.service <<UNIT
[Unit]
Description=Update CloudForge to the released version
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/bin/bash $REPO_ROOT/scripts/aws/update.sh --released
UNIT
cat > /etc/systemd/system/cloudforge-update.timer <<'UNIT'
[Unit]
Description=Catch up on CloudForge updates after the server starts

[Timer]
OnBootSec=60

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable cloudforge-update.timer

log "Checking the running site"
wait_until_healthy
if ! compose exec -T api python -c \
    'import boto3; print("AWS account:", boto3.client("sts", region_name="us-east-1").get_caller_identity()["Account"])' 2>/dev/null; then
    warn "the API has no AWS credentials. Attach an instance profile and set IMDSv2 with hop limit 2."
fi

cat <<DONE

CloudForge is running at https://$DOMAIN

Create the first operator account:
  sudo docker compose -f $COMPOSE_FILE exec api python -m cloudforge.cli.admin \\
    create-admin --username admin --db-path /var/lib/cloudforge/data/cloudforge.db
DONE
