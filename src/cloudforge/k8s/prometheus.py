"""Prometheus scrape configuration synthesis for CloudForge workloads."""

from __future__ import annotations

import yaml


def generate_prometheus_scrape_config(
    namespace: str,
    app_name: str,
    metrics_path: str = "/metrics",
    scrape_interval: str = "5s",
) -> str:
    """Generate a Prometheus scrape_configs YAML targeting `/metrics` on workload pods."""
    cfg = {
        "global": {
            "scrape_interval": scrape_interval,
            "evaluation_interval": scrape_interval,
        },
        "scrape_configs": [
            {
                "job_name": f"cloudforge-{app_name}",
                "metrics_path": metrics_path,
                "kubernetes_sd_configs": [
                    {
                        "role": "pod",
                        "namespaces": {"names": [namespace]},
                    }
                ],
                "relabel_configs": [
                    {
                        "source_labels": ["__meta_kubernetes_pod_label_app"],
                        "action": "keep",
                        "regex": app_name,
                    }
                ],
            }
        ],
    }
    return yaml.safe_dump(cfg, sort_keys=False)
