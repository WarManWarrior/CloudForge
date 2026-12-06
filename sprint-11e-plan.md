# Sprint 11E Plan — Modular Terraform + Helm + OIDC CD

**Status:** Approved; implementation in progress.
**Branch:** `feat/sprint-11e-modular-iac-helm` from `main` at `7c4a322` (Sprint 11C merge).
**Goal:** Add an additive Stage 2 bundle that emits modular Terraform, a Helm chart, and a GitHub Actions OIDC CD workflow wired to `OnboardingProfile`, adapter metadata, calibration bounds, and detected backing services.
**Non-goals:** Removing flat Kubernetes manifests, provisioning live AWS resources, claiming live 1M-RPS load, modifying Gate A–C evidence, or breaking the 11B research import boundary.

> **Confirmed decisions:** Terraform CLI primary with `CLOUDFORGE_TERRAFORM_BIN` fallback to `tofu`; bundle on by default for `full_pass`/`phase1_pass`/`phase1_fallback` with `iac_enabled`; PR body/manifest only (no branch/commit pushing); grouped Artifact Studio tree; zero blanket Checkov skips; Valkey when detected else Redis; commented S3+DynamoDB backend; EKS+IRSA+Karpenter in `compute/`; HPA/PDB only when `n_max > 1`; GitHub OIDC CD with `AWS_ROLE_ARN`, `AWS_REGION`, `TF_STATE_BUCKET`, `TF_STATE_LOCK_TABLE`; `iac` pytest marker excluded from default integration.
>
> **Adjustments applied:** kubeconform skips `ExternalSecret,ClusterSecretStore`; Karpenter `NodePool`/`EC2NodeClass` are standalone YAML (no `kubernetes_manifest`); security checks are satisfied in templates rather than suppressed; wheel smoke asserts nested `templates/iac/**/*.j2`; research-boundary test covers `compiler/iac/`.

---

## 1. Bundle contract

New `src/cloudforge/compiler/iac/` package:

- `models.py` — `ValidationResult`, `IaCBundle`.
- `backing_services.py` — service → toggles/ports/engine.
- `terraform.py` — module and environment roots.
- `helm.py` — chart and values.
- `cd_workflow.py` — OIDC CD workflow.
- `validators.py` — Terraform/tflint/Checkov/Helm wrappers.
- `bundle.py` — orchestration and artifact flattening.

`CompiledArtifacts` gains `terraform_files`, `helm_files`, `cd_workflow`, `iac_validation`, `iac_summary`, `iac_enabled`, all defaulted so old artifacts remain loadable.

---

## 2. Terraform (`infra/`)

Modules: `network`, `edge`, `compute`, `data`, `observability`; environments `dev`, `staging`, `prod`.

- `network`: multi-AZ VPC, public/private/isolated-data subnets, NAT (single in dev), VPC Flow Logs.
- `edge`: CloudFront, WAFv2 managed OWASP rules + rate limiting, ACM TLS 1.3, multi-AZ ALB with CloudFront prefix-list ingress.
- `compute`: EKS, OIDC/IRSA, Karpenter IAM + Helm, standalone `NodePool`/`EC2NodeClass` YAML.
- `data`: opt-in ElastiCache Valkey/Redis, Multi-AZ RDS PostgreSQL, optional DocumentDB; private/isolated, encrypted, TLS.
- `observability`: CloudWatch alarms/dashboard stubs.
- Security defaults: no public compute/DB, encryption, no wildcard IAM, no `0.0.0.0/0` except edge, `required_version`/provider pins.
- Each environment has a commented S3+DynamoDB `backend.tf`.

---

## 3. Helm (`deploy/helm/<app>/`)

`Chart.yaml`, `values.yaml`, `values-dev.yaml`, `values-prod.yaml`, and templates for deployment, service, ingress, PDB/HPA (only `n_max > 1`), networkpolicy, external-secret, autoscaler, `_helpers.tpl`.

- Hardened or explicitly relaxed security context, `emptyDir` writable paths, dynamic probes, topology spread, calibration provenance.
- Data ports: Redis/Valkey `6379`/`6380`, Postgres `5432`, Mongo `27017`.
- External Secrets Operator references AWS Secrets Manager; no raw values.
- Fallback/Tier 3: `calibration.available=false`, null calibrated values, explicit `not_measured` annotation.

---

## 4. CD workflow

Generated `.github/workflows/cd.yml`:

- `id-token: write`, `contents: read`, AWS role via GitHub OIDC, zero static keys.
- PR: `terraform fmt -check`, `validate`, `tflint`, `checkov`, `helm lint`, `terraform plan`.
- Merge: `terraform apply` + `helm upgrade --install --atomic --wait`.
- Variables: `AWS_ROLE_ARN`, `AWS_REGION`, `TF_STATE_BUCKET`, `TF_STATE_LOCK_TABLE`.

---

## 5. Validators, API, UI

- Structured `ValidationResult` wrappers; missing binaries → `unavailable`; `CLOUDFORGE_TERRAFORM_BIN` supports `terraform`/`tofu`.
- `helm template | kubeconform -strict -summary -skip ExternalSecret,ClusterSecretStore`.
- `RunnerArtifact`/`ArtifactOut` gain `path`; DB `artifacts.path` is used.
- `_execute_run` persists paths and passes backing services/cloud inputs.
- `create_pr` builds a structured PR body with file manifest, validation summary, calibration provenance (no git pushes).
- Artifact Studio groups `Infrastructure`, `Helm chart`, `Kubernetes (flat)`, `CI/CD`, `Validation`; flat tabs remain fallback.

---

## 6. Corpus and CI

- Corpus remains artifact-only; `iac_summary`/`iac_artifacts` added, counts unchanged (`11/11`, `blocked=1`, `fixture_12_executed=false`).
- Add `iac` marker; default non-Docker integration excludes it.
- Dedicated `iac-validator-integration` CI job installs pinned Terraform, tflint, Checkov, Helm, kubeconform and validates rendered bundles for Redis and Postgres fixtures (plus Spring).
- Wheel smoke asserts nested `compiler/templates/iac/**/*.j2`; research-boundary test includes `compiler/iac/`.

---

## 7. Verification

```bash
ruff check src tests
python -m pytest -m unit -q
python -m pytest -m unit -q --cov=cloudforge --cov-report=term-missing --cov-fail-under=75
python -m pytest -m "integration and not docker and not k3d and not node and not iac" -q
python -m cloudforge.cli.corpus --manifest tests/fixtures/repo_corpus/manifest.yaml \
  --out artifacts/sprint11c/corpus_report.json
python -m pytest -q tests/unit/test_research_boundary.py
python scripts/wheel_smoke.py
uv lock --check
python -m pip_audit -r <requirements> --progress-spinner off
bandit -r src -lll -q
python scripts/secret_scan.py
docker compose -f deploy/aws/docker-compose.aws.yml --env-file <temp-env> config -q
cd frontend && npm run typecheck && npm test -- --run && npm run build && npm audit --omit=dev --audit-level=high
```

New IaC gate:

```bash
CLOUDFORGE_IAC_REAL=1 python -m pytest -m "integration and iac" \
  tests/integration/test_iac_validators.py -q -s
terraform fmt -check -recursive <rendered>/infra
terraform -chdir=<rendered>/infra/environments/dev init -backend=false
terraform -chdir=<rendered>/infra/environments/dev validate
tflint --init --chdir=<rendered>/infra
checkov -d <rendered>/infra --framework terraform --compact
helm lint <rendered>/deploy/helm/<app> -f values-dev.yaml
helm template ... | kubeconform -strict -summary -skip ExternalSecret,ClusterSecretStore
```

---

## 8. Risks and rollback

| Risk | Mitigation |
|---|---|
| Generated IaC is valid but unsafe | Security defaults in templates, tflint/checkov, no apply in default CI. |
| Tool version drift | Pin CI versions; record tool versions in `iac_summary`. |
| Checkov false positives | Narrow inline skips only for pre-existing external resources; documented. |
| 25+ artifacts stress UI/DB | Use `artifact.path`, grouped tree, flat fallback. |
| Backward compatibility | Additive fields with defaults; flat manifests untouched; regression tests. |
| PR overpromises file commits | PR body/manifest only in 11E. |
| Calibration overclaim | `calibration.available=false`, null values, provenance annotations. |
| Data services enabled accidentally | Toggles default false; only detected services enable them. |

Rollback is a branch revert; flat Phase 1/2 behavior and Gate evidence are untouched. `iac_enabled=false` disables the new bundle.
