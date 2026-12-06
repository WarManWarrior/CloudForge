"""IaC bundle orchestration."""

from __future__ import annotations

import json

from cloudforge.compiler.iac.backing_services import from_inputs
from cloudforge.compiler.iac.cd_workflow import render_cd_workflow
from cloudforge.compiler.iac.helm import render_helm
from cloudforge.compiler.iac.models import IaCBundle, ValidationResult
from cloudforge.compiler.iac.terraform import render_terraform
from cloudforge.compiler.iac.validators import validate_iac_bundle
from cloudforge.contracts.models import CalibrationBounds, CompilerConfig, Phase1Artifacts

_VALIDATORS = (
    "terraform_fmt",
    "terraform_validate",
    "tflint",
    "checkov",
    "helm_lint",
    "kubeconform",
)


def render_bundle(
    config: CompilerConfig,
    calibration: CalibrationBounds | None,
    phase1: Phase1Artifacts | None = None,
    *,
    validate: bool = False,
) -> IaCBundle:
    data = from_inputs(config.backing_services)
    terraform_files = render_terraform(config, data, calibration, phase1)
    helm_files = render_helm(config, data, calibration, phase1)
    chart_path = next(
        (
            path.rsplit("/Chart.yaml", 1)[0]
            for path in sorted(helm_files)
            if path.endswith("/Chart.yaml")
        ),
        "deploy/helm/app",
    )
    cd_workflow = render_cd_workflow(config, chart_path)
    if validate:
        validation = validate_iac_bundle(
            terraform_files, helm_files, config.terraform_bin
        )
    else:
        validation = {
            name: ValidationResult(status="skipped") for name in _VALIDATORS
        }
    warnings: list[str] = []
    if not data.redis and not data.postgres and not data.mongodb:
        warnings.append(
            "No backing services were detected; data toggles are off. "
            "Enable them explicitly if the workload needs Redis/Postgres/MongoDB."
        )
    summary = {
        "enabled": True,
        "app_name": config.app_name,
        "chart_path": chart_path,
        "terraform_file_count": len(terraform_files),
        "helm_file_count": len(helm_files),
        "environment": config.environment,
        "aws_region": config.aws_region,
        "data_services": {
            "redis": data.redis,
            "redis_engine": data.redis_engine,
            "postgres": data.postgres,
            "mongodb": data.mongodb,
        },
        "validation": {name: result.status for name, result in validation.items()},
        "honest_validation": True,
    }
    return IaCBundle(
        terraform_files=terraform_files,
        helm_files=helm_files,
        cd_workflow=cd_workflow,
        validation=validation,
        summary=summary,
        warnings=warnings,
    )


def bundle_artifacts(bundle: IaCBundle) -> list[dict[str, str]]:
    """Flatten a bundle into artifact records (name/path/content/media_type)."""
    status = {name: result.status for name, result in bundle.validation.items()}
    artifacts: list[dict[str, str]] = []
    for path, content in sorted(bundle.terraform_files.items()):
        artifacts.append(
            {
                "name": path,
                "path": path,
                "content": content,
                "media_type": "application/x-hcl",
            }
        )
    for path, content in sorted(bundle.helm_files.items()):
        artifacts.append(
            {
                "name": path,
                "path": path,
                "content": content,
                "media_type": "text/yaml",
            }
        )
    artifacts.append(
        {
            "name": ".github/workflows/cd.yml",
            "path": ".github/workflows/cd.yml",
            "content": bundle.cd_workflow,
            "media_type": "text/yaml",
        }
    )
    artifacts.append(
        {
            "name": "iac-validation.json",
            "path": "validation/iac-validation.json",
            "content": json.dumps(
                {
                    "summary": bundle.summary,
                    "validation": {
                        name: result.as_dict()
                        for name, result in bundle.validation.items()
                    },
                    "status": status,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            "media_type": "application/json",
        }
    )
    return artifacts


__all__ = ["bundle_artifacts", "render_bundle"]
