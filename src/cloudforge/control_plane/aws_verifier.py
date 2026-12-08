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
            return False, f"AWS AssumeRole failed: {code}"
        except BotoCoreError as exc:
            return False, f"AWS AssumeRole failed: {type(exc).__name__}"
        except Exception:
            return False, "AWS AssumeRole failed: unexpected error"


__all__ = ["AwsConnectionVerifier"]
