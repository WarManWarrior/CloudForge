# CloudForge on AWS EC2 â€” Console Walkthrough

This runbook deploys the Sprint 9 API, isolated runner, and Sprint 10 static
React dashboard on one Ubuntu 24.04 EC2 instance. Nginx serves the Vite bundle
and is the only public container. The API and runner have no published host
ports; no application container mounts the host Docker socket, and both reach
Docker through the read-only `docker-socket-proxy`. SQLite is mounted writable
only by the API.

> **Scope and evidence:** this deployment does not turn Gate C's
> `calibrated_simulation` / `simulated_samples` bundle into live-cluster evidence.
> Gate A remains a valid statistical FAIL with the Q-13 CPU/memory fallback
> active. Gate B's local k3d evidence remains separately labeled.

## 1. Launch the EC2 instance in the AWS Console

1. In **EC2 â†’ Instances â†’ Launch instances**, choose Ubuntu Server 24.04 LTS.
2. Start with a **`t3.medium` (2 vCPU / 4 GiB)** for the API, Nginx, and
   simulation runner; real sandbox calibration benefits from additional memory
   and CPU.
3. In **Key pair**, do not create a publicly usable SSH workflow. Use Systems
   Manager Session Manager for administration.
4. In **Network settings â†’ Security group**, allow inbound:
   - TCP 80 from `0.0.0.0/0` (HTTP redirect / ACME challenge).
   - TCP 443 from `0.0.0.0/0` (HTTPS).
   - Do not add public SSH (TCP 22). Use SSM.
5. In **Configure storage**, enable EBS encryption. Use an encrypted EBS volume
   large enough for Docker images, working repositories, artifacts, and the
   SQLite database; monitor free space.
6. Attach an IAM instance profile with:
   - `AmazonSSMManagedInstanceCore`.
   - Only the CloudWatch permissions required by the deployment.
   - Optional, least-privilege Bedrock `InvokeModel` access for the selected
     model and region. Do not configure long-lived AWS access keys.
7. Launch the instance. Allocate/associate an Elastic IP if a stable address is
   needed. In **Route 53** or your DNS provider, point the deployment hostname
   to this instance.

## 2. Connect with Session Manager and install Docker

Open **EC2 â†’ Instances â†’ Connect â†’ Session Manager**. Install Docker Engine,
Compose, Git, and Certbot using the current Ubuntu 24.04 packages or their
official vendor instructions. Confirm:

```bash
docker version
docker compose version
git --version
```

Find the Docker socket group ID:

```bash
stat -c '%g' /var/run/docker.sock
```

The `docker-socket-proxy` sidecar is the only container with the Docker socket,
and it mounts the socket read-only. Record the returned numeric GID for
`DOCKER_GID`; the runner reaches the daemon through
`DOCKER_HOST=tcp://docker-socket-proxy:2375`. Do not expose the Docker TCP API.

## 3. Check out CloudForge and prepare environment secrets

Clone the approved CloudForge release/branch on the instance, then enter the
repository root. Create the deployment environment file:

```bash
cp deploy/aws/.env.example deploy/aws/.env
chmod 600 deploy/aws/.env
```

Edit `deploy/aws/.env` with a secure editor. Set:

- `CLOUDFORGE_ENV=production`
- `CLOUDFORGE_SERVICE_ROLE=api`
- `CLOUDFORGE_DEBUG=false`
- `CLOUDFORGE_JWT_SECRET` to a new random value (at least 32 bytes; generate a
  unique value per deployment).
- `CLOUDFORGE_RUNNER_TOKEN` to a separate random value (at least 32 bytes).
- `CF_ADMISSION_TOKEN` to a separate random value if the Gate B workload is
  used in this environment.
- `CLOUDFORGE_CORS_ORIGINS` to the exact `https://<your-domain>` origin.
- `CLOUDFORGE_DOMAIN` to the bare DNS hostname (no scheme).
- `CLOUDFORGE_CERT_DIR=/etc/cloudforge/certs`.
- `CLOUDFORGE_CFN_TEMPLATE_URL` to the public **S3** template object URL
  (`https://<bucket>.s3.<region>.amazonaws.com/...`); non-S3 URLs fail
  production startup.
- `CLOUDFORGE_AWS_VERIFY_MODE=live` and `CLOUDFORGE_DEPLOY_MODE=live`.
- `CLOUDFORGE_ECS_AUTOSCALER_ENABLED=true`,
  `CLOUDFORGE_ECS_AUTOSCALER_INTERVAL_SEC=60`.
- `CLOUDFORGE_RUNNER_MODE=simulation` while the socket proxy enforces
  `EXEC: "0"`; real profiling needs the profiler refactor.
- `CLOUDFORGE_ENABLE_RESEARCH_UI=true`.
- `CLOUDFORGE_BENCHMARK_ROOT=/opt/cloudforge/benchmarks`.
- `CLOUDFORGE_API_INTERNAL_URL=http://api:8000`.
- `CLOUDFORGE_CHAT_PROVIDER=gemini` and `GEMINI_API_KEY` **or**
  `CLOUDFORGE_CHAT_PROVIDER=bedrock` with the EC2 IAM role and `AWS_REGION`.
- `DOCKER_GID` to the socket GID found above (used by the socket proxy only) and
  `NGINX_CERT_GID=101`.

Generate secrets on the instance; never paste or commit them:

```bash
openssl rand -base64 48
```

Run the command separately for the JWT, runner, and admission tokens. Do not
put PATs or AWS access keys in this file. `deploy/aws/.env.example` contains
placeholders only. The runner receives only its runtime configuration and
shared runner token; it does not receive the JWT or Gemini secret.

## 4. Issue HTTPS certificates

The Nginx server blocks are rendered from
`deploy/aws/default.conf.template` at container startup. Set
`CLOUDFORGE_DOMAIN` to the DNS hostname from Step 1 in `deploy/aws/.env`
(for example `CLOUDFORGE_DOMAIN=app.example.com`). The Compose service uses
`NGINX_ENVSUBST_FILTER=^CLOUDFORGE_DOMAIN$` so Nginx variables such as `$host`,
`$remote_addr`, and `$proxy_add_x_forwarded_for` are never substituted.
`CLOUDFORGE_CORS_ORIGINS` must be the matching `https://<domain>` origin.

The unprivileged Nginx container exposes a loopback-only health endpoint at
`127.0.0.1:8081/nginx-health`; Compose uses it for the service healthcheck. It
is not published publicly and does not proxy through the API.

Edge rate limits are IP-level and intentionally looser than the per-user
control-plane buckets (PR `6/min` burst `3`, simulation `10/min` burst `3`,
run polling `120/min` burst `30`, admin `60/min` burst `20`, shared `60s`
window): PR `10r/m`, simulation `20r/m`, run polling `3r/s`, admin `1r/s`.
The matching `CLOUDFORGE_*_RATE_LIMIT`/`_BURST` values in `deploy/aws/.env`
are the per-user control-plane defaults; keep the edge ceilings looser than
those.

Recommended certificate path: Certbot on the EC2 host with standalone HTTP
validation. Issue a certificate before starting Compose:

```bash
sudo certbot certonly --standalone --cert-name cloudforge \
  -d <your-domain>
```

The Compose file mounts the host certificate directory read-only into Nginx.
Prepare files readable by the Nginx unprivileged container's certificate group
while keeping the private key non-world-readable:

```bash
sudo install -d -o root -g 101 -m 0750 /etc/cloudforge/certs
sudo install -o root -g 101 -m 0640 \
  /etc/letsencrypt/live/cloudforge/fullchain.pem \
  /etc/cloudforge/certs/fullchain.pem
sudo install -o root -g 101 -m 0640 \
  /etc/letsencrypt/live/cloudforge/privkey.pem \
  /etc/cloudforge/certs/privkey.pem
```

Verify the Nginx image's unprivileged UID/GID if changing its image tag. For
renewals, configure a Certbot deploy hook to copy renewed files with the same
owner/group/mode and restart only the Nginx service. Test the renewal hook
before relying on it.

Caddy is an alternative TLS terminator, but do not run Caddy and Nginx as
competing public TLS listeners. If choosing Caddy, reconfigure Compose so
Caddy alone publishes 80/443 and forwards to the internal Nginx service.

## 5. Build and start

From the repository root:

```bash
docker compose \
  --env-file deploy/aws/.env \
  -f deploy/aws/docker-compose.aws.yml \
  build

docker compose \
  --env-file deploy/aws/.env \
  -f deploy/aws/docker-compose.aws.yml \
  up -d
```

The `init-permissions` one-shot service prepares named volumes. The API mounts
the SQLite volume and owns database writes. The runner mounts only the shared
workspace, the k6 volume, and read-only Gate evidence; it never mounts the DB or
the host Docker socket. Inspect service health and recent logs without dumping
environment variables:

```bash
docker compose --env-file deploy/aws/.env \
  -f deploy/aws/docker-compose.aws.yml ps
docker compose --env-file deploy/aws/.env \
  -f deploy/aws/docker-compose.aws.yml logs --tail=80 api runner nginx
```

## 5.1 Harden instance metadata and the untrusted build sandbox

Untrusted repository builds are executed only inside an ephemeral rootless
BuildKit container. Two independent controls keep build containers away from the
EC2 instance role and the host:

```bash
# IMDSv2 only, hop limit 2 (Console: EC2 -> Actions -> Modify instance metadata options)
aws ec2 modify-instance-metadata-options \
  --instance-id <instance-id> \
  --http-tokens required \
  --http-put-response-hop-limit 2 \
  --http-endpoint enabled

aws ec2 describe-instance-metadata-options \
  --instance-id <instance-id> \
  --query 'InstanceMetadataOptions.{HttpTokens,HttpPutResponseHopLimit,HttpEndpoint}'
# expected: required, 2, enabled

# Deny metadata/link-local destinations for every Docker-forwarded packet.
sudo sh ./scripts/aws/docker-user-guard.sh apply
sudo sh ./scripts/aws/docker-user-guard.sh check
sudo netfilter-persistent save
```

Hop limit 2 is required so the API container can reach instance metadata for
host-account auto-detection and `sts:AssumeRole`. The `DOCKER-USER` guard drops
IMDS and link-local traffic for every Docker-forwarded packet, so untrusted build
containers still cannot reach it.

The runner writes rollout/build output under the shared workspace volume and
uses the `cloudforge-k6` named volume for sibling k6 scripts and summaries; it
never bind-mounts its container `/tmp`. Only `runner` and ephemeral builders are
attached to `cloudforge-build`; the builder never joins the application network.

Run the preflight after rebuilding images:

```bash
sudo sh ./scripts/aws/check-build-sandbox.sh
```

The detailed runbook, residual risks, and escape-test procedure are in
`docs/AWS_BUILD_SANDBOX.md`.

**Modular IaC/Helm (Sprint 11E).** Generated Terraform, Helm, and the OIDC CD
workflow are additive to the flat manifests and are statically validated only.
See `docs/MODULAR_IAC_AND_HELM.md` for the bundle layout, data-service toggles,
state-backend placeholders, and the narrow Checkov exception list.

**Research UI toggle.** Production Compose sets
`CLOUDFORGE_ENABLE_RESEARCH_UI=true`, so the Route Intelligence/Evidence views
and research endpoints are available. Setting it to `false` returns `404` for
those endpoints, hides the Evidence route, and stops the Guide emitting
`/evidence` links. Development/test default to `true`.

## 6. Bootstrap the first administrator

There is no default admin and no password environment variable. Create the
account interactively; the CLI prompts twice using `getpass`:

```bash
docker compose --env-file deploy/aws/.env \
  -f deploy/aws/docker-compose.aws.yml exec api \
  python -m cloudforge.cli.admin create-admin --username <admin-name>
```

Use a unique password meeting the Argon2id password policy. The database stores
only the encoded Argon2id hash.

## 7. Smoke-test the deployment

1. Open `https://<your-domain>` and confirm the static dashboard loads.
2. Inspect response headers in browser developer tools:
   - `Content-Security-Policy` has `script-src 'self'`, self-only stylesheets,
     and no inline-script or `unsafe-eval` allowance.
   - `style-src-attr 'unsafe-inline'` is the narrow exception for Recharts' SVG
     layout/tooltips; no inline script is permitted.
   - `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`,
     `Permissions-Policy`, and HSTS are present.
3. Register/login; verify refresh, logout, CSRF failures, and Admin visibility.
4. Onboard the built-in FastAPI and Express benchmarks, then a supported public
   GitHub backend. Confirm monorepo selection and unsupported-stack notices.
5. Start a pipeline. Confirm stage SSE updates and reconnect/polling fallback.
6. Inspect route/calibration data and the NetworkPolicy warning. By default,
   external egress is denied except explicit namespace/DNS rules; configure only
   reviewed CIDR/port rules required by the workload.
7. Verify artifact validator badges say `skipped` when validators did not run,
   and that Phase 2 provenance is visible.
8. Inspect Gate A/B/C evidence. Gate C must remain labeled
   `calibrated_simulation` / `simulated_samples`.
9. Run the Holt simulator and confirm every series includes those simulation
   labels.
10. Create a test PR with a least-privilege user PAT. Confirm the modal clears
    the PAT after submission and the value is absent from browser storage,
    URLs, logs, database, and responses.
11. Confirm normal users receive 403/404 for admin or foreign-owner objects.
12. Confirm the project/artifact views show the detected support tier and backing
    services. Tier 3/Phase 1-only runs and `phase1_fallback` runs must not show
    calibrated values; inspect the redacted `startup-diagnostic.txt` for a fallback.
    While Gate Aâ€™s Q-13 fallback is active, do not describe Tier 1 as better
    calibrated than Tier 2; its edge is static route discovery and zero-hop telemetry.

## 8. Backups, updates, and operations

- Keep encrypted EBS snapshots and test restoring them. Use SQLite's backup API
  or briefly stop the API before filesystem-level database copies; include the
  generated-artifacts volume in the backup plan.
- Keep GitHub PATs transient and rotate JWT/runner/Gemini secrets using a
  controlled maintenance window. Restart API/runner after secret rotation.
- Apply updates by pulling an approved release, rebuilding images, and using
  `docker compose up -d`; retain the previous image tags and an EBS snapshot for
  rollback.
- Never publish API or runner ports. Recheck the Security Group after changes;
  public ingress remains 80/443 only, with administration through SSM.
- Inspect health, logs, disk, and memory regularly. Logs must not contain
  cookies, JWTs, PATs, AWS credentials, or request bodies containing secrets.
