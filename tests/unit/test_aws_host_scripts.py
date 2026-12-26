"""The host scripts that recreate CloudForge in another AWS account."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(sys.platform == "win32", reason="host scripts need bash"),
]

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts" / "aws"

FAKE_DOCKER = """#!/bin/bash
echo "$*" >> "$FAKE_LOG"
case "$1 $2" in
  "volume ls") name="${*: -1}"; echo "aws_${name##*=}" ;;
  "volume inspect") echo "$FAKE_VOLUMES/${*: -1}" ;;
esac
"""
# Answers as the metadata service and as a healthy site.
FAKE_CURL = """#!/bin/bash
case "$*" in
  *api/token*) echo token ;;
  *instance-identity*) echo "{ \\"accountId\\" : \\"$FAKE_ACCOUNT\\" }" ;;
esac
"""


class Host:
    """A pretend server: real scripts, with Docker and root faked."""

    def __init__(self, root: Path, account: str = "111111111111") -> None:
        self.volumes = root / "volumes"
        for name in ("data", "deployments", "artifacts"):
            (self.volumes / f"aws_cloudforge-{name}").mkdir(parents=True)
        self.env_file = root / "env"
        self.backups = root / "backups"
        binaries = root / "bin"
        binaries.mkdir()
        for name, text in {
            "docker": FAKE_DOCKER,
            "curl": FAKE_CURL,
            "id": "#!/bin/sh\necho 0\n",
            "chown": "#!/bin/sh\n",
        }.items():
            (binaries / name).write_text(text, encoding="utf-8")
            (binaries / name).chmod(0o755)
        self.environ = {
            **os.environ,
            "PATH": f"{binaries}{os.pathsep}{os.environ['PATH']}",
            "FAKE_ACCOUNT": account,
            "FAKE_LOG": str(root / "docker.log"),
            "FAKE_VOLUMES": str(self.volumes),
            "CLOUDFORGE_ENV_FILE": str(self.env_file),
            "CLOUDFORGE_BACKUP_DIR": str(self.backups),
        }

    def volume(self, name: str) -> Path:
        return self.volumes / f"aws_cloudforge-{name}"

    def add_account(self, account: str) -> None:
        connection = sqlite3.connect(self.volume("data") / "cloudforge.db")
        connection.execute("CREATE TABLE aws_accounts (aws_account_id TEXT, region TEXT)")
        connection.execute("INSERT INTO aws_accounts VALUES (?, 'ap-south-1')", (account,))
        connection.commit()
        connection.close()

    def accounts(self) -> list[str]:
        connection = sqlite3.connect(self.volume("data") / "cloudforge.db")
        rows = [row[0] for row in connection.execute("SELECT aws_account_id FROM aws_accounts")]
        connection.close()
        return rows

    def run(self, script: str, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPTS / script), *args],
            env=self.environ, capture_output=True, text=True, check=False, timeout=60,
        )


def test_a_backup_restores_onto_a_host_in_another_account(tmp_path: Path) -> None:
    old = Host(tmp_path / "old")
    old.add_account("333333333333")
    old.env_file.write_text(
        "CLOUDFORGE_JWT_SECRET=old-secret/with+symbols=&\n"
        "CLOUDFORGE_DOMAIN=old.example\n"
        "CLOUDFORGE_BACKUP_BUCKET=\n",
        encoding="utf-8",
    )
    state = old.volume("deployments") / "dep-1" / "terraform.tfstate"
    state.parent.mkdir()
    state.write_text("state", encoding="utf-8")
    (state.parent / ".terraform").mkdir()
    (state.parent / ".terraform" / "provider").write_text("large", encoding="utf-8")
    saved = old.run("backup.sh")
    assert saved.returncode == 0, saved.stderr
    archive = next(old.backups.glob("cloudforge-*.tar.gz"))
    assert archive.stat().st_mode & 0o077 == 0

    new = Host(tmp_path / "new", account="222222222222")
    new.add_account("999999999999")
    new.env_file.write_text(
        "CLOUDFORGE_JWT_SECRET=new-secret\nCLOUDFORGE_DOMAIN=new.example\n", encoding="utf-8"
    )
    (new.volume("artifacts") / "stale").write_text("x", encoding="utf-8")
    restored = new.run("restore.sh", str(archive))
    assert restored.returncode == 0, restored.stderr

    assert new.accounts() == ["333333333333"]
    assert (new.volume("deployments") / "dep-1" / "terraform.tfstate").read_text() == "state"
    # `terraform init` recreates this; a missing folder is what triggers it.
    assert not (new.volume("deployments") / "dep-1" / ".terraform").exists()
    assert not (new.volume("artifacts") / "stale").exists()
    settings = new.env_file.read_text(encoding="utf-8")
    assert "CLOUDFORGE_JWT_SECRET=old-secret/with+symbols=&\n" in settings
    assert "CLOUDFORGE_DOMAIN=new.example\n" in settings
    assert "old.example" not in settings
    # The new host's own data was saved before it was replaced.
    assert len(list(new.backups.glob("cloudforge-*.tar.gz"))) == 1
    # The owner is told which accounts still trust the old host.
    assert "in AWS account 222222222222, not 111111111111" in restored.stdout
    assert "333333333333 (ap-south-1)" in restored.stdout


def test_restore_refuses_a_file_that_is_not_a_backup(tmp_path: Path) -> None:
    host = Host(tmp_path / "host")
    host.add_account("333333333333")
    host.env_file.write_text("CLOUDFORGE_DOMAIN=a.example\n", encoding="utf-8")
    wrong = tmp_path / "wrong.tar.gz"
    subprocess.run(["tar", "-czf", str(wrong), "-C", str(tmp_path), "host/env"], check=True)
    result = host.run("restore.sh", str(wrong))
    assert result.returncode != 0
    assert "not a CloudForge backup" in result.stderr
    assert host.accounts() == ["333333333333"]


def test_renewed_certificate_reaches_the_site_whatever_its_name(tmp_path: Path) -> None:
    lines = (SCRIPTS / "bootstrap.sh").read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.endswith("deploy/cloudforge.sh <<HOOK"))
    end = lines.index("HOOK", start)
    lineage, site, binaries = (tmp_path / name for name in ("example.sslip.io", "certs", "bin"))
    for folder in (lineage, site, binaries):
        folder.mkdir()
    for name in ("fullchain", "privkey"):
        (lineage / f"{name}.pem").write_text(f"new {name}", encoding="utf-8")
    # Only root may set the owner, so the stand-in just copies.
    fake_install = '#!/bin/bash\ncp "${@: -2:1}" "${@: -1}"\n'
    (binaries / "install").write_text(fake_install, encoding="utf-8")
    (binaries / "install").chmod(0o755)
    path = f"{binaries}{os.pathsep}{os.environ['PATH']}"
    environ = {**os.environ, "PATH": path, "CERT_DIR": str(site)}
    hook = subprocess.run(
        ["bash", "-c", "\n".join(["cat <<HOOK", *lines[start + 1 : end + 1]])],
        env=environ, capture_output=True, text=True, check=True, timeout=30,
    ).stdout
    subprocess.run(
        ["sh", "-c", hook],
        env={**environ, "RENEWED_LINEAGE": str(lineage)}, check=True, timeout=30,
    )
    assert (site / "fullchain.pem").read_text(encoding="utf-8") == "new fullchain"
    assert (site / "privkey.pem").read_text(encoding="utf-8") == "new privkey"


def test_scripts_parse() -> None:
    for script in SCRIPTS.glob("*.sh"):
        subprocess.run(["bash", "-n", str(script)], check=True)


def test_only_the_api_may_reach_instance_metadata() -> None:
    compose = yaml.safe_load(
        (ROOT / "deploy" / "aws" / "docker-compose.aws.yml").read_text(encoding="utf-8")
    )
    bridge = compose["networks"]["cloudforge-api-egress"]["driver_opts"][
        "com.docker.network.bridge.name"
    ]
    guard = (SCRIPTS / "docker-user-guard.sh").read_text(encoding="utf-8")
    assert f'API_BRIDGE="{bridge}"' in guard
    attached = [
        name for name, service in compose["services"].items()
        if "cloudforge-api-egress" in service.get("networks", [])
    ]
    assert attached == ["api"]


class _CloudFormationLoader(yaml.SafeLoader):
    """Reads the short intrinsic tags (!Ref, !Sub) as plain values."""


def _any_tag(loader: yaml.SafeLoader, _suffix: str, node: yaml.Node) -> object:
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_mapping(node, deep=True)


_CloudFormationLoader.add_multi_constructor("!", _any_tag)


def test_host_stack_is_not_tied_to_one_account() -> None:
    text = (ROOT / "deploy" / "aws" / "host.yaml").read_text(encoding="utf-8")
    resources = yaml.load(text, Loader=_CloudFormationLoader)["Resources"]  # noqa: S506
    host = resources["Host"]["Properties"]
    assert host["MetadataOptions"] == {
        "HttpTokens": "required", "HttpPutResponseHopLimit": 2, "HttpEndpoint": "enabled",
    }
    assert host["BlockDeviceMappings"][0]["Ebs"]["Encrypted"] is True
    # Fixed bucket names would collide with the ones in the previous account.
    for bucket in ("TemplateBucket", "BackupBucket"):
        assert "BucketName" not in resources[bucket]["Properties"]
        assert resources[bucket]["DeletionPolicy"] == "Retain"
