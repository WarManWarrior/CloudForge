# Gate C Full 480-Run Matrix

- **Execution Mode:** `calibrated_simulation`
- **Metric Source:** `simulated_samples`
- **Total Runs:** `480`
- **Primary analysis:** per `(baseline, metric, app, scenario)` cell
- **Multiple comparisons:** Holm-Bonferroni within each metric/app/scenario family

## Per-Cell Statistics

| Baseline | Metric | App | Scenario | n | Mean delta | 95% CI | Holm p | % Improvement |
|---|---|---|---|---:|---:|---|---:|---:|
| `Arm-A-hpa-default` | `p99_latency_ms` | fastapi | S1 | 5 | -1.5649 | [-2.4290, -0.7043] | 0.00219978 | 4.51% |
| `Arm-B-hpa-cpu40-min1` | `p99_latency_ms` | fastapi | S1 | 5 | 5.0031 | [3.9997, 6.0065] | 0.00219978 | -17.78% |
| `Arm-B-hpa-cpu40-min2` | `p99_latency_ms` | fastapi | S1 | 5 | 8.8063 | [7.9578, 9.6547] | 0.00219978 | -36.19% |
| `Arm-B-hpa-cpu50-min1` | `p99_latency_ms` | fastapi | S1 | 5 | 2.9757 | [2.8402, 3.1356] | 0.00219978 | -9.87% |
| `Arm-B-hpa-cpu50-min2` | `p99_latency_ms` | fastapi | S1 | 5 | 8.8063 | [7.9578, 9.6547] | 0.00219978 | -36.19% |
| `Arm-B-hpa-cpu60-min1` | `p99_latency_ms` | fastapi | S1 | 5 | -1.5649 | [-2.4290, -0.7043] | 0.00219978 | 4.51% |
| `Arm-B-hpa-cpu60-min2` | `p99_latency_ms` | fastapi | S1 | 5 | 8.8063 | [7.9578, 9.6547] | 0.00219978 | -36.19% |
| `Arm-C-keda-rate` | `p99_latency_ms` | fastapi | S1 | 5 | 11.1790 | [10.2319, 12.1260] | 0.00219978 | -50.91% |
| `Arm-D-holt-uniform` | `p99_latency_ms` | fastapi | S1 | 5 | 1.8015 | [0.9353, 2.6678] | 0.00219978 | -5.75% |
| `Arm-E-calibrated-hpa` | `p99_latency_ms` | fastapi | S1 | 5 | -4.5074 | [-5.7443, -3.1600] | 0.00219978 | 11.97% |
| `Arm-F-cloudforge-no-ewma` | `p99_latency_ms` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `p99_latency_ms` | fastapi | S2 | 5 | 1.8901 | [1.8538, 1.9265] | 0.00219978 | -7.50% |
| `Arm-B-hpa-cpu40-min1` | `p99_latency_ms` | fastapi | S2 | 5 | 1.8901 | [1.8538, 1.9265] | 0.00219978 | -7.50% |
| `Arm-B-hpa-cpu40-min2` | `p99_latency_ms` | fastapi | S2 | 5 | 7.2973 | [7.1894, 7.4237] | 0.00219978 | -36.85% |
| `Arm-B-hpa-cpu50-min1` | `p99_latency_ms` | fastapi | S2 | 5 | 1.8901 | [1.8538, 1.9265] | 0.00219978 | -7.50% |
| `Arm-B-hpa-cpu50-min2` | `p99_latency_ms` | fastapi | S2 | 5 | 7.2973 | [7.1894, 7.4237] | 0.00219978 | -36.85% |
| `Arm-B-hpa-cpu60-min1` | `p99_latency_ms` | fastapi | S2 | 5 | 1.8901 | [1.8538, 1.9265] | 0.00219978 | -7.50% |
| `Arm-B-hpa-cpu60-min2` | `p99_latency_ms` | fastapi | S2 | 5 | 7.2973 | [7.1894, 7.4237] | 0.00219978 | -36.85% |
| `Arm-C-keda-rate` | `p99_latency_ms` | fastapi | S2 | 5 | 7.4487 | [7.2656, 7.6319] | 0.00219978 | -37.91% |
| `Arm-D-holt-uniform` | `p99_latency_ms` | fastapi | S2 | 5 | 2.6041 | [2.4714, 2.7368] | 0.00219978 | -10.63% |
| `Arm-E-calibrated-hpa` | `p99_latency_ms` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-F-cloudforge-no-ewma` | `p99_latency_ms` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `p99_latency_ms` | fastapi | S3 | 5 | 65.6503 | [48.2921, 83.0085] | 0.00219978 | -12.03% |
| `Arm-B-hpa-cpu40-min1` | `p99_latency_ms` | fastapi | S3 | 5 | 65.6503 | [48.2921, 83.0085] | 0.00219978 | -12.03% |
| `Arm-B-hpa-cpu40-min2` | `p99_latency_ms` | fastapi | S3 | 5 | 469.4065 | [447.9390, 491.3828] | 0.00219978 | -331.06% |
| `Arm-B-hpa-cpu50-min1` | `p99_latency_ms` | fastapi | S3 | 5 | 65.6503 | [48.2921, 83.0085] | 0.00219978 | -12.03% |
| `Arm-B-hpa-cpu50-min2` | `p99_latency_ms` | fastapi | S3 | 5 | 469.4065 | [447.9390, 491.3828] | 0.00219978 | -331.06% |
| `Arm-B-hpa-cpu60-min1` | `p99_latency_ms` | fastapi | S3 | 5 | 65.6503 | [48.2921, 83.0085] | 0.00219978 | -12.03% |
| `Arm-B-hpa-cpu60-min2` | `p99_latency_ms` | fastapi | S3 | 5 | 469.4065 | [447.9390, 491.3828] | 0.00219978 | -331.06% |
| `Arm-C-keda-rate` | `p99_latency_ms` | fastapi | S3 | 5 | 469.4065 | [447.9390, 491.3828] | 0.00219978 | -331.06% |
| `Arm-D-holt-uniform` | `p99_latency_ms` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-E-calibrated-hpa` | `p99_latency_ms` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-F-cloudforge-no-ewma` | `p99_latency_ms` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `p99_latency_ms` | fastapi | S4 | 5 | 2.2309 | [2.1727, 2.2891] | 0.00219978 | -8.24% |
| `Arm-B-hpa-cpu40-min1` | `p99_latency_ms` | fastapi | S4 | 5 | 2.2309 | [2.1727, 2.2891] | 0.00219978 | -8.24% |
| `Arm-B-hpa-cpu40-min2` | `p99_latency_ms` | fastapi | S4 | 5 | 8.5724 | [8.4394, 8.7218] | 0.00219978 | -41.33% |
| `Arm-B-hpa-cpu50-min1` | `p99_latency_ms` | fastapi | S4 | 5 | 2.2309 | [2.1727, 2.2891] | 0.00219978 | -8.24% |
| `Arm-B-hpa-cpu50-min2` | `p99_latency_ms` | fastapi | S4 | 5 | 8.5724 | [8.4394, 8.7218] | 0.00219978 | -41.33% |
| `Arm-B-hpa-cpu60-min1` | `p99_latency_ms` | fastapi | S4 | 5 | 2.2309 | [2.1727, 2.2891] | 0.00219978 | -8.24% |
| `Arm-B-hpa-cpu60-min2` | `p99_latency_ms` | fastapi | S4 | 5 | 8.5724 | [8.4394, 8.7218] | 0.00219978 | -41.33% |
| `Arm-C-keda-rate` | `p99_latency_ms` | fastapi | S4 | 5 | 9.3141 | [9.0686, 9.4581] | 0.00219978 | -46.57% |
| `Arm-D-holt-uniform` | `p99_latency_ms` | fastapi | S4 | 5 | 2.7532 | [2.6947, 2.8129] | 0.00219978 | -10.37% |
| `Arm-E-calibrated-hpa` | `p99_latency_ms` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-F-cloudforge-no-ewma` | `p99_latency_ms` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `p99_latency_ms` | express | S1 | 5 | 1.8305 | [1.7882, 1.8700] | 0.00219978 | -5.97% |
| `Arm-B-hpa-cpu40-min1` | `p99_latency_ms` | express | S1 | 5 | 5.7579 | [5.0326, 6.4308] | 0.00219978 | -21.53% |
| `Arm-B-hpa-cpu40-min2` | `p99_latency_ms` | express | S1 | 5 | 10.0995 | [9.8606, 10.3029] | 0.00219978 | -45.08% |
| `Arm-B-hpa-cpu50-min1` | `p99_latency_ms` | express | S1 | 5 | 1.8305 | [1.7882, 1.8700] | 0.00219978 | -5.97% |
| `Arm-B-hpa-cpu50-min2` | `p99_latency_ms` | express | S1 | 5 | 10.0995 | [9.8606, 10.3029] | 0.00219978 | -45.08% |
| `Arm-B-hpa-cpu60-min1` | `p99_latency_ms` | express | S1 | 5 | 1.8305 | [1.7882, 1.8700] | 0.00219978 | -5.97% |
| `Arm-B-hpa-cpu60-min2` | `p99_latency_ms` | express | S1 | 5 | 10.0995 | [9.8606, 10.3029] | 0.00219978 | -45.08% |
| `Arm-C-keda-rate` | `p99_latency_ms` | express | S1 | 5 | 12.0198 | [11.5360, 12.3578] | 0.00219978 | -58.68% |
| `Arm-D-holt-uniform` | `p99_latency_ms` | express | S1 | 5 | 3.7993 | [3.7295, 3.8483] | 0.00219978 | -13.24% |
| `Arm-E-calibrated-hpa` | `p99_latency_ms` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-F-cloudforge-no-ewma` | `p99_latency_ms` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `p99_latency_ms` | express | S2 | 5 | 1.0132 | [0.9974, 1.0297] | 0.00219978 | -4.30% |
| `Arm-B-hpa-cpu40-min1` | `p99_latency_ms` | express | S2 | 5 | 1.0132 | [0.9974, 1.0297] | 0.00219978 | -4.30% |
| `Arm-B-hpa-cpu40-min2` | `p99_latency_ms` | express | S2 | 5 | 5.6553 | [5.5618, 5.7587] | 0.00219978 | -29.92% |
| `Arm-B-hpa-cpu50-min1` | `p99_latency_ms` | express | S2 | 5 | 1.0132 | [0.9974, 1.0297] | 0.00219978 | -4.30% |
| `Arm-B-hpa-cpu50-min2` | `p99_latency_ms` | express | S2 | 5 | 5.6553 | [5.5618, 5.7587] | 0.00219978 | -29.92% |
| `Arm-B-hpa-cpu60-min1` | `p99_latency_ms` | express | S2 | 5 | 1.0132 | [0.9974, 1.0297] | 0.00219978 | -4.30% |
| `Arm-B-hpa-cpu60-min2` | `p99_latency_ms` | express | S2 | 5 | 5.6553 | [5.5618, 5.7587] | 0.00219978 | -29.92% |
| `Arm-C-keda-rate` | `p99_latency_ms` | express | S2 | 5 | 5.8606 | [5.6354, 6.0859] | 0.00219978 | -31.35% |
| `Arm-D-holt-uniform` | `p99_latency_ms` | express | S2 | 5 | 1.5128 | [1.4117, 1.6140] | 0.00219978 | -6.57% |
| `Arm-E-calibrated-hpa` | `p99_latency_ms` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-F-cloudforge-no-ewma` | `p99_latency_ms` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `p99_latency_ms` | express | S3 | 5 | -1.5614 | [-2.2048, -0.8565] | 0.00219978 | 4.40% |
| `Arm-B-hpa-cpu40-min1` | `p99_latency_ms` | express | S3 | 5 | 3.4330 | [3.1407, 3.7253] | 0.00219978 | -11.25% |
| `Arm-B-hpa-cpu40-min2` | `p99_latency_ms` | express | S3 | 5 | 9.0682 | [8.5192, 9.7241] | 0.00219978 | -36.44% |
| `Arm-B-hpa-cpu50-min1` | `p99_latency_ms` | express | S3 | 5 | 3.4330 | [3.1407, 3.7253] | 0.00219978 | -11.25% |
| `Arm-B-hpa-cpu50-min2` | `p99_latency_ms` | express | S3 | 5 | 9.0682 | [8.5192, 9.7241] | 0.00219978 | -36.44% |
| `Arm-B-hpa-cpu60-min1` | `p99_latency_ms` | express | S3 | 5 | -1.5614 | [-2.2048, -0.8565] | 0.00219978 | 4.40% |
| `Arm-B-hpa-cpu60-min2` | `p99_latency_ms` | express | S3 | 5 | 9.0682 | [8.5192, 9.7241] | 0.00219978 | -36.44% |
| `Arm-C-keda-rate` | `p99_latency_ms` | express | S3 | 5 | 11.2189 | [10.8144, 11.7128] | 0.00219978 | -49.35% |
| `Arm-D-holt-uniform` | `p99_latency_ms` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-E-calibrated-hpa` | `p99_latency_ms` | express | S3 | 5 | -3.8790 | [-4.5486, -3.1556] | 0.00219978 | 10.25% |
| `Arm-F-cloudforge-no-ewma` | `p99_latency_ms` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `p99_latency_ms` | express | S4 | 5 | 1.0944 | [1.0657, 1.1152] | 0.00219978 | -4.49% |
| `Arm-B-hpa-cpu40-min1` | `p99_latency_ms` | express | S4 | 5 | 1.0944 | [1.0657, 1.1152] | 0.00219978 | -4.49% |
| `Arm-B-hpa-cpu40-min2` | `p99_latency_ms` | express | S4 | 5 | 5.9992 | [5.8707, 6.1224] | 0.00219978 | -30.84% |
| `Arm-B-hpa-cpu50-min1` | `p99_latency_ms` | express | S4 | 5 | 1.0944 | [1.0657, 1.1152] | 0.00219978 | -4.49% |
| `Arm-B-hpa-cpu50-min2` | `p99_latency_ms` | express | S4 | 5 | 5.9992 | [5.8707, 6.1224] | 0.00219978 | -30.84% |
| `Arm-B-hpa-cpu60-min1` | `p99_latency_ms` | express | S4 | 5 | 1.0944 | [1.0657, 1.1152] | 0.00219978 | -4.49% |
| `Arm-B-hpa-cpu60-min2` | `p99_latency_ms` | express | S4 | 5 | 5.9992 | [5.8707, 6.1224] | 0.00219978 | -30.84% |
| `Arm-C-keda-rate` | `p99_latency_ms` | express | S4 | 5 | 6.5566 | [6.3259, 6.7026] | 0.00219978 | -34.70% |
| `Arm-D-holt-uniform` | `p99_latency_ms` | express | S4 | 5 | 0.7436 | [0.7064, 0.7716] | 0.00219978 | -3.01% |
| `Arm-E-calibrated-hpa` | `p99_latency_ms` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-F-cloudforge-no-ewma` | `p99_latency_ms` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `sla_violation_rate` | fastapi | S1 | 5 | 0.0001 | [-0.0001, 0.0001] | 0.826717 | -40.09% |
| `Arm-B-hpa-cpu40-min1` | `sla_violation_rate` | fastapi | S1 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | N/A |
| `Arm-B-hpa-cpu40-min2` | `sla_violation_rate` | fastapi | S1 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | N/A |
| `Arm-B-hpa-cpu50-min1` | `sla_violation_rate` | fastapi | S1 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | -601.44% |
| `Arm-B-hpa-cpu50-min2` | `sla_violation_rate` | fastapi | S1 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | N/A |
| `Arm-B-hpa-cpu60-min1` | `sla_violation_rate` | fastapi | S1 | 5 | 0.0001 | [-0.0001, 0.0001] | 0.826717 | -40.09% |
| `Arm-B-hpa-cpu60-min2` | `sla_violation_rate` | fastapi | S1 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | N/A |
| `Arm-C-keda-rate` | `sla_violation_rate` | fastapi | S1 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | N/A |
| `Arm-D-holt-uniform` | `sla_violation_rate` | fastapi | S1 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | N/A |
| `Arm-E-calibrated-hpa` | `sla_violation_rate` | fastapi | S1 | 5 | -0.0004 | [-0.0008, -0.0001] | 0.00879912 | 66.67% |
| `Arm-F-cloudforge-no-ewma` | `sla_violation_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `sla_violation_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `sla_violation_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `sla_violation_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `sla_violation_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `sla_violation_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `sla_violation_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `sla_violation_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `sla_violation_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `sla_violation_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `sla_violation_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `sla_violation_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `sla_violation_rate` | fastapi | S3 | 5 | -0.0684 | [-0.0795, -0.0597] | 0.00219978 | 36.47% |
| `Arm-B-hpa-cpu40-min1` | `sla_violation_rate` | fastapi | S3 | 5 | -0.0683 | [-0.0795, -0.0597] | 0.00219978 | 36.45% |
| `Arm-B-hpa-cpu40-min2` | `sla_violation_rate` | fastapi | S3 | 5 | -0.0636 | [-0.0747, -0.0550] | 0.00219978 | 34.79% |
| `Arm-B-hpa-cpu50-min1` | `sla_violation_rate` | fastapi | S3 | 5 | -0.0683 | [-0.0795, -0.0597] | 0.00219978 | 36.45% |
| `Arm-B-hpa-cpu50-min2` | `sla_violation_rate` | fastapi | S3 | 5 | -0.0636 | [-0.0747, -0.0550] | 0.00219978 | 34.79% |
| `Arm-B-hpa-cpu60-min1` | `sla_violation_rate` | fastapi | S3 | 5 | -0.0683 | [-0.0795, -0.0597] | 0.00219978 | 36.45% |
| `Arm-B-hpa-cpu60-min2` | `sla_violation_rate` | fastapi | S3 | 5 | -0.0636 | [-0.0747, -0.0550] | 0.00219978 | 34.79% |
| `Arm-C-keda-rate` | `sla_violation_rate` | fastapi | S3 | 5 | -0.1191 | [-0.1378, -0.1085] | 0.00219978 | 49.98% |
| `Arm-D-holt-uniform` | `sla_violation_rate` | fastapi | S3 | 5 | 0.0250 | [0.0130, 0.0333] | 0.00219978 | -26.55% |
| `Arm-E-calibrated-hpa` | `sla_violation_rate` | fastapi | S3 | 5 | 0.0566 | [0.0455, 0.0653] | 0.00219978 | -90.49% |
| `Arm-F-cloudforge-no-ewma` | `sla_violation_rate` | fastapi | S3 | 5 | 0.0250 | [0.0130, 0.0333] | 0.00219978 | -26.55% |
| `Arm-A-hpa-default` | `sla_violation_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `sla_violation_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `sla_violation_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `sla_violation_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `sla_violation_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `sla_violation_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `sla_violation_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `sla_violation_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `sla_violation_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `sla_violation_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `sla_violation_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `sla_violation_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0001] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `sla_violation_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0001] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `sla_violation_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0001] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `sla_violation_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0001] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `sla_violation_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0001] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `sla_violation_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0001] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `sla_violation_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0001] | 1 | N/A |
| `Arm-C-keda-rate` | `sla_violation_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0001] | 1 | N/A |
| `Arm-D-holt-uniform` | `sla_violation_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0001] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `sla_violation_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-F-cloudforge-no-ewma` | `sla_violation_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `sla_violation_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `sla_violation_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `sla_violation_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `sla_violation_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `sla_violation_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `sla_violation_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `sla_violation_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `sla_violation_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `sla_violation_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `sla_violation_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `sla_violation_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `sla_violation_rate` | express | S3 | 5 | 0.0001 | [0.0000, 0.0003] | 0.614339 | -80.00% |
| `Arm-B-hpa-cpu40-min1` | `sla_violation_rate` | express | S3 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | -350.00% |
| `Arm-B-hpa-cpu40-min2` | `sla_violation_rate` | express | S3 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | N/A |
| `Arm-B-hpa-cpu50-min1` | `sla_violation_rate` | express | S3 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | -350.00% |
| `Arm-B-hpa-cpu50-min2` | `sla_violation_rate` | express | S3 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | N/A |
| `Arm-B-hpa-cpu60-min1` | `sla_violation_rate` | express | S3 | 5 | 0.0001 | [0.0000, 0.0003] | 0.614339 | -80.00% |
| `Arm-B-hpa-cpu60-min2` | `sla_violation_rate` | express | S3 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | N/A |
| `Arm-C-keda-rate` | `sla_violation_rate` | express | S3 | 5 | 0.0002 | [0.0001, 0.0003] | 0.00879912 | N/A |
| `Arm-D-holt-uniform` | `sla_violation_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-E-calibrated-hpa` | `sla_violation_rate` | express | S3 | 5 | -0.0002 | [-0.0006, -0.0000] | 0.0939906 | 50.00% |
| `Arm-F-cloudforge-no-ewma` | `sla_violation_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `sla_violation_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `sla_violation_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `sla_violation_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `sla_violation_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `sla_violation_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `sla_violation_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `sla_violation_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `sla_violation_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `sla_violation_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `sla_violation_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `sla_violation_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `shed_429_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `shed_429_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `shed_429_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `shed_429_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `shed_429_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `shed_429_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `shed_429_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `shed_429_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `shed_429_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `shed_429_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `shed_429_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `shed_429_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `shed_429_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `shed_429_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `shed_429_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `shed_429_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `shed_429_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `shed_429_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `shed_429_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `shed_429_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `shed_429_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `shed_429_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `shed_429_rate` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `shed_429_rate` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `shed_429_rate` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `shed_429_rate` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `shed_429_rate` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `shed_429_rate` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `shed_429_rate` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `shed_429_rate` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `shed_429_rate` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `shed_429_rate` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `shed_429_rate` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `shed_429_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `shed_429_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `shed_429_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `shed_429_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `shed_429_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `shed_429_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `shed_429_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `shed_429_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `shed_429_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `shed_429_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `shed_429_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `shed_429_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `shed_429_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `shed_429_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `shed_429_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `shed_429_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `shed_429_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `shed_429_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `shed_429_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `shed_429_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `shed_429_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `shed_429_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `shed_429_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `shed_429_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `shed_429_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `shed_429_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `shed_429_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `shed_429_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `shed_429_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `shed_429_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `shed_429_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `shed_429_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `shed_429_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `shed_429_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `shed_429_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `shed_429_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `shed_429_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `shed_429_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `shed_429_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `shed_429_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `shed_429_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `shed_429_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `shed_429_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `shed_429_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `shed_429_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `shed_429_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `shed_429_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `shed_429_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `shed_429_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `shed_429_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `shed_429_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `shed_429_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `shed_429_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `shed_429_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `shed_429_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `error_5xx_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `error_5xx_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `error_5xx_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `error_5xx_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `error_5xx_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `error_5xx_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `error_5xx_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `error_5xx_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `error_5xx_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `error_5xx_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `error_5xx_rate` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `error_5xx_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `error_5xx_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `error_5xx_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `error_5xx_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `error_5xx_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `error_5xx_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `error_5xx_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `error_5xx_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `error_5xx_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `error_5xx_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `error_5xx_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `error_5xx_rate` | fastapi | S3 | 5 | -0.0221 | [-0.0223, -0.0219] | 0.00219978 | 65.76% |
| `Arm-B-hpa-cpu40-min1` | `error_5xx_rate` | fastapi | S3 | 5 | -0.0221 | [-0.0223, -0.0219] | 0.00219978 | 65.76% |
| `Arm-B-hpa-cpu40-min2` | `error_5xx_rate` | fastapi | S3 | 5 | -0.0046 | [-0.0056, -0.0037] | 0.00219978 | 28.34% |
| `Arm-B-hpa-cpu50-min1` | `error_5xx_rate` | fastapi | S3 | 5 | -0.0221 | [-0.0223, -0.0219] | 0.00219978 | 65.76% |
| `Arm-B-hpa-cpu50-min2` | `error_5xx_rate` | fastapi | S3 | 5 | -0.0046 | [-0.0056, -0.0037] | 0.00219978 | 28.34% |
| `Arm-B-hpa-cpu60-min1` | `error_5xx_rate` | fastapi | S3 | 5 | -0.0221 | [-0.0223, -0.0219] | 0.00219978 | 65.76% |
| `Arm-B-hpa-cpu60-min2` | `error_5xx_rate` | fastapi | S3 | 5 | -0.0046 | [-0.0056, -0.0037] | 0.00219978 | 28.34% |
| `Arm-C-keda-rate` | `error_5xx_rate` | fastapi | S3 | 5 | -0.0046 | [-0.0056, -0.0037] | 0.00219978 | 28.34% |
| `Arm-D-holt-uniform` | `error_5xx_rate` | fastapi | S3 | 5 | 0.0001 | [0.0000, 0.0003] | 1 | -0.99% |
| `Arm-E-calibrated-hpa` | `error_5xx_rate` | fastapi | S3 | 5 | 0.0001 | [0.0000, 0.0004] | 0.482952 | -1.23% |
| `Arm-F-cloudforge-no-ewma` | `error_5xx_rate` | fastapi | S3 | 5 | 0.0001 | [0.0000, 0.0003] | 1 | -0.99% |
| `Arm-A-hpa-default` | `error_5xx_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `error_5xx_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `error_5xx_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `error_5xx_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `error_5xx_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `error_5xx_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `error_5xx_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `error_5xx_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `error_5xx_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `error_5xx_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `error_5xx_rate` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `error_5xx_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `error_5xx_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `error_5xx_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `error_5xx_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `error_5xx_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `error_5xx_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `error_5xx_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `error_5xx_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `error_5xx_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `error_5xx_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `error_5xx_rate` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `error_5xx_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `error_5xx_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `error_5xx_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `error_5xx_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `error_5xx_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `error_5xx_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `error_5xx_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `error_5xx_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `error_5xx_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `error_5xx_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `error_5xx_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `error_5xx_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `error_5xx_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `error_5xx_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `error_5xx_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `error_5xx_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `error_5xx_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `error_5xx_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `error_5xx_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `error_5xx_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `error_5xx_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `error_5xx_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `error_5xx_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min1` | `error_5xx_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu40-min2` | `error_5xx_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min1` | `error_5xx_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu50-min2` | `error_5xx_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min1` | `error_5xx_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-B-hpa-cpu60-min2` | `error_5xx_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-C-keda-rate` | `error_5xx_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-D-holt-uniform` | `error_5xx_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-E-calibrated-hpa` | `error_5xx_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-F-cloudforge-no-ewma` | `error_5xx_rate` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `allocated_mem_byte_seconds` | fastapi | S1 | 5 | -6309745807.0000 | [-6395720029.0000, -6223771585.0000] | 0.00219978 | 58.76% |
| `Arm-B-hpa-cpu40-min1` | `allocated_mem_byte_seconds` | fastapi | S1 | 5 | -10336277647.0000 | [-10422251869.0000, -10250303425.0000] | 0.00219978 | 70.01% |
| `Arm-B-hpa-cpu40-min2` | `allocated_mem_byte_seconds` | fastapi | S1 | 5 | -17047164047.0000 | [-17133138269.0000, -16961189825.0000] | 0.00219978 | 79.38% |
| `Arm-B-hpa-cpu50-min1` | `allocated_mem_byte_seconds` | fastapi | S1 | 5 | -9396753551.0000 | [-9579214785.0000, -9214292317.0000] | 0.00219978 | 67.97% |
| `Arm-B-hpa-cpu50-min2` | `allocated_mem_byte_seconds` | fastapi | S1 | 5 | -17047164047.0000 | [-17133138269.0000, -16961189825.0000] | 0.00219978 | 79.38% |
| `Arm-B-hpa-cpu60-min1` | `allocated_mem_byte_seconds` | fastapi | S1 | 5 | -6309745807.0000 | [-6395720029.0000, -6223771585.0000] | 0.00219978 | 58.76% |
| `Arm-B-hpa-cpu60-min2` | `allocated_mem_byte_seconds` | fastapi | S1 | 5 | -17047164047.0000 | [-17133138269.0000, -16961189825.0000] | 0.00219978 | 79.38% |
| `Arm-C-keda-rate` | `allocated_mem_byte_seconds` | fastapi | S1 | 5 | -21207913615.0000 | [-21836015144.0000, -20579812086.0000] | 0.00219978 | 82.73% |
| `Arm-D-holt-uniform` | `allocated_mem_byte_seconds` | fastapi | S1 | 5 | 988703553.0000 | [902729331.0000, 1074677775.0000] | 0.00219978 | -28.75% |
| `Arm-E-calibrated-hpa` | `allocated_mem_byte_seconds` | fastapi | S1 | 5 | 859742220.0000 | [687793776.0000, 1031690664.0000] | 0.00219978 | -24.10% |
| `Arm-F-cloudforge-no-ewma` | `allocated_mem_byte_seconds` | fastapi | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `allocated_mem_byte_seconds` | fastapi | S2 | 5 | -7298449360.0000 | [-7298449360.0000, -7298449360.0000] | 0.00219978 | 67.97% |
| `Arm-B-hpa-cpu40-min1` | `allocated_mem_byte_seconds` | fastapi | S2 | 5 | -7298449360.0000 | [-7298449360.0000, -7298449360.0000] | 0.00219978 | 67.97% |
| `Arm-B-hpa-cpu40-min2` | `allocated_mem_byte_seconds` | fastapi | S2 | 5 | -18035867600.0000 | [-18035867600.0000, -18035867600.0000] | 0.00219978 | 83.99% |
| `Arm-B-hpa-cpu50-min1` | `allocated_mem_byte_seconds` | fastapi | S2 | 5 | -7298449360.0000 | [-7298449360.0000, -7298449360.0000] | 0.00219978 | 67.97% |
| `Arm-B-hpa-cpu50-min2` | `allocated_mem_byte_seconds` | fastapi | S2 | 5 | -18035867600.0000 | [-18035867600.0000, -18035867600.0000] | 0.00219978 | 83.99% |
| `Arm-B-hpa-cpu60-min1` | `allocated_mem_byte_seconds` | fastapi | S2 | 5 | -7298449360.0000 | [-7298449360.0000, -7298449360.0000] | 0.00219978 | 67.97% |
| `Arm-B-hpa-cpu60-min2` | `allocated_mem_byte_seconds` | fastapi | S2 | 5 | -18035867600.0000 | [-18035867600.0000, -18035867600.0000] | 0.00219978 | 83.99% |
| `Arm-C-keda-rate` | `allocated_mem_byte_seconds` | fastapi | S2 | 5 | -17901649872.0000 | [-18841173968.0000, -16962125776.0000] | 0.00219978 | 83.89% |
| `Arm-D-holt-uniform` | `allocated_mem_byte_seconds` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-E-calibrated-hpa` | `allocated_mem_byte_seconds` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-F-cloudforge-no-ewma` | `allocated_mem_byte_seconds` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `allocated_mem_byte_seconds` | fastapi | S3 | 5 | -24358574739.0000 | [-25528803575.0000, -23188345903.0000] | 0.00219978 | 67.97% |
| `Arm-B-hpa-cpu40-min1` | `allocated_mem_byte_seconds` | fastapi | S3 | 5 | -42209532563.0000 | [-42510442340.0000, -41908622786.0000] | 0.00219978 | 78.62% |
| `Arm-B-hpa-cpu40-min2` | `allocated_mem_byte_seconds` | fastapi | S3 | 5 | -47578241683.0000 | [-47879151460.0000, -47277331906.0000] | 0.00219978 | 80.56% |
| `Arm-B-hpa-cpu50-min1` | `allocated_mem_byte_seconds` | fastapi | S3 | 5 | -35095992979.0000 | [-36266221815.0000, -33925764143.0000] | 0.00219978 | 75.36% |
| `Arm-B-hpa-cpu50-min2` | `allocated_mem_byte_seconds` | fastapi | S3 | 5 | -40464702099.0000 | [-41634930935.0000, -39294473263.0000] | 0.00219978 | 77.90% |
| `Arm-B-hpa-cpu60-min1` | `allocated_mem_byte_seconds` | fastapi | S3 | 5 | -26103405203.0000 | [-26404314980.0000, -25802495426.0000] | 0.00219978 | 69.46% |
| `Arm-B-hpa-cpu60-min2` | `allocated_mem_byte_seconds` | fastapi | S3 | 5 | -31472114323.0000 | [-31773024100.0000, -31171204546.0000] | 0.00219978 | 73.28% |
| `Arm-C-keda-rate` | `allocated_mem_byte_seconds` | fastapi | S3 | 5 | -13352721043.0000 | [-13653630820.0000, -13051811266.0000] | 0.00219978 | 53.78% |
| `Arm-D-holt-uniform` | `allocated_mem_byte_seconds` | fastapi | S3 | 5 | -2708187993.0000 | [-2880136437.0000, -2493252438.0000] | 0.00219978 | 19.09% |
| `Arm-E-calibrated-hpa` | `allocated_mem_byte_seconds` | fastapi | S3 | 5 | -3610917324.0000 | [-4341698211.0000, -2880136437.0000] | 0.00219978 | 23.93% |
| `Arm-F-cloudforge-no-ewma` | `allocated_mem_byte_seconds` | fastapi | S3 | 5 | -2708187993.0000 | [-2880136437.0000, -2493252438.0000] | 0.00219978 | 19.09% |
| `Arm-A-hpa-default` | `allocated_mem_byte_seconds` | fastapi | S4 | 5 | -7298449360.0000 | [-7298449360.0000, -7298449360.0000] | 0.00219978 | 67.97% |
| `Arm-B-hpa-cpu40-min1` | `allocated_mem_byte_seconds` | fastapi | S4 | 5 | -7298449360.0000 | [-7298449360.0000, -7298449360.0000] | 0.00219978 | 67.97% |
| `Arm-B-hpa-cpu40-min2` | `allocated_mem_byte_seconds` | fastapi | S4 | 5 | -18035867600.0000 | [-18035867600.0000, -18035867600.0000] | 0.00219978 | 83.99% |
| `Arm-B-hpa-cpu50-min1` | `allocated_mem_byte_seconds` | fastapi | S4 | 5 | -7298449360.0000 | [-7298449360.0000, -7298449360.0000] | 0.00219978 | 67.97% |
| `Arm-B-hpa-cpu50-min2` | `allocated_mem_byte_seconds` | fastapi | S4 | 5 | -18035867600.0000 | [-18035867600.0000, -18035867600.0000] | 0.00219978 | 83.99% |
| `Arm-B-hpa-cpu60-min1` | `allocated_mem_byte_seconds` | fastapi | S4 | 5 | -7298449360.0000 | [-7298449360.0000, -7298449360.0000] | 0.00219978 | 67.97% |
| `Arm-B-hpa-cpu60-min2` | `allocated_mem_byte_seconds` | fastapi | S4 | 5 | -18035867600.0000 | [-18035867600.0000, -18035867600.0000] | 0.00219978 | 83.99% |
| `Arm-C-keda-rate` | `allocated_mem_byte_seconds` | fastapi | S4 | 5 | -20317568976.0000 | [-20586004432.0000, -20049133520.0000] | 0.00219978 | 85.52% |
| `Arm-D-holt-uniform` | `allocated_mem_byte_seconds` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-E-calibrated-hpa` | `allocated_mem_byte_seconds` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-F-cloudforge-no-ewma` | `allocated_mem_byte_seconds` | fastapi | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `allocated_mem_byte_seconds` | express | S1 | 5 | -4432265200.0000 | [-4432265200.0000, -4432265200.0000] | 0.00219978 | 41.28% |
| `Arm-B-hpa-cpu40-min1` | `allocated_mem_byte_seconds` | express | S1 | 5 | -7653490672.0000 | [-7787708400.0000, -7385055216.0000] | 0.00219978 | 54.83% |
| `Arm-B-hpa-cpu40-min2` | `allocated_mem_byte_seconds` | express | S1 | 5 | -15169683440.0000 | [-15169683440.0000, -15169683440.0000] | 0.00219978 | 70.64% |
| `Arm-B-hpa-cpu50-min1` | `allocated_mem_byte_seconds` | express | S1 | 5 | -4432265200.0000 | [-4432265200.0000, -4432265200.0000] | 0.00219978 | 41.28% |
| `Arm-B-hpa-cpu50-min2` | `allocated_mem_byte_seconds` | express | S1 | 5 | -15169683440.0000 | [-15169683440.0000, -15169683440.0000] | 0.00219978 | 70.64% |
| `Arm-B-hpa-cpu60-min1` | `allocated_mem_byte_seconds` | express | S1 | 5 | -4432265200.0000 | [-4432265200.0000, -4432265200.0000] | 0.00219978 | 41.28% |
| `Arm-B-hpa-cpu60-min2` | `allocated_mem_byte_seconds` | express | S1 | 5 | -15169683440.0000 | [-15169683440.0000, -15169683440.0000] | 0.00219978 | 70.64% |
| `Arm-C-keda-rate` | `allocated_mem_byte_seconds` | express | S1 | 5 | -19330433008.0000 | [-20001521648.0000, -18659344368.0000] | 0.00219978 | 75.40% |
| `Arm-D-holt-uniform` | `allocated_mem_byte_seconds` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-E-calibrated-hpa` | `allocated_mem_byte_seconds` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-F-cloudforge-no-ewma` | `allocated_mem_byte_seconds` | express | S1 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `allocated_mem_byte_seconds` | express | S2 | 5 | -4432265200.0000 | [-4432265200.0000, -4432265200.0000] | 0.00219978 | 41.28% |
| `Arm-B-hpa-cpu40-min1` | `allocated_mem_byte_seconds` | express | S2 | 5 | -4432265200.0000 | [-4432265200.0000, -4432265200.0000] | 0.00219978 | 41.28% |
| `Arm-B-hpa-cpu40-min2` | `allocated_mem_byte_seconds` | express | S2 | 5 | -15169683440.0000 | [-15169683440.0000, -15169683440.0000] | 0.00219978 | 70.64% |
| `Arm-B-hpa-cpu50-min1` | `allocated_mem_byte_seconds` | express | S2 | 5 | -4432265200.0000 | [-4432265200.0000, -4432265200.0000] | 0.00219978 | 41.28% |
| `Arm-B-hpa-cpu50-min2` | `allocated_mem_byte_seconds` | express | S2 | 5 | -15169683440.0000 | [-15169683440.0000, -15169683440.0000] | 0.00219978 | 70.64% |
| `Arm-B-hpa-cpu60-min1` | `allocated_mem_byte_seconds` | express | S2 | 5 | -4432265200.0000 | [-4432265200.0000, -4432265200.0000] | 0.00219978 | 41.28% |
| `Arm-B-hpa-cpu60-min2` | `allocated_mem_byte_seconds` | express | S2 | 5 | -15169683440.0000 | [-15169683440.0000, -15169683440.0000] | 0.00219978 | 70.64% |
| `Arm-C-keda-rate` | `allocated_mem_byte_seconds` | express | S2 | 5 | -15035465712.0000 | [-15974989808.0000, -14095941616.0000] | 0.00219978 | 70.45% |
| `Arm-D-holt-uniform` | `allocated_mem_byte_seconds` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-E-calibrated-hpa` | `allocated_mem_byte_seconds` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-F-cloudforge-no-ewma` | `allocated_mem_byte_seconds` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `allocated_mem_byte_seconds` | express | S3 | 5 | -1752575158.0000 | [-1910203984.0000, -1673760745.0000] | 0.00219978 | 16.32% |
| `Arm-B-hpa-cpu40-min1` | `allocated_mem_byte_seconds` | express | S3 | 5 | -7121284278.0000 | [-7278913104.0000, -7042469865.0000] | 0.00219978 | 44.21% |
| `Arm-B-hpa-cpu40-min2` | `allocated_mem_byte_seconds` | express | S3 | 5 | -12489993398.0000 | [-12647622224.0000, -12411178985.0000] | 0.00219978 | 58.16% |
| `Arm-B-hpa-cpu50-min1` | `allocated_mem_byte_seconds` | express | S3 | 5 | -7121284278.0000 | [-7278913104.0000, -7042469865.0000] | 0.00219978 | 44.21% |
| `Arm-B-hpa-cpu50-min2` | `allocated_mem_byte_seconds` | express | S3 | 5 | -12489993398.0000 | [-12647622224.0000, -12411178985.0000] | 0.00219978 | 58.16% |
| `Arm-B-hpa-cpu60-min1` | `allocated_mem_byte_seconds` | express | S3 | 5 | -1752575158.0000 | [-1910203984.0000, -1673760745.0000] | 0.00219978 | 16.32% |
| `Arm-B-hpa-cpu60-min2` | `allocated_mem_byte_seconds` | express | S3 | 5 | -12489993398.0000 | [-12647622224.0000, -12411178985.0000] | 0.00219978 | 58.16% |
| `Arm-C-keda-rate` | `allocated_mem_byte_seconds` | express | S3 | 5 | -15845436598.0000 | [-16003065424.0000, -15766622185.0000] | 0.00219978 | 63.81% |
| `Arm-D-holt-uniform` | `allocated_mem_byte_seconds` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-E-calibrated-hpa` | `allocated_mem_byte_seconds` | express | S3 | 5 | 2679690042.0000 | [2522061216.0000, 2758504455.0000] | 0.00219978 | -42.50% |
| `Arm-F-cloudforge-no-ewma` | `allocated_mem_byte_seconds` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-A-hpa-default` | `allocated_mem_byte_seconds` | express | S4 | 5 | -4432265200.0000 | [-4432265200.0000, -4432265200.0000] | 0.00219978 | 41.28% |
| `Arm-B-hpa-cpu40-min1` | `allocated_mem_byte_seconds` | express | S4 | 5 | -4432265200.0000 | [-4432265200.0000, -4432265200.0000] | 0.00219978 | 41.28% |
| `Arm-B-hpa-cpu40-min2` | `allocated_mem_byte_seconds` | express | S4 | 5 | -15169683440.0000 | [-15169683440.0000, -15169683440.0000] | 0.00219978 | 70.64% |
| `Arm-B-hpa-cpu50-min1` | `allocated_mem_byte_seconds` | express | S4 | 5 | -4432265200.0000 | [-4432265200.0000, -4432265200.0000] | 0.00219978 | 41.28% |
| `Arm-B-hpa-cpu50-min2` | `allocated_mem_byte_seconds` | express | S4 | 5 | -15169683440.0000 | [-15169683440.0000, -15169683440.0000] | 0.00219978 | 70.64% |
| `Arm-B-hpa-cpu60-min1` | `allocated_mem_byte_seconds` | express | S4 | 5 | -4432265200.0000 | [-4432265200.0000, -4432265200.0000] | 0.00219978 | 41.28% |
| `Arm-B-hpa-cpu60-min2` | `allocated_mem_byte_seconds` | express | S4 | 5 | -15169683440.0000 | [-15169683440.0000, -15169683440.0000] | 0.00219978 | 70.64% |
| `Arm-C-keda-rate` | `allocated_mem_byte_seconds` | express | S4 | 5 | -17451384816.0000 | [-17719820272.0000, -17182949360.0000] | 0.00219978 | 73.46% |
| `Arm-D-holt-uniform` | `allocated_mem_byte_seconds` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-E-calibrated-hpa` | `allocated_mem_byte_seconds` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |
| `Arm-F-cloudforge-no-ewma` | `allocated_mem_byte_seconds` | express | S4 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | 0.00% |

## Pareto Frontier

| App | Scenario | Config | Allocated Mem byte-seconds | p99 (ms) | Dominated |
|---|---|---|---:|---:|---|
| fastapi | S1 | `Arm-A-hpa-default` | 10737418240.0 | 34.7040 | True |
| fastapi | S1 | `Arm-B-hpa-cpu40-min1` | 14763950080.0 | 28.1361 | False |
| fastapi | S1 | `Arm-B-hpa-cpu40-min2` | 21474836480.0 | 24.3329 | False |
| fastapi | S1 | `Arm-B-hpa-cpu50-min1` | 13824425984.0 | 30.1635 | False |
| fastapi | S1 | `Arm-B-hpa-cpu50-min2` | 21474836480.0 | 24.3329 | False |
| fastapi | S1 | `Arm-B-hpa-cpu60-min1` | 10737418240.0 | 34.7040 | True |
| fastapi | S1 | `Arm-B-hpa-cpu60-min2` | 21474836480.0 | 24.3329 | False |
| fastapi | S1 | `Arm-C-keda-rate` | 25635586048.0 | 21.9602 | False |
| fastapi | S1 | `Arm-D-holt-uniform` | 3438968880.0 | 31.3377 | False |
| fastapi | S1 | `Arm-E-calibrated-hpa` | 3567930213.0 | 37.6466 | True |
| fastapi | S1 | `Arm-F-cloudforge-no-ewma` | 4427672433.0 | 33.1392 | True |
| fastapi | S1 | `Arm-G-cloudforge-full` | 4427672433.0 | 33.1392 | True |
| fastapi | S2 | `Arm-A-hpa-default` | 10737418240.0 | 25.2081 | True |
| fastapi | S2 | `Arm-B-hpa-cpu40-min1` | 10737418240.0 | 25.2081 | True |
| fastapi | S2 | `Arm-B-hpa-cpu40-min2` | 21474836480.0 | 19.8010 | True |
| fastapi | S2 | `Arm-B-hpa-cpu50-min1` | 10737418240.0 | 25.2081 | True |
| fastapi | S2 | `Arm-B-hpa-cpu50-min2` | 21474836480.0 | 19.8010 | True |
| fastapi | S2 | `Arm-B-hpa-cpu60-min1` | 10737418240.0 | 25.2081 | True |
| fastapi | S2 | `Arm-B-hpa-cpu60-min2` | 21474836480.0 | 19.8010 | True |
| fastapi | S2 | `Arm-C-keda-rate` | 21340618752.0 | 19.6496 | False |
| fastapi | S2 | `Arm-D-holt-uniform` | 3438968880.0 | 24.4942 | False |
| fastapi | S2 | `Arm-E-calibrated-hpa` | 3438968880.0 | 27.0983 | True |
| fastapi | S2 | `Arm-F-cloudforge-no-ewma` | 3438968880.0 | 27.0983 | True |
| fastapi | S2 | `Arm-G-cloudforge-full` | 3438968880.0 | 27.0983 | True |
| fastapi | S3 | `Arm-A-hpa-default` | 35836133376.0 | 545.5451 | True |
| fastapi | S3 | `Arm-B-hpa-cpu40-min1` | 53687091200.0 | 545.5451 | True |
| fastapi | S3 | `Arm-B-hpa-cpu40-min2` | 59055800320.0 | 141.7889 | True |
| fastapi | S3 | `Arm-B-hpa-cpu50-min1` | 46573551616.0 | 545.5451 | True |
| fastapi | S3 | `Arm-B-hpa-cpu50-min2` | 51942260736.0 | 141.7889 | True |
| fastapi | S3 | `Arm-B-hpa-cpu60-min1` | 37580963840.0 | 545.5451 | True |
| fastapi | S3 | `Arm-B-hpa-cpu60-min2` | 42949672960.0 | 141.7889 | True |
| fastapi | S3 | `Arm-C-keda-rate` | 24830279680.0 | 141.7889 | False |
| fastapi | S3 | `Arm-D-holt-uniform` | 14185746630.0 | 611.1954 | True |
| fastapi | S3 | `Arm-E-calibrated-hpa` | 15088475961.0 | 611.1954 | True |
| fastapi | S3 | `Arm-F-cloudforge-no-ewma` | 14185746630.0 | 611.1954 | True |
| fastapi | S3 | `Arm-G-cloudforge-full` | 11477558637.0 | 611.1954 | False |
| fastapi | S4 | `Arm-A-hpa-default` | 10737418240.0 | 27.0842 | True |
| fastapi | S4 | `Arm-B-hpa-cpu40-min1` | 10737418240.0 | 27.0842 | True |
| fastapi | S4 | `Arm-B-hpa-cpu40-min2` | 21474836480.0 | 20.7426 | False |
| fastapi | S4 | `Arm-B-hpa-cpu50-min1` | 10737418240.0 | 27.0842 | True |
| fastapi | S4 | `Arm-B-hpa-cpu50-min2` | 21474836480.0 | 20.7426 | False |
| fastapi | S4 | `Arm-B-hpa-cpu60-min1` | 10737418240.0 | 27.0842 | True |
| fastapi | S4 | `Arm-B-hpa-cpu60-min2` | 21474836480.0 | 20.7426 | False |
| fastapi | S4 | `Arm-C-keda-rate` | 23756537856.0 | 20.0009 | False |
| fastapi | S4 | `Arm-D-holt-uniform` | 3438968880.0 | 26.5618 | False |
| fastapi | S4 | `Arm-E-calibrated-hpa` | 3438968880.0 | 29.3151 | True |
| fastapi | S4 | `Arm-F-cloudforge-no-ewma` | 3438968880.0 | 29.3151 | True |
| fastapi | S4 | `Arm-G-cloudforge-full` | 3438968880.0 | 29.3151 | True |
| express | S1 | `Arm-A-hpa-default` | 10737418240.0 | 30.6713 | True |
| express | S1 | `Arm-B-hpa-cpu40-min1` | 13958643712.0 | 26.7439 | False |
| express | S1 | `Arm-B-hpa-cpu40-min2` | 21474836480.0 | 22.4023 | False |
| express | S1 | `Arm-B-hpa-cpu50-min1` | 10737418240.0 | 30.6713 | True |
| express | S1 | `Arm-B-hpa-cpu50-min2` | 21474836480.0 | 22.4023 | False |
| express | S1 | `Arm-B-hpa-cpu60-min1` | 10737418240.0 | 30.6713 | True |
| express | S1 | `Arm-B-hpa-cpu60-min2` | 21474836480.0 | 22.4023 | False |
| express | S1 | `Arm-C-keda-rate` | 25635586048.0 | 20.4820 | False |
| express | S1 | `Arm-D-holt-uniform` | 6305153040.0 | 28.7025 | False |
| express | S1 | `Arm-E-calibrated-hpa` | 6305153040.0 | 32.5018 | True |
| express | S1 | `Arm-F-cloudforge-no-ewma` | 6305153040.0 | 32.5018 | True |
| express | S1 | `Arm-G-cloudforge-full` | 6305153040.0 | 32.5018 | True |
| express | S2 | `Arm-A-hpa-default` | 10737418240.0 | 23.5413 | True |
| express | S2 | `Arm-B-hpa-cpu40-min1` | 10737418240.0 | 23.5413 | True |
| express | S2 | `Arm-B-hpa-cpu40-min2` | 21474836480.0 | 18.8992 | True |
| express | S2 | `Arm-B-hpa-cpu50-min1` | 10737418240.0 | 23.5413 | True |
| express | S2 | `Arm-B-hpa-cpu50-min2` | 21474836480.0 | 18.8992 | True |
| express | S2 | `Arm-B-hpa-cpu60-min1` | 10737418240.0 | 23.5413 | True |
| express | S2 | `Arm-B-hpa-cpu60-min2` | 21474836480.0 | 18.8992 | True |
| express | S2 | `Arm-C-keda-rate` | 21340618752.0 | 18.6938 | False |
| express | S2 | `Arm-D-holt-uniform` | 6305153040.0 | 23.0417 | False |
| express | S2 | `Arm-E-calibrated-hpa` | 6305153040.0 | 24.5545 | True |
| express | S2 | `Arm-F-cloudforge-no-ewma` | 6305153040.0 | 24.5545 | True |
| express | S2 | `Arm-G-cloudforge-full` | 6305153040.0 | 24.5545 | True |
| express | S3 | `Arm-A-hpa-default` | 10737418240.0 | 35.5144 | True |
| express | S3 | `Arm-B-hpa-cpu40-min1` | 16106127360.0 | 30.5200 | False |
| express | S3 | `Arm-B-hpa-cpu40-min2` | 21474836480.0 | 24.8848 | False |
| express | S3 | `Arm-B-hpa-cpu50-min1` | 16106127360.0 | 30.5200 | False |
| express | S3 | `Arm-B-hpa-cpu50-min2` | 21474836480.0 | 24.8848 | False |
| express | S3 | `Arm-B-hpa-cpu60-min1` | 10737418240.0 | 35.5144 | True |
| express | S3 | `Arm-B-hpa-cpu60-min2` | 21474836480.0 | 24.8848 | False |
| express | S3 | `Arm-C-keda-rate` | 24830279680.0 | 22.7341 | False |
| express | S3 | `Arm-D-holt-uniform` | 8984843082.0 | 33.9530 | False |
| express | S3 | `Arm-E-calibrated-hpa` | 6305153040.0 | 37.8321 | False |
| express | S3 | `Arm-F-cloudforge-no-ewma` | 8984843082.0 | 33.9530 | False |
| express | S3 | `Arm-G-cloudforge-full` | 8984843082.0 | 33.9530 | False |
| express | S4 | `Arm-A-hpa-default` | 10737418240.0 | 24.3601 | False |
| express | S4 | `Arm-B-hpa-cpu40-min1` | 10737418240.0 | 24.3601 | False |
| express | S4 | `Arm-B-hpa-cpu40-min2` | 21474836480.0 | 19.4553 | False |
| express | S4 | `Arm-B-hpa-cpu50-min1` | 10737418240.0 | 24.3601 | False |
| express | S4 | `Arm-B-hpa-cpu50-min2` | 21474836480.0 | 19.4553 | False |
| express | S4 | `Arm-B-hpa-cpu60-min1` | 10737418240.0 | 24.3601 | False |
| express | S4 | `Arm-B-hpa-cpu60-min2` | 21474836480.0 | 19.4553 | False |
| express | S4 | `Arm-C-keda-rate` | 23756537856.0 | 18.8979 | False |
| express | S4 | `Arm-D-holt-uniform` | 6305153040.0 | 24.7109 | False |
| express | S4 | `Arm-E-calibrated-hpa` | 6305153040.0 | 25.4545 | True |
| express | S4 | `Arm-F-cloudforge-no-ewma` | 6305153040.0 | 25.4545 | True |
| express | S4 | `Arm-G-cloudforge-full` | 6305153040.0 | 25.4545 | True |
