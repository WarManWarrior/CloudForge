"""Generated GitHub Actions OIDC CD workflow."""

from __future__ import annotations

from cloudforge.contracts.models import CompilerConfig


def render_cd_workflow(config: CompilerConfig, chart_path: str) -> str:
    branch = config.github_branch or "main"
    return f"""name: CloudForge CD

on:
  pull_request:
    branches: ["{branch}"]
  push:
    branches: ["{branch}"]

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
      - uses: actions/checkout@v4
      - uses: hashicorp/setup-terraform@v3
        with:
          terraform_version: "1.9.8"
      - uses: terraform-linters/setup-tflint@v4
      - uses: bridgecrewio/checkov-action@v12
        with:
          directory: infra
          framework: terraform
          quiet: true
      - name: Configure AWS credentials (OIDC)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{{{ vars.AWS_ROLE_ARN }}}}
          aws-region: ${{{{ env.AWS_REGION }}}}
      - run: terraform fmt -check -recursive infra
      - run: terraform -chdir="${{TF_WORKING_DIR}}" init -input=false -backend-config="bucket=${{TF_STATE_BUCKET}}" -backend-config="dynamodb_table=${{TF_STATE_LOCK_TABLE}}"
      - run: terraform -chdir="${{TF_WORKING_DIR}}" validate
      - run: tflint --init --chdir=infra
      - run: tflint --chdir=infra
      - run: terraform -chdir="${{TF_WORKING_DIR}}" plan -input=false -no-color
      - run: helm lint {chart_path} -f {chart_path}/values-dev.yaml

  apply:
    if: github.event_name == 'push' && github.ref == 'refs/heads/{branch}'
    runs-on: ubuntu-latest
    environment: production
    steps:
      - uses: actions/checkout@v4
      - uses: hashicorp/setup-terraform@v3
        with:
          terraform_version: "1.9.8"
      - name: Configure AWS credentials (OIDC)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{{{ vars.AWS_ROLE_ARN }}}}
          aws-region: ${{{{ env.AWS_REGION }}}}
      - run: terraform -chdir="${{TF_WORKING_DIR}}" init -input=false -backend-config="bucket=${{TF_STATE_BUCKET}}" -backend-config="dynamodb_table=${{TF_STATE_LOCK_TABLE}}"
      - run: terraform -chdir="${{TF_WORKING_DIR}}" apply -input=false -auto-approve
      - uses: azure/setup-helm@v4
      - run: |
          aws eks update-kubeconfig --name cloudforge-{config.environment} --region "${{AWS_REGION}}"
          helm upgrade --install {_chart_name(chart_path)} {chart_path} \\
            --namespace default --create-namespace \\
            --values {chart_path}/values-prod.yaml --atomic --wait --timeout 10m
"""


def _chart_name(chart_path: str) -> str:
    return chart_path.rstrip("/").split("/")[-1]


__all__ = ["render_cd_workflow"]
