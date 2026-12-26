"""Generated GitHub Actions OIDC CD workflow."""

from __future__ import annotations

from cloudforge.contracts.models import CompilerConfig

# The lock table is optional; everything else identifies the target account.
_BACKEND_INIT = """\
          args=(-backend-config="bucket=${TF_STATE_BUCKET}" -backend-config="region=${AWS_REGION}")
          if [ -n "${TF_STATE_LOCK_TABLE}" ]; then args+=(-backend-config="dynamodb_table=${TF_STATE_LOCK_TABLE}"); fi
          terraform -chdir="${TF_WORKING_DIR}" init -reconfigure -input=false "${args[@]}\""""


def render_cd_workflow(config: CompilerConfig, chart_path: str) -> str:
    branch = config.github_branch or "main"
    init = _BACKEND_INIT
    return f"""name: CloudForge CD

on:
  pull_request:
    branches: ["{branch}"]
  # Creating infrastructure costs money, so it is only ever started by hand.
  workflow_dispatch:

permissions:
  id-token: write
  contents: read
  pull-requests: read

concurrency:
  group: cloudforge-${{{{ github.ref }}}}
  cancel-in-progress: false

env:
  AWS_REGION: ${{{{ vars.AWS_REGION }}}}
  TF_STATE_BUCKET: ${{{{ vars.TF_STATE_BUCKET }}}}
  TF_STATE_LOCK_TABLE: ${{{{ vars.TF_STATE_LOCK_TABLE }}}}
  TF_WORKING_DIR: infra/environments/{config.environment}

jobs:
  plan:
    if: github.event_name == 'pull_request'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: hashicorp/setup-terraform@v4
        with:
          terraform_version: "1.9.8"
      - uses: terraform-linters/setup-tflint@v6
        with:
          tflint_version: "v0.53.0"
      - uses: bridgecrewio/checkov-action@v12
        with:
          directory: infra
          framework: terraform
          quiet: true
          config_file: infra/checkov.yaml
      - run: terraform fmt -check -recursive infra
      - run: terraform -chdir="${{TF_WORKING_DIR}}" init -input=false -backend=false
      - run: terraform -chdir="${{TF_WORKING_DIR}}" validate
      - run: tflint --init --config "$PWD/infra/tflint.hcl"
        env:
          GITHUB_TOKEN: ${{{{ github.token }}}}
      - run: tflint --recursive --chdir=infra --config "$PWD/infra/tflint.hcl"
      - run: helm lint {chart_path} -f {chart_path}/values-dev.yaml
      - name: Explain a skipped plan
        if: vars.AWS_ROLE_ARN == '' || vars.TF_STATE_BUCKET == ''
        run: echo "::notice::Static checks only. Set the AWS_ROLE_ARN, AWS_REGION and TF_STATE_BUCKET repository variables to add a Terraform plan."
      - name: Configure AWS credentials (OIDC)
        if: vars.AWS_ROLE_ARN != '' && vars.TF_STATE_BUCKET != ''
        uses: aws-actions/configure-aws-credentials@v6
        with:
          role-to-assume: ${{{{ vars.AWS_ROLE_ARN }}}}
          aws-region: ${{{{ env.AWS_REGION }}}}
      - name: Plan
        if: vars.AWS_ROLE_ARN != '' && vars.TF_STATE_BUCKET != ''
        run: |
{init}
          terraform -chdir="${{TF_WORKING_DIR}}" plan -input=false -no-color

  apply:
    if: github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/{branch}'
    runs-on: ubuntu-latest
    environment: production
    steps:
      - uses: actions/checkout@v7
      - uses: hashicorp/setup-terraform@v4
        with:
          terraform_version: "1.9.8"
      - name: Configure AWS credentials (OIDC)
        uses: aws-actions/configure-aws-credentials@v6
        with:
          role-to-assume: ${{{{ vars.AWS_ROLE_ARN }}}}
          aws-region: ${{{{ env.AWS_REGION }}}}
      - run: |
{init}
      - run: terraform -chdir="${{TF_WORKING_DIR}}" apply -input=false -auto-approve
      - uses: azure/setup-helm@v5
      - run: |
          aws eks update-kubeconfig --name cloudforge-{config.environment} --region "${{AWS_REGION}}"
          helm upgrade --install {_chart_name(chart_path)} {chart_path} \\
            --namespace default --create-namespace \\
            --values {chart_path}/values-prod.yaml --atomic --wait --timeout 10m
"""


def _chart_name(chart_path: str) -> str:
    return chart_path.rstrip("/").split("/")[-1]


__all__ = ["render_cd_workflow"]
