# Sprint 8 Empirical Evaluation Report — 480-Run 7-Arm Campaign

- **Execution Mode:** `calibrated_simulation`
- **Total Runs:** `480` (12 configurations × 2 apps × 4 scenarios × 5 seeds)
- **Memory Cost Policy (`Q-37`):** Allocated (`replica_seconds × requests.memory`); actual `memory.current` efficiency reported alongside.

## 1. Per-Configuration Summary (Averaged Across Apps, Scenarios & Seeds)

| Config | Mode | Mean p95 (ms) | Mean SLA Viol | Shed 429 | 5xx Rate | Replica-s | Mem Eff |
|---|---|---:|---:|---:|---:|---:|---:|
| `Arm-A-static-1` | `calibrated_simulation` | 50.50 | 0.308 | 0.0000 | 0.0270 | 80.0 | 0.207 |
| `Arm-B-hpa-cpu50-min1` | `calibrated_simulation` | 21.21 | 0.000 | 0.0000 | 0.0000 | 169.1 | 0.201 |
| `Arm-B-hpa-cpu50-min2` | `calibrated_simulation` | 19.22 | 0.000 | 0.0000 | 0.0000 | 198.5 | 0.200 |
| `Arm-B-hpa-cpu70-min1` | `calibrated_simulation` | 25.19 | 0.041 | 0.0000 | 0.0015 | 137.0 | 0.202 |
| `Arm-B-hpa-cpu70-min2` | `calibrated_simulation` | 20.13 | 0.000 | 0.0000 | 0.0000 | 177.0 | 0.200 |
| `Arm-B-hpa-cpu85-min1` | `calibrated_simulation` | 28.46 | 0.058 | 0.0000 | 0.0020 | 113.9 | 0.204 |
| `Arm-B-hpa-cpu85-min2` | `calibrated_simulation` | 20.89 | 0.000 | 0.0000 | 0.0000 | 165.8 | 0.200 |
| `Arm-C-keda-rate` | `calibrated_simulation` | 20.33 | 0.000 | 0.0000 | 0.0000 | 178.0 | 0.200 |
| `Arm-D-cloudforge-uncalibrated` | `calibrated_simulation` | 36.30 | 0.189 | 0.0000 | 0.0077 | 106.6 | 0.204 |
| `Arm-E-calibrated-hpa` | `calibrated_simulation` | 25.19 | 0.041 | 0.0000 | 0.0015 | 137.0 | 0.202 |
| `Arm-F-cloudforge-no-ewma` | `calibrated_simulation` | 22.54 | 0.023 | 0.0000 | 0.0009 | 174.6 | 0.200 |
| `Arm-G-cloudforge-full` | `calibrated_simulation` | 22.33 | 0.008 | 0.0046 | 0.0004 | 158.6 | 0.201 |

## 2. Arm-G vs. Baselines (Paired Bootstrap 95% CI & Holm-Bonferroni)

| Baseline | Metric | Mean Delta | Median Delta | % Improvement | 95% CI | Holm p |
|---|---|---:|---:|---:|---|---:|
| `Arm-A-static-1` | `p95_latency_ms` | -28.1659 | -20.9370 | 55.77% | [-34.4888, -21.3380] | 0 |
| `Arm-B-hpa-cpu50-min1` | `p95_latency_ms` | 1.1191 | 0.2045 | -5.28% | [0.2873, 2.0698] | 0 |
| `Arm-B-hpa-cpu50-min2` | `p95_latency_ms` | 3.1189 | 1.9100 | -16.23% | [2.3139, 4.0389] | 0 |
| `Arm-B-hpa-cpu70-min1` | `p95_latency_ms` | -2.8560 | -2.9240 | 11.34% | [-3.6375, -1.9840] | 0 |
| `Arm-B-hpa-cpu70-min2` | `p95_latency_ms` | 2.2063 | 1.6015 | -10.96% | [1.3598, 3.1595] | 0 |
| `Arm-B-hpa-cpu85-min1` | `p95_latency_ms` | -6.1306 | -5.5290 | 21.54% | [-7.2017, -5.0531] | 0 |
| `Arm-B-hpa-cpu85-min2` | `p95_latency_ms` | 1.4417 | -0.0055 | -6.90% | [0.6401, 2.3706] | 0 |
| `Arm-C-keda-rate` | `p95_latency_ms` | 2.0083 | 1.0965 | -9.88% | [1.2454, 2.8894] | 0 |
| `Arm-D-cloudforge-uncalibrated` | `p95_latency_ms` | -13.9631 | -8.7590 | 38.47% | [-18.5946, -9.2189] | 0 |
| `Arm-E-calibrated-hpa` | `p95_latency_ms` | -2.8560 | -2.9240 | 11.34% | [-3.6375, -1.9840] | 0 |
| `Arm-F-cloudforge-no-ewma` | `p95_latency_ms` | -0.2043 | 0.0000 | 0.91% | [-0.7528, 0.2835] | 0.498 |
| `Arm-A-static-1` | `sla_violation_rate` | -0.3000 | -0.2500 | 97.46% | [-0.3844, -0.2062] | 0 |
| `Arm-B-hpa-cpu50-min1` | `sla_violation_rate` | 0.0078 | 0.0000 | 0.00% | [0.0016, 0.0156] | 0.156 |
| `Arm-B-hpa-cpu50-min2` | `sla_violation_rate` | 0.0078 | 0.0000 | 0.00% | [0.0016, 0.0156] | 0.156 |
| `Arm-B-hpa-cpu70-min1` | `sla_violation_rate` | -0.0328 | 0.0000 | 80.77% | [-0.0516, -0.0156] | 0 |
| `Arm-B-hpa-cpu70-min2` | `sla_violation_rate` | 0.0078 | 0.0000 | 0.00% | [0.0016, 0.0156] | 0.156 |
| `Arm-B-hpa-cpu85-min1` | `sla_violation_rate` | -0.0500 | 0.0000 | 86.49% | [-0.0719, -0.0297] | 0 |
| `Arm-B-hpa-cpu85-min2` | `sla_violation_rate` | 0.0078 | 0.0000 | 0.00% | [0.0016, 0.0156] | 0.156 |
| `Arm-C-keda-rate` | `sla_violation_rate` | 0.0078 | 0.0000 | 0.00% | [0.0016, 0.0156] | 0.156 |
| `Arm-D-cloudforge-uncalibrated` | `sla_violation_rate` | -0.1812 | 0.0000 | 95.87% | [-0.2641, -0.0984] | 0 |
| `Arm-E-calibrated-hpa` | `sla_violation_rate` | -0.0328 | 0.0000 | 80.77% | [-0.0516, -0.0156] | 0 |
| `Arm-F-cloudforge-no-ewma` | `sla_violation_rate` | -0.0156 | 0.0000 | 66.67% | [-0.0312, -0.0031] | 0.156 |
| `Arm-A-static-1` | `error_5xx_rate` | -0.0267 | -0.0047 | 98.62% | [-0.0368, -0.0170] | 0 |
| `Arm-B-hpa-cpu50-min1` | `error_5xx_rate` | 0.0004 | 0.0000 | 0.00% | [0.0001, 0.0008] | 0.156 |
| `Arm-B-hpa-cpu50-min2` | `error_5xx_rate` | 0.0004 | 0.0000 | 0.00% | [0.0001, 0.0008] | 0.156 |
| `Arm-B-hpa-cpu70-min1` | `error_5xx_rate` | -0.0011 | 0.0000 | 74.79% | [-0.0019, -0.0005] | 0 |
| `Arm-B-hpa-cpu70-min2` | `error_5xx_rate` | 0.0004 | 0.0000 | 0.00% | [0.0001, 0.0008] | 0.156 |
| `Arm-B-hpa-cpu85-min1` | `error_5xx_rate` | -0.0016 | 0.0000 | 81.04% | [-0.0027, -0.0006] | 0 |
| `Arm-B-hpa-cpu85-min2` | `error_5xx_rate` | 0.0004 | 0.0000 | 0.00% | [0.0001, 0.0008] | 0.156 |
| `Arm-C-keda-rate` | `error_5xx_rate` | 0.0004 | 0.0000 | 0.00% | [0.0001, 0.0008] | 0.156 |
| `Arm-D-cloudforge-uncalibrated` | `error_5xx_rate` | -0.0073 | 0.0000 | 95.13% | [-0.0122, -0.0032] | 0 |
| `Arm-E-calibrated-hpa` | `error_5xx_rate` | -0.0011 | 0.0000 | 74.79% | [-0.0019, -0.0005] | 0 |
| `Arm-F-cloudforge-no-ewma` | `error_5xx_rate` | -0.0005 | 0.0000 | 58.95% | [-0.0012, -0.0001] | 0.156 |
