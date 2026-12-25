# CloudForge on a single EC2 host (Docker Compose)

Production topology: an unprivileged Nginx container serving the built SPA and
proxying same-origin `/api`, the API container (one Uvicorn worker by design),
the sandbox runner container, and a read-only `docker-socket-proxy` sidecar. The
API talks to AWS using the **EC2 instance profile** — there are no static access
keys anywhere. Use **IMDSv2 with hop limit 2** and an **encrypted EBS** volume.

## 1. EC2 instance profile

CloudForge calls `sts:AssumeRole` into customer accounts, so the instance role
needs exactly that permission:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": "sts:AssumeRole",
    "Resource": "arn:aws:iam::*:role/CloudForgeDeployerRole"
  }]
}
```

1. Create the policy above and attach it to a role (for example
   `CloudForgeHostRole`).
2. Attach that role to the EC2 instance as its **instance profile**.
3. Do not create `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` entries in `.env`.
4. Set instance metadata to **IMDSv2 required, hop limit 2** so the API container
   can reach metadata for host-account detection and `sts:AssumeRole`; the host
   `DOCKER-USER` guard still blocks metadata from untrusted build containers.
5. Launch the instance with an **encrypted EBS** volume so the SQLite DB and
   `cloudforge-deployments` Terraform state are encrypted at rest.

With the instance profile in place, `GET /api/aws/onboarding` auto-detects the
host account through `sts:GetCallerIdentity`, pre-fills
`param_CloudForgeAccountId`, and returns `account_id_auto_detected: true` so
end-users never type an account ID. If the API has no AWS credentials (local
development), the studio falls back to the manual 12-digit input.

## 2. Host the CloudFormation template in S3

CloudFormation only accepts template URLs hosted on S3 in the stack's region.
CloudForge enforces this: only HTTPS S3 URLs
(`https://<bucket>.s3.<region>.amazonaws.com/...` or path-style
`https://s3.<region>.amazonaws.com/<bucket>/...`) generate a Quick-Create link.
A non-S3 value disables the link and fails production startup validation.

```bash
aws s3 mb s3://cloudforge-templates --region ap-south-1
aws s3 cp deploy/aws/cloudforge-byo-aws-role.yaml \
  s3://cloudforge-templates/cloudforge-byo-aws-role.yaml --region ap-south-1 \
  --acl public-read
```

Set the matching public HTTPS URL in `.env`:

```bash
CLOUDFORGE_CFN_TEMPLATE_URL=https://cloudforge-templates.s3.ap-south-1.amazonaws.com/cloudforge-byo-aws-role.yaml
```

Accounts connected before the `EcsActionsWithoutResourceScope` statement was
added need it too: Terraform is denied `ecs:DescribeTaskDefinition` without it.
Upload the new template, then choose **Update** on the existing CloudFormation
stack and replace its template. The role ARN and external ID stay the same.

## 3. Configure `.env`, start the stack, terminate TLS

```bash
cp deploy/aws/.env.example deploy/aws/.env
# edit deploy/aws/.env — replace every placeholder
docker compose -f deploy/aws/docker-compose.aws.yml up -d --build
```

Required values (the compose file fails closed if they are missing or empty):
`CLOUDFORGE_DOMAIN`, `CLOUDFORGE_CERT_DIR`, `CLOUDFORGE_JWT_SECRET`,
`CLOUDFORGE_RUNNER_TOKEN`, `CLOUDFORGE_CFN_TEMPLATE_URL`.

TLS: the bundled Nginx serves `:443` with `/etc/nginx/certs/fullchain.pem` and
`privkey.pem` (Let's Encrypt via certbot into `CLOUDFORGE_CERT_DIR`), and
redirects HTTP to HTTPS. The API sees `X-Forwarded-Proto` from `$scheme`, or
`https` when a trusted front proxy (ALB/Cloudflare Tunnel) supplies it, so
`CLOUDFORGE_COOKIE_SECURE=true` behaves correctly in both layouts. If you
terminate TLS on an ALB, forward `X-Forwarded-Proto: https` to this container
and keep the origin reachable only from the load balancer. Before a custom
domain exists, an Elastic IP plus `<eip-dashes>.sslip.io` and Let's Encrypt also
works. Nginx reads the hostname from `CLOUDFORGE_DOMAIN` at container start.

The runner defaults to `CLOUDFORGE_RUNNER_MODE=real`. Stage 2 validation uses
the pinned Hadolint, Kubeconform, Terraform, TFLint, Checkov, and Helm binaries
and their cache/temp paths live on the exec-capable `cloudforge-workspaces`
volume. Stage 3a builds the workload image with rootless BuildKit, runs the
target on the internal `cloudforge-sandbox-isolated` network, reads cgroup v2
CPU/memory stats through the Docker Engine stats API (`/containers/{id}/stats`),
and runs k6 in-process inside the runner container. The socket proxy keeps
`EXEC: "0"`; `NETWORKS: "1"` is needed only to verify/create the internal
profiling network.

Example certificate setup with Certbot standalone:

```bash
sudo certbot certonly --standalone --cert-name cloudforge -d <your-domain>
sudo install -d -o root -g 101 -m 0750 /etc/cloudforge/certs
sudo install -o root -g 101 -m 0640 \
  /etc/letsencrypt/live/cloudforge/fullchain.pem \
  /etc/cloudforge/certs/fullchain.pem
sudo install -o root -g 101 -m 0640 \
  /etc/letsencrypt/live/cloudforge/privkey.pem \
  /etc/cloudforge/certs/privkey.pem
```

Configure a renewal hook that re-applies owner/group/mode `root:101 0640` and
restarts only Nginx. Set `CLOUDFORGE_CERT_DIR=/etc/cloudforge/certs`.

Persistence and hardening are already wired:

| Volume | Container path | Contents |
|---|---|---|
| `cloudforge-data` | `/var/lib/cloudforge/data` | SQLite DB (`cloudforge.db`, WAL) |
| `cloudforge-deployments` | `/var/lib/cloudforge/deployments` | Terraform state + workspaces |
| `cloudforge-workspaces` | `/var/lib/cloudforge/workspaces` | cloned/build workspaces |
| `cloudforge-artifacts` | `/var/lib/cloudforge/artifacts` | runner artifacts |
| `cloudforge-k6` | `/var/lib/cloudforge/k6` | sibling k6 scripts/summaries |

All services run with `cap_drop: [ALL]`, `no-new-privileges`, read-only root
filesystems (tmpfs for caches), JSON log rotation (10 MB × 3), and only Nginx
publishes ports. The API sits on an internal service network and a separate
egress network; it is never bound to a host port. Uvicorn stays at one worker so
SQLite WAL writes and the in-process `EcsAutoscalerManager` are never duplicated.

Networks: `cloudforge-edge` (Nginx published ports only), `cloudforge` (internal
service network), `cloudforge-egress` (STS/ECR/CloudWatch), and
`cloudforge-build` (ephemeral rootless builders; the API never joins it).

Live deploys run `docker build`/`docker push` from the API container through a
restricted `docker-socket-proxy` sidecar (`CONTAINERS`, `IMAGES`, `BUILD`,
`POST`, `INFO` only, socket mounted read-only) on the internal network; the API
never gets the host Docker socket or root. The runner uses the same proxy
endpoint (`DOCKER_HOST=tcp://docker-socket-proxy:2375`) and the sandbox guard
accepts it only because `CLOUDFORGE_APPROVED_DOCKER_HOST` names that exact
value; no service mounts `/var/run/docker.sock`. Nginx re-resolves the `api`
service through Docker DNS every 10 s, so recreating the API container does not
require restarting the web tier.

## 4. Seed the first operator admin

```bash
docker compose -f deploy/aws/docker-compose.aws.yml exec api \
  python -m cloudforge.cli.admin create-admin \
  --username admin --db-path /var/lib/cloudforge/data/cloudforge.db
```

Then sign in at `https://<CLOUDFORGE_DOMAIN>/admin/login`. Operator accounts
cannot self-register.

## 5. Backups

SQLite (consistent snapshot via the Python backup API):

```bash
docker compose -f deploy/aws/docker-compose.aws.yml exec api python -c \
  "import sqlite3; s=sqlite3.connect('/var/lib/cloudforge/data/cloudforge.db'); d=sqlite3.connect('/tmp/cloudforge-backup.db'); s.backup(d); d.close(); s.close()"
docker compose -f deploy/aws/docker-compose.aws.yml cp \
  api:/tmp/cloudforge-backup.db ./cloudforge-backup.db
```

Terraform state (the deployment volume):

```bash
docker run --rm \
  -v "$(docker volume ls -q | grep cloudforge-deployments)":/data:ro \
  -v "$PWD":/backup alpine \
  tar czf /backup/cloudforge-deployments.tgz -C /data .
```

Restore by stopping the stack, extracting the archives back into the volumes,
and running compose up again. Treat the Terraform state archive as sensitive: it
can contain deployment environment values.

## Verification

```bash
docker compose -f deploy/aws/docker-compose.aws.yml config >/dev/null
curl -fsS https://<CLOUDFORGE_DOMAIN>/health
```

The API image verifies the pinned Terraform archive with SHA256 at build time
and ships the AWS CLI v2 (`aws ecr get-login-password`) and Docker CLI used by
live deploys.
