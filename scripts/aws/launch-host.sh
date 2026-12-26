#!/usr/bin/env bash
# Create a complete CloudForge host in the AWS account you are signed in to.
# Run it from AWS CloudShell, or anywhere the AWS CLI is signed in.
#
#   ./scripts/aws/launch-host.sh [Parameter=Value ...]
#
# Examples: DomainName=forge.example.com  InstanceType=t3.xlarge
# Parameters are listed in deploy/aws/host.yaml. STACK_NAME changes the name.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
STACK_NAME="${STACK_NAME:-cloudforge-host}"
REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-$(aws configure get region || true)}}"
[ -n "$REGION" ] || { echo "ERROR: set AWS_REGION, for example AWS_REGION=ap-south-1" >&2; exit 1; }
export AWS_REGION="$REGION" AWS_DEFAULT_REGION="$REGION"

echo "Account: $(aws sts get-caller-identity --query Account --output text)   Region: $REGION"
overrides=("$@")
if ! aws cloudformation describe-stacks --stack-name "$STACK_NAME" >/dev/null 2>&1; then
    # Pinned once. A newer image on a later update would replace the server.
    image="$(aws ssm get-parameter --query Parameter.Value --output text --name \
        /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id)"
    overrides+=("ImageId=$image")
fi

echo "Creating the host. This takes about 20 minutes and starts AWS charges."
aws cloudformation deploy --stack-name "$STACK_NAME" \
    --template-file "$ROOT/deploy/aws/host.yaml" \
    --capabilities CAPABILITY_IAM --disable-rollback --no-fail-on-empty-changeset \
    ${overrides[@]:+--parameter-overrides "${overrides[@]}"}
aws cloudformation describe-stacks --stack-name "$STACK_NAME" \
    --query 'Stacks[0].Outputs[].[OutputKey,OutputValue]' --output table
