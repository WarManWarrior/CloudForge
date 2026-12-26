# CloudForge on a single EC2 host (Docker Compose)

Production topology: an unprivileged Nginx container serving the built SPA and
proxying same-origin `/api`, the API container (one Uvicorn worker by design),
the sandbox runner container, and a read-only `docker-socket-proxy` sidecar. The
API talks to AWS using the **EC2 instance profile**, so there are no static
access keys anywhere.

Nothing in the repository is tied to one AWS account. Everything specific to a
host lives in `deploy/aws/.env` and the Docker volumes, and the scripts below
create, save and restore both.

## Set up a new host

Sign in to the AWS account that will run CloudForge, open **CloudShell** in the
region you want, and run:

```bash
git clone https://github.com/WarManWarrior/CloudForge.git && cd CloudForge
./scripts/aws/launch-host.sh
```

It deploys [`host.yaml`](host.yaml): a small network, one Ubuntu 24.04 server
with an encrypted disk and a fixed IP address, the permissions CloudForge needs,
a public bucket for the customer role template, and a private bucket for
backups. The server then runs [`bootstrap.sh`](../../scripts/aws/bootstrap.sh),
which generates the secrets, gets a TLS certificate and starts the stack. It
takes about 20 minutes, and the server, disk and IP address cost money for as
long as they exist.

With no options the address is `https://<ip-with-dashes>.sslip.io`. To change
the defaults, pass parameters from `host.yaml`:

```bash
./scripts/aws/launch-host.sh DomainName=forge.example.com InstanceType=t3.xlarge
```

A custom domain needs an A record for the printed `PublicIp`. Until it exists
the server uses a temporary self-signed certificate; run `bootstrap.sh` again
afterwards to get a real one.

`m7i-flex.large` is the default because it has the 8 GiB of memory the build
sandbox needs and is available on the AWS Free Plan. On a paid account,
`t3.large` also works.

Open a terminal on the server with Session Manager, no SSH key needed, then
create the first operator account ([section 4](#4-seed-the-first-operator-admin)):

```bash
aws ssm start-session --target <InstanceId>
```

If the stack reports a failure, read `/var/log/cloudforge-bootstrap.log` on the
server, fix the cause, and run `sudo /opt/cloudforge/scripts/aws/bootstrap.sh`
again with the options shown in the log. It never replaces existing secrets.

**On a server you already have** (any provider, Ubuntu 24.04, x86_64, 8 GiB):
clone the repository and run the same script. Outside AWS, live deployments need
AWS credentials from another source, so use the instance profile where you can.

```bash
sudo ./scripts/aws/bootstrap.sh --domain forge.example.com --template-bucket <bucket>
```

## Update a host

```bash
sudo ./scripts/aws/update.sh
```

It backs up, pulls the newest code, rebuilds, and restarts. Don't update by
changing the CloudFormation stack: a new `ImageId` replaces the server.

### Update automatically from GitHub

[`deploy-aws.yml`](../../.github/workflows/deploy-aws.yml) does this for you
after every push to `main` that passes CI. If the server is stopped, it updates
itself about a minute after its next start. It waits up to 20 minutes for
running pipelines and deployments, and leaves the old version in place if they
have not finished. It does not roll back a version that builds but fails to
start; the workflow fails and the backup from just before it is kept.

GitHub gets no AWS keys. It signs in as a role that only the `main` branch of
your repository can use, and that role can only name a commit and start the
update. Anyone who can push to `main` can therefore change what the server runs.

Set it up once per host. The server needs the `AmazonSSMManagedInstanceCore`
policy, which `host.yaml` already attaches.

1. On the server, run `sudo ./scripts/aws/update.sh`.
2. In the server's AWS account and region, deploy
   [`github-deploy.yaml`](github-deploy.yaml):

   ```bash
   REPO=<owner>/<repository>
   SUBJECT=$(curl -fsS "https://api.github.com/repos/$REPO" | python3 -c 'import json,sys
   r = json.load(sys.stdin)
   print("repo:%s@%s/%s@%s:ref:refs/heads/main" % (r["owner"]["login"], r["owner"]["id"], r["name"], r["id"]))')
   aws cloudformation deploy --stack-name cloudforge-github-deploy \
     --template-file deploy/aws/github-deploy.yaml --capabilities CAPABILITY_IAM \
     --parameter-overrides InstanceId=<InstanceId> "GitHubSubject=$SUBJECT"
   ```

   Repositories created before 15 July 2026 use `repo:<owner>/<repository>:ref:refs/heads/main`
   unless they opted in to the new format. If the account already has a GitHub
   identity provider, add `CreateProvider=false`.
3. In the GitHub repository, open **Settings → Secrets and variables → Actions →
   Variables** and add `AWS_DEPLOY_ROLE_ARN` (the stack's `RoleArn` output) and
   `AWS_DEPLOY_REGION`. Until both exist, the workflow does nothing.

## Move to another AWS account or server

1. On the old host, make a backup and stop CloudForge, so two hosts never scale
   the same services:

   ```bash
   sudo ./scripts/aws/backup.sh
   docker compose -f deploy/aws/docker-compose.aws.yml stop
   ```

   A host too old to have `backup.sh` needs `git pull` first.
2. In the new account, set up a host as above.
3. Copy the archive from `/var/backups/cloudforge/` to the new host. It holds
   your secrets and Terraform state, so use `scp` or the new stack's private
   backup bucket, never a public link.
4. On the new host, load it:

   ```bash
   sudo ./scripts/aws/restore.sh /path/to/cloudforge-<time>.tar.gz
   # or: sudo ./scripts/aws/restore.sh s3://<BackupBucketName>/cloudforge-<time>.tar.gz
   ```

   Users, projects, runs, deployments and secrets move over. The new host keeps
   its own domain, certificate and buckets.
5. If the new host is in a different AWS account, every connected account still
   trusts the old one. `restore.sh` lists them. In each, open CloudFormation,
   update the CloudForge stack with its current template, and change
   `CloudForgeAccountId` to the new account. Keep the `ExternalId`. Then choose
   **Re-verify** on the AWS accounts page.
6. Check the new site, then delete the old host.

This moves CloudForge itself. Apps it deployed keep running in the AWS accounts
they were deployed to. If one of those is the account you are leaving, connect
the new account, deploy the project there, and destroy the old deployment before
the old account closes.

The rest of this document explains what the scripts do, for setting up by hand.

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
   can reach metadata for host-account detection and `sts:AssumeRole`. Then run
   `sudo sh scripts/aws/docker-user-guard.sh apply`: it blocks metadata from every
   container network except the API's own (`cloudforge-api-egress`).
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

Bucket names are unique across all of AWS, so choose your own. Allow public
reads of this one object with a bucket policy; new buckets have ACLs disabled.

```bash
BUCKET=<your-bucket> REGION=<your-region>
aws s3 mb "s3://$BUCKET" --region "$REGION"
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=false,RestrictPublicBuckets=false
aws s3api put-bucket-policy --bucket "$BUCKET" --policy "{\"Version\":\"2012-10-17\",\"Statement\":[{
  \"Effect\":\"Allow\",\"Principal\":\"*\",\"Action\":\"s3:GetObject\",
  \"Resource\":\"arn:aws:s3:::$BUCKET/cloudforge-byo-aws-role.yaml\"}]}"
aws s3 cp deploy/aws/cloudforge-byo-aws-role.yaml "s3://$BUCKET/" --region "$REGION"
```

Set the matching public HTTPS URL in `.env`:

```bash
CLOUDFORGE_CFN_TEMPLATE_URL=https://<your-bucket>.s3.<your-region>.amazonaws.com/cloudforge-byo-aws-role.yaml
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
service network), `cloudforge-api-egress` (the API's route to STS, ECR and
CloudWatch, and the only network that can reach instance metadata),
`cloudforge-egress` (the runner), and `cloudforge-build` (ephemeral rootless builders; the API never joins it).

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

`bootstrap.sh` schedules [`backup.sh`](../../scripts/aws/backup.sh) every night.
Each archive holds a consistent copy of the database, the Terraform state, the
generated artifacts and `.env`. The newest seven stay in
`/var/backups/cloudforge`; with `CLOUDFORGE_BACKUP_BUCKET` set, each one is also
uploaded, and the stack's bucket deletes them after a year. Archives contain
secrets and deployment environment values, so keep them private.

[`restore.sh`](../../scripts/aws/restore.sh) saves the host's current data before
it replaces anything.

## Verification

```bash
docker compose -f deploy/aws/docker-compose.aws.yml config >/dev/null
curl -fsS https://<CLOUDFORGE_DOMAIN>/health
```

The API image verifies the pinned Terraform archive with SHA256 at build time
and ships the AWS CLI v2 (`aws ecr get-login-password`) and Docker CLI used by
live deploys.
