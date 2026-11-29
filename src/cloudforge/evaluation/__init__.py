"""Layer 5 Empirical Evaluation, 7-Arm Benchmarking & Analysis (research-validation)."""

from cloudforge.evaluation.analysis import (
    compare_arm_g_vs_baselines,
    holm_bonferroni,
    paired_bootstrap_ci,
    write_evidence_bundle,
)
from cloudforge.evaluation.harness import EXPERIMENT_CONFIGS, run_480_campaign, simulate_single_run
from cloudforge.evaluation.scenarios import (
    generate_scenario_windows,
    verify_s3_selective_reprofiling,
)

__all__ = [
    "EXPERIMENT_CONFIGS",
    "compare_arm_g_vs_baselines",
    "generate_scenario_windows",
    "holm_bonferroni",
    "paired_bootstrap_ci",
    "run_480_campaign",
    "simulate_single_run",
    "verify_s3_selective_reprofiling",
    "write_evidence_bundle",
]
