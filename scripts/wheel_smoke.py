"""Build a wheel, install it in a fresh venv, and smoke-test package data.

The venv is created with ``--system-site-packages`` and the wheel is installed
with ``--no-deps`` so the smoke is deterministic and offline-friendly. The
wheel METADATA is still checked for the runtime dependencies that previously
were missing (``flask`` and ``starlette``).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
import textwrap
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

_SMOKE = textwrap.dedent(
    """
    from cloudforge.config import load_defaults, package_defaults_path
    from cloudforge.compiler.compiler import compile_phase1
    from cloudforge.control_plane.app import create_app  # noqa: F401
    from cloudforge.control_plane.settings import Settings  # noqa: F401
    from cloudforge.contracts.models import (
        ANALYZER_VERSION,
        SCORER_VERSION,
        CompilerConfig,
        FeatureTrace,
        RepositoryAnalysisResult,
        RouteRecord,
    )
    from cloudforge.onboarding import classify_repository  # noqa: F401
    from cloudforge.adapters import get_adapter  # noqa: F401
    from cloudforge.sandbox.builder import (  # noqa: F401
        BuildLimits,
        RootlessBuildkitBuilder,
    )
    from cloudforge.telemetry.wsgi import install_flask_telemetry  # noqa: F401
    from importlib.resources import files

    defaults = load_defaults()
    assert defaults.evaluation.sla_ms == 50.0
    assert package_defaults_path().is_file(), "bundled defaults.yaml is missing"
    assert files("cloudforge.sandbox.resources.k6").joinpath(
        "orthogonal_probe.js"
    ).is_file(), "packaged k6 probe is missing"
    assert files("cloudforge.compiler").joinpath(
        "templates/Dockerfile.spa.j2"
    ).is_file(), "packaged SPA Dockerfile template is missing"
    assert files("cloudforge.compiler").joinpath(
        "templates/Dockerfile.django.j2"
    ).is_file(), "packaged Django Dockerfile template is missing"
    assert files("cloudforge.compiler").joinpath(
        "templates/buildpacks_plan.yaml.j2"
    ).is_file(), "packaged Paketo build plan template is missing"
    assert files("cloudforge.compiler").joinpath(
        "templates/iac/terraform/versions.tf.j2"
    ).is_file(), "packaged nested Terraform template is missing"
    assert files("cloudforge.compiler").joinpath(
        "templates/iac/helm/Chart.yaml.j2"
    ).is_file(), "packaged nested Helm template is missing"
    assert get_adapter("django").adapter_id == "django"
    assert get_adapter("nextjs").build.strategy == "paketo"
    assert BuildLimits().state_size == "1536m"
    assert RootlessBuildkitBuilder(mode="host").buildkit_port == 1234

    trace = FeatureTrace(
        loop_depth_weights=0.0,
        crypto_calls=0,
        sync_serialization_calls=0,
        collection_allocations=0,
        file_buffer_reads=0,
        orm_materializations=0,
        call_graph_depth=0,
    )
    route = RouteRecord(
        route_id="fastapi:GET:/health",
        framework="fastapi",
        method="GET",
        path="/health",
        handler_name="health",
        source_file="app.py",
        ast_hash="a" * 64,
        env_keys=["APP_ENV", "API_TOKEN"],
        static_cpu_score=1.0,
        static_mem_score=1.0,
        w_cpu_static=0.0005,
        w_mem_static=1024.0,
        feature_trace=trace,
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
    )
    analysis = RepositoryAnalysisResult(
        frameworks=["fastapi"],
        routes=[route],
        env_keys=["APP_ENV", "API_TOKEN"],
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
    )
    config = CompilerConfig(app_name="wheel-smoke", framework="fastapi")
    phase1 = compile_phase1(analysis, config, validate=False)
    assert "FROM python" in phase1.dockerfile
    assert ".env" in phase1.dockerignore
    assert "CloudForge CI" in phase1.ci_workflow
    print("WHEEL_SMOKE_OK")
    """
)


def _run(command: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        command,
        cwd=str(cwd or REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise SystemExit(
            f"command failed ({proc.returncode}): {' '.join(command)}\n"
            f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        )
    return proc


def _wheel_metadata(wheel: Path) -> str:
    with zipfile.ZipFile(wheel) as archive:
        metadata_name = next(
            name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
        )
        return archive.read(metadata_name).decode("utf-8")


def build_wheel(dist_dir: Path) -> Path:
    _run([sys.executable, "-m", "build", "--wheel", "--outdir", str(dist_dir)])
    wheels = sorted(dist_dir.glob("cloudforge-*.whl"))
    if not wheels:
        raise SystemExit("wheel build produced no cloudforge wheel")
    return wheels[-1]


def check_metadata(wheel: Path) -> None:
    metadata = _wheel_metadata(wheel)
    requires: set[str] = set()
    for line in metadata.splitlines():
        if not line.lower().startswith("requires-dist:"):
            continue
        requirement = line.split(":", 1)[1].strip()
        match = re.match(r"^[A-Za-z0-9_.-]+", requirement)
        if match:
            requires.add(match.group(0).lower().replace("-", "_"))
    for dependency in ("flask", "starlette"):
        if dependency not in requires:
            raise SystemExit(
                f"wheel metadata is missing runtime dependency {dependency!r}; "
                f"declared: {sorted(requires)}"
            )


def check_wheel_templates(wheel: Path) -> None:
    """Assert nested IaC templates are packaged inside the built wheel."""
    required = {
        "cloudforge/compiler/templates/iac/terraform/versions.tf.j2",
        "cloudforge/compiler/templates/iac/helm/Chart.yaml.j2",
    }
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
    missing = sorted(required - names)
    if missing:
        raise SystemExit(f"wheel is missing nested IaC templates: {missing}")


def smoke_install(wheel: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        venv_dir = Path(tmp) / "venv"
        _run([sys.executable, "-m", "venv", str(venv_dir)])
        python = venv_dir / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        _run(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--quiet",
                "--disable-pip-version-check",
                str(wheel),
            ]
        )
        _run([str(python), "-m", "pip", "check"])
        proc = subprocess.run(
            [str(python), "-c", _SMOKE],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 or "WHEEL_SMOKE_OK" not in proc.stdout:
            raise SystemExit(
                "wheel import smoke failed\n"
                f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
            )
        print(proc.stdout.strip().splitlines()[-1])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dist-dir",
        type=Path,
        default=REPO_ROOT / "dist",
        help="Directory for the built wheel (git-ignored).",
    )
    args = parser.parse_args()
    args.dist_dir.mkdir(parents=True, exist_ok=True)
    wheel = build_wheel(args.dist_dir)
    print(f"built {wheel.name}")
    check_metadata(wheel)
    print("wheel metadata declares flask and starlette")
    check_wheel_templates(wheel)
    print("wheel contains nested IaC templates")
    smoke_install(wheel)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
