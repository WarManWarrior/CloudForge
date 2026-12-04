# Sprint 1 Validation Report — Layer 0: AST-to-Cost Spike

- **Gate Producer:** `ml-calibration`
- **Protocol Version:** `sprint1-layer0-holdout-v1`
- **Corpus Hash:** `de3f85c1533f8831fd8cd18f9a69099941a44ea9eef6dfdba134f685477c4d63`
- **Verdict:** **PASS**

## 1. Pooled Spearman Gate (N = 20)

| Metric | Value | Threshold | Status |
|---|---|---|---|
| CPU Spearman `rho` | `0.6888` | `>= 0.60` | PASS |
| CPU `p`-value (two-sided) | `0.000783671` | `< 0.05` | PASS |
| Memory Spearman `rho` (diagnostic) | `0.2052` | N/A | Diagnostic |
| Memory `p`-value (diagnostic) | `0.385454` | N/A | Diagnostic |

## 2. Per-Framework Diagnostic Correlation

| Framework | N | CPU `rho` | CPU `p` | Memory `rho` (diag) | Memory `p` (diag) |
|---|---|---|---|---|---|
| `fastapi` | 10 | `0.8186` | `0.00378524` | `0.1297` | `0.720944` |
| `express` | 10 | `0.8283` | `0.00307477` | `-0.2091` | `0.562139` |

## 3. Per-Route Static vs. Empirical Measurements

| Route ID | Tier | Static CPU | Empirical CPU (ms/req) | Static Mem | Empirical Mem (B·s/req) | Reqs | Errors | p95 (ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `fastapi:GET:/health` | trivial | 1.00 | 0.6458 | 3.00 | 524.9 | 16735 | 0 | 3.30 |
| `fastapi:GET:/version` | trivial | 1.00 | 0.6235 | 3.00 | 681.2 | 17462 | 0 | 3.19 |
| `fastapi:POST:/user-normalize` | light | 1.00 | 0.6600 | 3.00 | 649.0 | 15945 | 0 | 3.55 |
| `fastapi:GET:/csv-format` | light | 3.70 | 0.6881 | 3.50 | 563.0 | 15719 | 0 | 3.57 |
| `fastapi:GET:/fibonacci-iter` | medium | 2.50 | 0.8622 | 3.00 | 325.9 | 12433 | 0 | 4.80 |
| `fastapi:GET:/prime-sieve` | medium | 7.20 | 1.0731 | 5.50 | 461.2 | 9673 | 0 | 5.36 |
| `fastapi:GET:/hmac-sign` | medium | 3.00 | 1.1730 | 3.00 | 637.0 | 8797 | 0 | 5.90 |
| `fastapi:GET:/scrypt-derive` | heavy_cpu | 10.00 | 9.2454 | 3.00 | 80889.9 | 2180 | 0 | 54.88 |
| `fastapi:GET:/chunk-concat-md` | heavy_mem | 3.00 | 0.7662 | 5.00 | 3611.8 | 13748 | 0 | 3.84 |
| `fastapi:GET:/chunk-concat-lg` | heavy_mem | 4.20 | 1.0029 | 7.50 | 9164.7 | 10203 | 0 | 5.07 |
| `express:GET:/health` | trivial | 0.45 | 0.2324 | 3.00 | 2483.8 | 42575 | 0 | 1.59 |
| `express:GET:/version` | trivial | 0.45 | 0.2624 | 3.00 | 2746.3 | 38117 | 0 | 1.68 |
| `express:POST:/user-normalize` | light | 0.45 | 0.3300 | 3.00 | 3425.6 | 32593 | 0 | 2.14 |
| `express:GET:/csv-format` | light | 1.80 | 0.2744 | 3.50 | 2944.7 | 37129 | 0 | 1.68 |
| `express:GET:/fibonacci-iter` | medium | 1.20 | 0.2613 | 3.00 | 2659.6 | 38523 | 0 | 1.63 |
| `express:GET:/prime-sieve` | medium | 3.55 | 0.2699 | 5.50 | 2598.2 | 38061 | 0 | 1.61 |
| `express:GET:/hmac-sign` | medium | 4.45 | 1.0597 | 5.00 | 10200.7 | 10541 | 0 | 6.57 |
| `express:GET:/scrypt-derive` | heavy_cpu | 9.45 | 8.6802 | 5.00 | 53248.9 | 1199 | 0 | 53.47 |
| `express:GET:/chunk-concat-md` | heavy_mem | 3.95 | 0.4154 | 5.00 | 1201.2 | 31699 | 0 | 2.30 |
| `express:GET:/chunk-concat-lg` | heavy_mem | 4.55 | 0.5812 | 7.50 | 1690.5 | 23819 | 0 | 3.12 |
