# Gate C 40-Run Pilot

- **Execution Mode:** `calibrated_simulation`
- **Metric Source:** `simulated_samples`
- **Total Runs:** `40`
- **Primary analysis:** per `(baseline, metric, app, scenario)` cell
- **Multiple comparisons:** Holm-Bonferroni within each metric/app/scenario family

## Per-Cell Statistics

| Baseline | Metric | App | Scenario | n | Mean delta | 95% CI | Holm p | % Improvement |
|---|---|---|---|---:|---:|---|---:|---:|
| `Arm-A-hpa-default` | `p99_latency_ms` | fastapi | S2 | 5 | 1.8901 | [1.8538, 1.9265] | 0.00019998 | -7.50% |
| `Arm-A-hpa-default` | `p99_latency_ms` | fastapi | S3 | 5 | 65.6503 | [48.2921, 83.0085] | 0.00019998 | -12.03% |
| `Arm-A-hpa-default` | `p99_latency_ms` | express | S2 | 5 | 1.0132 | [0.9974, 1.0297] | 0.00019998 | -4.30% |
| `Arm-A-hpa-default` | `p99_latency_ms` | express | S3 | 5 | -1.5614 | [-2.2048, -0.8565] | 0.00019998 | 4.40% |
| `Arm-A-hpa-default` | `sla_violation_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `sla_violation_rate` | fastapi | S3 | 5 | -0.0684 | [-0.0795, -0.0597] | 0.00019998 | 36.47% |
| `Arm-A-hpa-default` | `sla_violation_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `sla_violation_rate` | express | S3 | 5 | 0.0001 | [0.0000, 0.0003] | 0.153585 | -80.00% |
| `Arm-A-hpa-default` | `shed_429_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `shed_429_rate` | fastapi | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `shed_429_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `shed_429_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `error_5xx_rate` | fastapi | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `error_5xx_rate` | fastapi | S3 | 5 | -0.0221 | [-0.0223, -0.0219] | 0.00019998 | 65.76% |
| `Arm-A-hpa-default` | `error_5xx_rate` | express | S2 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `error_5xx_rate` | express | S3 | 5 | 0.0000 | [0.0000, 0.0000] | 1 | N/A |
| `Arm-A-hpa-default` | `allocated_mem_byte_seconds` | fastapi | S2 | 5 | -7298449360.0000 | [-7298449360.0000, -7298449360.0000] | 0.00019998 | 67.97% |
| `Arm-A-hpa-default` | `allocated_mem_byte_seconds` | fastapi | S3 | 5 | -24358574739.0000 | [-25528803575.0000, -23188345903.0000] | 0.00019998 | 67.97% |
| `Arm-A-hpa-default` | `allocated_mem_byte_seconds` | express | S2 | 5 | -4432265200.0000 | [-4432265200.0000, -4432265200.0000] | 0.00019998 | 41.28% |
| `Arm-A-hpa-default` | `allocated_mem_byte_seconds` | express | S3 | 5 | -1752575158.0000 | [-1910203984.0000, -1673760745.0000] | 0.00019998 | 16.32% |

## Pareto Frontier

| App | Scenario | Config | Allocated Mem byte-seconds | p99 (ms) | Dominated |
|---|---|---|---:|---:|---|
| fastapi | S2 | `Arm-A-hpa-default` | 10737418240.0 | 25.2081 | False |
| fastapi | S2 | `Arm-G-cloudforge-full` | 3438968880.0 | 27.0983 | False |
| fastapi | S3 | `Arm-A-hpa-default` | 35836133376.0 | 545.5451 | False |
| fastapi | S3 | `Arm-G-cloudforge-full` | 11477558637.0 | 611.1954 | False |
| express | S2 | `Arm-A-hpa-default` | 10737418240.0 | 23.5413 | False |
| express | S2 | `Arm-G-cloudforge-full` | 6305153040.0 | 24.5545 | False |
| express | S3 | `Arm-A-hpa-default` | 10737418240.0 | 35.5144 | True |
| express | S3 | `Arm-G-cloudforge-full` | 8984843082.0 | 33.9530 | False |
