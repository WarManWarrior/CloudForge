# Modular IaC and Helm Bundle

Sprint 11E adds an additive Terraform + Helm + GitHub Actions OIDC CD bundle to
Stage 2. The existing flat Kubernetes manifests remain the compatibility
contract.

## What is generated

- `infra/modules/{network,edge,compute,data,observability}/`
- `infra/environments/{dev,staging,prod}/`
- `deploy/helm/<app>/` with deployment, service, ingress, networkpolicy,
  external-secret, autoscaler, and conditional PDB/HPA templates
- `.github/workflows/cd.yml`
- `validation/iac-validation.json` summary

## Honest validation

11E is static validation only:

```bash
terraform fmt -check -recursive infra
terraform -chdir=infra/environments/dev init -backend=false -input=false
terraform -chdir=infra/environments/dev validate
tflint --init --chdir=infra
checkov -d infra --framework terraform --compact
helm lint deploy/helm/<app> -f deploy/helm/<app>/values-dev.yaml
helm template deploy/helm/<app> -f deploy/helm/<app>/values-prod.yaml | \
  kubeconform -strict -summary -skip ExternalSecret,ClusterSecretStore
```

`-skip ExternalSecret,ClusterSecretStore` only skips the External Secrets
Operator CRDs; core Kubernetes resources remain strictly validated.

The `terraform_fmt` validator runs `terraform fmt -recursive` on a temporary
copy before `terraform fmt -check`, so generated files are verified to be
idempotently formatted without mutating the workspace.

No AWS resources are provisioned by default CI, and no live 1M-RPS claim is
made from 11E artifacts.

## Data services

Toggles default off and are enabled only from `OnboardingProfile.backing_services`:

| Service | Engine | Port |
|---|---|---|
| Redis | `redis` | 6379 |
| Redis-compatible | `valkey` | 6380 |
| PostgreSQL | RDS | 5432 |
| MongoDB-compatible | DocumentDB | 27017 |

## Checkov policy

No blanket suppression. Core security checks (encryption, private subnets, no
public data stores, WAF, TLS, EKS logging, VPC Flow Logs, scoped IAM) are
satisfied in the templates. `infra/checkov.yaml` contains a narrow, documented
exception list only for checks that require a pre-existing external resource or
are a known false positive:

- Karpenter account-wide EC2 discovery (`CKV_AWS_288`, `CKV_AWS_290`,
  `CKV_AWS_355`);
- CloudFront origin failover / global geo access (`CKV_AWS_310`,
  `CKV_AWS_374`);
- static AZ zone-id pinning (`CKV_AWS_394`);
- CloudFront/S3 log-bucket false positive (`CKV2_AWS_46`);
- WAF Log4j AMR parser false positive (`CKV2_AWS_47`, `CKV2_AWS_76`);
- S3 log-archive access logging, notifications, and cross-region replication
  (`CKV_AWS_18`, `CKV_AWS_144`, `CKV2_AWS_62`).

Every entry carries an inline reason in the generated `infra/checkov.yaml`.
No new skip should be added without a matching resource-level reason.

## Karpenter and state

Karpenter `NodePool`/`EC2NodeClass` are standalone YAML under
`infra/modules/compute/karpenter/`; no `kubernetes_manifest` resource is used, so
offline `terraform validate` works.

Each environment `backend.tf` is a commented S3 + DynamoDB placeholder. Set
`TF_STATE_BUCKET` and `TF_STATE_LOCK_TABLE` before the generated CD apply job.
