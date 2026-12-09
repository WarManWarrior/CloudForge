# CloudForge on a single EC2 host (Docker Compose)

Production topology: an unprivileged Nginx container serving the built SPA and
proxying same-origin `/api`, the API container (one Uvicorn worker by design),
and the sandbox runner container. The API talks to AWS using the **EC2 instance
profile** — there are no static access keys anywhere.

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

With the instance profile in place, `GET /api/aws/onboarding` auto-detects the
host account through `sts:GetCallerIdentity`, pre-fills
`param_CloudForgeAccountId`, and returns `account_id_auto_detected: true` so
end-users never type an account ID. If the API has no AWS credentials (local
development), the studio falls back to the manual 12-digit input.

## 2. Host the CloudFormation template in S3

CloudFormation only accepts template URLs hosted on S3 in the stack's region.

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
and keep the origin reachable only from the load balancer.

Persistence and hardening are already wired:

| Volume | Container path | Contents |
|---|---|---|
| `cloudforge-data` | `/var/lib/cloudforge/data` | SQLite DB (`cloudforge.db`, WAL) |
| `cloudforge-deployments` | `/var/lib/cloudforge/deployments` | Terraform state + workspaces |
| `cloudforge-workspaces` | `/var/lib/cloudforge/workspaces` | cloned/build workspaces |
| `cloudforge-artifacts` | `/var/lib/cloudforge/artifacts` | runner artifacts |

All services run with `cap_drop: [ALL]`, `no-new-privileges`, read-only root
filesystems (tmpfs for caches), JSON log rotation (10 MB × 3), and only Nginx
publishes ports. The API sits on an internal service network and a separate
egress network; it is never bound to a host port. Uvicorn stays at one worker so
SQLite WAL writes and the in-process `EcsAutoscalerManager` are never duplicated.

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
