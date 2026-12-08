"""BYO-AWS connection verification through STS AssumeRole."""

from __future__ import annotations

import boto3
from botocore.exceptions import BotoCoreError, ClientError


class AwsConnectionVerifier:
    """Verify a customer role without exposing boto3 tracebacks to the API."""

    def __init__(self, mode: str = "live") -> None:
        self.mode = mode

    def verify(
        self,
        role_arn: str,
        external_id: str,
        region: str,
        *,
        expected_account_id: str | None = None,
    ) -> tuple[bool, str | None]:
        if self.mode == "mock":
            return True, None
        try:
            sts = boto3.client("sts", region_name=region)
            assumed = sts.assume_role(
                RoleArn=role_arn,
                RoleSessionName="cloudforge-verify",
                ExternalId=external_id,
            )
            credentials = assumed["Credentials"]
            assumed_sts = boto3.client(
                "sts",
                region_name=region,
                aws_access_key_id=credentials["AccessKeyId"],
                aws_secret_access_key=credentials["SecretAccessKey"],
                aws_session_token=credentials["SessionToken"],
            )
            identity = assumed_sts.get_caller_identity()
            account = str(identity.get("Account", ""))
            if expected_account_id and account != expected_account_id:
                return (
                    False,
                    f"AWS identity account {account} does not match role account "
                    f"{expected_account_id}",
                )
            return True, None
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "AccessDenied")
            if code in {"AccessDenied", "AccessDeniedException"}:
                detail = self._account_mismatch_detail(role_arn, region)
                if detail is not None:
                    return False, f"AWS AssumeRole failed: {code}. {detail}"
            return False, f"AWS AssumeRole failed: {code}"
        except BotoCoreError as exc:
            return False, f"AWS AssumeRole failed: {type(exc).__name__}"
        except Exception:
            return False, "AWS AssumeRole failed: unexpected error"

    def _account_mismatch_detail(self, role_arn: str, region: str) -> str | None:
        """Name the caller account when it differs from the role's account.

        STS denies the call before the trust policy can be inspected, so the
        common misconfiguration -- CloudForge running under a different account
        than the stack's ``CloudForgeAccountId`` -- otherwise looks identical to
        a wrong ExternalId. Only an account ID is reported; credentials are never
        included.
        """

        caller = self._caller_account(region)
        parts = role_arn.split(":")
        role_account = parts[4] if len(parts) > 4 else ""
        if caller is None or not role_account or caller == role_account:
            return None
        return (
            f"CloudForge credentials belong to account {caller}, but the role "
            f"trust policy names account {role_account}. Recreate or update the "
            "CloudFormation stack so CloudForgeAccountId is the account CloudForge "
            "runs in, and confirm the ExternalId matches."
        )

    def _caller_account(self, region: str) -> str | None:
        try:
            identity = boto3.client("sts", region_name=region).get_caller_identity()
        except (BotoCoreError, ClientError):
            return None
        account = str(identity.get("Account", "") or "")
        if len(account) == 12 and account.isascii() and account.isdigit():
            return account
        return None


__all__ = ["AwsConnectionVerifier"]
