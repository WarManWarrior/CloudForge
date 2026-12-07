"""Live k3d cluster integration test (kubernetes-observability ownership)."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

import pytest
from kubernetes import client, config

from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.autoscaler.k8s_scaler import KubernetesReplicaScaler
from cloudforge.compiler.compiler import compile_phase1, compile_phase2
from cloudforge.contracts.models import CalibrationBounds, CompilerConfig
from cloudforge.k8s.cluster import (
    apply_yaml_manifests,
    create_k3d_cluster,
    delete_k3d_cluster,
    ensure_namespace,
    import_image_to_k3d,
    wait_and_measure_pod_boot_latency,
)
from cloudforge.sandbox.isolation import generate_sandbox_network_policy

REPO_ROOT = Path(__file__).resolve().parents[2]
_MIB = 1024 * 1024

pytestmark = [pytest.mark.integration, pytest.mark.docker, pytest.mark.k3d]


def test_k3d_cluster_deployment_network_policy_and_scaler() -> None:
    env = os.environ.copy()
    if env.get("USERPROFILE") and "DOCKER_CONFIG" not in env:
        env["DOCKER_CONFIG"] = str(Path(env["USERPROFILE"]) / ".docker-cloudforge")

    analysis = analyze_repository_full(
        REPO_ROOT / "corpus" / "fastapi_app", framework_hint="fastapi"
    )
    cfg = CompilerConfig(
        app_name="k3d-fastapi",
        framework="fastapi",
        image_repo="cloudforge-k3d-demo",
        image_tag="sprint7",
        entrypoint="app:app",
        port=8000,
        namespace="cloudforge-test",
        replicas=1,
        read_only_root_fs=True,
    )
    phase1 = compile_phase1(analysis, cfg)
    image_tag = "cloudforge-k3d-demo:sprint7"
    with tempfile.TemporaryDirectory() as td:
        ctx_dir = Path(td) / "app"
        shutil.copytree(REPO_ROOT / "corpus" / "fastapi_app", ctx_dir)
        (ctx_dir / "Dockerfile").write_text(phase1.dockerfile, encoding="utf-8")
        subprocess.run(
            ["docker", "build", "-t", image_tag, str(ctx_dir)],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )

    cluster_name = f"cloudforge-s7-{uuid.uuid4().hex[:6]}"
    ns = "cloudforge-test"
    try:
        ctx = create_k3d_cluster(cluster_name, agents=0)
        import_image_to_k3d(cluster_name, image_tag)
        ensure_namespace(ctx, ns)

        bounds = CalibrationBounds(
            c_max_cpu_cores=0.5,
            m_idle_bytes=32 * _MIB,
            m_peak_bytes=128 * _MIB,
            c_max_mem_bytes=111 * _MIB,
        )
        compiled = compile_phase2(analysis, bounds, cfg, validate=False)
        netpol = generate_sandbox_network_policy(namespace=ns)
        test_secret = (
            f"apiVersion: v1\nkind: Secret\nmetadata:\n  name: k3d-fastapi-secrets\n"
            f"  namespace: {ns}\ntype: Opaque\nstringData:\n  APP_ENV: k3d-test\n"
        )

        # The rendered deployment reads APP_ENV via configMapKeyRef, so the
        # generated ConfigMap must be applied; otherwise the pod enters
        # CreateContainerConfigError before the container starts.
        apply_yaml_manifests(
            ctx,
            [
                test_secret,
                compiled.k8s_configmap,
                compiled.k8s_deployment,
                compiled.k8s_service,
                netpol,
            ],
            namespace=ns,
        )

        delta_t_boot = wait_and_measure_pod_boot_latency(
            ctx, ns, label_selector="app=k3d-fastapi", timeout_seconds=90
        )
        assert delta_t_boot >= 0.0

        api_client = config.new_client_from_config(context=ctx)
        scaler = KubernetesReplicaScaler(apps_v1_api=client.AppsV1Api(api_client=api_client))
        scaler.scale(ns, "k3d-fastapi", 2)

        apps_v1 = client.AppsV1Api(api_client=api_client)
        dep = apps_v1.read_namespaced_deployment("k3d-fastapi", ns)
        assert dep.spec.replicas == 2
    finally:
        delete_k3d_cluster(cluster_name)
