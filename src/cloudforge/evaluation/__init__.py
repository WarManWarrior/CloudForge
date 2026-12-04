"""Layer 5 Empirical Evaluation, 7-Arm Benchmarking & Analysis (research-validation)."""

from cloudforge.evaluation.analysis import (
    holm_bonferroni,
    paired_bootstrap_ci,
    pareto_frontier,
    per_cell_comparisons,
    write_evidence_bundle,
)
from cloudforge.evaluation.arms import (
    EXPERIMENT_CONFIGS,
    ArmConfig,
    pilot_configs,
)
from cloudforge.evaluation.harness import (
    run_480_campaign,
    run_pilot_campaign,
    simulate_single_run,
)
from cloudforge.evaluation.scenarios import (
    generate_scenario_windows,
    verify_s3_selective_reprofiling,
)

__all__ = [
    "EXPERIMENT_CONFIGS",
    "ArmConfig",
    "generate_scenario_windows",
    "holm_bonferroni",
    "paired_bootstrap_ci",
    "pareto_frontier",
    "per_cell_comparisons",
    "pilot_configs",
    "run_480_campaign",
    "run_pilot_campaign",
    "simulate_single_run",
    "verify_s3_selective_reprofiling",
    "write_evidence_bundle",
]
